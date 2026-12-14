import pathlib, unittest
HTML = pathlib.Path(__file__).resolve().parents[1].joinpath("index.html").read_text(encoding="utf-8")
class UiSpecPolish(unittest.TestCase):
    def test_desktop_leaderboard_two_columns(self):
        self.assertIn("@media (min-width: 900px)", HTML)
        self.assertIn("grid-template-columns: repeat(2, minmax(0, 1fr))", HTML)
    def test_desktop_filter_wraps(self):
        self.assertIn("@media (min-width: 768px)", HTML)
        self.assertIn("flex-wrap: wrap; overflow-x: visible; mask-image: none", HTML)
    def test_reset_button(self):
        self.assertIn('id="reset-filters"', HTML)
        self.assertIn("function resetFilters()", HTML)
        self.assertIn("function updateResetVisibility()", HTML)
    def test_reading_width_and_safe_area(self):
        self.assertIn("max-width: 78ch", HTML)
        self.assertIn("env(safe-area-inset-bottom, 0px)", HTML)
    def test_mobile_hist_actions_and_sample_low(self):
        self.assertIn("grid-template-columns: 44px 1fr 1fr 1.15fr", HTML)
        self.assertIn("sample-low", HTML)
        self.assertIn("低水佔比 ${profile.belowRatePct}%", HTML)
        self.assertNotIn("低水佔比 ${profile.belowRatePct}%（樣本少）", HTML)
        self.assertIn("const lowRateHtml = profile.saleCount < 3", HTML)
        self.assertIn("const lowRateStatHtml = p.saleCount < 3", HTML)
        self.assertIn('<span class="stat sample-low"><span class="nowrap">低水佔比 ${p.belowRatePct}%</span></span>', HTML)
    def test_no_preview_residue_and_tracking_kept(self):
        self.assertNotIn("window.__SR_PREVIEW_DATA__={", HTML)  # 正式版無假數據，只保留 loadData 讀取邏輯
        self.assertIn('const EPN_CAMP_ID = "5339265301"', HTML)
        self.assertIn("buildCustomId", HTML)
        self.assertIn("top: 28px", HTML)

    def test_six_bug_fixes(self):
        self.assertIn('btn.textContent = "✓";', HTML)
        self.assertNotIn("已複製連結", HTML)
        self.assertIn("oldBackSet", HTML)
        self.assertIn("const needle = String(q || \"\").trim().toLowerCase();", HTML)
        self.assertIn('document.getElementById("history-section").scrollIntoView', HTML)
        self.assertIn('currentPriceTier = "ALL";', HTML)
        self.assertIn(".fold.fold-high", HTML)
        self.assertIn('p.avgFold >= 10 ? " fold-high"', HTML)
        self.assertIn("const totalCards = soldProfiles.length;", HTML)
        self.assertIn("if (!matchesRefType(d, currentRefType)) return false;", HTML)
        self.assertIn("按成交樣本、低水佔比及平均折數排序", HTML)
        self.assertEqual(HTML.count(".card-footer.hist-footer .btn {"), 1)

    def test_last_three_fixes(self):
        self.assertIn('currentRefType = "ALL";', HTML)
        self.assertIn('.ref-btn[data-ref]', HTML)
        self.assertIn("clearTimeout(btn._copyTimer);", HTML)
        self.assertIn('btn._copyTimer = setTimeout(() => { btn.textContent = "分享"; }, 2000);', HTML)
        self.assertIn("暫無符合條件的結標紀錄", HTML)
        self.assertIn("if (historicalDeals.length > 0)", HTML)
if __name__ == "__main__":
    unittest.main()
