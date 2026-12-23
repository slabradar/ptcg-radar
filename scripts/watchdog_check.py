#!/usr/bin/env python3
"""SlabRadar watchdog: detect stale public data and classify the failure.

Run by .github/workflows/watchdog.yml every 30 minutes (cron '5,35 * * * *'
UTC, offset from the scanner's :15/:45). Stdlib only, no packages to install.

What it checks:
  1. Public https://slab-radar.com/deals_data.json `generated_at` age
     (cache-busting query + no-cache header so CDN cache cannot hide staleness).
  2. Repo checkout `deals_data.json` `generated_at` age. Comparing the two
     separates "scanner stopped" (both stale) from "Pages build/deploy
     failed" (repo fresh, public stale).
  3. Public /en/ and /sitemap.xml HTTP status (deployment served but key
     pages 404, e.g. after generated files are removed from the repo).

Notification (Discord, via DISCORD_WEBHOOK_URL env / GitHub secret):
  Stateless anti-spam. For age-based alerts, notify only when the public
  data age is in the first window [2h, 3.0h), then re-notify every 6 hours
  while age % 6h < 1.0h. With a 30-minute cron each window gets two runs,
  so one delayed/missed cron run does not lose the alert; worst case is
  about 4 messages a day, never one every 30 minutes.
  Site-error alerts (fetch failure / non-200) have no age to key on, so
  they notify on the :05 run only (once an hour while the site is down),
  or earlier if the stale-age window above also fires.

Modes:
  --mode live   normal check; silent + exit 0 when healthy.
  --mode test   send one test Discord message immediately, proving the
                webhook works. Does not run the live checks.

The watchdog never auto-reruns the scanner, rolls back, or merges anything;
it only classifies and notifies.
"""

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

BASE_URL = "https://slab-radar.com"
ACTIONS_URL = "https://github.com/slabradar/ptcg-radar/actions"
USER_AGENT = (
    "Mozilla/5.0 (compatible; SlabRadarWatchdog/1.0; +https://slab-radar.com)"
)
HKT = timezone(timedelta(hours=8))

STALE_HOURS = 2.0          # public data older than this is stale
FIRST_WINDOW_END = 3.0     # first alert window: age in [2h, 3.0h)
REMIND_EVERY_HOURS = 6.0   # then re-alert every 6 hours ...
REMIND_WINDOW_HOURS = 1.0  # ... while age % 6h < 1.0h

CATEGORY_OK = "ok"
CATEGORY_PAGES = "pages_deploy_failed"
CATEGORY_SCANNER = "scanner_stale"
CATEGORY_SITE = "site_error"


# --------------------------------------------------------------------------
# Pure logic (unit-tested with fake times, no network)
# --------------------------------------------------------------------------

def parse_generated_at(data):
    """Extract generated_at from a deals_data dict. None if absent/invalid.

    Falls back to scan_metadata.generated_at. Naive timestamps are treated
    as UTC, matching ebay_snkrdunk_checker.format_iso_with_tz.
    """
    if not isinstance(data, dict):
        return None
    raw = data.get("generated_at")
    if not raw and isinstance(data.get("scan_metadata"), dict):
        raw = data["scan_metadata"].get("generated_at")
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def age_hours(generated_at, now):
    return (now - generated_at).total_seconds() / 3600.0


def should_notify_age(age):
    """Stateless anti-spam window for age-based alerts.

    First alert while age in [2h, 3.0h); reminders while age % 6h < 1.0h
    (i.e. ages 6-7h, 12-13h, ...). Each 1-hour window contains two
    30-minute cron runs, tolerating one delayed/missed run.
    """
    if age is None or age < STALE_HOURS:
        return False
    if age < FIRST_WINDOW_END:
        return True
    return (age % REMIND_EVERY_HOURS) < REMIND_WINDOW_HOURS


def should_notify_site_error(now, public_age):
    """Site errors have no reliable age; notify on the :05 cron run only
    (once an hour), or whenever the stale-age window fires."""
    if now.minute < 30:
        return True
    return should_notify_age(public_age)


def classify(public_age, repo_age, site_errors, now):
    """Return (category, should_notify).

    public_age / repo_age: hours (float) or None if unknown.
    site_errors: list of human-readable fetch/HTTP problems (may be empty).
    """
    if site_errors or public_age is None:
        return CATEGORY_SITE, should_notify_site_error(now, public_age)
    if public_age < STALE_HOURS:
        return CATEGORY_OK, False
    # Public data is stale; repo freshness separates the two causes.
    # Unknown repo age counts as scanner-side (cannot prove Pages is at fault).
    if repo_age is not None and repo_age < STALE_HOURS:
        return CATEGORY_PAGES, should_notify_age(public_age)
    return CATEGORY_SCANNER, should_notify_age(public_age)


def format_age(hours):
    if hours is None:
        return "未知"
    if hours < 1:
        return "%d 分鐘" % max(0, round(hours * 60))
    return "%.1f 小時" % hours


def format_hkt(moment):
    if moment is None:
        return "未知"
    return moment.astimezone(HKT).strftime("%Y-%m-%d %H:%M HKT")


def build_message(category, public_generated, public_age,
                  repo_generated, repo_age, site_errors):
    """Discord message text, classified by failure type. No travel prefix."""
    if category == CATEGORY_PAGES:
        lines = [
            "⚠️ SlabRadar Pages 疑似 build/deploy 失敗",
            "repo 數據 %s（%s前），公開站停喺 %s（%s前）。" % (
                format_hkt(repo_generated), format_age(repo_age),
                format_hkt(public_generated), format_age(public_age)),
            "建議：Cloudflare dashboard 睇最新 deployment，失敗就 retry 或 rollback 上一個成功版。",
        ]
    elif category == CATEGORY_SCANNER:
        if repo_generated is None:
            detail = "公開站停喺 %s（%s前），repo deals_data.json 讀唔到 generated_at。" % (
                format_hkt(public_generated), format_age(public_age))
        else:
            detail = "公開站同 repo 都停喺 %s（%s前）。" % (
                format_hkt(public_generated), format_age(public_age))
        lines = [
            "⚠️ SlabRadar scanner 停更",
            detail,
            "建議：GitHub app 手動重跑 scanner workflow（Auto Update PTCG Arbitrage Deals）：%s" % ACTIONS_URL,
            "再失敗就等，個站仲喺度只係數據舊，唔使改 code。",
        ]
    elif category == CATEGORY_SITE:
        lines = ["⚠️ SlabRadar 網站異常"]
        lines.extend("・%s" % error for error in site_errors)
        if public_generated is not None:
            lines.append("公開站數據 %s（%s前）。" % (
                format_hkt(public_generated), format_age(public_age)))
        lines.append("建議：等 30 分鐘睇有冇再提（可能係短暫事故）；持續先入 Cloudflare dashboard 查。")
    else:
        lines = ["SlabRadar watchdog：正常（公開站數據 %s，%s前）" % (
            format_hkt(public_generated), format_age(public_age))]
    return "\n".join(lines)


TEST_MESSAGE = (
    "🧪 SlabRadar watchdog 測試：webhook 通。\n"
    "live 模式每 30 分鐘查公開站數據年齡，停更超過 2 小時先出分類警告"
    "（Pages build/deploy 失敗／scanner 停更／網站異常），正常唔出聲。"
)


# --------------------------------------------------------------------------
# Network / IO
# --------------------------------------------------------------------------

def _fetch(url, timeout=15):
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Cache-Control": "no-cache",
    })
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.status, response.read()


def fetch_public(base_url, now):
    """Return (public_generated_at or None, site_errors list)."""
    errors = []
    public_generated = None
    cache_bust = int(now.timestamp())
    try:
        status, body = _fetch(
            "%s/deals_data.json?watchdog=%d" % (base_url, cache_bust))
        if status != 200:
            errors.append("deals_data.json HTTP %d" % status)
        else:
            try:
                public_generated = parse_generated_at(
                    json.loads(body.decode("utf-8")))
            except (ValueError, UnicodeDecodeError):
                public_generated = None
            if public_generated is None:
                errors.append("deals_data.json 冇有效 generated_at")
    except urllib.error.HTTPError as exc:
        errors.append("deals_data.json HTTP %d" % exc.code)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        errors.append("deals_data.json fetch 失敗：%s" % exc)

    for path in ("/en/", "/sitemap.xml"):
        try:
            status, _ = _fetch("%s%s?watchdog=%d" % (base_url, path, cache_bust))
            if status != 200:
                errors.append("%s HTTP %d" % (path, status))
        except urllib.error.HTTPError as exc:
            errors.append("%s HTTP %d" % (path, exc.code))
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            errors.append("%s fetch 失敗：%s" % (path, exc))
    return public_generated, errors


def read_repo_generated(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return parse_generated_at(json.load(handle))
    except (OSError, ValueError):
        return None


def send_discord(webhook_url, content, timeout=15):
    payload = json.dumps({"content": content}).encode("utf-8")
    request = urllib.request.Request(
        webhook_url, data=payload, method="POST",
        headers={"Content-Type": "application/json", "User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        if response.status not in (200, 204):
            raise RuntimeError("Discord webhook HTTP %d" % response.status)


# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------

def main(argv=None):
    parser = argparse.ArgumentParser(description="SlabRadar watchdog check")
    parser.add_argument("--mode", choices=("live", "test"), default="live")
    parser.add_argument("--repo-deals", default="deals_data.json",
                        help="path to repo checkout deals_data.json")
    parser.add_argument("--base-url", default=BASE_URL)
    parser.add_argument("--dry-run", action="store_true",
                        help="print the Discord message instead of sending")
    parser.add_argument("--now", default=None,
                        help="ISO timestamp override (manual verification)")
    args = parser.parse_args(argv)

    webhook = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()

    if args.mode == "test":
        if args.dry_run:
            print(TEST_MESSAGE)
            return 0
        if not webhook:
            print("ERROR: DISCORD_WEBHOOK_URL not set; cannot send test message",
                  file=sys.stderr)
            return 1
        send_discord(webhook, TEST_MESSAGE)
        print("watchdog test message sent")
        return 0

    if args.now:
        now = datetime.fromisoformat(args.now.replace("Z", "+00:00"))
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
    else:
        now = datetime.now(timezone.utc)

    public_generated, site_errors = fetch_public(args.base_url.rstrip("/"), now)
    repo_generated = read_repo_generated(args.repo_deals)
    public_age = age_hours(public_generated, now) if public_generated else None
    repo_age = age_hours(repo_generated, now) if repo_generated else None

    category, notify = classify(public_age, repo_age, site_errors, now)
    print("watchdog: category=%s notify=%s public_age=%s repo_age=%s errors=%s" % (
        category, notify,
        ("%.2fh" % public_age) if public_age is not None else "unknown",
        ("%.2fh" % repo_age) if repo_age is not None else "unknown",
        site_errors or "none"))

    if not notify:
        return 0
    message = build_message(category, public_generated, public_age,
                            repo_generated, repo_age, site_errors)
    if args.dry_run:
        print(message)
        return 0
    if not webhook:
        print("ERROR: DISCORD_WEBHOOK_URL not set; alert not sent:\n%s" % message,
              file=sys.stderr)
        return 1
    send_discord(webhook, message)
    print("watchdog alert sent (%s)" % category)
    return 0


if __name__ == "__main__":
    sys.exit(main())
