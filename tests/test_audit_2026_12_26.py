"""2026-12-26 data-audit regression tests (stdlib only, no network).

1. Ditto 064/080 1ED (item 900197633601, label CLASH/SUMMIT-1ST ED,
   title silent on edition) was paired with the unlimited product
   (apparels/562531); true 1ED product is apparels/562529.
2. Infernape 4 LV.X #004 1ED (item 307339465336, label
   INFERNAPE HALF DK-1ST ED, title silent on edition) was paired
   with the unlimited product (apparels/450124); true 1ED product
   is apparels/450123.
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
    "ebay_snkrdunk_checker_audit1226", ROOT / "ebay_snkrdunk_checker.py"
)
checker = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(checker)


class DittoEditionTests(unittest.TestCase):
    def test_audited_item_override_is_1ed(self):
        self.assertEqual(
            checker.KNOWN_EDITION_OVERRIDES.get("900197633601"), "1ED")

    def test_unknown_edition_fails_closed(self):
        self.assertIn(("064/080", "メタモン"), checker.AMBIGUOUS_EDITION_KEYS)
        diag = {}
        result = checker.get_snkrdunk_price(
            mock.Mock(), "064/080", "メタモン", "", "", 0.04845, diag=diag)
        self.assertEqual(result, (0.0, 0, "", ""))
        self.assertEqual(diag.get("miss_reason"), "EDITION_AMBIGUOUS")

    def test_edition_compatible_splits_1ed_and_unlimited(self):
        self.assertTrue(checker._edition_compatible(
            "1ED", False, "メタモン :1ED [L3 064/080] PSA10"))
        self.assertFalse(checker._edition_compatible(
            "1ED", False, "メタモン [L3 064/080] PSA10"))
        self.assertTrue(checker._edition_compatible(
            "UNLI", False, "メタモン [L3 064/080] PSA10"))
        self.assertFalse(checker._edition_compatible(
            "UNLI", False, "メタモン :1ED [L3 064/080] PSA10"))


class InfernapeEditionTests(unittest.TestCase):
    def test_audited_item_override_is_1ed(self):
        self.assertEqual(
            checker.KNOWN_EDITION_OVERRIDES.get("307339465336"), "1ED")

    def test_unknown_edition_fails_closed_both_keys(self):
        for key in ("#004", "004/018"):
            self.assertIn((key, "ゴウカザル"), checker.AMBIGUOUS_EDITION_KEYS)
            diag = {}
            result = checker.get_snkrdunk_price(
                mock.Mock(), key, "ゴウカザル", "", "", 0.04845, diag=diag)
            self.assertEqual(result, (0.0, 0, "", ""))
            self.assertEqual(diag.get("miss_reason"), "EDITION_AMBIGUOUS")

    def test_edition_compatible_splits_1ed_and_unlimited(self):
        self.assertTrue(checker._edition_compatible(
            "1ED", False, "ゴウカザルLV.X :1ED [Pt 004/018] PSA10"))
        self.assertFalse(checker._edition_compatible(
            "1ED", False, "ゴウカザルLV.X [Pt 004/018] PSA10"))
        self.assertTrue(checker._edition_compatible(
            "UNLI", False, "ゴウカザルLV.X [Pt 004/018] PSA10"))
        self.assertFalse(checker._edition_compatible(
            "UNLI", False, "ゴウカザルLV.X :1ED [Pt 004/018] PSA10"))


if __name__ == "__main__":
    unittest.main()
