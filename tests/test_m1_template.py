import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SLUG = "pokemon-151-charizard-ex-jp-psa-10"


class M1TemplateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run([sys.executable, "build_en.py"], cwd=ROOT,
                       check=True, capture_output=True)
        cls.en = (ROOT / "en/cards" / SLUG / "index.html").read_text()
        cls.zh = (ROOT / "zh/cards" / SLUG / "index.html").read_text()

    def test_bilingual_content_and_title(self):
        self.assertIn("<title>Charizard ex 201/165 Japanese PSA 10 Price | SlabRadar</title>", self.en)
        self.assertIn("About this card", self.en)
        self.assertIn("呢張卡係咩", self.zh)
        self.assertIn("常見問題", self.zh)
        self.assertNotIn("Recent verified eBay outcomes", self.zh)
        self.assertNotIn("Deal alerts</h2>", self.zh)

    def test_zh_hkd_and_alert_currency(self):
        self.assertIn("HK$", self.zh)
        self.assertIn('name="max_price_hkd"', self.zh)
        self.assertNotIn('name="max_price_usd"', self.zh)
        self.assertIn('name="max_price_usd"', self.en)

    def test_price_ladder_no_invented_rows(self):
        # Ladder hidden until a second tier has data (P2 decision).
        self.assertNotIn("Price ladder", self.en)
        self.assertNotIn("價格梯", self.zh)
        self.assertIn("PSA 10", self.zh)
        # No pop data registered yet: no population figure may appear.
        self.assertNotIn("PSA 10 population", self.en)
        self.assertNotIn("PSA 10 數量", self.zh)

    def test_related_and_language_switch_same_language(self):
        self.assertIn(f'href="/zh/cards/{SLUG}/"', self.en)
        self.assertIn(f'href="/en/cards/{SLUG}/"', self.zh)
        related_zh = self.zh.split("相關卡", 1)[1]
        self.assertNotIn('href="/en/cards/', related_zh)
        self.assertIn('href="/zh/cards/', related_zh)

    def test_faqpage_matches_visible_faq(self):
        for page in (self.en, self.zh):
            self.assertIn('"@type": "FAQPage"', page)
            self.assertIn("<details><summary>", page)

    def test_no_double_escape(self):
        for path in list((ROOT / "en").rglob("index.html")) + list((ROOT / "zh").rglob("index.html")):
            self.assertNotIn("&amp;#x27;", path.read_text(), str(path))

    def test_content_slugs_align_registries(self):
        content = json.loads((ROOT / "card_content.json").read_text())
        en = {c["slug"] for c in json.load(open(ROOT / "en_cards.json"))}
        zh = {c["slug"] for c in json.load(open(ROOT / "zh_cards.json"))}
        for slug, pack in content.items():
            self.assertIn(slug, en)
            for field in ("about_en", "about_zh", "faq_en", "faq_zh"):
                self.assertTrue(pack.get(field), f"{slug} {field}")
            for rel in pack.get("related_zh", []):
                self.assertIn(rel, zh)

    def test_official_image_wins_over_ebay_photo(self):
        content = json.loads((ROOT / "card_content.json").read_text())
        pack = content[SLUG]
        self.assertTrue(pack["official_image_url"].startswith("https://www.pokemon-card.com/"))
        for page in (self.en, self.zh):
            self.assertIn(pack["official_image_url"], page)
            self.assertIn(pack["official_image_source_url"], page)
            bigslab = page.split('class="bigslab"', 1)[1].split("</div>", 1)[0]
            self.assertNotIn("i.ebayimg.com", bigslab)
        # Cards without an official image still render (eBay fallback).
        other = (ROOT / "en/cards/expedition-gengar-jp-psa-10/index.html").read_text()
        self.assertIn('class="bigslab"><img src="http', other)

    def test_zh_home_h1_and_static_links(self):
        home = (ROOT / "index.html").read_text()
        self.assertIn('<html lang="zh-Hant">', home)
        self.assertEqual(home.count("<h1"), 1)
        zh = json.loads((ROOT / "zh_cards.json").read_text())
        for c in zh:
            self.assertIn(f'href="/zh/cards/{c["slug"]}/"', home, c["slug"])

    def test_methodology_link_opens_details(self):
        self.assertIn('href="/#methodology">運作原理', self.zh)
        self.assertIn('href="/en/#how">How it works', self.en)
        home = (ROOT / "index.html").read_text()
        self.assertIn('id="methodology"', home)
        self.assertIn("openMethodologyFromHash", home)
        en_home = (ROOT / "en/index.html").read_text()
        self.assertIn('id="how"', en_home)

    def test_no_discount_headline_without_sold_vs_sold(self):
        # Live eBay price vs JP reference is never sold-vs-sold, so card
        # pages and hubs must not headline a discount % or saving claim.
        for base in ("en/cards", "zh/cards", "en/hubs"):
            for path in (ROOT / base).rglob("index.html"):
                page = path.read_text()
                self.assertNotIn("唔好當成交折數", page, str(path))
                self.assertNotIn("% OFF — Save", page, str(path))
                self.assertNotIn('class="offbadge"', page, str(path))
                self.assertNotRegex(page, r"平 \d+%", str(path))
        if "非成交價比較" in self.zh:
            self.assertIn("Not a sold-price comparison", self.en)


if __name__ == "__main__":
    unittest.main()
