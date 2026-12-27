"""Datastore inventory skill."""

from __future__ import annotations

import json
from pathlib import Path

from pc_lib.analytics import snapshot_dates, total_market_value
from pc_lib.canonical import (
    ACCOUNT_HISTORY_DEDUP_KEYS,
    ACCOUNT_HISTORY_FIELDS,
    ACCOUNTS_FIELDS,
    BALANCES_FIELDS,
    CASH_FIELDS,
    CONTENT_HASH_ALGO,
    CONTENT_HASH_NEWLINE_NORMALIZATION,
    DERIVED_CANONICAL_TABLES,
    INGESTION_MANIFEST_FIELDS,
    ORDER_DEDUP_KEYS,
    ORDERS_FIELDS,
    PERSISTENCE_COMPARE_FIELDS,
    POSITION_LOT_LEVEL_FIELDS,
    DatastoreLayoutError,
    canonical_dir,
    date_range_for_table,
    file_sha256,
    load_canonical,
    persistence_compare_row,
    persistence_verified,
    raw_dir,
    read_csv,
    render_persistence_table,
    validate_layout,
    verify_csv_readback,
    work_dir,
    write_csv,
)
from pc_lib.pack_meta import pack_metadata
from pc_lib.cli import SkillArgs, SkillResult
from pc_lib.etrade_ingest import full_file_sha256
from pc_lib.etrade_rebuild import parse_portfolio_export
from pc_lib.validation import (
    collect_fail_closed_errors,
    hashes_match,
    portfolio_cash_on_deposit,
    validation_metrics,
)

RAW_SUBFOLDERS = ("account_history", "balances", "orders", "portfolio_lot_level")


def _row_matches_raw_file(row: dict[str, str], path: Path) -> bool:
    stored = _normalize_stored_path(row.get("RawStoredPath") or "")
    return stored.endswith(path.name) or path.name in stored.split("/")[-1]


def _canonical_reported_totals(
    raw_root: Path,
    positions: list[dict[str, str]],
    cash_rows: list[dict[str, str]],
) -> list[tuple[str, float, float]]:
    """Reconcile each export TOTAL against canonical positions MV + cash on deposit.

    Prefers on-disk canonical rows so empty cash.csv / stale lots fail inventory
    even if a live re-parse of the raw file would now be correct.
    """
    folder = raw_root / "portfolio_lot_level"
    if not folder.is_dir():
        return []
    out: list[tuple[str, float, float]] = []
    for path in sorted(folder.iterdir()):
        if not path.is_file():
            continue
        parsed = parse_portfolio_export(path, "", path.name)
        reported = parsed.get("reportedTotalMarketValue")
        if reported is None:
            continue
        file_pos = [r for r in positions if _row_matches_raw_file(r, path)]
        file_cash = [r for r in cash_rows if _row_matches_raw_file(r, path)]
        if file_pos or file_cash:
            computed = total_market_value(file_pos) + portfolio_cash_on_deposit(file_cash)
        else:
            computed = total_market_value(parsed["positions"]) + portfolio_cash_on_deposit(parsed["cash"])
        out.append((path.name, computed, float(reported)))
    return out


def _normalize_stored_path(path: str) -> str:
    return path.replace("\\", "/").strip().lstrip("./")


def _on_disk_raw_files(datastore: Path, raw_root: Path) -> dict[str, Path]:
    """Map datastore-relative posix paths to on-disk files."""
    root = datastore.expanduser().resolve()
    files: dict[str, Path] = {}
    for sub in RAW_SUBFOLDERS:
        folder = raw_root / sub
        if not folder.is_dir():
            continue
        for path in folder.iterdir():
            if path.is_file():
                files[path.relative_to(root).as_posix()] = path
    return files


def _on_disk_raw_paths(datastore: Path, raw_root: Path) -> set[str]:
    return set(_on_disk_raw_files(datastore, raw_root))


def _manifest_path_aliases(stored: str) -> set[str]:
    normalized = _normalize_stored_path(stored)
    if not normalized:
        return set()
    aliases = {normalized}
    if normalized.startswith("data/raw/"):
        aliases.add(normalized[len("data/") :])
    elif normalized.startswith("raw/"):
        aliases.add(f"data/{normalized}")
    return aliases


def _detect_manifest_drift(
    datastore: Path,
    raw_root: Path,
    manifest_rows: list[dict[str, str]],
) -> tuple[list[dict[str, str]], list[str]]:
    """Compare manifest paths AND SHA-256 content hashes against on-disk raw files.

    SourceHash is SHA-256 of the file's raw bytes with no CRLF/LF normalization
    (see CONTENT_HASH_NEWLINE_NORMALIZATION = "none"). The same digest is written
    at ingest time by full_file_sha256.
    """
    on_disk_files = _on_disk_raw_files(datastore, raw_root)
    on_disk = set(on_disk_files)
    manifest_by_path: dict[str, dict[str, str]] = {}
    manifest_aliases: set[str] = set()
    for row in manifest_rows:
        stored = _normalize_stored_path(row.get("RawStoredPath", ""))
        if not stored:
            continue
        manifest_by_path[stored] = row
        manifest_aliases.update(_manifest_path_aliases(stored))

    drift_rows: list[dict[str, str]] = []
    for stored, row in manifest_by_path.items():
        hits = _manifest_path_aliases(stored) & on_disk
        if not hits:
            drift_rows.append(
                {
                    "DriftType": "manifest_missing_on_disk",
                    "RawStoredPath": stored,
                    "SourceHash": row.get("SourceHash", ""),
                    "ExportType": row.get("ExportType", ""),
                    "Details": "ingestion_manifest.csv references a raw file that is absent on disk",
                }
            )
            continue
        disk_rel = sorted(hits)[0]
        disk_path = on_disk_files[disk_rel]
        actual = full_file_sha256(disk_path)
        expected = row.get("SourceHash", "")
        if expected and not hashes_match(expected, actual):
            drift_rows.append(
                {
                    "DriftType": "content_hash_mismatch",
                    "RawStoredPath": stored,
                    "SourceHash": expected,
                    "ExportType": row.get("ExportType", ""),
                    "Details": (
                        f"on-disk {CONTENT_HASH_ALGO} {actual} does not match manifest "
                        f"SourceHash {expected} (raw bytes, newline normalization="
                        f"{CONTENT_HASH_NEWLINE_NORMALIZATION})"
                    ),
                }
            )

    for disk_path in sorted(on_disk):
        if disk_path not in manifest_aliases:
            drift_rows.append(
                {
                    "DriftType": "disk_not_in_manifest",
                    "RawStoredPath": disk_path,
                    "SourceHash": "",
                    "ExportType": "",
                    "Details": "raw file on disk is not listed in ingestion_manifest.csv",
                }
            )

    messages: list[str] = []
    if drift_rows:
        missing = sum(1 for row in drift_rows if row["DriftType"] == "manifest_missing_on_disk")
        extra = sum(1 for row in drift_rows if row["DriftType"] == "disk_not_in_manifest")
        hash_mismatch = sum(1 for row in drift_rows if row["DriftType"] == "content_hash_mismatch")
        messages.append(
            f"Manifest drift detected: {missing} manifest entry/entries missing on disk, "
            f"{extra} on-disk file(s) not in manifest, "
            f"{hash_mismatch} content-hash mismatch(es). See RawManifestDrift.csv."
        )
    return drift_rows, messages


def _count_rows(rows: list[dict]) -> int:
    return len(rows)


def _account_activity_range(rows: list[dict], account_id: str, col: str) -> tuple[str, str]:
    subset = [r for r in rows if r.get("AccountId") == account_id and r.get(col)]
    if not subset:
        return "", ""
    dates = sorted(r.get(col, "")[:10] for r in subset)
    return dates[0], dates[-1]


def _latest_value(rows: list[dict], account_id: str, date_col: str, value_col: str) -> str:
    subset = [r for r in rows if r.get("AccountId") == account_id and r.get(date_col)]
    if not subset:
        return ""
    latest = max(subset, key=lambda r: r.get(date_col, ""))
    return latest.get(value_col, "")


def _dedup_key_violations(rows: list[dict], keys: list[str]) -> int:
    seen: set[tuple[str, ...]] = set()
    dupes = 0
    for row in rows:
        key = tuple(row.get(k, "") for k in keys)
        if key in seen:
            dupes += 1
        seen.add(key)
    return dupes


def _build_section_fragments(
    layout_name: str,
    inventory_rows: list[dict],
    coverage_rows: list[dict],
    metrics: dict[str, str],
    derived_rows: list[dict[str, str]],
) -> dict[str, str]:
    canon_count = len([r for r in inventory_rows if r.get("ArtifactType") == "canonical"])
    derived_count = len([r for r in inventory_rows if r.get("ArtifactType") == "derived"])
    raw_count = len([r for r in inventory_rows if r.get("ArtifactType") == "raw"])
    orders_row = next((r for r in inventory_rows if r.get("Name") == "orders.csv"), {})

    derived_lines = []
    for row in derived_rows:
        name = row.get("Name", "")
        rows = row.get("RowCount", "0")
        dmin = row.get("DateMin", "")
        dmax = row.get("DateMax", "")
        range_text = f"{dmin} -> {dmax}" if dmin and dmax else "n/a"
        derived_lines.append(f"- `{name}`: {rows} rows ({range_text})")

    section4 = (
        "Cash and income derived tables profiled from canonical rebuild output. "
        f"Cash table present: {metrics.get('cashTablePresent', 'false')}.\n\n"
        + ("\n".join(derived_lines) if derived_lines else "- No derived tables present on disk.")
    )

    manifest_rows = metrics.get("ingestionManifestRows", "0")
    drift_note = ""
    if metrics.get("manifestDriftDetected") == "True":
        drift_note = (
            f" **Manifest drift:** {metrics.get('manifestMissingOnDiskCount', '0')} manifest "
            f"entry/entries missing on disk; {metrics.get('diskNotInManifestCount', '0')} on-disk "
            "file(s) not in manifest. See `RawManifestDrift.csv`."
        )

    section5 = (
        f"Layout resolved: {layout_name}. "
        f"Order dedup key violations: {metrics.get('ordersDedupViolations', '0')}. "
        f"Account history dedup violations: {metrics.get('accountHistoryDedupViolations', '0')}. "
        f"Manifest rows: {manifest_rows}; on-disk raw files: {raw_count}. "
        f"Manifest drift: {'detected' if metrics.get('manifestDriftDetected') == 'True' else 'none'}. "
        f"Content-hash mismatches: {metrics.get('contentHashMismatchCount', '0')}. "
        f"Validation: {'Pass' if metrics.get('validationPass') == 'True' else 'Fail'}"
        + (
            f" ({metrics.get('validationErrors')})"
            if metrics.get("validationErrors")
            else ""
        )
        + ". See `Metrics.csv` for summary flags."
    )

    return {
        "section1_inventory": (
            f"Datastore layout: **{layout_name}**. "
            f"Indexed {raw_count} raw file(s), {canon_count} core canonical table(s), "
            f"and {derived_count} derived table(s). "
            f"Ingestion manifest lists {manifest_rows} raw export(s).{drift_note} "
            f"See `DataStoreInventory.csv` for row counts, date ranges, and hashes."
        ),
        "section2_account_coverage": (
            f"Profiled {len(coverage_rows)} account(s). "
            "Per-account activity ranges, balances, and row counts are in `AccountCoverage.csv`."
        ),
        "section3_activity_coverage": (
            "Activity coverage derived from canonical orders and account_history tables. "
            f"Orders date range (canonical): {orders_row.get('DateMin', 'n/a')} → {orders_row.get('DateMax', 'n/a')}. "
            f"Position snapshots: {metrics.get('positionSnapshotCount', '0')} "
            f"({metrics.get('positionSnapshotDateMin', 'n/a')} → {metrics.get('positionSnapshotDateMax', 'n/a')})."
            + (
                " **Warning:** fewer than two position snapshots — period weight reconstruction may use earliest-snapshot fallback."
                if metrics.get("positionSnapshotSparseWarn") == "True"
                else ""
            )
        ),
        "section4_cash_income": section4,
        "section5_data_quality": section5,
    }


def run(args: SkillArgs) -> SkillResult:
    try:
        layout = validate_layout(args.datastore)
    except DatastoreLayoutError as exc:
        return SkillResult(skill="datastore-inventory", status="error", messages=[str(exc)])

    out = work_dir(args.workspace, "datastore-inventory")
    canon = canonical_dir(args.datastore)
    raw = raw_dir(args.datastore)
    messages = list(layout.warnings)

    inventory_rows: list[dict[str, str]] = []
    for sub in RAW_SUBFOLDERS:
        folder = raw / sub
        if folder.is_dir():
            for f in sorted(folder.glob("*")):
                if f.is_file():
                    inventory_rows.append(
                        {
                            "ArtifactType": "raw",
                            "Name": f.name,
                            "Subfolder": sub,
                            "RowCount": "",
                            "DateMin": "",
                            "DateMax": "",
                            "Sha256Prefix": file_sha256(f),
                        }
                    )

    canonical_tables = [
        "accounts.csv",
        "account_history.csv",
        "balances.csv",
        "cash.csv",
        "orders.csv",
        "positions_lot_level.csv",
        "ingestion_manifest.csv",
    ]
    for name in canonical_tables:
        path = canon / name
        rows = read_csv(path) if path.is_file() else []
        dmin, dmax = date_range_for_table(rows, name)
        inventory_rows.append(
            {
                "ArtifactType": "canonical",
                "Name": name,
                "Subfolder": "canonical",
                "RowCount": str(_count_rows(rows)),
                "DateMin": dmin,
                "DateMax": dmax,
                "Sha256Prefix": file_sha256(path) if path.is_file() else "",
            }
        )

    derived_inventory_rows: list[dict[str, str]] = []
    for name in DERIVED_CANONICAL_TABLES:
        path = canon / name
        rows = read_csv(path) if path.is_file() else []
        dmin, dmax = date_range_for_table(rows, name)
        derived_inventory_rows.append(
            {
                "ArtifactType": "derived",
                "Name": name,
                "Subfolder": "canonical",
                "RowCount": str(_count_rows(rows)),
                "DateMin": dmin,
                "DateMax": dmax,
                "Sha256Prefix": file_sha256(path) if path.is_file() else "",
            }
        )
        inventory_rows.append(derived_inventory_rows[-1])

    orders = load_canonical(args.datastore, "orders.csv")
    history = load_canonical(args.datastore, "account_history.csv")
    balances = load_canonical(args.datastore, "balances.csv")
    positions = load_canonical(args.datastore, "positions_lot_level.csv")
    pos_snaps = snapshot_dates(positions)
    pos_snap_count = len(pos_snaps)
    pos_snap_min = pos_snaps[0] if pos_snaps else ""
    pos_snap_max = pos_snaps[-1] if pos_snaps else ""
    pos_snap_sparse = pos_snap_count < 2

    accounts = load_canonical(args.datastore, "accounts.csv")

    coverage_rows: list[dict[str, str]] = []
    for acct in accounts:
        aid = acct.get("AccountId", "")
        acct_orders = [r for r in orders if r.get("AccountId") == aid]
        acct_history = [r for r in history if r.get("AccountId") == aid]
        order_dmin, order_dmax = _account_activity_range(acct_orders, aid, "Date")
        hist_dmin, hist_dmax = _account_activity_range(acct_history, aid, "ActivityDate")
        if not hist_dmin:
            hist_dmin, hist_dmax = _account_activity_range(acct_history, aid, "ActivityDateTime")
        latest_balance = _latest_value(balances, aid, "AsOfLocal", "LiveAccountValue")
        latest_as_of = _latest_value(balances, aid, "AsOfLocal", "AsOfLocal")
        gaps: list[str] = []
        if not acct_orders:
            gaps.append("no_orders")
        if not acct_history:
            gaps.append("no_account_history")
        if not latest_as_of:
            gaps.append("no_balance_snapshot")
        coverage_rows.append(
            {
                "AccountId": aid,
                "MaskedAccount": acct.get("MaskedAccount", ""),
                "AccountLabel": acct.get("AccountLabel", ""),
                "OrderRows": str(len(acct_orders)),
                "AccountHistoryRows": str(len(acct_history)),
                "OrderDateMin": order_dmin,
                "OrderDateMax": order_dmax,
                "ActivityDateMin": hist_dmin,
                "ActivityDateMax": hist_dmax,
                "LatestBalanceAsOf": latest_as_of,
                "LatestLiveAccountValue": latest_balance,
                "PositionRows": str(len([r for r in positions if r.get("AccountId") == aid])),
                "CoverageGaps": ";".join(gaps) if gaps else "",
                "Notes": "",
            }
        )

    orders_dedup = _dedup_key_violations(orders, list(ORDER_DEDUP_KEYS))
    history_dedup = _dedup_key_violations(history, list(ACCOUNT_HISTORY_DEDUP_KEYS))
    cash_path = canon / "cash.csv"
    cash_rows = load_canonical(args.datastore, "cash.csv")
    manifest_rows = load_canonical(args.datastore, "ingestion_manifest.csv")
    drift_rows, drift_messages = _detect_manifest_drift(args.datastore, raw, manifest_rows)
    raw_file_count = len([r for r in inventory_rows if r["ArtifactType"] == "raw"])
    missing_on_disk = sum(1 for row in drift_rows if row["DriftType"] == "manifest_missing_on_disk")
    not_in_manifest = sum(1 for row in drift_rows if row["DriftType"] == "disk_not_in_manifest")
    hash_mismatch = sum(1 for row in drift_rows if row["DriftType"] == "content_hash_mismatch")
    reported_totals = _canonical_reported_totals(raw, positions, cash_rows)
    dest_header_specs = {
        "positions_lot_level.csv": POSITION_LOT_LEVEL_FIELDS,
        "cash.csv": CASH_FIELDS,
        "accounts.csv": ACCOUNTS_FIELDS,
        "ingestion_manifest.csv": INGESTION_MANIFEST_FIELDS,
        "orders.csv": ORDERS_FIELDS,
        "account_history.csv": ACCOUNT_HISTORY_FIELDS,
        "balances.csv": BALANCES_FIELDS,
    }
    persist_errors: list[str] = []
    persist_rows: list[dict[str, str]] = []
    for name, headers in dest_header_specs.items():
        dest = canon / name
        persist_errors.extend(verify_csv_readback(dest, headers))
        dest_bytes = dest.read_bytes() if dest.is_file() else b""
        persist_rows.append(
            persistence_compare_row(
                destination=dest,
                local_bytes=dest_bytes if dest_bytes else None,
                expected_headers=headers,
                kind="csv",
            )
        )
    local_fail = collect_fail_closed_errors(
        raw_etrade=raw,
        canonical=canon,
        positions=positions,
        manifest_rows=manifest_rows,
        hash_drift=hash_mismatch > 0,
        cash_rows=cash_rows,
        reported_totals=reported_totals,
    )
    local_metrics = validation_metrics(local_fail, orders_dedup, history_dedup)
    local_pass = local_metrics["validationPass"] == "True"
    persist_ok = persistence_verified(persist_rows) if persist_rows else False
    fail_closed = list(local_fail)
    fail_closed.extend(persist_errors)
    val_metrics = validation_metrics(fail_closed, orders_dedup, history_dedup)
    overall_pass = local_pass and persist_ok
    val_metrics["validationPass"] = str(overall_pass)

    metrics: dict[str, str] = {
        "canonicalTableCount": str(sum(1 for n in canonical_tables if (canon / n).is_file())),
        "derivedTableCount": str(sum(1 for n in DERIVED_CANONICAL_TABLES if (canon / n).is_file())),
        "rawFileCount": str(raw_file_count),
        "layoutResolved": layout.name,
        "cashTablePresent": str(cash_path.is_file()),
        "ingestionManifestRows": str(len(manifest_rows)),
        "manifestDriftDetected": str(bool(drift_rows)),
        "manifestMissingOnDiskCount": str(missing_on_disk),
        "diskNotInManifestCount": str(not_in_manifest),
        "contentHashMismatchCount": str(hash_mismatch),
        "contentHashAlgo": CONTENT_HASH_ALGO,
        "contentHashNewlineNormalization": CONTENT_HASH_NEWLINE_NORMALIZATION,
        "manifestDriftPass": str(not drift_rows),
        "ordersDedupViolations": str(orders_dedup),
        "accountHistoryDedupViolations": str(history_dedup),
        "localValidationPass": str(local_pass),
        "persistenceVerified": str(persist_ok),
        "validationPass": str(overall_pass),
        "validationErrors": val_metrics["validationErrors"],
        "validationErrorCount": val_metrics["validationErrorCount"],
        **pack_metadata(),
        "accountCount": str(len(accounts)),
        "positionSnapshotCount": str(pos_snap_count),
        "positionSnapshotDateMin": pos_snap_min,
        "positionSnapshotDateMax": pos_snap_max,
        "positionSnapshotSparseWarn": str(pos_snap_sparse),
    }
    for row in derived_inventory_rows:
        metric_key = row["Name"].replace(".csv", "Rows")
        metrics[metric_key] = row["RowCount"]

    inv_path = write_csv(
        out / "DataStoreInventory.csv",
        ["ArtifactType", "Name", "Subfolder", "RowCount", "DateMin", "DateMax", "Sha256Prefix"],
        inventory_rows,
    )
    cov_path = write_csv(
        out / "AccountCoverage.csv",
        [
            "AccountId",
            "MaskedAccount",
            "AccountLabel",
            "OrderRows",
            "AccountHistoryRows",
            "OrderDateMin",
            "OrderDateMax",
            "ActivityDateMin",
            "ActivityDateMax",
            "LatestBalanceAsOf",
            "LatestLiveAccountValue",
            "PositionRows",
            "CoverageGaps",
            "Notes",
        ],
        coverage_rows,
    )
    met_path = write_csv(
        out / "Metrics.csv",
        ["Metric", "Value"],
        [{"Metric": k, "Value": v} for k, v in metrics.items()],
    )
    drift_path = write_csv(
        out / "RawManifestDrift.csv",
        ["DriftType", "RawStoredPath", "SourceHash", "ExportType", "Details"],
        drift_rows,
    )
    persist_path = write_csv(
        out / "PersistenceVerification.csv",
        PERSISTENCE_COMPARE_FIELDS,
        persist_rows,
    )

    fragments = _build_section_fragments(layout.name, inventory_rows, coverage_rows, metrics, derived_inventory_rows)
    fragments["section_persistence"] = (
        "Validated persisted remote `{userDatastore}` canonical files "
        f"(localValidationPass={local_pass}; persistenceVerified={persist_ok}). "
        "Do not trust a workspace copy or a self-attested datastore-merge-complete gate.\n\n"
        + render_persistence_table(persist_rows)
    )
    frag_path = out / "ReportSectionFragments.json"
    frag_path.write_text(json.dumps(fragments, indent=2) + "\n", encoding="utf-8")

    extra_msgs: list[str] = []
    if val_metrics["validationErrors"]:
        extra_msgs.append(f"Validation failed (fail-closed): {val_metrics['validationErrors']}")
    if not persist_ok:
        extra_msgs.append(
            "Persistence verification failed on remote {userDatastore} canonical files."
        )
    if not overall_pass:
        extra_msgs.append(
            "Overall pass requires localValidationPass AND persistenceVerified; run failed."
        )

    return SkillResult(
        skill="datastore-inventory",
        status="ok" if overall_pass else "error",
        artifacts=[
            str(inv_path), str(cov_path), str(met_path), str(drift_path),
            str(persist_path), str(frag_path),
        ],
        metrics={k: v for k, v in metrics.items()},
        messages=messages + drift_messages + extra_msgs + [
            "Wrote datastore inventory artifacts and report section fragments"
        ],
    )
