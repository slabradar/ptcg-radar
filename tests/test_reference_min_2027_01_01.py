"""2027-01-01 方案 A regression tests (stdlib only, no network).

參考價 = min(SOLD, 同 product ASK)，用邊個標邊個。
Groudon ex 002/ADV-P: SOLD ¥370,000 顯示 6.17 折，同版 ASK
¥238,000 計約 9.60 折，未達平 ≥8% 入選門檻。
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
    "checker_refmin", ROOT / "ebay_snkrdunk_checker.py")
checker = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(checker)


def _tile(pid, name, price, sold=False):
    return (f'<a href="https://snkrdunk.com/apparels/{pid}/used/1">'
            f"{name} PSA10{' Sold out' if sold else ''} ¥ {price:,}</a>")


KEY, JP = "002/ADV-P", "グラードンex"
NAME = "グラードンex [ADV-P 002/ADV-P]"
# Groudon: same product SOLD 370,000 / ASK 238,000
GROUDON_HTML = "".join([
    _tile(111111, NAME, 370000, sold=True),
    _tile(111111, NAME, 238000),
])


def _parse(html, extra=None, diag=None):
    return checker._parse_snkr_jp_search_html(
        html, KEY, JP, "", "", 0.04818, extra=extra, diag=diag)


class ReferenceMinTests(unittest.TestCase):
    def test_select_min_ask_wins(self):
        self.assertEqual(
            checker._select_snkr_reference([370000], 238000),
            (238000, "ASK"))

    def test_select_sold_when_ask_higher_or_equal(self):
        self.assertEqual(
            checker._select_snkr_reference([100000], 120000),
            (100000, "SOLD"))
        self.assertEqual(
            checker._select_snkr_reference([100000], 100000),
            (100000, "SOLD"))

    def test_select_no_sold_ask_unchanged(self):
        self.assertEqual(
            checker._select_snkr_reference([], 49800), (49800, "ASK"))
        self.assertEqual(checker._select_snkr_reference([], 0), (0, ""))

    def test_groudon_parse_ref_is_ask(self):
        extra, diag = {}, {}
        hkd, jpy, p_type, url = _parse(GROUDON_HTML, extra, diag)
        self.assertEqual((jpy, p_type), (238000, "ASK"))
        self.assertEqual(url, "https://snkrdunk.com/apparels/111111")
        # 兩邊原價仍同時輸出，歷史庫分得清
        self.assertEqual(extra["snkr_sold_jpy"], 370000)
        self.assertEqual(extra["snkr_ask_jpy"], 238000)
        self.assertEqual(diag.get("ref_ask_below_sold"), 1)

    def test_groudon_below_threshold_with_min(self):
        # eBay 連運費 HK$11,024：對 SOLD 平 38%，對 ASK 只平約 4%
        _, jpy, _, _ = _parse(GROUDON_HTML)
        ref_hkd = jpy * 0.04818
        spread = checker.calc_discount_pct_raw(11024, ref_hkd)
        self.assertLess(spread, checker.MIN_DISCOUNT_PCT)

    def test_cross_product_ask_not_used(self):
        # ASK 嚟自另一 product（普通版）唔可以拉低 Mirror SOLD 參考
        html = "".join([
            _tile(558728, "シャワーズ ◆ :ミラー :1ED [L2-L 016/080]",
                  138000, sold=True),
            _tile(558729, "シャワーズ ◆ :1ED [L2-L 016/080]", 80000),
        ])
        hkd, jpy, p_type, url = checker._parse_snkr_jp_search_html(
            html, "016/080", "シャワーズ", "", "1ED", 0.04818,
            promo_variant_tag="MIRROR", mirror_tag="MIRROR")
        self.assertEqual((jpy, p_type), (138000, "SOLD"))

    def test_sanity_reject_ask_not_used(self):
        # ASK 低過 SOLD 一半（捉錯價）丟棄，參考價照用 SOLD
        html = "".join([
            _tile(222222, NAME, 167800, sold=True),
            _tile(222222, NAME, 7990),
        ])
        _, jpy, p_type, _ = _parse(html)
        self.assertEqual((jpy, p_type), (167800, "SOLD"))

    def test_ask_ref_clears_last_sold_fields(self):
        # ASK 做參考時 snkr_last_sold_* 必須 None，唔扮成交
        self.assertEqual(
            checker.snkr_last_sold_values("ASK", 11486, 238000),
            (None, None))


if __name__ == "__main__":
    unittest.main()
