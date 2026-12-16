import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class EnPagesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run([sys.executable, "build_en.py"], cwd=ROOT,
                       check=True, capture_output=True)
        cls.cards = json.loads((ROOT / "en_cards.json").read_text())

    def test_twenty_cards_home_and_sitemap(self):
        self.assertEqual(len(self.cards), 20)
        home = (ROOT / "en/index.html").read_text()
        self.assertIn('hreflang="en"', home)
        self.assertIn('hreflang="zh-Hant"', home)
        self.assertNotIn("previewbar", home)
        sitemap = (ROOT / "sitemap.xml").read_text()
        self.assertEqual(sitemap.count("<loc>"), 22)
        for c in self.cards:
            self.assertIn(f"/en/cards/{c['slug']}/", sitemap)
            self.assertIn(f"/en/cards/{c['slug']}/", home)

    def test_card_pages_seo_and_mobile_rules(self):
        for c in self.cards:
            page = (ROOT / "en/cards" / c["slug"] / "index.html").read_text()
            self.assertEqual(page.count("<h1"), 1, c["slug"])
            self.assertIn(
                f'rel="canonical" href="https://slab-radar.com/en/cards/{c["slug"]}/"',
                page)
            self.assertIn("overflow-wrap:anywhere", page)
            self.assertIn("max-height:260px", page)
            self.assertIn(".cta .btn{width:100%}", page)
            crumb = re.search(r'class="crumb".*?</p>', page, re.S).group(0)
            self.assertNotIn("/en/cards/" + c["slug"], crumb)
            self.assertIn('name="email"', page)
            self.assertIn(f'value="{c["slug"]}"', page)
            self.assertIn("US$9/month", page)
            self.assertIn("campid=5339265301", page)
            m = re.search(r"customid=([A-Za-z0-9]+)", page)
            self.assertTrue(m and len(m.group(1)) <= 64)
            if c["benchmark_type"] == "ASK":
                self.assertIn("not a sold price", page)

    def test_no_sample_data_and_root_hreflang(self):
        for path in (ROOT / "en").rglob("index.html"):
            text = path.read_text()
            self.assertNotIn("SAMPLE", text)
            self.assertNotIn("PREVIEW ONLY", text)
        root = (ROOT / "index.html").read_text()
        self.assertIn('hreflang="en" href="https://slab-radar.com/en/"', root)

    def test_ui_polish_sort_countdown_reltime_related(self):
        home = (ROOT / "en/index.html").read_text()
        self.assertIn('id="sort"', home)
        self.assertIn("Biggest discount", home)
        self.assertIn("Ending soon", home)
        self.assertIn("data-discount=", home)
        self.assertIn("data-ends-ts=", home)
        self.assertIn("data-rel-time=", home)
        self.assertNotRegex(home, r"Last scan: 20\d\d-")
        for c in self.cards:
            page = (ROOT / "en/cards" / c["slug"] / "index.html").read_text()
            self.assertIn("More below-market deals", page, c["slug"])
            related = page.split("More below-market deals", 1)[1]
            self.assertEqual(related.count("data-listing-card="), 4, c["slug"])
            self.assertNotIn(f'href="/en/cards/{c["slug"]}/"', related, c["slug"])

    def test_full_board_search_and_curated_links(self):
        data = json.loads((ROOT / "deals_data.json").read_text())
        home = (ROOT / "en/index.html").read_text()
        deals = home.split('id="deals"', 1)[1].split("Featured card price pages", 1)[0]
        self.assertEqual(deals.count("data-listing-card="), len(data["auction_deals"]))
        self.assertIn('id="deal-search"', home)
        self.assertIn("data-search=", deals)
        self.assertIn("campid=5339265301", deals)
        curated_urls = {c["snkr_url"] for c in self.cards}
        for d in data["auction_deals"]:
            self.assertIn(str(d["ebay_item_id"]), deals)
            if d["snkr_url"] in curated_urls:
                slug = next(c["slug"] for c in self.cards if c["snkr_url"] == d["snkr_url"])
                self.assertIn(f'href="/en/cards/{slug}/"', deals)

    def test_event_locale_en_and_zh(self):
        home = (ROOT / "en/index.html").read_text()
        self.assertIn("locale:'en'", home)
        self.assertIn("card_slug:el.dataset.slug", home)
        # Every external eBay link on the board is tracked, not just buttons.
        deals = home.split('id="deals"', 1)[1].split("Featured card price pages", 1)[0]
        ebay_links = re.findall(r'href="https://www\.ebay\.[^"]*"[^>]*>', deals)
        self.assertTrue(ebay_links)
        for link in ebay_links:
            self.assertIn('data-track="ebay_click"', link)
        for c in self.cards:
            page = (ROOT / "en/cards" / c["slug"] / "index.html").read_text()
            self.assertIn("locale:'en'", page, c["slug"])
        root = (ROOT / "index.html").read_text()
        self.assertIn('locale: "zh"', root)

    def test_waitlist_function_honest_without_kv(self):
        fn = (ROOT / "functions/api/waitlist.js").read_text()
        self.assertIn("WAITLIST_KV", fn)
        self.assertIn("503", fn)
        self.assertIn("pay_intent", fn)


if __name__ == "__main__":
    unittest.main()
