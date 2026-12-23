import json
import re
import subprocess
import sys
import unittest
import importlib.util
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
        self.assertIn("Biggest % off", home)
        self.assertIn("Ending soon", home)
        self.assertIn("data-discount=", home)
        self.assertIn("data-ends-ts=", home)
        self.assertIn("data-rel-time=", home)
        self.assertNotRegex(home, r"Last scan: 20\d\d-")
        for c in self.cards:
            page = (ROOT / "en/cards" / c["slug"] / "index.html").read_text()
            heading = "Related cards" if "Related cards" in page else "More below-market deals"
            self.assertIn(heading, page, c["slug"])
            related = page.split(heading, 1)[1]
            self.assertGreaterEqual(related.count("data-listing-card="), 1, c["slug"])
            self.assertLessEqual(related.count("data-listing-card="), 4, c["slug"])
            self.assertNotIn(f'href="/en/cards/{c["slug"]}/"', related, c["slug"])

    def test_full_board_search_and_curated_links(self):
        data = json.loads((ROOT / "deals_data.json").read_text())
        home = (ROOT / "en/index.html").read_text()
        deals = home.split('id="deals"', 1)[1].split("Featured card price pages", 1)[0]
        # Same-card listings group into one tile per snkr_url.
        self.assertEqual(deals.count("data-listing-card="),
                         len({d["snkr_url"] for d in data["auction_deals"]}))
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


    def test_cut1_name_cleaning_grouping_sort_date(self):
        spec = importlib.util.spec_from_file_location("build_en", ROOT / "build_en.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        cases = {
            "2002 Pokemon JPN Mysterious Mountains 1st Ed Crobat Crystal Holo #090 PSA 1":
                "Mysterious Mountains 1st Ed. Crobat Crystal",
            "VENUSAUR PSA 10 Gem Mint #3 1998 POKEMON JAPANESE CD PROMO HOLO Rare":
                "Venusaur CD Promo",
            "2012 POKEMON JAPANESE BW-P NOBUNAGA'S AMBITION #144 RAYQUAZA-HOLO PSA 10":
                "BW-P Nobunaga's Ambition Rayquaza",
            "1998 POKEMON JAPANESE VENDING SERIES III #80 SLOWBRO PSA 10":
                "Vending Series III Slowbro",
            "2008 POKEMON JAPANESE GALACTIC'S CONQUEST 1ST EDITION #051 GIRATINA-HOLO PS":
                "Galactic's Conquest 1st Ed. Giratina",
            "2016 Pokemon Japanese XY Promo Special Box #296 FA Luigi Pikachu PSA 10 GEM":
                "XY Special Box Full Art Luigi Pikachu",
        }
        for raw, expected in cases.items():
            self.assertEqual(mod.clean_ebay_title(raw), expected, raw)
        # Grouping: cheapest first, every listing retained.
        deals = [
            {"snkr_url": "u1", "ebay_current_hkd": 300, "ebay_shipping_hkd": 0},
            {"snkr_url": "u1", "ebay_current_hkd": 200, "ebay_shipping_hkd": 50},
            {"snkr_url": "u2", "ebay_current_hkd": 100, "ebay_shipping_hkd": 0},
        ]
        groups = mod.group_deals(deals)
        self.assertEqual(len(groups), 2)
        self.assertEqual(mod.deal_total_hkd(groups[0][0]), 250)
        self.assertEqual(sum(len(g) for g in groups), 3)
        home = (ROOT / "en/index.html").read_text()
        deals_html = home.split('id="deals"', 1)[1].split(
            "Featured card price pages", 1)[0]
        data = json.loads((ROOT / "deals_data.json").read_text())
        for d in data["auction_deals"]:
            self.assertIn(str(d["ebay_item_id"]), deals_html)
        if any(len(g) > 1 for g in mod.group_deals(data["auction_deals"])):
            self.assertIn("listings ▾", deals_html)
        # Best deals order: SOLD benchmark tiles before ASK tiles.
        badges = re.findall(r'data-benchmark="(sold|ask)"[^>]*>View on eBay',
                            deals_html)
        self.assertEqual(badges, sorted(badges, key=lambda b: b != "sold"))
        # Benchmark as of is a date, never a raw ISO timestamp.
        for c in self.cards:
            page = (ROOT / "en/cards" / c["slug"] / "index.html").read_text()
            m = re.search(r"JP price as of</th><td>([^<]+)</td>", page)
            self.assertRegex(m.group(1), r"^\d{4}-\d{2}-\d{2}$", c["slug"])

    def test_cut2_mobile_prices_and_guide_marker(self):
        home = (ROOT / "en/index.html").read_text()
        # Mobile: one big eBay price line + small "vs JP" line, no nested boxes.
        self.assertIn(".card .prices{display:block;line-height:1.3;min-height:32px}", home)
        self.assertIn('class="price price-ebay"', home)
        self.assertIn("vs. JP Sold", home)
        # Curated board cards carry a Price guide marker to their card page;
        # featured links section stays at the bottom.
        guides = re.findall(r'class="guide" href="(/en/cards/[^"]+/)"', home)
        self.assertTrue(guides)
        self.assertLess(home.index('class="guide"'),
                        home.index("Featured card price pages"))

    def test_redesign_native_wording_badges_recent_sales(self):
        home = (ROOT / "en/index.html").read_text()
        self.assertIn('Snipe Japanese PSA 10s <span class="accent">below Japan prices.</span>', home)
        self.assertIn("letter-spacing:-0.03em", home)
        self.assertIn(".endschip{position:absolute;right:8px;bottom:8px;top:auto;", home)
        self.assertIn("return m+'m ago'", home)
        self.assertNotIn("(ask) ·", home)
        self.assertIn("background:#0d1a22;padding:4px;border-radius:14px", home)
        self.assertIn("font-variant-numeric:tabular-nums", home)
        self.assertNotIn("SOLD benchmark", home)
        self.assertNotIn("of Japan price", home)
        self.assertIn('class="offbadge"', home)
        self.assertIn("vs. JP Sold", home)
        self.assertIn("height:162px", home)
        self.assertIn('data-tab="recent"', home)
        self.assertIn("Most $ saved", home)
        data = json.loads((ROOT / "deals_data.json").read_text())
        sold = [h for h in data["closed_outcomes"] if h.get("verified_sold")
                and h.get("outcome") == "sold"
                and float(h.get("ebay_last_sold_hkd") or 0) > 0]
        below = [h for h in sold if h.get("below_snkr_ref")]
        recent = home.split('id="recent-panel"', 1)[1].split(
            "Featured card price pages", 1)[0]
        self.assertEqual(recent.count('class="soldtag"'), min(24, len(below)))
        self.assertIn(f"{len(below)} below-reference sales", recent)
        self.assertIn(f"{len(sold)} verified sales", recent)
        for link in re.findall(r'href="https://www\.ebay\.[^"]*"[^>]*>', recent):
            self.assertIn('data-track="ebay_click"', link)
            self.assertIn("campid=5339265301", link)

    def test_cardpage_polish_cta_fx_pills_related(self):
        data = json.loads((ROOT / "deals_data.json").read_text())
        jpy_usd = data["rates"]["usd_to_hkd"] / data["rates"]["jpy_to_hkd"]
        for c in self.cards:
            page = (ROOT / "en/cards" / c["slug"] / "index.html").read_text()
            self.assertNotIn("USD/HKD", page, c["slug"])
            self.assertIn(f"JPY → USD at scan time (~{jpy_usd:,.1f})", page, c["slug"])
            # CTA sits between banner and detail table.
            self.assertLess(page.index('class="banner"'), page.index('class="cta"'), c["slug"])
            self.assertLess(page.index('class="cta"'), page.index("<table>"), c["slug"])
            # eBay price box before JP price box; no duplicated JP Sold capsule.
            prices = page.split('<div class="prices">', 1)[1].split('<div class="banner">', 1)[0]
            self.assertLess(prices.index("eBay"), max(prices.index("JP Sold") if "JP Sold" in prices else 0,
                                                       prices.index("JP Ask") if "JP Ask" in prices else 0), c["slug"])
            self.assertNotIn('class="badge sold"', page, c["slug"])
            if 'JP Ask (not a sold price)' in page:
                self.assertIn('class="badge ask"', page, c["slug"])
            # Waitlist pills + Join waitlist, form fields unchanged.
            self.assertIn('class="pay-options"', page, c["slug"])
            self.assertIn(">Join waitlist</button>", page, c["slug"])
            for v in ("yes", "maybe", "no"):
                self.assertIn(f'name="pay_intent" value="{v}"', page, c["slug"])
            # Related clearance + Save on own line.
            self.assertIn(".related .card .thumb{padding-top:34px}", page, c["slug"])
            self.assertIn(".vsline .save{display:block", page, c["slug"])
            self.assertNotIn("· <span class=\"save\">", page, c["slug"])
            # Empty history is a small note, not a big section.
            if "Recent verified eBay outcomes" not in page:
                self.assertNotIn("<h2>Price history</h2>", page, c["slug"])
                self.assertIn('class="note history-note"', page, c["slug"])


    def test_home_card_alignment_badge_clearance_no_orphan_dot(self):
        home = (ROOT / "en/index.html").read_text()
        # OFF badge sits in a reserved top band, never over the PSA label.
        self.assertIn("padding:34px 10px 10px", home)
        self.assertIn("padding:34px 4px 4px", home)
        # Fixed slots: 2-line title, 1-line meta, 2-line vs/Save, reserved subline.
        self.assertIn("min-height:2.5em", home)
        self.assertIn(".meta{color:var(--muted);font-size:13px;line-height:1.4;min-height:1.4em;white-space:nowrap", home)
        self.assertIn("min-height:2.8em", home)
        self.assertIn(".subline{", home)
        self.assertIn("min-height:40px", home)
        # Every live deal tile renders the subline slot (empty when no guide/listings).
        deals = home.split('id="live-panel"', 1)[1].split('id="recent-panel"', 1)[0]
        self.assertEqual(deals.count('class="card"'), deals.count('class="subline"'))
        # No orphan separator dot before Save; Save is its own block line.
        self.assertNotIn("· <span class=\"save\">", home)
        self.assertNotIn("·<span class=\"save\">", home)
        self.assertIn('<span class="vs">', home)
        self.assertIn(".vsline .save{display:block", home)

    def test_recent_sales_sold_date_not_truncated(self):
        spec = importlib.util.spec_from_file_location("build_en", ROOT / "build_en.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.assertEqual(mod.sold_date_label("2026-12-16"), "Sold Dec 16")
        self.assertEqual(mod.sold_date_label("2026-01-05"), "Sold Jan 5")
        home = (ROOT / "en/index.html").read_text()
        recent = home.split('id="recent-panel"', 1)[1].split(
            "Featured card price pages", 1)[0]
        metas = re.findall(r'<p class="meta">(.*?)</p>', recent)
        self.assertTrue(metas)
        for meta in metas:
            self.assertNotIn("PSA 10", meta)
            self.assertRegex(meta, r"Sold [A-Z][a-z]{2} \d{1,2}</span>$")
            self.assertNotRegex(meta, r"\d{4}-\d{2}-\d{2}")
        # Live Deals meta keeps PSA 10.
        live = home.split('id="live-panel"', 1)[1].split('id="recent-panel"', 1)[0]
        self.assertIn("· PSA 10 ·", live)

    def test_group_tile_survives_one_ended_listing(self):
        # Regression: a same-card group whose earliest auction ended must
        # stay visible while another listing is still live (EN 37 vs ZH 39).
        spec = importlib.util.spec_from_file_location(
            "build_en", ROOT / "build_en.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        from datetime import datetime, timedelta, timezone
        now = datetime.now(timezone.utc)
        base = {"snkr_url": "u1", "card_name": "Gyarados", "series": "L-P",
                "search_key": "004/L-P", "snkr_price_type": "SOLD",
                "listing_type": "auction", "image_url": "https://x/y.jpg",
                "ebay_shipping_hkd": 0, "snkr_ref_hkd": 10000}
        ended = dict(base, ebay_item_id=111, ebay_current_hkd=5000,
                     item_end_time=(now - timedelta(hours=1)).isoformat())
        live = dict(base, ebay_item_id=222, ebay_current_hkd=6000,
                    item_end_time=(now + timedelta(hours=2)).isoformat())
        tile = mod.deal_tile([ended, live], {}, 7.8)
        # Every listing end is carried for per-listing live counting.
        self.assertIn("data-ends-list=", tile)
        ends = re.search(r'data-ends-list="([\d,]+)"', tile).group(1)
        self.assertEqual(len(ends.split(",")), 2)
        # data-ends-ts is the latest end, so the tile is not "ended".
        self.assertGreater(
            int(re.search(r'data-ends-ts="(\d+)"', tile).group(1)),
            int(now.timestamp()))
        # Headline is the live listing, countdown carries both ends.
        self.assertIn("222", tile.split("View on eBay")[0])
        self.assertIn("data-ends-group=", tile)
        home = (ROOT / "en/index.html").read_text()
        self.assertIn("function liveListings(card)", home)
        self.assertIn("liveListings(card)===0", home)

    def test_waitlist_function_honest_without_kv(self):
        fn = (ROOT / "functions/api/waitlist.js").read_text()
        self.assertIn("WAITLIST_KV", fn)
        self.assertIn("503", fn)
        self.assertIn("pay_intent", fn)


if __name__ == "__main__":
    unittest.main()
