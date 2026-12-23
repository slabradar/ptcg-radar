"""Task 3B §4.1 NO_CODE shadow 分類 tests（stdlib，no network/secrets）。

只驗 classify_no_code 純分類＋scan_metadata 分類計數；
入選邏輯（strict -> Tier 1 -> 掉）唔應該俾呢個 PR 改到，
下面有 test 鎖住「分類唔會令任何盤入選」。
"""
import importlib.util
import json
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
    "ebay_snkrdunk_checker_no_code", ROOT / "ebay_snkrdunk_checker.py"
)
checker = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(checker)


def _metadata(**overrides):
    kwargs = dict(
        generated_at="2026-12-23T20:00:00+08:00",
        ebay_auction_summaries=2236,
        ebay_bin_summaries=700,
        candidates=526,
        skipped_no_code=127,
        skipped_ambiguous_old_back=25,
        snkr_candidate_lookups=405,
        snkr_lookup_hits=349,
        snkr_skipped_over_cap=0,
        snkr_http_stats={"HTTP_200": 405},
        auction_deals=[],
        historical_deals=[],
        watchlist_count=0,
        fx_meta={},
    )
    kwargs.update(overrides)
    return checker.build_scan_metadata(**kwargs)


class ClassifyNoCodeTests(unittest.TestCase):
    def test_each_class(self):
        cases = [
            ("Pokemon Japanese Charizard 201 PSA 10", "BARE_NUMBER_NO_HASH"),
            ("Pokemon Japanese Umbreon VMAX 095 PSA 10 Alt Art",
             "BARE_NUMBER_NO_HASH"),
            # set 名＋裸號：裸號優先，之後 §4.3 評估先數到呢批
            ("Pokemon Japanese Eevee Heroes Umbreon 095 PSA 10",
             "BARE_NUMBER_NO_HASH"),
            ("Pokemon Japanese #201 PSA 10 Gem Mint", "HASH_NO_JP_NAME"),
            ("Pokemon Japanese Unknownthing #045 PSA 10", "HASH_NO_JP_NAME"),
            # Pokemon Card 151 個 151 係 set 名一部分，唔係裸卡號
            ("Pokemon Card 151 Charizard PSA 10 Japanese", "SET_NAME_ONLY"),
            ("Pokemon Japanese Eevee Heroes PSA 10", "SET_NAME_ONLY"),
            ("Pokemon Japanese Charizard PSA 10 Gem Mint", "NAME_ONLY"),
            ("Pokemon Japanese Mario Pikachu PSA 10", "NAME_ONLY"),
            ("ポケモン リザードン PSA 10", "NAME_ONLY"),
            ("Pokemon Japanese Charizard 3 Cards PSA 10", "MULTI_OR_SET"),
            ("Pokemon Japanese Charizard Sequential Pair PSA 10",
             "MULTI_OR_SET"),
            ("Pokemon Japanese Charizard x2 PSA 10", "MULTI_OR_SET"),
            ("Pokemon Japanese PSA 10 Gem Mint", "OTHER"),
            ("ポケモン PSA 10 Japanese", "OTHER"),
            ("", "OTHER"),
            (None, "OTHER"),
        ]
        for title, expected in cases:
            with self.subTest(title=title):
                self.assertEqual(checker.classify_no_code(title), expected)

    def test_non_card_numbers_are_not_bare(self):
        # 年份／HP／pop／PSA 10／價錢／1st／set code 入面嘅數字唔係裸卡號
        for title in [
            "2023 Pokemon Japanese Charizard PSA 10",
            "Pokemon Japanese Charizard 330 HP PSA 10",
            "Pokemon Japanese Charizard PSA 10 Pop 12",
            "Pokemon Japanese Charizard $500 PSA 10",
            "Pokemon Japanese Charizard 1st Edition PSA 10",
            "Pokemon Japanese sv2a Charizard PSA 10",
        ]:
            with self.subTest(title=title):
                self.assertEqual(checker.classify_no_code(title), "NAME_ONLY")

    def test_hash_with_jp_name_rejected_by_tier1_is_other(self):
        # 有 #xxx＋日文名但 Tier 1 reject（sealed），唔係 HASH_NO_JP_NAME
        title = "Pokemon Japanese Charizard #201 Sealed PSA 10"
        self.assertEqual(checker.classify_no_code(title), "OTHER")

    def test_full_slash_code_is_other(self):
        title = "Pokemon Japanese Charizard 201/165 PSA 10"
        self.assertEqual(checker.classify_no_code(title), "OTHER")

    def test_realistic_no_code_titles_are_actually_dropped(self):
        # 呢啲標題真係過到日版 PSA 10 filter、但 strict＋Tier 1 都認唔出，
        # 即係 production 入面真係會入 no_code 分支俾 classify 嗰批。
        titles = [
            "Pokemon Japanese Charizard 201 PSA 10",
            "Pokemon Japanese #201 PSA 10 Gem Mint",
            "Pokemon Card 151 Charizard PSA 10 Japanese",
            "Pokemon Japanese Charizard PSA 10 Gem Mint",
            "Pokemon Japanese Charizard 3 Cards PSA 10",
            "Pokemon Japanese PSA 10 Gem Mint",
        ]
        for title in titles:
            with self.subTest(title=title):
                self.assertTrue(checker.is_japanese_psa10(title))
                self.assertEqual(checker.extract_strict_card_code(title), "")
                self.assertEqual(checker.extract_tier1_hash_code(title), "")
                self.assertIn(
                    checker.classify_no_code(title), checker.NO_CODE_CLASSES
                )

    def test_classification_does_not_admit_anything(self):
        # 零入選改動：classify 完之後，入選抽取結果同之前一模一樣；
        # 本來入到嘅照入，本來掉嘅照掉，邊個 class 都唔例外。
        admitted = "Pokemon Japanese Charizard 201/165 PSA 10"
        self.assertEqual(checker.classify_no_code(admitted), "OTHER")
        self.assertEqual(checker.extract_strict_card_code(admitted), "201/165")
        for title in [
            "Pokemon Japanese Charizard 201 PSA 10",
            "Pokemon Japanese #201 PSA 10 Gem Mint",
            "Pokemon Japanese Charizard PSA 10 Gem Mint",
        ]:
            checker.classify_no_code(title)
            self.assertEqual(checker.extract_strict_card_code(title), "")
            self.assertEqual(checker.extract_tier1_hash_code(title), "")


class NoCodePriceBucketTests(unittest.TestCase):
    def test_boundaries(self):
        self.assertEqual(checker.no_code_price_bucket(2500), "hkd_lt_5000")
        self.assertEqual(checker.no_code_price_bucket(4999), "hkd_lt_5000")
        self.assertEqual(checker.no_code_price_bucket(5000), "hkd_5000_9999")
        self.assertEqual(checker.no_code_price_bucket(9999), "hkd_5000_9999")
        self.assertEqual(checker.no_code_price_bucket(10000), "hkd_10000_plus")
        self.assertEqual(checker.no_code_price_bucket(88000), "hkd_10000_plus")


class NoCodeMetadataTests(unittest.TestCase):
    def test_zero_filled_when_omitted(self):
        meta = _metadata()
        self.assertEqual(
            meta["no_code_by_class"],
            {cls: 0 for cls in checker.NO_CODE_CLASSES},
        )
        self.assertEqual(
            meta["no_code_price_buckets_by_class"],
            {
                cls: {bucket: 0 for bucket in checker.NO_CODE_PRICE_BUCKETS}
                for cls in checker.NO_CODE_CLASSES
            },
        )
        json.dumps(meta)

    def test_counts_normalised_and_sum_to_skipped(self):
        by_class = {
            "BARE_NUMBER_NO_HASH": 50,
            "HASH_NO_JP_NAME": 30,
            "SET_NAME_ONLY": 10,
            "NAME_ONLY": 20,
            "MULTI_OR_SET": 5,
            "OTHER": 12,
            "NOT_A_CLASS": 999,
        }
        buckets = {
            "BARE_NUMBER_NO_HASH": {
                "hkd_lt_5000": 20, "hkd_5000_9999": 20,
                "hkd_10000_plus": 10, "hkd_nope": 999,
            },
            "HASH_NO_JP_NAME": {"hkd_10000_plus": 30},
        }
        meta = _metadata(
            no_code_by_class=by_class,
            no_code_price_buckets_by_class=buckets,
        )
        self.assertEqual(sum(meta["no_code_by_class"].values()),
                         meta["skipped_no_code"])
        self.assertNotIn("NOT_A_CLASS", meta["no_code_by_class"])
        bare = meta["no_code_price_buckets_by_class"]["BARE_NUMBER_NO_HASH"]
        self.assertEqual(sum(bare.values()), 50)
        self.assertNotIn("hkd_nope", bare)
        # 未俾桶數嘅 class 全部零填，唔缺 key
        self.assertEqual(
            meta["no_code_price_buckets_by_class"]["NAME_ONLY"],
            {bucket: 0 for bucket in checker.NO_CODE_PRICE_BUCKETS},
        )
        json.dumps(meta)

    def test_metadata_holds_counts_only_no_raw_listings(self):
        meta = _metadata(
            no_code_by_class={"BARE_NUMBER_NO_HASH": 127},
            no_code_price_buckets_by_class={
                "BARE_NUMBER_NO_HASH": {"hkd_lt_5000": 127}
            },
        )
        for value in meta["no_code_by_class"].values():
            self.assertIsInstance(value, int)
        for per_class in meta["no_code_price_buckets_by_class"].values():
            for value in per_class.values():
                self.assertIsInstance(value, int)
        dumped = json.dumps(meta)
        self.assertNotIn("title", dumped)
        self.assertNotIn("item_id", dumped)


if __name__ == "__main__":
    unittest.main()
