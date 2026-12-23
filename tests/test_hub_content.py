import json
import re
import subprocess
import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPANDED = ("pikachu", "charizard", "umbreon", "gengar", "mew", "promo")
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
        keys = {"pikachu": ["pikachu"],
                "charizard": ["charizard"], "umbreon": ["umbreon"],
                "gengar": ["gengar"],
                "mew": ["mew ex", "'s mew", " mew "],
                "promo": ["promo", "-p ", "/sm-p", "/xy-p", "/s-p",
                          "/bw-p", "/dp-p"]}[hub]
        return [c for c in self.cards
                if any(k in (c["english_name"] + " " + c["set_name_en"]
                             + " " + c["card_number"]).lower() + " "
                       for k in keys)]

    def test_expanded_hubs_word_count(self):
        # Small hubs keep the 550-800 band. Pikachu (24 members) and
        # Promo (34 members) repeat every member in the matrix and the
        # tile grid, so their bands scale with member count instead of
        # forcing thinner prose.
        bands = {"pikachu": (1400, 1900), "promo": (1750, 2300)}
        for hub in EXPANDED:
            words = visible_words(self.pages[hub])
            low, high = bands.get(hub, (550, 800))
            self.assertGreaterEqual(words, low, f"{hub}: {words}")
            self.assertLessEqual(words, high, f"{hub}: {words}")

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

    def test_hub_subtitle_english_and_ask_wording(self):
        # All 6 EN hubs: no Chinese name leaking into the subtitle, and
        # JP Ask is an unsold asking price, never "unverified".
        for hub, page in self.pages.items():
            note = re.search(r'<p class="note">\d+ verified card pages.*?</p>',
                             page)
            self.assertIsNotNone(note, hub)
            self.assertNotRegex(note.group(0), r"[\u4e00-\u9fff]", hub)
            self.assertIn("JP Ask (unsold asking price)", note.group(0), hub)
            self.assertNotIn("unverified", page, hub)

    def test_no_deal_tile_cta_is_price_guide_not_view_deal(self):
        # Every internal tile (6 hubs + related tiles on EN/ZH card
        # pages): a tile with no eBay price (eBay —) must not show the
        # filled-green "View deal"; it shows secondary "View price
        # guide" (EN) / secondary 查看價錢 (ZH). "View deal" may only
        # appear on a tile with a live eBay price.
        pages = list(self.pages.values())
        for pattern in ("en/cards/*/index.html", "zh/cards/*/index.html"):
            pages += [f.read_text() for f in sorted(ROOT.glob(pattern))]
        checked = 0
        for page in pages:
            for tile in re.findall(r'<article class="card".*?</article>',
                                   page, re.S):
                if "/cards/" not in tile or 'class="cta"' not in tile:
                    continue
                checked += 1
                if "<strong>—</strong>" in tile:
                    self.assertNotIn(">View deal</a>", tile)
                    self.assertTrue(
                        'class="btn secondary"' in tile
                        and (">View price guide</a>" in tile
                             or ">查看價錢</a>" in tile), tile[-300:])
                if ">View deal</a>" in tile:
                    self.assertIn('class="btn" href="/en/cards/', tile)
                    self.assertNotIn("<strong>—</strong>", tile)
        self.assertGreater(checked, 100)

    def test_q3_faq_is_hub_specific_collector_question(self):
        content = json.loads((ROOT / "hub_content.json").read_text())
        charizard_q3 = content["charizard"]["faq_en"][2]
        umbreon_q3 = content["umbreon"]["faq_en"][2]
        for q, _a in (charizard_q3, umbreon_q3):
            self.assertNotIn("No ≥8% deal now", q)
        self.assertIn("002/016", charizard_q3[0])
        self.assertIn("booster", charizard_q3[0])
        self.assertIn("SP Deck Kit", charizard_q3[1])
        self.assertIn("1st Edition stamp", charizard_q3[1])
        self.assertIn("Moonbreon", umbreon_q3[0])
        self.assertIn("095/069", umbreon_q3[1])
        self.assertIn("095/203", umbreon_q3[1])
        gengar_q3 = content["gengar"]["faq_en"][2]
        mew_q3 = content["mew"]["faq_en"][2]
        for q, _a in (gengar_q3, mew_q3):
            self.assertNotIn("No ≥8% deal now", q)
        self.assertIn("020/019", gengar_q3[0])
        self.assertIn("booster", gengar_q3[0])
        self.assertIn("High-Class Deck", gengar_q3[1])
        self.assertIn("013/PLAY", mew_q3[0])
        self.assertIn("Continuation Kits", mew_q3[1])
        self.assertIn("second straight season", mew_q3[1])
        pikachu_q3 = content["pikachu"]["faq_en"][2]
        promo_q3 = content["promo"]["faq_en"][2]
        for q, _a in (pikachu_q3, promo_q3):
            self.assertNotIn("No \u22658% deal now", q)
        self.assertIn("203/XY-P", pikachu_q3[0])
        self.assertIn("booster", pikachu_q3[0])
        self.assertIn("Pikachu Mega Campaign", pikachu_q3[1])
        self.assertIn("275/XY-P", pikachu_q3[1])
        self.assertIn("018/T", promo_q3[0])
        self.assertIn("Volume 19", promo_q3[1])
        self.assertIn("016/T", promo_q3[1])
        self.assertIn("017/T", promo_q3[1])

    def test_release_types_cover_every_member_no_chinese_leak(self):
        content = json.loads((ROOT / "hub_content.json").read_text())
        for hub in EXPANDED:
            release = content[hub].get("release_types") or {}
            for card in self.members(hub):
                self.assertIn(card["slug"], release,
                              f"{hub}: {card['slug']}")
            self.assertNotRegex(json.dumps(content[hub], ensure_ascii=False),
                                r"[\u4e00-\u9fff]", hub)

    def test_no_invented_pop_or_price_in_hub_content(self):
        content = (ROOT / "hub_content.json").read_text()
        self.assertNotRegex(content, r"population|pop \d|gem rate")
        self.assertNotRegex(content, r"\$\d|HK\$|¥\d")


if __name__ == "__main__":
    unittest.main()
