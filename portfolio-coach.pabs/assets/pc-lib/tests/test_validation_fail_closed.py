"""Fail-closed validation: 0-row parse, missing canonical positions, $0 MV."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from pc_lib.canonical import ROW_TYPE_POSITION_SUMMARY, write_csv
from pc_lib.cli import SkillArgs
from pc_lib.etrade_rebuild import parse_portfolio_export, rebuild_canonical
from pc_lib.skills import datastore_ingest, datastore_inventory
from pc_lib.validation import collect_fail_closed_errors, validation_metrics

from synthetic_fixtures import VIEW_SUMMARY_ALL_POSITIONS_CSV, VIEW_SUMMARY_EMPTY_HOLDINGS_CSV


def _layout_dirs(root: Path) -> tuple[Path, Path]:
    raw = root / "data" / "raw" / "etrade"
    canon = root / "data" / "canonical"
    (raw / "portfolio_lot_level").mkdir(parents=True, exist_ok=True)
    canon.mkdir(parents=True, exist_ok=True)
    return raw, canon


class CollectFailClosedErrorsTests(unittest.TestCase):
    def test_zero_row_parse(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            raw, canon = _layout_dirs(root)
            errors = collect_fail_closed_errors(
                raw_etrade=raw,
                canonical=canon,
                positions=[],
                manifest_rows=[{"RawStoredPath": "data/raw/etrade/portfolio_lot_level/empty.csv", "RowCount": "0"}],
            )
            self.assertTrue(any("parsed to 0 rows" in e for e in errors))

    def test_missing_positions_when_portfolio_raw_exists(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            raw, canon = _layout_dirs(root)
            (raw / "portfolio_lot_level" / "synth.csv").write_text("x", encoding="utf-8")
            errors = collect_fail_closed_errors(
                raw_etrade=raw,
                canonical=canon,
                positions=[],
                manifest_rows=[],
            )
            self.assertTrue(any("positions_lot_level.csv is missing" in e for e in errors))

    def test_zero_mv_on_nonempty_positions(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            raw, canon = _layout_dirs(root)
            positions = [
                {
                    "RowType": ROW_TYPE_POSITION_SUMMARY,
                    "PositionRaw": "SYNTH1 +10 Shares",
                    "Symbol": "SYNTH1",
                    "MarketValue": "0",
                    "AsOfLocal": "2026-07-01",
                }
            ]
            errors = collect_fail_closed_errors(
                raw_etrade=raw,
                canonical=canon,
                positions=positions,
                manifest_rows=[],
            )
            self.assertTrue(any("MarketValue is 0" in e for e in errors))
            metrics = validation_metrics(errors, 0, 0)
            self.assertEqual(metrics["validationPass"], "False")
            self.assertTrue(metrics["validationErrors"])

    def test_reported_total_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            raw, canon = _layout_dirs(root)
            positions = [
                {
                    "RowType": ROW_TYPE_POSITION_SUMMARY,
                    "PositionRaw": "SYNTH1 +10 Shares",
                    "Symbol": "SYNTH1",
                    "MarketValue": "100.00",
                    "AsOfLocal": "2026-07-01",
                }
            ]
            errors = collect_fail_closed_errors(
                raw_etrade=raw,
                canonical=canon,
                positions=positions,
                manifest_rows=[],
                reported_totals=[("synth.csv", 100.00, 999.00)],
            )
            self.assertTrue(any("does not reconcile" in e for e in errors))

    def test_healthy_positions_pass_closed_checks(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            raw, canon = _layout_dirs(root)
            positions = [
                {
                    "RowType": ROW_TYPE_POSITION_SUMMARY,
                    "PositionRaw": "SYNTH1 +10 Shares",
                    "Symbol": "SYNTH1",
                    "MarketValue": "100.00",
                    "AsOfLocal": "2026-07-01",
                }
            ]
            write_csv(
                canon / "positions_lot_level.csv",
                ["Symbol", "MarketValue", "RowType", "PositionRaw", "AsOfLocal"],
                positions,
            )
            errors = collect_fail_closed_errors(
                raw_etrade=raw,
                canonical=canon,
                positions=positions,
                manifest_rows=[{"RawStoredPath": "data/raw/etrade/portfolio_lot_level/ok.csv", "RowCount": "1"}],
                reported_totals=[("ok.csv", 100.00, 100.00)],
            )
            self.assertEqual(errors, [])
            self.assertEqual(validation_metrics(errors, 0, 0)["validationPass"], "True")


class IngestInventoryFailClosedTests(unittest.TestCase):
    def test_ingest_empty_view_summary_fails_validation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            raw, _canon = _layout_dirs(root)
            (raw / "portfolio_lot_level" / "empty-view-summary.csv").write_text(
                VIEW_SUMMARY_EMPTY_HOLDINGS_CSV, encoding="utf-8"
            )
            ws = root / "workspace"
            ws.mkdir()
            result = datastore_ingest.run(SkillArgs(datastore=root, workspace=ws))
            self.assertEqual(result.metrics["validationPass"], "False")
            self.assertTrue(result.metrics["validationErrors"])

    def test_ingest_valid_view_summary_has_nonzero_mv(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            raw, _canon = _layout_dirs(root)
            (raw / "portfolio_lot_level" / "view-summary.csv").write_text(
                VIEW_SUMMARY_ALL_POSITIONS_CSV, encoding="utf-8"
            )
            ws = root / "workspace"
            ws.mkdir()
            result = datastore_ingest.run(SkillArgs(datastore=root, workspace=ws))
            self.assertGreater(int(result.metrics["positionRowsAfter"]), 0)
            self.assertEqual(result.metrics["validationPass"], "True", result.metrics.get("validationErrors"))

    def test_inventory_missing_positions_file_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            raw, canon = _layout_dirs(root)
            (raw / "portfolio_lot_level" / "view-summary.csv").write_text(
                VIEW_SUMMARY_ALL_POSITIONS_CSV, encoding="utf-8"
            )
            write_csv(canon / "accounts.csv", ["AccountId"], [])
            write_csv(canon / "orders.csv", ["Symbol"], [])
            write_csv(canon / "account_history.csv", ["AccountId"], [])
            write_csv(canon / "balances.csv", ["AccountId"], [])
            write_csv(canon / "cash.csv", ["AccountId"], [])
            write_csv(
                canon / "ingestion_manifest.csv",
                ["ExportType", "SourceHash", "RawStoredPath", "OriginalFileName", "ExportTitle",
                 "ExportedAtLocal", "ExportedAtTimeZone", "RowCount", "MinDate", "MaxDate", "RebuiltAtLocal"],
                [{
                    "ExportType": "portfolio_lot_level",
                    "SourceHash": "deadbeef",
                    "RawStoredPath": "data/raw/etrade/portfolio_lot_level/view-summary.csv",
                    "OriginalFileName": "view-summary.csv",
                    "ExportTitle": "Account Summary",
                    "ExportedAtLocal": "2026-07-01 10:00:00",
                    "ExportedAtTimeZone": "EST",
                    "RowCount": "3",
                    "MinDate": "2026-07-01",
                    "MaxDate": "2026-07-01",
                    "RebuiltAtLocal": "2026-07-01 10:00:00",
                }],
            )
            ws = root / "workspace"
            ws.mkdir()
            result = datastore_inventory.run(SkillArgs(datastore=root, workspace=ws))
            self.assertEqual(result.metrics["validationPass"], "False")
            self.assertIn("positions_lot_level.csv is missing", result.metrics["validationErrors"])

    def test_rebuild_view_summary_populates_accounts_cash_positions(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            raw, _canon = _layout_dirs(root)
            (raw / "portfolio_lot_level" / "view-summary.csv").write_text(
                VIEW_SUMMARY_ALL_POSITIONS_CSV, encoding="utf-8"
            )
            from pc_lib.canonical import resolve_layout

            layout = resolve_layout(root)
            stats = rebuild_canonical(root, layout)
            self.assertGreater(stats["positionRows"], 0)
            self.assertGreater(stats["accountRows"], 0)
            parsed = parse_portfolio_export(
                raw / "portfolio_lot_level" / "view-summary.csv", "h", "p"
            )
            self.assertEqual(parsed["reportedTotalMarketValue"], 12500.00)


if __name__ == "__main__":
    unittest.main()
