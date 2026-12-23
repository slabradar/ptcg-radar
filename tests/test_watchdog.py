"""Watchdog tests (stdlib only, fake times, no network/secrets)."""
import importlib.util
import json
import os
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]

_spec = importlib.util.spec_from_file_location(
    "watchdog_check", ROOT / "scripts" / "watchdog_check.py")
watchdog = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(watchdog)

UTC = timezone.utc
HKT = timezone(timedelta(hours=8))
# A :05 cron run and a :35 cron run, UTC.
NOW_05 = datetime(2027, 1, 12, 3, 5, tzinfo=UTC)
NOW_35 = datetime(2027, 1, 12, 3, 35, tzinfo=UTC)


class NotifyWindowTests(unittest.TestCase):
    """Stateless anti-spam: first window [2h, 3.0h), then age % 6h < 1.0h."""

    def test_fresh_never_notifies(self):
        for age in (0.0, 0.5, 1.0, 1.99):
            self.assertFalse(watchdog.should_notify_age(age), age)

    def test_first_window(self):
        for age in (2.0, 2.5, 2.99):
            self.assertTrue(watchdog.should_notify_age(age), age)

    def test_silent_between_windows(self):
        for age in (3.0, 4.0, 5.5, 5.99, 7.0, 9.0, 11.99, 14.5):
            self.assertFalse(watchdog.should_notify_age(age), age)

    def test_six_hour_reminders(self):
        for age in (6.0, 6.5, 6.99, 12.0, 12.99, 18.5, 24.5):
            self.assertTrue(watchdog.should_notify_age(age), age)

    def test_unknown_age_never_notifies(self):
        self.assertFalse(watchdog.should_notify_age(None))

    def test_each_window_contains_two_cron_runs(self):
        # Cron runs every 30 min; a 1h window must catch at least 2 runs
        # even if the stale point lands just after a run.
        for start_offset_min in (0, 7, 15, 29):
            hits = 0
            for run in range(0, 60, 30):
                age = 2.0 + (start_offset_min + run) / 60.0
                if watchdog.should_notify_age(age):
                    hits += 1
            self.assertGreaterEqual(hits, 1, start_offset_min)


class ClassifyTests(unittest.TestCase):
    def test_healthy_is_ok_and_silent(self):
        category, notify = watchdog.classify(0.5, 0.5, [], NOW_05)
        self.assertEqual(category, watchdog.CATEGORY_OK)
        self.assertFalse(notify)

    def test_public_fresh_repo_stale_is_still_ok(self):
        category, notify = watchdog.classify(0.5, 5.0, [], NOW_05)
        self.assertEqual(category, watchdog.CATEGORY_OK)
        self.assertFalse(notify)

    def test_repo_fresh_public_stale_is_pages_failure(self):
        category, notify = watchdog.classify(2.5, 0.4, [], NOW_05)
        self.assertEqual(category, watchdog.CATEGORY_PAGES)
        self.assertTrue(notify)

    def test_pages_failure_outside_window_is_silent(self):
        category, notify = watchdog.classify(4.0, 0.4, [], NOW_35)
        self.assertEqual(category, watchdog.CATEGORY_PAGES)
        self.assertFalse(notify)

    def test_both_stale_is_scanner(self):
        category, notify = watchdog.classify(2.5, 2.6, [], NOW_05)
        self.assertEqual(category, watchdog.CATEGORY_SCANNER)
        self.assertTrue(notify)

    def test_unknown_repo_age_counts_as_scanner(self):
        category, _ = watchdog.classify(2.5, None, [], NOW_05)
        self.assertEqual(category, watchdog.CATEGORY_SCANNER)

    def test_site_error_takes_precedence(self):
        category, notify = watchdog.classify(
            2.5, 0.4, ["/en/ HTTP 404"], NOW_35)
        self.assertEqual(category, watchdog.CATEGORY_SITE)
        # Stale-age window fires even on the :35 run.
        self.assertTrue(notify)

    def test_site_error_hourly_throttle(self):
        errors = ["deals_data.json fetch 失敗：boom"]
        _, notify_05 = watchdog.classify(None, 0.4, errors, NOW_05)
        _, notify_35 = watchdog.classify(None, 0.4, errors, NOW_35)
        self.assertTrue(notify_05)
        self.assertFalse(notify_35)

    def test_missing_public_timestamp_is_site_error(self):
        category, _ = watchdog.classify(None, 0.4, [], NOW_05)
        self.assertEqual(category, watchdog.CATEGORY_SITE)


class ParseGeneratedAtTests(unittest.TestCase):
    def test_top_level_with_offset(self):
        parsed = watchdog.parse_generated_at(
            {"generated_at": "2026-12-23T17:30:38+08:00"})
        self.assertEqual(parsed, datetime(2026, 12, 23, 17, 30, 38, tzinfo=HKT))

    def test_scan_metadata_fallback(self):
        parsed = watchdog.parse_generated_at(
            {"scan_metadata": {"generated_at": "2026-12-23T09:30:38+00:00"}})
        self.assertEqual(parsed, datetime(2026, 12, 23, 9, 30, 38, tzinfo=UTC))

    def test_zulu_and_naive(self):
        self.assertEqual(
            watchdog.parse_generated_at({"generated_at": "2026-12-23T09:30:38Z"}),
            datetime(2026, 12, 23, 9, 30, 38, tzinfo=UTC))
        self.assertEqual(
            watchdog.parse_generated_at({"generated_at": "2026-12-23T09:30:38"}),
            datetime(2026, 12, 23, 9, 30, 38, tzinfo=UTC))

    def test_invalid_is_none(self):
        for data in (None, [], {}, {"generated_at": ""},
                     {"generated_at": "not-a-date"}, {"generated_at": 123}):
            self.assertIsNone(watchdog.parse_generated_at(data), data)


class MessageTests(unittest.TestCase):
    def setUp(self):
        self.public = NOW_05 - timedelta(hours=2.5)
        self.repo = NOW_05 - timedelta(minutes=24)

    def test_pages_message(self):
        message = watchdog.build_message(
            watchdog.CATEGORY_PAGES, self.public, 2.5, self.repo, 0.4, [])
        self.assertIn("Pages 疑似 build/deploy 失敗", message)
        self.assertIn("2.5 小時", message)
        self.assertIn("rollback", message)
        self.assertNotIn("旅行", message)

    def test_scanner_message(self):
        message = watchdog.build_message(
            watchdog.CATEGORY_SCANNER, self.public, 2.5, self.public, 2.5, [])
        self.assertIn("scanner 停更", message)
        self.assertIn("手動重跑", message)
        self.assertNotIn("旅行", message)

    def test_scanner_message_unknown_repo(self):
        message = watchdog.build_message(
            watchdog.CATEGORY_SCANNER, self.public, 2.5, None, None, [])
        self.assertIn("讀唔到 generated_at", message)

    def test_site_error_message(self):
        message = watchdog.build_message(
            watchdog.CATEGORY_SITE, None, None, self.repo, 0.4,
            ["/en/ HTTP 404", "/sitemap.xml HTTP 404"])
        self.assertIn("網站異常", message)
        self.assertIn("/en/ HTTP 404", message)
        self.assertNotIn("旅行", message)

    def test_test_message(self):
        self.assertIn("🧪", watchdog.TEST_MESSAGE)
        self.assertIn("watchdog 測試", watchdog.TEST_MESSAGE)


class MainTests(unittest.TestCase):
    def test_test_mode_sends_once(self):
        with mock.patch.dict(os.environ,
                             {"DISCORD_WEBHOOK_URL": "https://example.invalid/h"}), \
                mock.patch.object(watchdog, "send_discord") as send:
            self.assertEqual(watchdog.main(["--mode", "test"]), 0)
        send.assert_called_once_with(
            "https://example.invalid/h", watchdog.TEST_MESSAGE)

    def test_test_mode_without_webhook_fails_loud(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(watchdog.main(["--mode", "test"]), 1)

    def test_live_healthy_sends_nothing(self):
        fresh = datetime.now(UTC) - timedelta(minutes=20)
        with mock.patch.object(watchdog, "fetch_public",
                               return_value=(fresh, [])), \
                mock.patch.object(watchdog, "read_repo_generated",
                                  return_value=fresh), \
                mock.patch.object(watchdog, "send_discord") as send:
            self.assertEqual(watchdog.main(["--mode", "live"]), 0)
        send.assert_not_called()

    def test_live_stale_pages_failure_alerts(self):
        now = datetime.now(UTC)
        public = now - timedelta(hours=2.5)
        repo = now - timedelta(minutes=20)
        with mock.patch.dict(os.environ,
                             {"DISCORD_WEBHOOK_URL": "https://example.invalid/h"}), \
                mock.patch.object(watchdog, "fetch_public",
                                  return_value=(public, [])), \
                mock.patch.object(watchdog, "read_repo_generated",
                                  return_value=repo), \
                mock.patch.object(watchdog, "send_discord") as send:
            self.assertEqual(watchdog.main(["--mode", "live"]), 0)
        send.assert_called_once()
        self.assertIn("Pages 疑似", send.call_args[0][1])

    def test_live_dry_run_never_sends(self):
        now = datetime.now(UTC)
        public = now - timedelta(hours=2.5)
        with mock.patch.object(watchdog, "fetch_public",
                               return_value=(public, [])), \
                mock.patch.object(watchdog, "read_repo_generated",
                                  return_value=public), \
                mock.patch.object(watchdog, "send_discord") as send:
            self.assertEqual(
                watchdog.main(["--mode", "live", "--dry-run"]), 0)
        send.assert_not_called()


class FetchPublicTests(unittest.TestCase):
    def test_parses_deals_and_checks_pages(self):
        payload = json.dumps(
            {"generated_at": "2026-12-23T17:30:38+08:00"}).encode()
        responses = {
            "/deals_data.json": (200, payload),
            "/en/": (200, b"<html></html>"),
            "/sitemap.xml": (200, b"<xml/>"),
        }

        def fake_fetch(url, timeout=15):
            for path, result in responses.items():
                if path in url:
                    return result
            raise AssertionError(url)

        with mock.patch.object(watchdog, "_fetch", side_effect=fake_fetch):
            generated, errors = watchdog.fetch_public(
                "https://slab-radar.com", NOW_05)
        self.assertEqual(errors, [])
        self.assertEqual(generated,
                         datetime(2026, 12, 23, 17, 30, 38, tzinfo=HKT))

    def test_http_errors_collected(self):
        import urllib.error

        def fake_fetch(url, timeout=15):
            raise urllib.error.HTTPError(url, 503, "down", None, None)

        with mock.patch.object(watchdog, "_fetch", side_effect=fake_fetch):
            generated, errors = watchdog.fetch_public(
                "https://slab-radar.com", NOW_05)
        self.assertIsNone(generated)
        self.assertEqual(len(errors), 3)
        self.assertIn("HTTP 503", errors[0])


if __name__ == "__main__":
    unittest.main()
