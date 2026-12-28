"""Phase 1 history-DB fields: additive only, no selection change."""
import importlib.util
import sys
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
_fake = types.ModuleType("curl_cffi")
_fake.requests = types.SimpleNamespace(Session=mock.Mock())
sys.modules.setdefault("curl_cffi", _fake)
_spec = importlib.util.spec_from_file_location(
    "checker_phase1", ROOT / "ebay_snkrdunk_checker.py")
checker = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(checker)
sys.path.insert(0, str(ROOT))
from price_snapshots import build_snapshot_row  # noqa: E402


def _tile(pid, price, sold=False):
    return (f'<a href="https://snkrdunk.com/apparels/{pid}/used/1">'
            f'ピカチュウ [SV2a 173/165] PSA10{" Sold out" if sold else ""} '
            f'¥ {price:,}</a>')


class Phase1FieldsTests(unittest.TestCase):
    def test_parser_extra_sold_and_ask_both(self):
        html = _tile(1, 100000, sold=True) + _tile(1, 90000) + _tile(1, 95000)
        extra = {}
        hkd, jpy, p_type, _url = checker._parse_snkr_jp_search_html(
            html, "173/165", "ピカチュウ", "", "", 0.05, extra=extra)
        # Reference selection unchanged: SOLD wins.
        self.assertEqual((jpy, p_type), (100000, "SOLD"))
        self.assertEqual(extra["snkr_sold_jpy"], 100000)
        self.assertEqual(extra["snkr_sold_hkd"], 5000)
        self.assertEqual(extra["snkr_ask_jpy"], 90000)
        self.assertEqual(extra["snkr_ask_hkd"], 4500)

    def test_parser_extra_ask_only_sold_none(self):
        extra = {}
        _hkd, jpy, p_type, _url = checker._parse_snkr_jp_search_html(
            _tile(1, 90000), "173/165", "ピカチュウ", "", "", 0.05, extra=extra)
        self.assertEqual((jpy, p_type), (90000, "ASK"))
        self.assertIsNone(extra["snkr_sold_jpy"])
        self.assertEqual(extra["snkr_ask_jpy"], 90000)

    def test_history_fields_full_title_pool_fx(self):
        title = "X" * 120
        f = checker.history_phase1_fields(
            {"raw_title": title, "variant_tag": "SAR", "edition_tag": "1ED",
             "seller_feedback_score": 123, "seller_feedback_pct": 99.5},
            pool_tier="active", usd_to_hkd=7.8, jpy_to_hkd=0.05,
            snkr_extra={"snkr_sold_jpy": 100000, "snkr_ask_jpy": 90000})
        self.assertEqual(f["card_name_full"], title)
        self.assertEqual(f["pool_tier"], "active")
        self.assertEqual(f["fx_usd_hkd"], 7.8)
        self.assertEqual(f["fx_jpy_hkd"], 0.05)
        self.assertEqual(f["snkr_sold_jpy"], 100000)
        self.assertEqual(f["snkr_ask_jpy"], 90000)
        self.assertEqual(f["seller_feedback_score"], 123)

    def test_snapshot_row_phase1_fields(self):
        row = build_snapshot_row(
            {"ebay_item_id": "1", "listing_type": "BIN",
             "search_key": "173/165", "marketplace_id": "EBAY_GB",
             "ebay_current_hkd": 1000, "ebay_shipping_hkd": 50,
             "bids_count": 0},
            observed_at=datetime.now(timezone.utc),
            pool_tier="scored_bin", fx_usd_hkd=7.8, fx_jpy_hkd=0.05,
            snkr_extra={"snkr_sold_hkd": 5000, "snkr_ask_hkd": 4500})
        self.assertEqual(row["pool_tier"], "scored_bin")
        self.assertEqual(row["fx_usd_hkd"], 7.8)
        self.assertEqual(row["snkr_sold_hkd"], 5000)
        self.assertEqual(row["snkr_ask_hkd"], 4500)
        self.assertEqual(row["mkt"], "EBAY_GB")

    def test_active_output_wiring_present(self):
        src = (ROOT / "ebay_snkrdunk_checker.py").read_text(encoding="utf-8")
        self.assertIn('"marketplace_id": c["marketplace_id"],\n                "listing_type"', src)
        self.assertIn('pool_tier="active"', src)
        self.assertIn('pool_tier="watchlist"', src)
        self.assertIn('"scored_bin" if c["listing_type"] == "BIN"', src)


if __name__ == "__main__":
    unittest.main()
