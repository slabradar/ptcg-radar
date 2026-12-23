"""Alert funnel tracking tests (static checks, no network/secrets).

Covers the 2026-12-23 tracking-only change: success only on API 2xx,
attempt/error/invalid separated, card-page form denominator, confirm
landing events, channel-pref probe, modal-open dedupe, zh card page_type.
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INDEX = (ROOT / "index.html").read_text(encoding="utf-8")
BUILD = (ROOT / "build_en.py").read_text(encoding="utf-8")
CONFIRM = (ROOT / "functions/api/alert-confirm.js").read_text(encoding="utf-8")


class SubmitEventTests(unittest.TestCase):
    def test_no_bare_alert_submit_event_anywhere(self):
        # The old pre-fetch 'alert_submit' (attempt masquerading as submit)
        # must not survive on either surface.
        for src in (INDEX, BUILD):
            self.assertNotRegex(src, r"""track(?:Event)?\(["']alert_submit["']""")

    def test_homepage_attempt_error_invalid_success(self):
        for event in ("alert_submit_click", "alert_submit_attempt",
                      "alert_submit_invalid", "alert_submit_error",
                      "alert_submit_success"):
            self.assertIn(f'trackEvent("{event}"', INDEX)
        # Success fires only after the !res.ok branch returns.
        self.assertLess(INDEX.index('trackEvent("alert_submit_error"'),
                        INDEX.index('trackEvent("alert_submit_success"'))
        self.assertIn('page_type:"home"', INDEX)

    def test_card_attempt_error_invalid_success(self):
        for event in ("alert_submit_attempt", "alert_submit_invalid",
                      "alert_submit_error", "alert_submit_success"):
            self.assertIn(f"alertTrack('{event}'", BUILD)
        self.assertIn("if(res.ok){alertTrack('alert_submit_success'", BUILD)
        self.assertIn("else{alertTrack('alert_submit_error'", BUILD)
        self.assertIn("alertTrack('alert_submit_error',{status:0,error:'network'})", BUILD)


class CardFormDenominatorTests(unittest.TestCase):
    def test_form_view_and_focus_once_only(self):
        self.assertIn("alertTrack('alert_form_view')", BUILD)
        self.assertIn("alertTrack('alert_form_focus')", BUILD)
        self.assertIn("if(formViewed)return;formViewed=true;", BUILD)
        self.assertIn("if(formFocused)return;formFocused=true;", BUILD)
        self.assertIn("IntersectionObserver", BUILD)
        # Card denominator is distinct from the homepage modal denominator.
        self.assertNotIn("track('alert_modal_open'", BUILD)


class ConfirmLandingTests(unittest.TestCase):
    def test_confirm_events_and_reasons(self):
        self.assertIn('"alert_confirm_success"', CONFIRM)
        self.assertIn('"alert_confirm_error"', CONFIRM)
        for reason in ("missing_token", "expired_or_invalid", "not_found",
                       "unsubscribed", "cap_reached", "service_unavailable"):
            self.assertIn(f'reason: "{reason}"', CONFIRM)
        self.assertIn("already_active: true", CONFIRM)
        self.assertIn("already_active: false", CONFIRM)

    def test_token_never_reaches_umami(self):
        self.assertIn('data-auto-track="false"', CONFIRM)
        self.assertIn("history.replaceState", CONFIRM)
        self.assertIn("location.pathname", CONFIRM)

    def test_confirmation_logic_unchanged(self):
        self.assertIn('sub.status = "active";', CONFIRM)
        self.assertIn("countActiveAlerts(env, sub.email) >= MAX_ACTIVE_ALERTS", CONFIRM)
        self.assertIn("await env.ALERT_KV.delete(`confirm:${t}`);", CONFIRM)


class ChannelPrefAndDedupeTests(unittest.TestCase):
    def test_channel_pref_both_surfaces_zero_backend(self):
        self.assertIn('trackEvent("alert_channel_pref"', INDEX)
        self.assertIn("較想用 Telegram / Discord 收通知？", INDEX)
        self.assertIn("alertTrack('alert_channel_pref'", BUILD)
        self.assertIn("較想用 Telegram / Discord 收通知？", BUILD)
        self.assertIn("Prefer Telegram / Discord alerts?", BUILD)

    def test_modal_open_only_on_closed_to_open(self):
        self.assertEqual(
            INDEX.count('if(!alertModal.classList.contains("open"))trackEvent("alert_modal_open"'),
            2)

    def test_zh_card_ebay_click_page_type(self):
        self.assertIn(r"/\\/(en|zh)\\/cards\\//", BUILD)
        self.assertNotIn("indexOf('/en/cards/')===0?'card':'home'", BUILD)


if __name__ == "__main__":
    unittest.main()
