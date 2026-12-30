#!/usr/bin/env python3
"""SlabRadar Sports MVP scanner (testing).

eBay: Browse API, category 261328 (Sports Trading Card Singles),
AUCTION ending within 24h, currentBidPrice >= US$1,280 (~HK$10,000)
filtered locally (price filter basis for pure auctions is undocumented).
Sports in scope: soccer, basketball, baseball, F1. NFL excluded.
CardHobby: public auction HTML is readable without login, but the
search/list page is JS-rendered and its JSON endpoint is unverified;
left as an interface stub until verified. No login, no high-frequency
scraping, no anti-bot bypass.
Last sold: 130point has no official API and is Cloudflare-protected;
we only attach a manual check link per listing. Median/sample/confidence
fields are reserved for step 2.
"""
import json, os, re, sys, urllib.parse
from datetime import datetime, timedelta, timezone

import requests

USD_TO_HKD = 7.8
MIN_USD = 1280
CATEGORY = "261328"

SPORT_KEYWORDS = {
    "basketball": r"\b(NBA|Basketball|Prizm|Optic|Select|National Treasures|Flawless|Immaculate|Donruss|Hoops|Mosaic|Revolution|Crown Royale)\b",
    "soccer": r"\b(Soccer|FIFA|UEFA|Premier League|Champions League|World Cup|Topps Chrome UEFA|Merlin|Finest UEFA)\b",
    "baseball": r"\b(Baseball|MLB|Bowman|Topps Chrome Baseball|Topps Series|Heritage Baseball|Allen & Ginter)\b",
    "f1": r"\b(F1|Formula 1|Formula One|Grand Prix|Topps Chrome F1|Dynasty F1)\b",
}
EXCLUDE = r"\b(NFL|Football \(NFL\)|NHL|Hockey|UFC|MMA|WWE|Wrestling|Golf|Tennis|Pokemon|Yu-Gi-Oh|Magic)\b"
# Ambiguous: "Football" alone is often NFL in US listings; require soccer context above.
NOISE = r"\b(INVEST|HOT|RARE|SSP|SP|MINT|GEM|LOOK|READ)\b"


def classify(title: str):
    if re.search(EXCLUDE, title, re.I):
        return None
    # F1 first (small volume, distinctive), then soccer, basketball, baseball.
    for sport in ("f1", "soccer", "basketball", "baseball"):
        if re.search(SPORT_KEYWORDS[sport], title, re.I):
            return sport
    return None


def clean_title_for_130point(title: str) -> str:
    cleaned = re.sub(NOISE, "", title, flags=re.I)
    cleaned = re.sub(r"[^\w\s/#-]", " ", cleaned)
    return " ".join(cleaned.split()[:8])


def get_token() -> str:
    cid = os.environ.get("EBAY_CLIENT_ID", "").strip()
    secret = os.environ.get("EBAY_CLIENT_SECRET", "").strip()
    if not cid or not secret:
        sys.exit("EBAY_CLIENT_ID / EBAY_CLIENT_SECRET not set (GitHub Actions secrets).")
    r = requests.post(
        "https://api.ebay.com/identity/v1/oauth2/token",
        auth=(cid, secret),
        data={"grant_type": "client_credentials",
              "scope": "https://api.ebay.com/oauth/api_scope"},
        timeout=20,
    )
    r.raise_for_status()
    return r.json()["access_token"]


def scan_ebay(token: str, hours_ahead: int = 24):
    now = datetime.now(timezone.utc)
    end = now + timedelta(hours=hours_ahead)
    time_range = f"[{now.strftime('%Y-%m-%dT%H:%M:%SZ')}..{end.strftime('%Y-%m-%dT%H:%M:%SZ')}]"
    headers = {"Authorization": f"Bearer {token}",
               "X-EBAY-C-MARKETPLACE-ID": "EBAY_US"}
    items, offset, total = [], 0, None
    while offset < 1000:
        params = {
            "q": "(PSA,BGS)",
            "category_ids": CATEGORY,
            "filter": f"buyingOptions:{{AUCTION}},itemEndDate:{time_range}",
            "sort": "endingSoonest",
            "limit": 200,
            "offset": offset,
        }
        r = requests.get("https://api.ebay.com/buy/browse/v1/item_summary/search",
                         headers=headers, params=params, timeout=30)
        r.raise_for_status()
        data = r.json()
        total = data.get("total", 0)
        batch = data.get("itemSummaries", [])
        items.extend(batch)
        if len(batch) < 200:
            break
        offset += 200
    return items, total


def main():
    token = get_token()
    raw, total = scan_ebay(token)
    now = datetime.now(timezone.utc)
    results, stats = [], {"scanned": len(raw), "api_total": total,
                          "below_min": 0, "excluded_sport": 0, "unclassified": 0,
                          "by_sport": {"soccer": 0, "basketball": 0, "baseball": 0, "f1": 0}}
    for it in raw:
        title = it.get("title", "")
        bid = it.get("currentBidPrice") or {}
        price_usd = float(bid.get("value", 0) or 0)
        if bid.get("currency") != "USD" or price_usd < MIN_USD:
            stats["below_min"] += 1
            continue
        sport = classify(title)
        if sport is None:
            if re.search(EXCLUDE, title, re.I):
                stats["excluded_sport"] += 1
            else:
                stats["unclassified"] += 1
            continue
        stats["by_sport"][sport] += 1
        q130 = clean_title_for_130point(title)
        results.append({
            "source": "eBay",
            "sport": sport,
            "title": title,
            "price_usd": price_usd,
            "price_hkd": round(price_usd * USD_TO_HKD),
            "bid_count": it.get("bidCount", 0),
            "end_date": it.get("itemEndDate", ""),
            "item_url": it.get("itemWebUrl", ""),
            "image_url": (it.get("image") or {}).get("imageUrl", ""),
            "seller_feedback": (it.get("seller") or {}).get("feedbackPercentage"),
            "check_130point": "https://130point.com/sales/?search=" + urllib.parse.quote(q130),
            # Step 2 reserved: last sold mapping
            "last_sold_median_hkd": None,
            "last_sold_sample": None,
            "last_sold_confidence": None,
            "vs_median_pct": None,
        })
    results.sort(key=lambda x: x["end_date"])
    out = {"generated_at_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
           "window_hours": 24, "min_hkd": 10000, "min_usd": MIN_USD,
           "stats": stats, "items": results,
           "cardhobby": {"status": "interface_reserved",
                         "note": "Public HTML readable without login; search page JS-rendered, JSON endpoint unverified."}}
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sports_data.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(json.dumps(stats, ensure_ascii=False))
    print(f"kept {len(results)} listings -> {path}")


if __name__ == "__main__":
    main()
