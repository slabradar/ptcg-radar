"""2026-12-20 data-audit regression tests (stdlib only, no network).

1. Arceus LV.X 011/017: Grass & Fire deck (SNKR apparels/927950)
   was paired with the Lightning & Psychic deck product
   (apparels/927951). Same code + name, two deck variants.
2. Omastar delta 027/052 1ED (item 128226311647, label 1ST ED,
   title silent on edition) was paired with the resale product
   (apparels/109363); true 1ED product is apparels/109354.
3. Mewtwo EX SR 055/052 1ED ASK floor: two genuine low asks
   (¥496,800 / ¥498,000) were dropped as outliers by the
   median x 0.65 guard, leaving ¥528,000 as the floor.
4. Machamp 045/080 mirror 1ED (item 307332176821, label
   CLASH/SUMMIT-1ST ED., title silent on edition; 2026-12-21
   audit) was paired with the unlimited mirror product
   (apparels/562459); true mirror 1ED product is apparels/108834.
"""
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
_fake_requests = types.SimpleNamespace(
    get=mock.Mock(side_effect=AssertionError("network disabled in tests")),
    post=mock.Mock(side_effect=AssertionError("network disabled in tests")),
    Session=mock.Mock(side_effect=AssertionError("network disabled in tests")),
)
_fake_curl = types.ModuleType("curl_cffi")
_fake_curl.requests = _fake_requests
sys.modules.setdefault("curl_cffi", _fake_curl)
_spec = importlib.util.spec_from_file_location(
    "ebay_snkrdunk_checker_audit1220", ROOT / "ebay_snkrdunk_checker.py"
)
checker = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(checker)

GRASS_TITLE = ("Pokemon PSA 10 Arceus LV.X Holo 2009 011/017 "
               "Arceus LV.X Deck: Grass & Fire Japanese")
LIGHTNING_TITLE = ("Pokemon PSA 10 Arceus LV.X Holo 2009 011/017 "
                   "Arceus LV.X Deck: Lightning & Psychic Japanese")
OMASTAR_TITLE = ("PSA 10 Omastar Delta Species Holo 027/052 "
                 "Pokemon Holon Phantoms Japanese")


def _tile(product_id, name, price, sold=False):
    sold_txt = " Sold out" if sold else ""
    return (f'<a href="https://snkrdunk.com/apparels/{product_id}/used/1">'
            f"{name} PSA10{sold_txt} ¥ {price:,}</a>")


ARCEUS_HTML = "".join([
    _tile(927951, "アルセウスLV.X [Pt 011/017]"
          "(構築スタンダードデッキ「アルセウスLV.X 雷&超」)", 218000, sold=True),
    _tile(927950, "アルセウスLV.X [Pt 011/017]"
          "(構築スタンダードデッキ「アルセウスLV.X 草&炎」)", 400000),
])


class ArceusDeckVariantTests(unittest.TestCase):
    def test_extract_deck_tag_from_title(self):
        self.assertEqual(
            checker.extract_promo_variant_tag(GRASS_TITLE, "011/017", "アルセウス"),
            "GRASS_FIRE")
        self.assertEqual(
            checker.extract_promo_variant_tag(LIGHTNING_TITLE, "011/017", "アルセウス"),
            "LIGHTNING_PSYCHIC")

    def test_title_without_deck_name_fails_closed(self):
        tag = checker.extract_promo_variant_tag(
            "Arceus LV.X 011/017 PSA 10 Japanese", "011/017", "アルセウス")
        self.assertEqual(tag, "")
        diag = {}
        result = checker.get_snkrdunk_price(
            mock.Mock(), "011/017", "アルセウス", "", "", 0.04845,
            diag=diag, promo_variant_tag=tag)
        self.assertEqual(result, (0.0, 0, "", ""))
        self.assertEqual(diag.get("miss_reason"), "AMBIGUOUS_PROMO_VARIANT")

    def test_other_011_017_card_not_affected(self):
        # Keyed by (code, jp name): a different Pokemon at 011/017
        # must not be forced into the Arceus deck variants.
        self.assertIsNone(checker._ambiguous_variants("011/017", "ピカチュウ"))
        self.assertTrue(checker._promo_variant_compatible(
            "011/017", "", "ピカチュウ [Pt 011/017] PSA10", "ピカチュウ"))

    def test_parser_picks_grass_fire_product(self):
        hkd, jpy, p_type, url = checker._parse_snkr_jp_search_html(
            ARCEUS_HTML, "011/017", "アルセウス", "", "", 0.04845,
            promo_variant_tag="GRASS_FIRE")
        self.assertEqual(jpy, 400000)
        self.assertEqual(p_type, "ASK")
        self.assertEqual(url, "https://snkrdunk.com/apparels/927950")

    def test_parser_picks_lightning_psychic_product(self):
        hkd, jpy, p_type, url = checker._parse_snkr_jp_search_html(
            ARCEUS_HTML, "011/017", "アルセウス", "", "", 0.04845,
            promo_variant_tag="LIGHTNING_PSYCHIC")
        self.assertEqual(jpy, 218000)
        self.assertEqual(p_type, "SOLD")
        self.assertEqual(url, "https://snkrdunk.com/apparels/927951")

    def test_legacy_watchlist_snap_without_deck_tag_untrusted(self):
        snap = {
            "card_name": GRASS_TITLE[:70],
            "search_key": "011/017",
            "ebay_item_id": "801043610471",
            "snkr_url": "https://snkrdunk.com/apparels/927951",
            "promo_variant_tag": "",
            "edition_tag": "",
        }
        self.assertFalse(checker.watchlist_snapshot_is_trusted(snap))
        snap["promo_variant_tag"] = "GRASS_FIRE"
        self.assertTrue(checker.watchlist_snapshot_is_trusted(snap))


class OmastarEditionTests(unittest.TestCase):
    def test_audited_item_override_is_1ed(self):
        self.assertEqual(
            checker.KNOWN_EDITION_OVERRIDES.get("128226311647"), "1ED")

    def test_unknown_edition_fails_closed(self):
        self.assertIn(("027/052", "オムスター"), checker.AMBIGUOUS_EDITION_KEYS)
        diag = {}
        result = checker.get_snkrdunk_price(
            mock.Mock(), "027/052", "オムスター", "", "", 0.04845, diag=diag)
        self.assertEqual(result, (0.0, 0, "", ""))
        self.assertEqual(diag.get("miss_reason"), "EDITION_AMBIGUOUS")

    def test_edition_compatible_splits_1ed_and_resale(self):
        self.assertTrue(checker._edition_compatible(
            "1ED", False, "オムスターδ-デルタ種 R: 1ED[PCG7 027/052] PSA10"))
        self.assertFalse(checker._edition_compatible(
            "1ED", False, "オムスターδ-デルタ種 R: 再販[PCG7 027/052] PSA10"))
        self.assertTrue(checker._edition_compatible(
            "UNLI", False, "オムスターδ-デルタ種 R: 再販[PCG7 027/052] PSA10"))

    def test_watchlist_snap_trust(self):
        snap = {
            "card_name": OMASTAR_TITLE,
            "search_key": "027/052",
            "ebay_item_id": "128226311647",
            "snkr_url": "https://snkrdunk.com/apparels/109363",
            "edition_tag": "",
        }
        # Audited override item: trusted (re-paired as 1ED next scan).
        self.assertTrue(checker.watchlist_snapshot_is_trusted(snap))
        # Same card, unknown item, no edition evidence: untrusted.
        snap["ebay_item_id"] = "999999999999"
        self.assertFalse(checker.watchlist_snapshot_is_trusted(snap))
        snap["edition_tag"] = "UNLI"
        self.assertTrue(checker.watchlist_snapshot_is_trusted(snap))


class MachampEditionTests(unittest.TestCase):
    def test_audited_item_override_is_1ed(self):
        self.assertEqual(
            checker.KNOWN_EDITION_OVERRIDES.get("307332176821"), "1ED")

    def test_unknown_edition_fails_closed(self):
        self.assertIn(("045/080", "カイリキー"), checker.AMBIGUOUS_EDITION_KEYS)
        diag = {}
        result = checker.get_snkrdunk_price(
            mock.Mock(), "045/080", "カイリキー", "", "", 0.04845, diag=diag)
        self.assertEqual(result, (0.0, 0, "", ""))
        self.assertEqual(diag.get("miss_reason"), "EDITION_AMBIGUOUS")

    def test_edition_compatible_splits_1ed_and_unlimited_mirror(self):
        self.assertTrue(checker._edition_compatible(
            "1ED", False, "カイリキー ☆ :ミラー :1ED [L3 045/080] PSA10"))
        self.assertFalse(checker._edition_compatible(
            "1ED", False, "カイリキー ☆ :ミラー [L3 045/080] PSA10"))
        self.assertTrue(checker._edition_compatible(
            "UNLI", False, "カイリキー ☆ :ミラー [L3 045/080] PSA10"))
        self.assertFalse(checker._edition_compatible(
            "UNLI", False, "カイリキー ☆ :ミラー :1ED [L3 045/080] PSA10"))

    def test_title_with_1st_edition_extracts_1ed(self):
        title = ("PSA 10 Machamp Rev Foil 045/080 Clash at the Summit "
                 "1st Edition Japanese")
        self.assertEqual(checker.extract_edition_tag(title), "1ED")
        self.assertEqual(checker.extract_jp_name_hint(title), "カイリキー")


class RobustActiveFloorTests(unittest.TestCase):
    def test_mewtwo_clustered_low_asks_are_the_floor(self):
        # SNKR search page 2026-12-20: active asks for 055/052 1ED.
        asks = [568000, 496800, 498000, 528000,
                777777, 777777, 880000, 1500000]
        self.assertEqual(checker._select_robust_active_floor(asks), 496800)

    def test_single_freak_low_ask_still_guarded(self):
        asks = [10000, 100000, 110000, 120000]
        self.assertEqual(checker._select_robust_active_floor(asks), 100000)

    def test_two_asks_and_empty(self):
        self.assertEqual(checker._select_robust_active_floor([]), 0)
        self.assertEqual(checker._select_robust_active_floor([50000]), 50000)
        self.assertEqual(
            checker._select_robust_active_floor([90000, 50000]), 50000)


if __name__ == "__main__":
    unittest.main()
