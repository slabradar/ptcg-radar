"""Long-term low-water outcome/profile tests (no network/secrets)."""
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
_fake_requests = types.SimpleNamespace(
    get=mock.Mock(side_effect=AssertionError("network disabled in tests")),
    post=mock.Mock(side_effect=AssertionError("network disabled in tests")),
    Session=mock.Mock(side_effect=AssertionError("network disabled in tests")),
)
_fake_curl = types.ModuleType("curl_cffi")
_fake_curl.requests = _fake_requests
sys.modules.setdefault("curl_cffi", _fake_curl)
_spec = importlib.util.spec_from_file_location(
    "ebay_snkrdunk_checker_long_term", ROOT / "ebay_snkrdunk_checker.py"
)
checker = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(checker)


def snap(item_id="123456789012"):
    return {
        "card_name": "Pikachu 227/S-P PSA 10",
        "series": "227/S-P",
        "search_key": "227/S-P",
        "ebay_item_id": item_id,
        "ebay_shipping_hkd": 100,
        "snkr_ref_hkd": 10000,
        "snkr_ref_jpy": 200000,
        "snkr_price_type": "SOLD",
    }


class ClosedOutcomeTests(unittest.TestCase):
    def test_sold_below_ref_is_recorded(self):
        outcome = checker.build_closed_outcome(snap(), 7900, "SOLD (API)", "2026-12-14", 7.8)
        self.assertEqual(outcome["outcome"], "sold")
        self.assertTrue(outcome["below_snkr_ref"])
        self.assertEqual(outcome["ebay_last_sold_hkd"], 8000)
        self.assertEqual(outcome["edge_pct"], 20.0)

    def test_sold_at_or_above_ref_is_recorded_with_negative_edge(self):
        outcome = checker.build_closed_outcome(snap(), 10900, "SOLD (HTML_TEXT)", "2026-12-14", 7.8)
        self.assertEqual(outcome["outcome"], "sold")
        self.assertFalse(outcome["below_snkr_ref"])
        self.assertEqual(outcome["ebay_last_sold_hkd"], 11000)
        self.assertEqual(outcome["edge_pct"], -10.0)

    def test_unsold_is_verified_but_not_a_sale(self):
        outcome = checker.build_closed_outcome(snap(), 0, "ENDED_UNSOLD (API: 0 bids)", "2026-12-14", 7.8)
        self.assertEqual(outcome["outcome"], "unsold")
        self.assertTrue(outcome["verified_outcome"])
        self.assertFalse(outcome["verified_sold"])
        self.assertIsNone(outcome["below_snkr_ref"])

    def test_verification_failure_is_not_counted_as_unsold_or_denominator(self):
        outcomes = [
            checker.build_closed_outcome(snap("111111111111"), 7900, "SOLD", "2026-12-14", 7.8),
            checker.build_closed_outcome(snap("222222222222"), 10900, "SOLD", "2026-12-14", 7.8),
            checker.build_closed_outcome(snap("333333333333"), 0, "ENDED_UNSOLD (HTML)", "2026-12-14", 7.8),
            checker.build_closed_outcome(snap("444444444444"), 0, "API_HTTP_404 -> CAPTCHA_BLOCKED", "2026-12-14", 7.8),
        ]
        summary = checker.summarize_closed_outcomes(outcomes)
        self.assertEqual(summary["sold"], 2)
        self.assertEqual(summary["below_ref_rate_pct"], 50.0)
        self.assertEqual(summary["unsold"], 1)
        self.assertEqual(summary["verification_failed"], 1)
        self.assertEqual(summary["tracked_verified_outcomes"], 3)

    def test_still_active_keeps_tracking(self):
        self.assertIsNone(
            checker.build_closed_outcome(snap(), 0, "STILL_ACTIVE_IN_API", "2026-12-14", 7.8)
        )

    def test_merge_dedupes_by_item_id_and_prefers_new(self):
        old = [dict(snap(), outcome="sold", edge_pct=1)]
        new = [dict(snap(), outcome="sold", edge_pct=2)]
        merged = checker.merge_closed_outcomes(old, new)
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["edge_pct"], 2)


class FrontendLongTermTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (ROOT / "index.html").read_text(encoding="utf-8")

    def test_leaderboard_and_profile_ui_exist(self):
        self.assertIn("長期低水排行榜", self.html)
        self.assertIn("低水檔案", self.html)
        self.assertIn("buildCardProfiles", self.html)
        self.assertIn("closed_outcomes", self.html)

    def test_small_sample_and_legacy_bias_are_disclosed(self):
        self.assertIn("樣本少", self.html)
        self.assertIn("舊紀錄只保存低過參考價", self.html)
        self.assertIn("核實失敗會分開記錄，唔入比例分母", self.html)
        self.assertIn("唔代表長期必然低水", self.html)

    def test_section_tab_nav_exists_and_is_sticky(self):
        for text in ('class="section-nav"', 'href="#live-section"',
                     'href="#long-term-section"', 'href="#history-section"',
                     'id="live-section"', 'id="history-section"',
                     "position: sticky", "scroll-margin-top"):
            self.assertIn(text, self.html)

    def test_profile_stats_include_required_fields(self):
        # 定版：折數改以「平幾多 %」顯示（avgFold/minFold 換算 avgOffPct/minOffPct），
        # 變數名 profile 改 p，低水佔比文案改「平過市價」。
        for text in ("成交 <strong>${p.saleCount} 次</strong>",
                     "const avgOffPct = Number.isFinite(p.avgFold)",
                     "平均平 <span class=\"fold\">${avgOffPct}%</span>",
                     "const minOffPct = Number.isFinite(p.minFold)",
                     "最平嗰次平 <span class=\"fold\">${minOffPct}%</span>",
                     "<strong>${p.belowRatePct}%</strong> 平過市價"):
            self.assertIn(text, self.html)


if __name__ == "__main__":
    unittest.main()

class LeaderboardMobileLayoutTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (ROOT / "index.html").read_text(encoding="utf-8")

    def test_sample_tag_nowrap_and_rank_badge(self):
        for text in (".sample-tag", "white-space: nowrap", "leader-thumb-wrap",
                     ".leader-rank.rank-1", ".leader-rank.rank-2", ".leader-rank.rank-3",
                     "top: 28px"):
            self.assertIn(text, self.html)

    def test_dual_actions_with_epn_search(self):
        for text in ("搵 eBay 現貨", "ebay_leaderboard_search_click",
                     "leaderboard_history_click", "leader-actions"):
            self.assertIn(text, self.html)

    def test_note_collapsed_to_one_line_with_info(self):
        self.assertIn("邊款卡最常平過日本市價 · 數據累積中", self.html)
        self.assertIn("note-info", self.html)
