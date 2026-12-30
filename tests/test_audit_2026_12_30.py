"""2026-12-30 data-audit regression tests (stdlib only, no network).

Gengar 094/165 (SV2a) has three same-code variants on SNKRDUNK:
normal / Monster Ball Mirror / Master Ball Mirror
(apparels/128212, SOLD JPY 167,800). Two live listings
(227680561345 auction, label without MASTER BALL;
820541299927 BIN, title "Monball Mirror") were both priced
against the Master Ball product. Fix: ban both items and
require the eBay title to state the variant, fail-closed
otherwise (same mechanism as Arceus 011/017, 2026-12-20).
Fixture prices for normal/monster tiles are synthetic.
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
    "ebay_snkrdunk_checker_audit1230", ROOT / "ebay_snkrdunk_checker.py"
)
checker = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(checker)

KEY, JP = "094/165", "ゲンガー"


def _tile(product_id, name, price, sold=False):
    sold_txt = " Sold out" if sold else ""
    return (f'<a href="https://snkrdunk.com/apparels/{product_id}/used/1">'
            f"{name} PSA10{sold_txt} ¥ {price:,}</a>")


HTML = "".join([
    _tile(128212, "ゲンガー R: マスターボールミラー[SV2a 094/165]",
          167800, sold=True),
    _tile(128211, "ゲンガー R: モンスターボールミラー[SV2a 094/165]",
          20000, sold=True),
    _tile(128210, "ゲンガー R [SV2a 094/165]", 8000, sold=True),
])


def _parse(tag):
    return checker._parse_snkr_jp_search_html(
        HTML, KEY, JP, "", "", 0.04845, promo_variant_tag=tag)


class GengarVariantTests(unittest.TestCase):
    def test_both_mismatched_items_banned(self):
        self.assertIn("227680561345", checker.BANNED_EBAY_ITEM_IDS)
        self.assertIn("820541299927", checker.BANNED_EBAY_ITEM_IDS)

    def test_extract_variant_from_title(self):
        cases = [
            ("PSA 10 Gengar Master Ball Mirror 094/165 SV2a Japanese",
             "MASTER_BALL"),
            ("Gengar Monball Mirror 094/165 PSA 10", "MONSTER_BALL"),
            ("Gengar Monster Ball Reverse Holo 094/165 PSA 10",
             "MONSTER_BALL"),
            # "not Master Ball" must not be grabbed by the master regex
            ("Gengar Monball Mirror 094/165 PSA 10 (not Master Ball)",
             "MONSTER_BALL"),
            ("Gengar 094/165 Non Holo PSA 10 Japanese", "NORMAL"),
            ("PSA 10 Gengar 094/165 SV2a Japanese", ""),
            # Reverse Holo alone is ambiguous (monster and master)
            ("Gengar Reverse Holo 094/165 PSA 10", ""),
        ]
        for title, want in cases:
            self.assertEqual(
                checker.extract_promo_variant_tag(title, KEY, JP), want,
                title)

    def test_title_without_variant_fails_closed(self):
        diag = {}
        result = checker.get_snkrdunk_price(
            mock.Mock(), KEY, JP, "", "", 0.04845,
            diag=diag, promo_variant_tag="")
        self.assertEqual(result, (0.0, 0, "", "", None))
        self.assertEqual(diag.get("miss_reason"),
                         "AMBIGUOUS_PROMO_VARIANT")

    def test_master_ball_title_gets_master_price_and_link(self):
        _hkd, jpy, p_type, url = _parse("MASTER_BALL")
        self.assertEqual((jpy, p_type), (167800, "SOLD"))
        self.assertEqual(url, "https://snkrdunk.com/apparels/128212")

    def test_monster_and_normal_never_get_master_price(self):
        self.assertEqual(_parse("MONSTER_BALL")[1], 20000)
        self.assertEqual(_parse("NORMAL")[1], 8000)

    def test_other_094_165_card_not_affected(self):
        # Keyed by (code, jp name): another Pokemon at 094/165
        # must not be forced into the Gengar variant table.
        self.assertIsNone(checker._ambiguous_variants(KEY, "ピカチュウ"))

    def test_old_watchlist_snap_without_variant_tag_untrusted(self):
        snap = {"ebay_item_id": "999999999999", "search_key": KEY,
                "card_name": "Gengar 094/165 PSA 10"}
        self.assertFalse(checker.watchlist_snapshot_is_trusted(snap))
        snap["promo_variant_tag"] = "MASTER_BALL"
        self.assertTrue(checker.watchlist_snapshot_is_trusted(snap))


if __name__ == "__main__":
    unittest.main()
