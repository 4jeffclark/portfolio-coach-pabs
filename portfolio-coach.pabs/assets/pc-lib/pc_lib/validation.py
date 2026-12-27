"""Fail-closed datastore validation helpers.

validationPass is False whenever a raw export parsed to 0 rows, a required
canonical table is missing, positions exist with $0 computed market value, or
computed MV fails to reconcile with an export-reported total.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import re
from pc_lib.analytics import symbols_from_positions, total_market_value
from pc_lib.canonical import parse_float


def hashes_match(expected: str, actual: str) -> bool:
    """Compare SHA-256 hex digests. Full hashes or a prefix of at least 16 chars match."""
    exp = (expected or "").strip().lower()
    act = (actual or "").strip().lower()
    if not exp or not act:
        return False
    if exp == act:
        return True
    shorter, longer = (exp, act) if len(exp) <= len(act) else (act, exp)
    return len(shorter) >= 16 and longer.startswith(shorter)


def market_value_reconciles(
    computed: float,
    reported: float,
    rel_tol: float = 0.001,
    abs_tol: float = 0.02,
) -> bool:
    """True when computed NAV (positions MV + PortfolioCashOnDeposit) matches TOTAL."""
    return abs(computed - reported) <= max(abs_tol, rel_tol * max(abs(reported), abs(computed), 1.0))


def portfolio_cash_on_deposit(cash_rows: list[dict[str, str]]) -> float:
    """Sum PortfolioCashOnDeposit only — do not add overlapping BP / withdraw fields."""
    total = 0.0
    for row in cash_rows:
        if (row.get("CashConcept") or "") == "PortfolioCashOnDeposit":
            total += parse_float(row.get("Amount"))
    return total


def raw_portfolio_has_cash_marker(raw_etrade: Path) -> bool:
    """True when a portfolio raw export contains a CASH or Cash on Deposit row."""
    folder = raw_etrade / "portfolio_lot_level"
    if not folder.is_dir():
        return False
    for path in folder.iterdir():
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            continue
        if re.search(r"(?im)^CASH\b", text) or re.search(r"(?i)cash on deposit", text):
            return True
    return False


def _raw_portfolio_present(raw_etrade: Path) -> bool:
    folder = raw_etrade / "portfolio_lot_level"
    if not folder.is_dir():
        return False
    return any(p.is_file() for p in folder.iterdir())


def collect_fail_closed_errors(
    *,
    raw_etrade: Path,
    canonical: Path,
    positions: list[dict[str, str]],
    manifest_rows: list[dict[str, str]],
    extra_zero_row_paths: list[str] | None = None,
    reported_totals: list[tuple[str, float, float]] | None = None,
    hash_drift: bool = False,
    cash_rows: list[dict[str, str]] | None = None,
    cash_expected: bool | None = None,
) -> list[str]:
    """Return explicit error reasons. Empty list means validation may still pass other checks."""
    errors: list[str] = []
    cash_rows = cash_rows or []

    zero_row_paths = list(extra_zero_row_paths or [])
    for row in manifest_rows:
        stored = row.get("RawStoredPath") or row.get("OriginalFileName") or ""
        count_raw = (row.get("RowCount") or "").strip()
        if count_raw == "0":
            if stored and stored not in zero_row_paths:
                zero_row_paths.append(stored)
    for stored in zero_row_paths:
        errors.append(f"raw export {stored or '(unnamed)'} parsed to 0 rows")

    if _raw_portfolio_present(raw_etrade):
        pos_path = canonical / "positions_lot_level.csv"
        if not pos_path.is_file():
            errors.append(
                "required canonical file positions_lot_level.csv is missing "
                "while portfolio raw exports exist"
            )
        elif not positions:
            errors.append(
                "required canonical file positions_lot_level.csv has 0 rows "
                "while portfolio raw exports exist"
            )
        expect_cash = raw_portfolio_has_cash_marker(raw_etrade) if cash_expected is None else cash_expected
        if expect_cash:
            cash_path = canonical / "cash.csv"
            deposits = [
                r for r in cash_rows if (r.get("CashConcept") or "") == "PortfolioCashOnDeposit"
            ]
            if not cash_path.is_file():
                errors.append(
                    "required canonical file cash.csv is missing while portfolio "
                    "raw exports contain CASH"
                )
            elif not deposits:
                errors.append(
                    "cash.csv has no PortfolioCashOnDeposit rows while portfolio "
                    "raw exports contain CASH"
                )

    symbol_count = len(symbols_from_positions(positions))
    if positions or symbol_count:
        computed = total_market_value(positions)
        if computed == 0:
            errors.append(
                f"positions exist ({len(positions)} rows, {symbol_count} symbols) "
                "yet total computed MarketValue is 0"
            )

    for label, computed, reported in reported_totals or []:
        if reported is None:
            continue
        if not market_value_reconciles(computed, reported):
            errors.append(
                f"computed NAV (positions MV + PortfolioCashOnDeposit) {computed:.2f} "
                f"does not reconcile with export reported TOTAL {reported:.2f} ({label})"
            )

    if hash_drift:
        errors.append(
            "ingestion_manifest.csv SourceHash does not match on-disk SHA-256 "
            "(raw bytes, no newline normalization)"
        )

    return errors


def validation_metrics(errors: list[str], orders_dedup: int, history_dedup: int) -> dict[str, Any]:
    reasons = list(errors)
    if orders_dedup:
        reasons.append(f"orders.csv dedup violations: {orders_dedup}")
    if history_dedup:
        reasons.append(f"account_history.csv dedup violations: {history_dedup}")
    return {
        "validationPass": str(not reasons),
        "validationErrors": "; ".join(reasons) if reasons else "",
        "validationErrorCount": str(len(reasons)),
        "ordersDedupViolations": str(orders_dedup),
        "accountHistoryDedupViolations": str(history_dedup),
    }


def parse_reported_total(value: str | None) -> float | None:
    if value is None or str(value).strip() == "":
        return None
    parsed = parse_float(value, default=float("nan"))
    if parsed != parsed:  # NaN
        return None
    return parsed
