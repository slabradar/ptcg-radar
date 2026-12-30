import pathlib, unittest
HTML = pathlib.Path(__file__).resolve().parents[1].joinpath("index.html").read_text(encoding="utf-8")
class UiSpecPolish(unittest.TestCase):
    def test_desktop_leaderboard_two_columns(self):
        self.assertIn("@media (min-width: 900px)", HTML)
        self.assertIn("grid-template-columns: repeat(2, minmax(0, 1fr))", HTML)
    def test_desktop_filter_wraps(self):
        # 定版改：filter chips 全尺寸單行橫向滑動（唔食首屏高度），
        # 桌面唔再 wrap 展開；舊 wrap override 唔准返嚟。
        self.assertIn(".filter-scroll { display: flex; flex-wrap: nowrap; overflow-x: auto;", HTML)
        self.assertIn(".filter-scroll .tab-btn, .filter-scroll .tier-btn { flex-shrink: 0; white-space: nowrap; }", HTML)
        self.assertNotIn("flex-wrap: wrap; overflow-x: visible; mask-image: none", HTML)
    def test_reset_button(self):
        self.assertIn('id="reset-filters"', HTML)
        self.assertIn("function resetFilters()", HTML)
        self.assertIn("function updateResetVisibility()", HTML)
    def test_reading_width_and_safe_area(self):
        self.assertIn("max-width: 78ch", HTML)
        self.assertIn("env(safe-area-inset-bottom, 0px)", HTML)
    def test_mobile_hist_actions_and_sample_low(self):
        self.assertIn("grid-template-columns: 44px 1fr 1fr 1.15fr", HTML)
        # 定版改：低水佔比改「% 平過市價」正常 stat；樣本少改 meta 行
        # 「成交次數少」sample-tag（saleCount < 3），唔再用 sample-low 淡化 stat。
        self.assertIn('<span class="stat"><span class="nowrap"><strong>${p.belowRatePct}%</strong> 平過市價</span></span>', HTML)
        self.assertNotIn("低水佔比 ${p.belowRatePct}%（樣本少）", HTML)
        self.assertIn('${p.saleCount < 3 ? `<span class="sample-tag">成交次數少</span>` : ""}', HTML)
        self.assertNotIn('class="stat sample-low"', HTML)
    def test_no_preview_residue_and_tracking_kept(self):
        self.assertNotIn("window.__SR_PREVIEW_DATA__={", HTML)  # 正式版無假數據，只保留 loadData 讀取邏輯
        self.assertIn('const EPN_ENABLED = true', HTML)  # EPN reactivated 2026-12-30
        self.assertIn("本站 eBay 連結為聯盟連結", HTML)
        self.assertIn("buildCustomId", HTML)
        self.assertIn("top: 28px", HTML)

    def test_six_bug_fixes(self):
        self.assertIn('btn.textContent = "✓";', HTML)
        self.assertNotIn("已複製連結", HTML)
        self.assertIn("oldBackSet", HTML)
        self.assertIn("const needle = String(q || \"\").trim().toLowerCase();", HTML)
        self.assertIn('document.getElementById("history-section").scrollIntoView', HTML)
        self.assertIn('currentPriceTier = "ALL";', HTML)
        # 定版改：平均折數 >= 10（冇平過市價）嘅卡直接唔入排行榜，
        # 唔再用 fold-high 淡化顯示。
        self.assertIn(".filter(p => p.avgFold !== null && p.avgFold < 10 && p.belowCount > 0)", HTML)
        self.assertIn("const totalCards = soldProfiles.length;", HTML)
        # SOLD/ASK 篩選已移除；結標列表保留價位篩選防線。
        self.assertIn("if (!matchesPriceTier(d, currentPriceTier)) return false;", HTML)
        self.assertIn("只列平均平過日本市價嘅卡款；成交 3 次以上優先，再按最常平過市價排。", HTML)
        self.assertEqual(HTML.count(".card-footer.hist-footer .btn {"), 1)

    def test_last_three_fixes(self):
        # SOLD/ASK 篩選已移除；重設要清晒盤源＋價位，掣嘅亮暗由 syncFilterUI 統一推導。
        self.assertIn('currentFilter = "ALL"; currentPriceTier = "ALL";', HTML)
        self.assertIn('document.querySelectorAll(".tab-btn").forEach(b => b.classList.toggle("active", b.dataset.filter === currentFilter));', HTML)
        self.assertIn("clearTimeout(btn._copyTimer);", HTML)
        self.assertIn('btn._copyTimer = setTimeout(() => { btn.textContent = "分享"; btn.disabled = false; }, 2000);', HTML)
        self.assertIn("暫無符合條件的結標紀錄", HTML)
        self.assertIn("if (historicalDeals.length > 0)", HTML)
if __name__ == "__main__":
    unittest.main()
