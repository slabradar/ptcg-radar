"""2026-12-31 audit regression tests (stdlib only, no network).

1) Vaporeon 016/080 1ED BIN 128278024422: title/label silent on
Mirror, priced vs Mirror 1ED product apparels/558728 SOLD
JPY 138,000. Fix: ban item, variant table fail-closed, plus a
generic guard rejecting SNKR mirror tiles when the eBay title
does not state Mirror/Reverse Holo.
2) ASK column cross-product pooling: Vaporeon ASK JPY 49,800 came
from the normal product while SOLD came from Mirror; Gengar
Master Ball ASK JPY 7,990 vs SOLD 167,800 (page ask 177,777+).
Fix: ASK only from the SOLD product, discard ASK < 50% of SOLD.
Fixture prices for normal tiles are synthetic.
"""
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
_fake = types.ModuleType("curl_cffi")
_fake.requests = types.SimpleNamespace(
    get=mock.Mock(side_effect=AssertionError("network disabled")),
    post=mock.Mock(side_effect=AssertionError("network disabled")),
    Session=mock.Mock(side_effect=AssertionError("network disabled")),
)
sys.modules.setdefault("curl_cffi", _fake)
_spec = importlib.util.spec_from_file_location(
    "checker_audit1231", ROOT / "ebay_snkrdunk_checker.py")
checker = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(checker)

KEY, JP = "016/080", "シャワーズ"


def _tile(pid, name, price, sold=False):
    return (f'<a href="https://snkrdunk.com/apparels/{pid}/used/1">'
            f"{name} PSA10{' Sold out' if sold else ''} ¥ {price:,}</a>")


# Mirror 1ED sold 138,000, no mirror ask; normal 1ED ask 49,800.
VAP_HTML = "".join([
    _tile(558728, "シャワーズ ◆ :ミラー :1ED [L2-L 016/080]",
          138000, sold=True),
    _tile(558729, "シャワーズ ◆ :1ED [L2-L 016/080]", 49800),
    _tile(558729, "シャワーズ ◆ :1ED [L2-L 016/080]", 55000, sold=True),
])


def _parse(html, key, jp, tag="", mirror="", edition="1ED", extra=None):
    return checker._parse_snkr_jp_search_html(
        html, key, jp, "", edition, 0.04818,
        promo_variant_tag=tag, mirror_tag=mirror, extra=extra)


class VaporeonTests(unittest.TestCase):
    def test_item_banned(self):
        self.assertIn("128278024422", checker.BANNED_EBAY_ITEM_IDS)

    def test_extract_variant(self):
        cases = [
            ("Vaporeon 016/080 Mirror 1st Edition PSA 10", "MIRROR"),
            ("Vaporeon Reverse Holo 016/080 PSA 10", "MIRROR"),
            ("Vaporeon 016/080 Non-Mirror PSA 10", "NORMAL"),
            ("Vaporeon 016/080 Holo 1st Edition PSA 10", ""),
        ]
        for title, want in cases:
            self.assertEqual(
                checker.extract_promo_variant_tag(title, KEY, JP), want, title)

    def test_silent_title_fail_closed_via_lookup_guard(self):
        # get_snkrdunk_price refuses ambiguous variant without tag;
        # parse with NORMAL tag must never take the mirror price.
        _h, jpy, p_type, url = _parse(VAP_HTML, KEY, JP, tag="NORMAL")
        # 2027-01-01 方案 A：同 product ASK 49,800 < SOLD 55,000，
        # 參考價用 min 標 ASK；重點仍係唔攞 Mirror 138,000。
        self.assertEqual((jpy, p_type), (49800, "ASK"))
        self.assertIn("558729", url)

    def test_mirror_title_gets_mirror_price(self):
        _h, jpy, _t, url = _parse(VAP_HTML, KEY, JP, tag="MIRROR")
        self.assertEqual(jpy, 138000)
        self.assertIn("558728", url)

    def test_ask_not_pooled_from_other_product(self):
        extra = {}
        _parse(VAP_HTML, KEY, JP, tag="MIRROR", extra=extra)
        self.assertEqual(extra["snkr_sold_jpy"], 138000)
        # 49,800 is the normal product's ask; mirror has no ask.
        self.assertIsNone(extra["snkr_ask_jpy"])


class GenericMirrorGuardTests(unittest.TestCase):
    HTML = "".join([
        _tile(111, "カイリキー ◆ :ミラー :1ED [L3 045/080]",
              200000, sold=True),
        _tile(112, "カイリキー ◆ :1ED [L3 045/080]", 80000, sold=True),
    ])

    def test_silent_title_rejects_mirror_tile(self):
        _h, jpy, _t, url = _parse(self.HTML, "045/080", "カイリキー")
        self.assertEqual(jpy, 80000)
        self.assertIn("112", url)

    def test_mirror_title_allows_mirror_tile(self):
        html = _tile(111, "カイリキー ◆ :ミラー :1ED [L3 045/080]",
                     200000, sold=True)
        _h, jpy, _t, _u = _parse(
            html, "045/080", "カイリキー", mirror="MIRROR")
        self.assertEqual(jpy, 200000)
        # silent title: mirror-only tile rejected, no price
        res = _parse(html, "045/080", "カイリキー")
        self.assertEqual(res[1], 0)

    def test_extract_mirror_tag(self):
        self.assertEqual(checker.extract_mirror_tag(
            "Machamp Mirror Holo PSA 10"), "MIRROR")
        self.assertEqual(checker.extract_mirror_tag(
            "Machamp Non-Mirror PSA 10"), "")
        self.assertEqual(checker.extract_mirror_tag(
            "Machamp Holo PSA 10"), "")


class AskSanityTests(unittest.TestCase):
    def test_ask_below_half_sold_discarded(self):
        html = "".join([
            _tile(128212, "ゲンガー R: マスターボールミラー[SV2a 094/165]",
                  167800, sold=True),
            _tile(128212, "ゲンガー R: マスターボールミラー[SV2a 094/165]",
                  7990),
            _tile(128212, "ゲンガー R: マスターボールミラー[SV2a 094/165]",
                  177777),
        ])
        extra, diag = {}, {}
        checker._parse_snkr_jp_search_html(
            html, "094/165", "ゲンガー", "", "", 0.04818,
            promo_variant_tag="MASTER_BALL", extra=extra, diag=diag)
        self.assertEqual(extra["snkr_sold_jpy"], 167800)
        self.assertIsNone(extra["snkr_ask_jpy"])
        self.assertEqual(diag.get("ask_sanity_reject"), 1)

    def test_plausible_same_product_ask_kept(self):
        html = "".join([
            _tile(128212, "ゲンガー R: マスターボールミラー[SV2a 094/165]",
                  167800, sold=True),
            _tile(128212, "ゲンガー R: マスターボールミラー[SV2a 094/165]",
                  177777),
        ])
        extra = {}
        checker._parse_snkr_jp_search_html(
            html, "094/165", "ゲンガー", "", "", 0.04818,
            promo_variant_tag="MASTER_BALL", extra=extra)
        self.assertEqual(extra["snkr_ask_jpy"], 177777)

    def test_ask_reference_without_sold_unchanged(self):
        html = _tile(999, "シャワーズ ◆ :1ED [L2-L 016/080]", 49800)
        extra = {}
        _h, jpy, p_type, _u = _parse(
            html, KEY, JP, tag="NORMAL", extra=extra)
        self.assertEqual((jpy, p_type), (49800, "ASK"))
        self.assertEqual(extra["snkr_ask_jpy"], 49800)


if __name__ == "__main__":
    unittest.main()
