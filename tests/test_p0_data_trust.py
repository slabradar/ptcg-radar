"""P0 data-trust regression tests (stdlib only, no network/secrets)."""
import importlib.util
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]

# Stub curl_cffi so importing the checker never needs the real dependency/network.
_fake_requests = types.SimpleNamespace(
    get=mock.Mock(side_effect=AssertionError("network disabled in tests")),
    post=mock.Mock(side_effect=AssertionError("network disabled in tests")),
    Session=mock.Mock(side_effect=AssertionError("network disabled in tests")),
)
_fake_curl = types.ModuleType("curl_cffi")
_fake_curl.requests = _fake_requests
sys.modules.setdefault("curl_cffi", _fake_curl)

_spec = importlib.util.spec_from_file_location(
    "ebay_snkrdunk_checker", ROOT / "ebay_snkrdunk_checker.py"
)
checker = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(checker)


class JapaneseEvidenceTests(unittest.TestCase):
    def test_english_card_with_numeric_code_is_excluded(self):
        title = "2021 Pokemon SWSH Evolving Skies Rayquaza VMAX #218/203 PSA 10 GEM MINT"
        self.assertFalse(checker.is_japanese_psa10(title))

    def test_english_base_set_is_excluded(self):
        self.assertFalse(
            checker.is_japanese_psa10("1999 Pokemon Base Set Charizard #4 PSA 10")
        )

    def test_explicit_japanese_is_kept(self):
        self.assertTrue(
            checker.is_japanese_psa10(
                "2021 Pokemon Japanese Rayquaza VMAX 083/067 PSA 10"
            )
        )

    def test_promo_suffix_is_japanese_evidence(self):
        self.assertTrue(
            checker.is_japanese_psa10("Pikachu 282/SM-P Promo PSA 10")
        )

    def test_keyword_and_jp_set_name_are_evidence(self):
        self.assertTrue(checker.is_japanese_psa10("Mario Pikachu PSA 10"))
        self.assertTrue(
            checker.is_japanese_psa10(
                "2002 Pokemon The Town On No Map Espeon #046 PSA 10"
            )
        )


class VariantCompatibilityTests(unittest.TestCase):
    def test_extracts_variant_and_rarity_tags(self):
        tags = checker.extract_variant_tags("Charizard ex SAR 201/165 PSA 10")
        self.assertIn("EX", tags)
        self.assertIn("SAR", tags)
        self.assertNotIn("AR", tags)  # SAR must not double-count as AR

    def test_snkr_text_must_match_ebay_tags(self):
        tag = checker.extract_variant_tag("Mewtwo EX UR 065/059 PSA 10")
        self.assertTrue(checker._variant_compatible(tag, "ミュウツーEX UR 065/059 PSA 10"))
        self.assertFalse(checker._variant_compatible(tag, "ミュウツーEX SR 065/059 PSA 10"))

    def test_v_and_csr_tags(self):
        tag = checker.extract_variant_tag("Dragonite V CSR 074/067 PSA 10")
        self.assertTrue(checker._variant_compatible(tag, "カイリューV CSR PSA 10"))
        self.assertFalse(checker._variant_compatible(tag, "カイリューVMAX CSR PSA 10"))


class SnkrReferenceTests(unittest.TestCase):
    def test_sold_reference(self):
        self.assertEqual(checker._select_snkr_reference([100000], 120000), (100000, "SOLD"))

    def test_ask_fallback_is_labelled_ask(self):
        self.assertEqual(checker._select_snkr_reference([], 90000), (90000, "ASK"))

    def test_sold_above_ask_still_uses_sold(self):
        # Lau 2026-12-23 拍板：SOLD 優先，冇成交先用 ASK，唔邊個平揀邊個。
        self.assertEqual(checker._select_snkr_reference([120000], 90000), (120000, "SOLD"))

    def test_sold_slightly_above_ask_still_uses_sold(self):
        # Charizard 001/025 實例：成交 ¥84,000 vs 最低掛盤 ¥82,980（差 1.2%）應顯示 SOLD。
        self.assertEqual(checker._select_snkr_reference([84000], 82980), (84000, "SOLD"))
        # Hoopa 155/XY-P 實例：成交 ¥195,000 vs 掛盤 ¥190,000（差 2.6%）。
        self.assertEqual(checker._select_snkr_reference([195000], 190000), (195000, "SOLD"))

    def test_ask_can_be_disabled(self):
        self.assertEqual(
            checker._select_snkr_reference([], 90000, allow_ask_reference=False),
            (0, ""),
        )


class DiscountTests(unittest.TestCase):
    def test_discount_definition_is_vs_snkr(self):
        # Total 5,530 vs SNKR 6,850 = 19.3% below SNKR (not +23.9% over cost).
        self.assertEqual(checker.calc_discount_pct(5530, 6850), 19.3)
        self.assertEqual(checker.calc_discount_pct(7000, 6850), -2.2)

    def test_anomaly_caps(self):
        self.assertTrue(checker.is_discount_within_cap("AUCTION", 45.0))
        self.assertFalse(checker.is_discount_within_cap("AUCTION", 62.5))  # 3.8-fold case
        self.assertTrue(checker.is_discount_within_cap("BIN", 40.0))
        self.assertFalse(checker.is_discount_within_cap("BIN", 40.1))


class ShippingTests(unittest.TestCase):
    FX = {"USD": 7.83, "HKD": 1.0}

    def test_explicit_free_shipping_is_known_zero(self):
        item = {"shippingOptions": [{"shippingCost": {"value": "0.00", "currency": "USD"}}]}
        self.assertEqual(
            checker.extract_shipping_hkd(item, "USD", self.FX, 7.83),
            (0.0, False, False),
        )

    def test_paid_shipping_is_known(self):
        item = {"shippingOptions": [{"shippingCost": {"value": "10.00", "currency": "USD"}}]}
        ship, estimated, unknown = checker.extract_shipping_hkd(item, "USD", self.FX, 7.83)
        self.assertEqual(ship, 78.0)
        self.assertFalse(estimated)
        self.assertFalse(unknown)

    def test_missing_shipping_is_flagged_estimate(self):
        for item in ({}, {"shippingOptions": []}, {"shippingOptions": [{}]}):
            ship, estimated, unknown = checker.extract_shipping_hkd(
                item, "USD", self.FX, 7.83
            )
            self.assertEqual(ship, float(checker.SHIPPING_HKD))
            self.assertTrue(estimated)
            self.assertTrue(unknown)


def _deal(item_id):
    return {
        "card_name": f"Card {item_id}",
        "series": "JP PSA 10 · 001/001",
        "search_key": "001/001",
        "ebay_url": f"https://www.ebay.com/itm/{item_id}",
        "snkr_url": "https://snkrdunk.com/search?keywords=001",
        "snkr_price_type": "SOLD",
        "listing_type": "AUCTION",
        "ebay_item_id": str(item_id),
        "ebay_current_hkd": 5000,
        "ebay_shipping_hkd": 150,
        "shipping_estimated": True,
        "shipping_unknown": True,
        "bids_count": 3,
        "hours_left": 5.0,
        "seller_feedback_pct": 99.9,
        "seller_feedback_score": 100,
        "snkr_ref_hkd": 6850,
        "snkr_ref_jpy": 139500,
        "snkr_last_sold_hkd": 6850,
        "snkr_last_sold_jpy": 139500,
        "spread_hkd": 1700,
        "spread_pct": 24.8,
    }


class DiscordDecouplingTests(unittest.TestCase):
    def test_only_first_five_ids_are_returned_as_sent(self):
        deals = [_deal(i) for i in range(7)]
        fake_res = types.SimpleNamespace(status_code=204, text="")
        with mock.patch.dict(os.environ, {"DISCORD_WEBHOOK_URL": "https://example.invalid/hook"}), \
                mock.patch.object(checker.cffi_req, "post", return_value=fake_res):
            sent = checker.send_discord_alerts(deals, "2026-12-13 01:00 HKT")
        self.assertEqual(sent, ["0", "1", "2", "3", "4"])

    def test_discord_failure_does_not_block_saved_payload(self):
        payload = {"auction_deals": [_deal(1)], "alerted_history": {}}
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "deals_data.json")
            checker.save_payload(payload, path)

            def boom():
                raise RuntimeError("webhook down")

            sent = checker._notify_safely("Discord", boom)
            self.assertEqual(sent, [])
            with open(path, encoding="utf-8") as f:
                saved = json.load(f)
            self.assertEqual(len(saved["auction_deals"]), 1)
            self.assertEqual(saved["alerted_history"], {})


class FrontendCopyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (ROOT / "index.html").read_text(encoding="utf-8")

    def test_absolute_claims_removed(self):
        self.assertNotIn("100% 原價直對", self.html)
        self.assertNotIn("已核實", self.html)

    def test_sold_ask_filter_and_labels_exist(self):
        # 定版：SOLD/ASK 篩選掣已移除，改逐卡標明日本市價來源（即時＋結標兩處），
        # ASK 明確標「未成交」，唔可以扮成交價。
        self.assertNotIn('data-ref="SOLD"', self.html)
        self.assertNotIn('data-ref="ASK"', self.html)
        label = 'd.snkr_price_type === "ASK" ? "SNKR 掛盤（未成交）" : "SNKR 最新成交"'
        self.assertGreaterEqual(self.html.count(label), 2)
        self.assertIn("SNKRDUNK 最新成交價，或者最低掛盤價（賣家開價、未成交）", self.html)

    def test_auction_and_shipping_labels_exist(self):
        # 定版文案：卡上「拍賣中 · 未截標」＋運作原理「拍賣係現價、未截標」；
        # 運費估算改 fmtMoney（支援 TWD 切換），唔再寫死 HK$，* 標示未確認。
        self.assertIn("拍賣中 · 未截標", self.html)
        self.assertIn("拍賣係現價、未截標", self.html)
        self.assertIn("9 折建議最高出價", self.html)
        self.assertIn("運費估算 ${fmtMoney(deal.ebay_shipping_hkd || 0)}*", self.html)


if __name__ == "__main__":
    unittest.main()
