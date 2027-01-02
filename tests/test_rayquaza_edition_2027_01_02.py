"""2027-01-02 審計：Rayquaza 077/093 EBB 1ED 配 unlimited 價。

BW/XY 雙版系列 edition 未知 fail-closed + ban 錯配 item。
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
    "checker_rayquaza", ROOT / "ebay_snkrdunk_checker.py")
chk = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(chk)


class TestBanAndAmbiguousKey(unittest.TestCase):
    def test_rayquaza_item_banned(self):
        self.assertIn("920057271304", chk.BANNED_EBAY_ITEM_IDS)

    def test_rayquaza_ambiguous_key(self):
        self.assertIn(("077/093", "レックウザ"), chk.AMBIGUOUS_EDITION_KEYS)


class TestBwXyGuard(unittest.TestCase):
    def test_ebb_no_edition_blocked(self):
        # 審計原盤標題（無 edition）
        self.assertTrue(chk.is_bw_xy_edition_ambiguous(
            "PSA 10 Rayquaza 077/093 EBB Pokemon Card Japanese Holo",
            "077/093", ""))

    def test_xy_no_edition_blocked(self):
        self.assertTrue(chk.is_bw_xy_edition_ambiguous(
            "2015 POKEMON JAPANESE XY BANDIT RING #085 FA/AMPHAROS EX PSA 10",
            "#085", ""))

    def test_bw_set_code_blocked(self):
        self.assertTrue(chk.is_bw_xy_edition_ambiguous(
            "Pokemon Japanese BW7 Plasma Gale Kyurem 021/070 PSA 10",
            "021/070", ""))

    def test_black_white_words_blocked(self):
        self.assertTrue(chk.is_bw_xy_edition_ambiguous(
            "Pokemon Japanese Black & White Reshiram 055/053 PSA 10",
            "055/053", ""))

    def test_edition_stated_passes(self):
        self.assertFalse(chk.is_bw_xy_edition_ambiguous(
            "2015 POKEMON JAPANESE XY BANDIT RING #085 AMPHAROS EX 1ST EDITION",
            "#085", "1ED"))
        self.assertFalse(chk.is_bw_xy_edition_ambiguous(
            "Pokemon Japanese XY Charizard 011/087 Unlimited PSA 10",
            "011/087", "UNLI"))

    def test_promo_passes(self):
        # BW-P / XY-P promo 無 edition 之分
        self.assertFalse(chk.is_bw_xy_edition_ambiguous(
            "Pokemon Card Umbreon 115/BW-P Dark Rush Promo Japanese PSA 10",
            "115/BW-P", ""))
        self.assertFalse(chk.is_bw_xy_edition_ambiguous(
            "Poncho Pikachu 203/XY-P Japanese PSA 10", "203/XY-P", ""))

    def test_modern_sets_pass(self):
        self.assertFalse(chk.is_bw_xy_edition_ambiguous(
            "2024 POKEMON JAPANESE SV8 SUPER ELECTRIC BREAKER #132 PIKACHU EX",
            "132/106", ""))
        self.assertFalse(chk.is_bw_xy_edition_ambiguous(
            "Charizard ex SAR 201/165 SV2a Japanese PSA 10", "201/165", ""))

    def test_no_code_passes(self):
        self.assertFalse(chk.is_bw_xy_edition_ambiguous(
            "1999 POKEMON JAPANESE PROMO SOUTHERN ISLANDS #39 JIGGLYPUFF",
            "NO.039", ""))


class TestWatchlistTrust(unittest.TestCase):
    def _snap(self, **kw):
        base = {
            "ebay_item_id": "111111111111",
            "search_key": "077/093",
            "card_name": "PSA 10 Rayquaza 077/093 EBB Pokemon Card Japanese",
            "edition_tag": "",
        }
        base.update(kw)
        return base

    def test_banned_snap_untrusted(self):
        self.assertFalse(chk.watchlist_snapshot_is_trusted(
            self._snap(ebay_item_id="920057271304")))

    def test_bwxy_unknown_edition_snap_untrusted(self):
        self.assertFalse(chk.watchlist_snapshot_is_trusted(self._snap()))

    def test_bwxy_stated_edition_snap_trusted(self):
        self.assertTrue(chk.watchlist_snapshot_is_trusted(self._snap(
            card_name="Rayquaza 077/093 EBB 1ST EDITION PSA 10",
            edition_tag="1ED")))

    def test_modern_snap_trusted(self):
        self.assertTrue(chk.watchlist_snapshot_is_trusted(self._snap(
            search_key="201/165",
            card_name="Charizard ex SAR 201/165 SV2a PSA 10")))


if __name__ == "__main__":
    unittest.main()
