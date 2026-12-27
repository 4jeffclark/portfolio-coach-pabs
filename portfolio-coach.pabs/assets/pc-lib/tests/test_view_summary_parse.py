"""Synthetic View Summary - All Positions parser and MV aggregation tests."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from pc_lib.analytics import (
    _parse_asof,
    positions_at_snapshot,
    symbol_market_values,
    total_market_value,
)
from pc_lib.canonical import ROW_TYPE_LOT_DETAIL, ROW_TYPE_POSITION_SUMMARY, is_position_summary_row
from pc_lib.etrade_ingest import classify_raw_subfolder
from pc_lib.etrade_rebuild import parse_portfolio_export

from synthetic_fixtures import (
    EXPECTED_SYMBOL_MV,
    EXPECTED_TOTAL_MV,
    LEGACY_LOT_LEVEL_CSV,
    VIEW_SUMMARY_ALL_POSITIONS_CSV,
)


def _write(tmp: Path, name: str, text: str) -> Path:
    path = tmp / name
    path.write_text(text, encoding="utf-8")
    return path


class ViewSummaryParseTests(unittest.TestCase):
    def setUp(self) -> None:
        self._ctx = tempfile.TemporaryDirectory()
        self.tmp = Path(self._ctx.name)
        self.path = _write(self.tmp, "view-summary-all-positions.csv", VIEW_SUMMARY_ALL_POSITIONS_CSV)
        self.parsed = parse_portfolio_export(self.path, "abc123", "data/raw/etrade/portfolio_lot_level/view-summary-all-positions.csv")

    def tearDown(self) -> None:
        self._ctx.cleanup()

    def test_classify_filename_and_content(self) -> None:
        self.assertEqual(classify_raw_subfolder(self.path), "portfolio_lot_level")
        renamed = _write(self.tmp, "AccountSummary.csv", VIEW_SUMMARY_ALL_POSITIONS_CSV)
        self.assertEqual(classify_raw_subfolder(renamed), "portfolio_lot_level")

    def test_footer_asof_and_account_id_fallback(self) -> None:
        self.assertTrue(self.parsed["asOfLocal"].startswith("2026-07-01"))
        accounts = self.parsed["accounts"]
        self.assertEqual(len(accounts), 1)
        self.assertEqual(accounts[0]["MaskedAccount"], "x9001")
        self.assertEqual(accounts[0]["AccountId"], "MASKED_X9001")
        self.assertTrue(accounts[0]["AccountId"])
        cash = self.parsed["cash"]
        self.assertTrue(cash)
        for row in cash:
            self.assertEqual(row["AccountId"], "MASKED_X9001")
            self.assertTrue(row["AccountId"])

    def test_parent_and_lot_row_types(self) -> None:
        positions = self.parsed["positions"]
        summaries = [r for r in positions if r["RowType"] == ROW_TYPE_POSITION_SUMMARY]
        lots = [r for r in positions if r["RowType"] == ROW_TYPE_LOT_DETAIL]
        self.assertEqual({r["Symbol"] for r in summaries}, {"SYNTH1", "SYNTH2", "DEMOETF"})
        self.assertGreaterEqual(len(lots), 3)
        for row in summaries:
            self.assertTrue(is_position_summary_row(row))
            self.assertIn("Share", row["PositionRaw"])
        for row in lots:
            self.assertFalse(is_position_summary_row(row))
            self.assertIn(row["Symbol"], {"SYNTH1", "SYNTH2", "DEMOETF"})

    def test_symbol_market_values_once_per_symbol_nonzero(self) -> None:
        mv = symbol_market_values(self.parsed["positions"])
        self.assertEqual(mv, EXPECTED_SYMBOL_MV)
        self.assertEqual(total_market_value(self.parsed["positions"]), EXPECTED_TOTAL_MV)
        self.assertEqual(self.parsed["reportedTotalMarketValue"], EXPECTED_TOTAL_MV)
        # Lot MV sums to parent MV for SYNTH1 (2000+3000) but must not be double-counted.
        synth1_lots = [
            float(r["MarketValue"])
            for r in self.parsed["positions"]
            if r["Symbol"] == "SYNTH1" and r["RowType"] == ROW_TYPE_LOT_DETAIL
        ]
        self.assertEqual(sum(synth1_lots), 5000.00)
        self.assertEqual(mv["SYNTH1"], 5000.00)

    def test_cash_not_in_symbol_mv(self) -> None:
        mv = symbol_market_values(self.parsed["positions"])
        self.assertNotIn("CASH", mv)
        self.assertNotIn("TOTAL", mv)
        cash_concepts = {r["CashConcept"] for r in self.parsed["cash"]}
        self.assertIn("PortfolioCashOnDeposit", cash_concepts)


class CompactAsOfTests(unittest.TestCase):
    def test_compact_yyyymmdd_matches_iso_snapshot(self) -> None:
        rows = [
            {
                "AsOfLocal": "20260701",
                "RowType": ROW_TYPE_POSITION_SUMMARY,
                "PositionRaw": "SYNTH1 +10 Shares",
                "Symbol": "SYNTH1",
                "MarketValue": "1234.50",
            }
        ]
        self.assertEqual(_parse_asof(rows[0]), "2026-07-01")
        snap = positions_at_snapshot(rows, "2026-07-01")
        self.assertEqual(len(snap), 1)
        mv = symbol_market_values(snap)
        self.assertEqual(mv["SYNTH1"], 1234.50)

    def test_iso_datetime_still_works(self) -> None:
        row = {"AsOfLocal": "2026-07-01 10:00:00"}
        self.assertEqual(_parse_asof(row), "2026-07-01")


class LegacyPortfolioStillWorksTests(unittest.TestCase):
    def test_indented_share_rows_and_lots(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = _write(Path(td), "legacy-positions.csv", LEGACY_LOT_LEVEL_CSV)
            parsed = parse_portfolio_export(path, "def456", "data/raw/etrade/portfolio_lot_level/legacy-positions.csv")
            mv = symbol_market_values(parsed["positions"])
            self.assertEqual(mv["SYNTH1"], 5000.00)
            lots = [r for r in parsed["positions"] if r["RowType"] == ROW_TYPE_LOT_DETAIL]
            self.assertEqual(len(lots), 2)
            cash = parsed["cash"]
            self.assertTrue(any(r["CashConcept"] == "PortfolioCashOnDeposit" for r in cash))
            self.assertEqual(parsed["accounts"][0]["AccountId"], "900001001")
            self.assertEqual(parsed["accounts"][0]["MaskedAccount"], "x9001")


if __name__ == "__main__":
    unittest.main()
