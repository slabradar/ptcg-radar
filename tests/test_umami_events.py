"""Umami event tracking tests (static checks, no network/secrets)."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "index.html").read_text(encoding="utf-8")


class UmamiScriptTests(unittest.TestCase):
    def test_umami_script_present_once(self):
        self.assertEqual(HTML.count("https://cloud.umami.is/script.js"), 1)
        self.assertIn("data-website-id=", HTML)

    def test_track_event_helper_guarded(self):
        self.assertIn("function trackEvent(name, properties)", HTML)
        self.assertIn('typeof window.umami.track === "function"', HTML)
        # Guarded with try/catch so tracking never breaks page functionality.
        helper = re.search(r"function trackEvent\(.*?\n    \}", HTML, re.S).group(0)
        self.assertIn("try {", helper)
        self.assertIn("catch (_)", helper)


class NewEventTests(unittest.TestCase):
    def test_cta_click_header_and_footer(self):
        # 定版改：header 社交掣已移除（header 只剩幣值切換＋EN），
        # 三個平台 CTA 只喺 footer，cta_click 追蹤照舊。
        for platform in ("threads", "instagram", "facebook"):
            self.assertIn(f'data-cta-platform="{platform}" data-cta-location="footer"', HTML)
        self.assertNotIn('data-cta-location="header"', HTML)
        self.assertIn('trackEvent("cta_click"', HTML)
        for prop in ("platform:", "location:", "source: trafficSource"):
            self.assertIn(prop, HTML)

    def test_share_click_live_and_historical(self):
        self.assertIn('data-share-section="live"', HTML)
        self.assertIn('data-share-section="historical"', HTML)
        self.assertIn('trackEvent("share_click"', HTML)
        for prop in ("card_code:", "card_name:", "item_id:", "section:"):
            self.assertIn(prop, HTML)

    def test_search_used_debounced_and_private(self):
        self.assertIn('trackEvent("search_used"', HTML)
        self.assertIn("query_length:", HTML)
        self.assertIn("has_results:", HTML)
        self.assertIn("}, 800);", HTML)
        self.assertIn("q.length < 2", HTML)
        # Privacy: the raw query string must never be sent as a property.
        search_block = re.search(
            r'trackEvent\("search_used", \{(.*?)\}\);', HTML, re.S
        ).group(1)
        self.assertNotIn("query:", search_block)
        self.assertNotIn("currentQuery", search_block)

    def test_filter_used_all_filters(self):
        # ref_type 篩選已移除；現行 filter_used 覆蓋盤源／價位／urgent，
        # 加埋清除單個（clear_one）同重設（reset）。
        for name in ("listing_type", "price_tier", "urgent", "clear_one", "reset"):
            self.assertIn(f'filter: "{name}"', HTML)
        self.assertGreaterEqual(HTML.count('trackEvent("filter_used"'), 5)

    def test_sort_and_methodology(self):
        self.assertIn('trackEvent("sort_used"', HTML)
        self.assertIn("sort: currentSort", HTML)
        self.assertIn('trackEvent("methodology_open"', HTML)
        self.assertIn('getElementById("methodology").addEventListener("toggle"', HTML)

    def test_existing_outbound_events_preserved(self):
        for event in (
            "ebay_click",
            "snkr_click",
            "ebay_hist_click",
            "snkr_hist_click",
            "ebay_hist_search_click",
        ):
            self.assertIn(f'data-track-event="{event}"', HTML)
        # Outbound handler still sends the original properties via trackEvent.
        self.assertIn("trackEvent(link.dataset.trackEvent", HTML)
        self.assertIn("spread_pct:", HTML)

    def test_event_names_snake_case(self):
        names = re.findall(r'trackEvent\("([a-z_]+)"', HTML)
        self.assertTrue(names)
        for name in names:
            self.assertRegex(name, r"^[a-z]+(_[a-z]+)+$")


if __name__ == "__main__":
    unittest.main()
