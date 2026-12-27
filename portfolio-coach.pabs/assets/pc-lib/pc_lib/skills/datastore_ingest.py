"""Datastore ingest skill — stage attachments, rebuild canonical, validate."""

from __future__ import annotations

import json

from pc_lib.analytics import mapping_universe
from pc_lib.canonical import (
    ACCOUNT_HISTORY_DEDUP_KEYS,
    ORDER_DEDUP_KEYS,
    POSITION_LOT_LEVEL_FIELDS,
    DatastoreLayoutError,
    load_canonical,
    validate_layout,
    verify_csv_readback,
    work_dir,
    write_csv,
)
from pc_lib.cli import SkillArgs, SkillResult
from pc_lib.etrade_ingest import stage_inputs
from pc_lib.etrade_rebuild import rebuild_canonical
from pc_lib.validation import collect_fail_closed_errors, validation_metrics


def _dedup_violations(rows: list[dict], keys: list[str]) -> int:
    seen: set[tuple[str, ...]] = set()
    dupes = 0
    for row in rows:
        key = tuple(row.get(k, "") for k in keys)
        if key in seen:
            dupes += 1
        seen.add(key)
    return dupes


def _available_range(datastore) -> tuple[str, str]:
    history = load_canonical(datastore, "account_history.csv")
    orders = load_canonical(datastore, "orders.csv")
    dates: list[str] = []
    for row in history:
        if row.get("ActivityDate"):
            dates.append(row["ActivityDate"][:10])
    for row in orders:
        if row.get("Date"):
            dates.append(row["Date"][:10])
    if not dates:
        return "", ""
    dates.sort()
    return dates[0].replace("-", ""), dates[-1].replace("-", "")


def run(args: SkillArgs) -> SkillResult:
    try:
        layout = validate_layout(args.datastore)
    except DatastoreLayoutError as exc:
        return SkillResult(skill="datastore-ingest", status="error", messages=[str(exc)])

    out = work_dir(args.workspace, "datastore-ingest")
    messages = list(layout.warnings)

    staged, stage_messages = stage_inputs(args.datastore, layout)
    messages.extend(stage_messages)

    positions_before: list[dict[str, str]] = []
    orders_before: list[dict[str, str]] = []
    try:
        positions_before = load_canonical(args.datastore, "positions_lot_level.csv")
    except FileNotFoundError:
        positions_before = []
    try:
        orders_before = load_canonical(args.datastore, "orders.csv")
    except FileNotFoundError:
        orders_before = []
    position_rows_before = len(positions_before)
    symbol_count_before = len(mapping_universe(positions_before, orders_before, None, None))

    rebuild_stats = rebuild_canonical(args.datastore, layout)
    messages.append(
        f"Rebuilt canonical tables at {rebuild_stats['rebuiltAtLocal']}: "
        f"{rebuild_stats['orderRows']} orders, {rebuild_stats['historyRows']} history rows, "
        f"{rebuild_stats.get('cashActivityDailyRows', 0)} cash-activity rows."
    )

    orders = load_canonical(args.datastore, "orders.csv")
    history = load_canonical(args.datastore, "account_history.csv")
    positions_after = load_canonical(args.datastore, "positions_lot_level.csv")
    cash_after = load_canonical(args.datastore, "cash.csv")
    position_rows_after = rebuild_stats.get("positionRows", len(positions_after))
    symbol_count_after = len(mapping_universe(positions_after, orders, None, None))
    symbol_count_delta = symbol_count_after - symbol_count_before
    orders_dedup = _dedup_violations(orders, list(ORDER_DEDUP_KEYS))
    history_dedup = _dedup_violations(history, list(ACCOUNT_HISTORY_DEDUP_KEYS))
    range_start, range_end = _available_range(args.datastore)
    manifest_rows = load_canonical(args.datastore, "ingestion_manifest.csv")
    persist_errors: list[str] = []
    for path, headers, count in (
        (layout.canonical / "positions_lot_level.csv", POSITION_LOT_LEVEL_FIELDS, int(rebuild_stats.get("positionRows", 0))),
        (layout.canonical / "accounts.csv", ["AccountId", "MaskedAccount", "AccountLabel"], int(rebuild_stats.get("accountRows", 0))),
        (layout.canonical / "cash.csv", ["CashConcept", "Amount", "MaskedAccount", "AccountId"], len(cash_after)),
        (layout.canonical / "orders.csv", None, int(rebuild_stats.get("orderRows", 0))),
        (layout.canonical / "account_history.csv", None, int(rebuild_stats.get("historyRows", 0))),
        (layout.canonical / "ingestion_manifest.csv", None, int(rebuild_stats.get("manifestRows", 0))),
    ):
        persist_errors.extend(verify_csv_readback(path, headers, count))
    fail_closed = collect_fail_closed_errors(
        raw_etrade=layout.raw_etrade,
        canonical=layout.canonical,
        positions=positions_after,
        manifest_rows=manifest_rows,
        extra_zero_row_paths=list(rebuild_stats.get("zeroRowRawPaths") or []),
        reported_totals=list(rebuild_stats.get("reportedTotals") or []),
        cash_rows=cash_after,
    )
    fail_closed.extend(persist_errors)
    val_metrics = validation_metrics(fail_closed, orders_dedup, history_dedup)

    merge_rows = staged or [{"OriginalFileName": "", "Action": "none", "Subfolder": "", "SourceHash": "", "StoredFileName": ""}]
    merge_path = write_csv(
        out / "MergeLog.csv",
        ["OriginalFileName", "Action", "Subfolder", "SourceHash", "StoredFileName", "RawStoredPath"],
        [{**row, "RawStoredPath": row.get("RawStoredPath", "")} for row in merge_rows],
    )

    metrics = {
        "layoutResolved": layout.name,
        "filesStaged": str(len([r for r in staged if r.get("Action") == "staged"])),
        "filesSkippedDuplicate": str(len([r for r in staged if r.get("Action") == "skipped_duplicate"])),
        "rebuiltAtLocal": rebuild_stats["rebuiltAtLocal"],
        "orderRows": str(rebuild_stats["orderRows"]),
        "historyRows": str(rebuild_stats["historyRows"]),
        "manifestRows": str(rebuild_stats["manifestRows"]),
        "cashActivityDailyRows": str(rebuild_stats.get("cashActivityDailyRows", 0)),
        "cashBalanceEstimatedRows": str(rebuild_stats.get("cashBalanceEstimatedRows", 0)),
        "incomeEventRows": str(rebuild_stats.get("incomeEventRows", 0)),
        "positionRowsBefore": str(position_rows_before),
        "positionRowsAfter": str(position_rows_after),
        "portfolioSymbolCountBefore": str(symbol_count_before),
        "portfolioSymbolCountAfter": str(symbol_count_after),
        "portfolioSymbolCountDelta": str(symbol_count_delta),
        "ordersDedupViolations": str(orders_dedup),
        "accountHistoryDedupViolations": str(history_dedup),
        "validationPass": val_metrics["validationPass"],
        "validationErrors": val_metrics["validationErrors"],
        "validationErrorCount": val_metrics["validationErrorCount"],
        "availableRangeStart": range_start,
        "availableRangeEnd": range_end,
    }
    met_path = write_csv(out / "Metrics.csv", ["Metric", "Value"], [{"Metric": k, "Value": v} for k, v in metrics.items()])

    fragments = {
        "section1_layout": (
            f"Datastore layout: **{layout.name}**. "
            f"Staged **{metrics['filesStaged']}** new file(s); "
            f"skipped **{metrics['filesSkippedDuplicate']}** duplicate(s)."
        ),
        "section2_attachments": "See `MergeLog.csv` for per-file staging outcomes.",
        "section3_validation": (
            f"Canonical rebuild completed at **{rebuild_stats['rebuiltAtLocal']}**. "
            f"Order dedup violations: **{orders_dedup}**. "
            f"Account history dedup violations: **{history_dedup}**. "
            f"Validation: **{'Pass' if metrics['validationPass'] == 'True' else 'Fail'}**. "
            + (
                f" Fail-closed reasons: {metrics['validationErrors']}."
                if metrics.get("validationErrors")
                else ""
            )
            + " "
            f"Portfolio symbol universe: **{symbol_count_before}** → **{symbol_count_after}** "
            f"(delta **{symbol_count_delta:+d}**; position rows **{position_rows_before}** → **{position_rows_after}**)."
        ),
        "section4_available_range": (
            f"Available activity range after rebuild: **{range_start}** → **{range_end}** "
            "(from canonical orders and account_history)."
        ),
    }
    frag_path = out / "ReportSectionFragments.json"
    frag_path.write_text(json.dumps(fragments, indent=2) + "\n", encoding="utf-8")

    if val_metrics["validationErrors"]:
        messages.append(f"Validation failed (fail-closed): {val_metrics['validationErrors']}")

    return SkillResult(
        skill="datastore-ingest",
        status="ok",
        artifacts=[str(merge_path), str(met_path), str(frag_path)],
        metrics=metrics,
        messages=messages,
    )
