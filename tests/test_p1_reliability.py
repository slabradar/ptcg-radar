"""P1 reliability tests (stdlib + node, no network/secrets)."""
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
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
    "ebay_snkrdunk_checker_p1", ROOT / "ebay_snkrdunk_checker.py"
)
checker = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(checker)


class TimestampTests(unittest.TestCase):
    def test_generated_at_has_timezone(self):
        hk = timezone(timedelta(hours=8))
        text = checker.format_iso_with_tz(datetime(2026, 12, 13, 2, 30, tzinfo=hk))
        self.assertEqual(text, "2026-12-13T02:30:00+08:00")
        self.assertIsNotNone(datetime.fromisoformat(text).tzinfo)

    def test_naive_datetime_treated_as_utc(self):
        text = checker.format_iso_with_tz(datetime(2026, 12, 13, 2, 30))
        self.assertTrue(text.endswith("+00:00"))

    def test_parse_item_end_time_zulu_and_offset(self):
        parsed = checker.parse_item_end_time("2026-12-13T10:00:00.000Z")
        self.assertEqual(parsed, datetime(2026, 12, 13, 10, 0, tzinfo=timezone.utc))
        parsed = checker.parse_item_end_time("2026-12-13T18:00:00+08:00")
        self.assertEqual(parsed.utcoffset(), timedelta(hours=8))

    def test_parse_item_end_time_missing_or_invalid_is_none(self):
        for raw in (None, "", "  ", "not-a-date", 12345, {}):
            self.assertIsNone(checker.parse_item_end_time(raw))


class ScanMetadataTests(unittest.TestCase):
    def test_counts_are_derived_from_actual_lists(self):
        deals = [
            {"snkr_price_type": "SOLD", "listing_type": "AUCTION"},
            {"snkr_price_type": "ASK", "listing_type": "AUCTION"},
            {"snkr_price_type": "SOLD", "listing_type": "BIN"},
        ]
        meta = checker.build_scan_metadata(
            generated_at="2026-12-13T02:30:00+08:00",
            ebay_auction_summaries=500,
            ebay_bin_summaries=120,
            candidates=200,
            skipped_no_code=10,
            skipped_ambiguous_old_back=2,
            snkr_candidate_lookups=180,
            snkr_lookup_hits=150,
            snkr_skipped_over_cap=7,
            snkr_http_stats={"HTTP_200": 190, "HTTP_403": 3},
            auction_deals=deals,
            historical_deals=[{}, {}],
            watchlist_count=25,
            fx_meta={"source": "open.er-api.com", "is_fallback": False},
        )
        self.assertEqual(meta["active_deals"], 3)
        self.assertEqual(meta["active_sold"], 2)
        self.assertEqual(meta["active_ask"], 1)
        self.assertEqual(meta["active_auction"], 2)
        self.assertEqual(meta["active_bin"], 1)
        self.assertEqual(meta["snkr_lookup_misses"], 30)
        self.assertEqual(meta["snkr_skipped_over_cap"], 7)
        self.assertEqual(meta["snkr_lookup_cap"], checker.MAX_SNKR_LOOKUPS)
        self.assertEqual(meta["snkr_http_stats"]["HTTP_403"], 3)
        self.assertEqual(meta["fx"]["source"], "open.er-api.com")
        json.dumps(meta)  # must stay JSON-serialisable


class FxMetaTests(unittest.TestCase):
    def test_fx_failure_reports_hardcoded_fallback(self):
        with mock.patch.object(
            checker.cffi_req, "get", side_effect=RuntimeError("down")
        ):
            usd, jpy, _fx, meta = checker.get_live_fx_rates_with_meta()
        self.assertEqual((usd, jpy), (7.83, 0.0491))
        self.assertTrue(meta["is_fallback"])
        self.assertEqual(meta["source"], "hardcoded_fallback")
        self.assertIsNotNone(datetime.fromisoformat(meta["fetched_at"]).tzinfo)

    def test_fx_success_reports_source(self):
        fake_res = types.SimpleNamespace(
            status_code=200,
            json=lambda: {"rates": {"HKD": 7.8, "JPY": 155.0, "AUD": 1.5,
                                    "GBP": 0.79, "EUR": 0.92, "CAD": 1.4}},
        )
        with mock.patch.object(checker.cffi_req, "get", return_value=fake_res):
            usd, jpy, _fx, meta = checker.get_live_fx_rates_with_meta()
        self.assertEqual(usd, 7.8)
        self.assertAlmostEqual(jpy, round(7.8 / 155.0, 5))
        self.assertFalse(meta["is_fallback"])
        self.assertEqual(meta["source"], "open.er-api.com")


class FrontendReliabilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (ROOT / "index.html").read_text(encoding="utf-8")

    def test_stale_banner_and_threshold_exist(self):
        self.assertIn('id="stale-data-banner"', self.html)
        self.assertIn("STALE_DATA_THRESHOLD_MINUTES = 45", self.html)
        self.assertIn("數據可能已過期", self.html)

    def test_minute_tick_exists(self):
        self.assertIn("60 * 1000", self.html)
        self.assertIn("updateStaleBanner()", self.html)

    @unittest.skipUnless(shutil.which("node"), "node not available")
    def test_pure_helpers_via_node(self):
        start = self.html.index("// === P1 reliability pure helpers (start) ===")
        end = self.html.index("// === P1 reliability pure helpers (end) ===")
        helpers = self.html[start:end]
        script = helpers + """
const assert = require("assert");
const gen = Date.parse("2026-12-13T02:30:00+08:00");
// generated_at 解析 + 舊 last_updated fallback
assert.strictEqual(parseDataTimestampMs({generated_at: "2026-12-13T02:30:00+08:00"}), gen);
assert.strictEqual(parseDataTimestampMs({last_updated: "2026-12-13 02:30 HKT"}), gen);
assert.strictEqual(parseDataTimestampMs({}), null);
assert.strictEqual(parseDataTimestampMs(null), null);
// 過期門檻：45 分鐘內唔警告，超過先警告
assert.strictEqual(isDataStaleAt(gen, gen + 45 * 60000), false);
assert.strictEqual(isDataStaleAt(gen, gen + 46 * 60000), true);
assert.strictEqual(isDataStaleAt(null, gen + 999 * 60000), false);
// item_end_time 優先；舊數據用 generated_at + hours_left 推算
const deal = {item_end_time: "2026-12-13T05:30:00+08:00", hours_left: 99};
assert.strictEqual(remainingHoursAt(deal, gen, gen), 3);
const legacy = {hours_left: 2.5};
assert.strictEqual(remainingHoursAt(legacy, gen, gen), 2.5);
assert.strictEqual(isDealEndedAt(legacy, gen, gen + 3 * 3600000), true);
assert.strictEqual(isDealEndedAt(legacy, gen, gen + 1 * 3600000), false);
// 推算唔到就 null（照舊顯示，唔會當已截標隱藏）
assert.strictEqual(dealEndTimeMs({}, null), null);
assert.strictEqual(isDealEndedAt({}, null, gen), false);
assert.strictEqual(formatRemainingAt({}, null, gen), "剩餘 —h");
assert.strictEqual(formatRemainingAt({hours_left: 0.5}, gen, gen), "最後 30 分鐘");
console.log("node helpers ok");
"""
        with tempfile.NamedTemporaryFile(
            "w", suffix=".js", delete=False, encoding="utf-8"
        ) as f:
            f.write(script)
            path = f.name
        result = subprocess.run(
            ["node", path], capture_output=True, text=True, timeout=30
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("node helpers ok", result.stdout)


class WorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workflow = (
            ROOT / ".github" / "workflows" / "update_cards.yml"
        ).read_text(encoding="utf-8")

    def test_timeout_and_failure_notification(self):
        self.assertIn("timeout-minutes: 20", self.workflow)
        self.assertIn("if: failure()", self.workflow)
        self.assertIn("secrets.DISCORD_WEBHOOK_URL", self.workflow)

    def test_concurrency_and_permissions_kept(self):
        self.assertIn("group: ptcg-radar-scan", self.workflow)
        self.assertIn("contents: write", self.workflow)


if __name__ == "__main__":
    unittest.main()
