"""Task 4B: pop_registry validation + pop display gating.

Registry entries are hand-checked from the PSA Population Report
(psa10_pop / total_graded / gem_rate as a 0-1 decimal / source /
as_of_date). No pop numbers are filled yet; these tests keep a future
fill honest and keep the price ladder hidden until a real, sourced
PSA 9 price exists -- psa10_pop alone must not revive it.
"""
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

_spec = importlib.util.spec_from_file_location(
    "build_en_pop", ROOT / "build_en.py")
build_en = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build_en)

CONTENT = {
    "set_name_en": "Pokémon Card 151", "set_name_zh": "寶可夢卡牌151",
    "set_code": "SV2a", "card_number": "201/165", "rarity": "SAR",
    "release_date": "2023-06-16", "illustrator": "5ban Graphics",
    "about_en": "About.", "about_zh": "簡介。",
    "variant_note_en": "", "variant_note_zh": "",
    "faq_en": [], "faq_zh": [],
}

POP = {
    "psa10_pop": 12345,
    "total_graded": 23456,
    "gem_rate": 0.526,
    "source": "PSA Population Report (psacard.com/pop)",
    "as_of_date": "2026-12-23",
}


class PopRegistryValidationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = json.loads((ROOT / "pop_registry.json").read_text())
        cls.en_slugs = {c["slug"] for c in
                        json.loads((ROOT / "en_cards.json").read_text())}

    def test_registry_entries_are_valid(self):
        self.assertIsInstance(self.registry, dict)
        for slug, entry in self.registry.items():
            with self.subTest(slug=slug):
                # A typo'd slug would silently never display.
                self.assertIn(slug, self.en_slugs)
                self.assertIsInstance(entry, dict)
                psa10 = entry.get("psa10_pop")
                total = entry.get("total_graded")
                self.assertIsInstance(psa10, int)
                self.assertNotIsInstance(psa10, bool)
                self.assertGreater(psa10, 0)
                self.assertIsInstance(total, int)
                self.assertNotIsInstance(total, bool)
                self.assertLessEqual(psa10, total)
                gem = entry.get("gem_rate")
                self.assertIsInstance(gem, (int, float))
                self.assertNotIsInstance(gem, bool)
                # Stored as a 0-1 decimal, never as a percentage.
                self.assertGreaterEqual(gem, 0)
                self.assertLessEqual(gem, 1)


class PopDisplayTests(unittest.TestCase):
    def identity(self, locale, pop):
        html_out, _ = build_en.content_sections(CONTENT, locale, pop)
        return html_out

    def test_identity_shows_pop_gem_and_as_of_date(self):
        en = self.identity("en", POP)
        self.assertIn("PSA 10 population", en)
        self.assertIn("12,345 (gem rate 53%) · 2026-12-23", en)
        zh = self.identity("zh", POP)
        self.assertIn("PSA 10 數量", zh)
        self.assertIn("12,345（10 分率 53%） · 2026-12-23", zh)

    def test_identity_as_of_legacy_fallback(self):
        legacy = dict(POP)
        legacy["as_of"] = legacy.pop("as_of_date")
        self.assertIn("· 2026-12-23", self.identity("en", legacy))
        # as_of_date wins when both are present.
        both = dict(POP, as_of="2020-01-01")
        en = self.identity("en", both)
        self.assertIn("· 2026-12-23", en)
        self.assertNotIn("2020-01-01", en)

    def test_gem_hidden_without_positive_total_graded(self):
        for total in (0, None, -5):
            pop = dict(POP, total_graded=total)
            en = self.identity("en", pop)
            self.assertIn("12,345", en)
            self.assertNotIn("gem rate", en)

    def test_gem_out_of_range_never_displayed(self):
        # e.g. a percentage (52.6) stored by mistake.
        en = self.identity("en", dict(POP, gem_rate=52.6))
        self.assertNotIn("gem rate", en)
        self.assertNotIn("5260%", en)

    def test_no_pop_no_identity_row(self):
        self.assertNotIn("PSA 10 population", self.identity("en", None))
        self.assertNotIn("PSA 10 population", self.identity("en", {}))

    def test_price_ladder_not_revived_by_psa10_pop_alone(self):
        for locale in ("en", "zh"):
            self.assertEqual(
                build_en.price_ladder(locale, 500, 400, "SOLD", 7.8, POP), "")
            self.assertEqual(
                build_en.price_ladder(locale, 500, 400, "SOLD", 7.8, None), "")

    def test_price_ladder_needs_sourced_psa9_price(self):
        unsourced = dict(POP, psa9_price_usd=250)
        self.assertEqual(
            build_en.price_ladder("en", 500, 400, "SOLD", 7.8, unsourced), "")
        zero = dict(POP, psa9_price_usd=0, psa9_source="SNKRDUNK sold")
        self.assertEqual(
            build_en.price_ladder("en", 500, 400, "SOLD", 7.8, zero), "")

    def test_price_ladder_with_real_psa9_data(self):
        pop = dict(POP, psa9_price_usd=250, psa9_source="SNKRDUNK sold")
        en = build_en.price_ladder("en", 500, 400, "SOLD", 7.8, pop)
        self.assertIn("Price ladder", en)
        self.assertIn("<th>PSA 9</th>", en)
        self.assertIn("SNKRDUNK sold", en)
        self.assertIn("<th>PSA 10</th>", en)
        self.assertIn("PSA 10 population 12,345 (gem rate 53%) · 2026-12-23", en)
        zh = build_en.price_ladder("zh", 500, 400, "SOLD", 7.8, pop)
        self.assertIn("價格梯", zh)
        self.assertIn("PSA 10 數量 12,345（10 分率 53%） · 2026-12-23", zh)


if __name__ == "__main__":
    unittest.main()
