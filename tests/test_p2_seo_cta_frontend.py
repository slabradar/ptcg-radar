"""P2 SEO / CTA / frontend tests (static checks, no network/secrets)."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "index.html").read_text(encoding="utf-8")


class SeoTests(unittest.TestCase):
    def test_title_and_meta_description(self):
        self.assertIn("<title>SlabRadar｜日版 PTCG PSA 10 低水雷達", HTML)
        m = re.search(r'<meta name="description" content="([^"]+)"', HTML)
        self.assertIsNotNone(m)
        self.assertIn("SNKRDUNK", m.group(1))
        self.assertIn("SOLD", m.group(1))
        self.assertIn("ASK", m.group(1))

    def test_no_absolute_claims_in_meta(self):
        meta_contents = " ".join(
            re.findall(r'<meta[^>]+content="([^"]*)"', HTML.split("</head>")[0])
        )
        for banned in ("100%", "保證", "唔玩文字遊戲"):
            self.assertNotIn(banned, meta_contents)

    def test_canonical(self):
        self.assertIn(
            '<link rel="canonical" href="https://slab-radar.com/" />', HTML
        )

    def test_open_graph_and_twitter_card(self):
        for needle in (
            'property="og:title"',
            'property="og:description"',
            'property="og:url" content="https://slab-radar.com/"',
            'property="og:type" content="website"',
            'property="og:image" content="https://slab-radar.com/og-image.png"',
            'name="twitter:card" content="summary_large_image"',
            'name="twitter:image" content="https://slab-radar.com/og-image.png"',
        ):
            self.assertIn(needle, HTML)

    def test_og_image_asset_exists_in_repo(self):
        # og-image.png is the 1200x630 brand asset referenced by og:image.
        self.assertTrue((ROOT / "og-image.png").exists())
        self.assertGreater((ROOT / "og-image.png").stat().st_size, 0)
        self.assertIn('property="og:image:width" content="1200"', HTML)
        self.assertIn('property="og:image:height" content="630"', HTML)

    def test_robots_and_sitemap(self):
        robots = (ROOT / "robots.txt").read_text(encoding="utf-8")
        self.assertIn("User-agent: *", robots)
        self.assertIn("Sitemap: https://slab-radar.com/sitemap.xml", robots)
        sitemap = (ROOT / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn("<loc>https://slab-radar.com/</loc>", sitemap)


class CtaAndMethodologyTests(unittest.TestCase):
    def test_social_cta_links_with_utm(self):
        for needle in (
            "https://www.threads.com/@slab.radar?utm_source=website",
            "https://www.instagram.com/slab.radar?utm_source=website",
            "https://www.facebook.com/profile.php?id=61597131376751&amp;utm_source=website",
        ):
            self.assertIn(needle, HTML)

    def test_no_confrontational_copy(self):
        self.assertNotIn("唔玩文字遊戲", HTML)

    def test_methodology_section(self):
        self.assertIn('id="methodology"', HTML)
        for needle in ("SOLD vs ASK", "運費估算", "未截標", "45 分鐘", "每 30 分鐘"):
            self.assertIn(needle, HTML)


class FrontendBugTests(unittest.TestCase):
    def test_seller_not_clipped(self):
        seller_css = re.search(r"\.seller \{(.*?)\}", HTML, re.S).group(1)
        self.assertNotIn("text-overflow: ellipsis", seller_css)
        self.assertIn("overflow-wrap: anywhere", seller_css)

    def test_lightbox_escape_and_focus(self):
        self.assertIn('e.key === "Escape"', HTML)
        self.assertIn("closeLightbox", HTML)
        self.assertIn('role="dialog"', HTML)
        self.assertIn('aria-modal="true"', HTML)
        self.assertIn("lightboxReturnFocus", HTML)
        self.assertIn("e.target === lightbox", HTML)  # background click closes

    def test_loading_state_no_zero_flash(self):
        self.assertIn("loading-state", HTML)
        self.assertIn("dataLoaded", HTML)
        self.assertNotIn("全部盤源 (0)", HTML)
        self.assertNotIn("全部價位 (0)", HTML)
        self.assertIn("正在載入即時低水訊號", HTML)

    def test_search_label_and_aliases(self):
        self.assertIn('for="search-input"', HTML)
        self.assertIn('aria-label="搜尋卡名或編號"', HTML)
        self.assertIn("SEARCH_ALIASES", HTML)
        for alias, target in (
            ("比卡超", "pikachu"),
            ("ピカチュウ", "pikachu"),
            ("噴火龍", "charizard"),
            ("リザードン", "charizard"),
            ("月亮伊貝", "umbreon"),
            ("ブラッキー", "umbreon"),
            ("耿鬼", "gengar"),
            ("超夢", "mewtwo"),
            ("烈空坐", "rayquaza"),
            ("洛奇亞", "lugia"),
            ("仙子伊貝", "sylveon"),
            ("謎擬q", "mimikyu"),
        ):
            self.assertIn(f'"{alias}": "{target}"', HTML)
        self.assertIn("matchesQuery", HTML)

    def test_image_fallback(self):
        self.assertIn("FALLBACK_IMG", HTML)
        self.assertIn("this.onerror=null;this.src=", HTML)

    def test_session_storage_guarded(self):
        self.assertIn("safeSessionGet", HTML)
        self.assertIn("safeSessionSet", HTML)
        # No bare sessionStorage access outside the guarded helpers.
        bare = [
            line
            for line in HTML.splitlines()
            if "sessionStorage." in line and "try" not in line
        ]
        self.assertEqual(bare, [])

    def test_price_tier_label_states_snkr_basis(self):
        self.assertIn("價位以 SNKR 參考價計", HTML)
        # Logic really uses the SNKR reference price.
        self.assertIn("const snkrHkd = snkrRefHkd(deal);", HTML)

    def test_share_link_per_card(self):
        self.assertIn("data-share-id", HTML)
        self.assertIn("data-card-id", HTML)
        self.assertIn("navigator.clipboard", HTML)
        self.assertIn("execCommand", HTML)  # clipboard fallback
        self.assertIn('get("card")', HTML)
        self.assertIn("highlightSharedCard", HTML)
        self.assertIn("scrollIntoView", HTML)
        self.assertIn("card-highlight", HTML)

    def test_mobile_card_simplified(self):
        # 徽章合併一行、刪重複差價行同公式括號，誠實標示搬去列表頂部/方法論/頁尾
        self.assertIn("以下係拍賣現價，未截標，截標前價格會變", HTML)
        self.assertIn("SNKR 成交 SOLD", HTML)
        self.assertIn("SNKR 掛盤 ASK", HTML)
        self.assertIn("eBay 連運費", HTML)
        self.assertIn("運費估算 HK$", HTML)
        self.assertNotIn("現價 · 未截標", HTML)
        self.assertNotIn("現價比 SNKR 參考價平", HTML)
        self.assertNotIn("price-diff-bar", HTML)
        self.assertNotIn("（SNKR 參考價 × 0.9 − 運費", HTML)
        # 公式同星號說明喺方法論/頁尾講一次
        self.assertIn("「9 折建議最高出價」= SNKR 參考價 × 0.9 − 運費", HTML)
        self.assertIn("*運費估算：", HTML)

    def test_homepage_header_simplified(self):
        # 標題一行、meta 一行細字、篩選橫滑、搜尋+排序一行
        self.assertIn("日版 PSA10 低水雷達", HTML)
        self.assertNotIn("自動化跨平台比價終端", HTML)
        self.assertNotIn("status-pills", HTML)
        self.assertNotIn("追蹤 SlabRadar，每日睇低水精選同結標一覽", HTML)
        self.assertIn('class="meta-line"', HTML)
        self.assertIn('class="filter-scroll"', HTML)
        self.assertIn("overflow-x: auto", HTML)
        self.assertIn('class="search-sort-row"', HTML)
        # 追蹤掣保留 cta 追蹤屬性
        for plat in ("threads", "instagram", "facebook"):
            self.assertIn(f'data-cta-platform="{plat}" data-cta-location="header"', HTML)
            self.assertIn(f'data-cta-platform="{plat}" data-cta-location="footer"', HTML)
        # 功能保留
        for needle in ("stale-data-banner", "methodology", "sort-select", "search-input"):
            self.assertIn(needle, HTML)

    def test_p0_p1_features_preserved(self):
        for needle in (
            "SOLD 最新已售價",
            "ASK 最低掛盤",
            "以下係拍賣現價，未截標，截標前價格會變",
            "9 折建議最高出價",
            "STALE_DATA_THRESHOLD_MINUTES = 45",
            "isDealEndedAt",
            "formatRemainingAt",
        ):
            self.assertIn(needle, HTML)


if __name__ == "__main__":
    unittest.main()


class UiPolishTests(unittest.TestCase):
    def test_header_no_overlap_structure(self):
        # Grid 分欄 + 品牌文字上下排 + 40px 圓形社交掣，手機唔重疊
        self.assertIn("grid-template-columns: minmax(0,1fr) auto", HTML)
        self.assertIn('class="brand-text"', HTML)
        self.assertIn("width: 40px; height: 40px; border-radius: 50%", HTML)
        self.assertIn('aria-label="Threads @slab.radar"', HTML)
        self.assertNotIn("brand-title-row", HTML)

    def test_meta_layered_and_section_titles_short(self):
        self.assertIn('class="meta-primary live-summary-bar"', HTML)
        self.assertIn('class="meta-secondary"', HTML)
        self.assertIn('id="hist-summary"', HTML)
        self.assertIn(">⚡ 即時低水訊號</h2>", HTML)
        self.assertIn("低過 SNKR 參考價 8% 或以上", HTML)
        self.assertIn(">📊 近期結標紀錄", HTML)

    def test_spacing_touch_and_responsive_guards(self):
        for needle in ("--sp-4: 16px", "mask-image: linear-gradient",
                       "grid-template-columns: minmax(0,1fr) minmax(132px, 220px)",
                       "height: 44px", "minmax(min(360px,100%),1fr)",
                       "text-overflow: ellipsis", "prefers-reduced-motion",
                       ":focus-visible"):
            self.assertIn(needle, HTML)


class LandingCountsTests(unittest.TestCase):
    def test_landing_meta_has_no_sold_ask_counts(self):
        self.assertNotIn("soldCount", HTML)
        self.assertNotIn("askCount", HTML)
        # 卡片誠實標籤保留
        self.assertIn("SNKR 成交 SOLD", HTML)
        self.assertIn("SNKR 掛盤 ASK", HTML)
