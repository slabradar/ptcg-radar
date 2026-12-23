import json
import re
import subprocess
import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPANDED = ("gengar", "mew")
ALL_HUBS = ("pikachu", "charizard", "umbreon", "gengar", "mew", "promo")


class _Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.out = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip and data.strip():
            self.out.append(data.strip())


def visible_words(html_text):
    parser = _Text()
    parser.feed(html_text)
    return len(re.findall(r"[A-Za-z0-9][A-Za-z0-9'/-]*", " ".join(parser.out)))


class HubContentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run([sys.executable, "build_en.py"], cwd=ROOT,
                       check=True, capture_output=True)
        cls.pages = {h: (ROOT / "en/hubs" / h / "index.html").read_text()
                     for h in ALL_HUBS}
        cls.cards = json.loads((ROOT / "en_cards.json").read_text())

    def members(self, hub):
        keys = {"gengar": ["gengar"],
                "mew": ["mew ex", "'s mew", " mew "]}[hub]
        return [c for c in self.cards
                if any(k in (c["english_name"] + " " + c["set_name_en"]
                             + " " + c["card_number"]).lower() + " "
                       for k in keys)]

    def test_expanded_hubs_word_count(self):
        for hub in EXPANDED:
            words = visible_words(self.pages[hub])
            self.assertGreaterEqual(words, 550, f"{hub}: {words}")
            self.assertLessEqual(words, 800, f"{hub}: {words}")

    def test_matrix_links_every_member_no_orphans(self):
        for hub in EXPANDED:
            page = self.pages[hub]
            matrix = page.split('<table class="matrix">')[1].split("</table>")[0]
            rows = matrix.count("<tr><td>")
            members = self.members(hub)
            self.assertEqual(rows, len(members), hub)
            for card in members:
                self.assertIn(f'href="/en/cards/{card["slug"]}/"', matrix)
            for col in ("Card", "Set &amp; No.", "Release type",
                        "JP reference", "Deal status"):
                self.assertIn(col, matrix)

    def test_modules_traps_pricing_faq_crosslinks(self):
        for hub in EXPANDED:
            page = self.pages[hub]
            self.assertIn("Collector traps: check the printing", page)
            self.assertIn("How ", page)
            self.assertIn("prices are compared", page)
            self.assertIn("PSA 10 FAQ", page)
            self.assertEqual(page.count("<details>"), 3, hub)
            for other in ALL_HUBS:
                if other != hub:
                    self.assertIn(f'href="/en/hubs/{other}/"', page)

    def test_faq_schema_no_product_offer(self):
        for hub in EXPANDED:
            page = self.pages[hub]
            self.assertIn('"@type": "FAQPage"', page)
            self.assertEqual(page.count('"@type": "Question"'), 3, hub)
            self.assertNotIn('"@type": "Product"', page)
            self.assertNotIn('"@type": "Offer"', page)
            self.assertIn("JP Sold", page)
            self.assertIn("JP Ask", page)

    def test_no_invented_pop_or_price_in_hub_content(self):
        content = (ROOT / "hub_content.json").read_text()
        self.assertNotRegex(content, r"population|pop \d|gem rate")
        self.assertNotRegex(content, r"\$\d|HK\$|¥\d")


if __name__ == "__main__":
    unittest.main()
