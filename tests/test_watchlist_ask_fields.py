"""Watchlist legacy-snap trust + ASK snkr_last_sold_* regression tests.

2026-12-16 audit: PR #35 variant/edition guards only blocked new
lookups; a pre-guard mismatched snap (Flareon 001/T Trainers Mag
paired with Expert Deck apparels/91855) survived in
closing_watchlist via the keep-old-snap fallback. Separately, ASK
reference prices were copied into snkr_last_sold_*.
No network/secrets.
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
    "ebay_snkrdunk_checker_watchlist", ROOT / "ebay_snkrdunk_checker.py"
)
checker = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(checker)


def flareon_snap(**over):
    snap = {
        "card_name": "2002 POKEMON JAPANESE T PROMO VOL. 14 #001/T FLAREON PSA 10",
        "search_key": "001/T",
        "ebay_item_id": "900154885768",
        "snkr_url": "https://snkrdunk.com/apparels/91855",
        "snkr_price_type": "SOLD",
        "snkr_ref_hkd": 17811.0,
        "snkr_ref_jpy": 368000,
        "snkr_last_sold_hkd": 17811.0,
        "snkr_last_sold_jpy": 368000,
    }
    snap.update(over)
    return snap


def charizard_g_snap(item_id, **over):
    snap = {
        "card_name": "2009 POKEMON JAPANESE CHARIZARD HALF DECK #002 CHARIZARD G LV.X-HOLO P",
        "search_key": "002/016",
        "ebay_item_id": item_id,
        "snkr_url": "https://snkrdunk.com/apparels/93201",
        "snkr_price_type": "SOLD",
        "snkr_ref_hkd": 25071.0,
        "snkr_ref_jpy": 518000,
    }
    snap.update(over)
    return snap


class WatchlistTrustTests(unittest.TestCase):
    def test_legacy_flareon_mismatch_snap_is_untrusted(self):
        self.assertFalse(checker.watchlist_snapshot_is_trusted(flareon_snap()))

    def test_guarded_flareon_snap_with_variant_tag_is_trusted(self):
        snap = flareon_snap(promo_variant_tag="TRAINERS_MAG")
        self.assertTrue(checker.watchlist_snapshot_is_trusted(snap))

    def test_bogus_variant_tag_is_untrusted(self):
        snap = flareon_snap(promo_variant_tag="NOPE")
        self.assertFalse(checker.watchlist_snapshot_is_trusted(snap))

    def test_charizard_g_edition_override_is_trusted(self):
        # 117561546964 audited 1ED -> apparels/93201, keep tracking.
        self.assertTrue(
            checker.watchlist_snapshot_is_trusted(charizard_g_snap("117561546964"))
        )

    def test_charizard_g_without_edition_evidence_is_untrusted(self):
        snap = charizard_g_snap(
            "117561546994", snkr_url="https://snkrdunk.com/apparels/93202"
        )
        self.assertFalse(checker.watchlist_snapshot_is_trusted(snap))

    def test_charizard_g_with_stored_edition_tag_is_trusted(self):
        snap = charizard_g_snap("123456789012", edition_tag="UNLI")
        self.assertTrue(checker.watchlist_snapshot_is_trusted(snap))

    def test_known_mismatch_and_banned_are_untrusted(self):
        snap = flareon_snap(
            ebay_item_id="820449317747", search_key="070/066",
            card_name="Gardenia 070/066 PSA 10",
        )
        self.assertFalse(checker.watchlist_snapshot_is_trusted(snap))

    def test_ordinary_snap_is_trusted(self):
        snap = {
            "card_name": "Pikachu 227/S-P PSA 10",
            "search_key": "227/S-P",
            "ebay_item_id": "123456789012",
            "snkr_price_type": "ASK",
            "snkr_ref_hkd": 10000,
        }
        self.assertTrue(checker.watchlist_snapshot_is_trusted(snap))


class AskLastSoldFieldTests(unittest.TestCase):
    def test_ask_values_are_none_sold_values_pass_through(self):
        self.assertEqual(
            checker.snkr_last_sold_values("ASK", 9000, 180000), (None, None)
        )
        self.assertEqual(
            checker.snkr_last_sold_values("SOLD", 9000, 180000), (9000, 180000)
        )
        self.assertEqual(
            checker.snkr_last_sold_values("", 9000, 180000), (None, None)
        )

    def test_normalize_ask_clears_last_sold_keeps_ref(self):
        rec = {
            "snkr_price_type": "ASK",
            "snkr_ref_hkd": 9000, "snkr_ref_jpy": 180000,
            "snkr_last_sold_hkd": 9000, "snkr_last_sold_jpy": 180000,
        }
        checker.normalize_snkr_price_fields(rec)
        self.assertEqual(rec["snkr_ref_hkd"], 9000)
        self.assertIsNone(rec["snkr_last_sold_hkd"])
        self.assertIsNone(rec["snkr_last_sold_jpy"])

    def test_normalize_legacy_ask_without_ref_backfills_first(self):
        rec = {
            "snkr_price_type": "ASK",
            "snkr_last_sold_hkd": 9000, "snkr_last_sold_jpy": 180000,
        }
        checker.normalize_snkr_price_fields(rec)
        self.assertEqual(rec["snkr_ref_hkd"], 9000)
        self.assertEqual(rec["snkr_ref_jpy"], 180000)
        self.assertIsNone(rec["snkr_last_sold_hkd"])

    def test_normalize_sold_backfills_last_sold(self):
        rec = {"snkr_price_type": "SOLD", "snkr_ref_hkd": 9000,
               "snkr_ref_jpy": 180000}
        checker.normalize_snkr_price_fields(rec)
        self.assertEqual(rec["snkr_last_sold_hkd"], 9000)

    def test_closed_outcome_from_ask_snap_uses_ref_and_nulls_last_sold(self):
        snap = {
            "card_name": "Pikachu 227/S-P PSA 10",
            "search_key": "227/S-P",
            "ebay_item_id": "123456789012",
            "ebay_shipping_hkd": 100,
            "snkr_price_type": "ASK",
            "snkr_ref_hkd": 10000, "snkr_ref_jpy": 200000,
            "snkr_last_sold_hkd": 10000, "snkr_last_sold_jpy": 200000,
        }
        outcome = checker.build_closed_outcome(
            snap, 7900, "SOLD (API)", "2026-12-16", 7.8
        )
        self.assertEqual(outcome["snkr_ref_hkd"], 10000)
        self.assertIsNone(outcome["snkr_last_sold_hkd"])
        self.assertTrue(outcome["below_snkr_ref"])
        self.assertEqual(outcome["edge_pct"], 20.0)

    def test_merge_closed_outcomes_cleans_legacy_ask(self):
        old = [{
            "ebay_item_id": "123456789012", "outcome": "sold",
            "snkr_price_type": "ASK",
            "snkr_ref_hkd": 10000, "snkr_last_sold_hkd": 10000,
        }]
        merged = checker.merge_closed_outcomes(old, [])
        self.assertIsNone(merged[0]["snkr_last_sold_hkd"])
        self.assertEqual(merged[0]["snkr_ref_hkd"], 10000)


if __name__ == "__main__":
    unittest.main()
