import os
import json
import re
import time
import base64
import urllib.parse
from datetime import datetime, timezone, timedelta
from curl_cffi import requests as cffi_req

# ================= 實戰套利參數區 =================
MIN_SNKR_VALUE_HKD = 5000  # SNKRDUNK 參考價值門檻 (HK$5,000+)
MIN_EBAY_BID_HKD = 1200    # eBay 當前出價最低門檻 (HK$)
MAX_HOURS_LEFT = 24.0      # 拍賣剩餘時間窗口 (小時)
MIN_SPREAD_PCT = 8.0       # 套利訊號最低淨價差 (%)
SHIPPING_HKD = 150         # 估算國際運費 (HK$)
EPN_CAMPAIGN_ID = "5339265301"

KEYWORD_TO_CODE = {
    "yokohama": "282/SM-P", "tea party": "325/SM-P", "hakama": "208/SM-P",
    "kanazawa": "144/S-P", "shibuya": "002/S-P", "mario pikachu": "294/XY-P",
    "luigi pikachu": "296/XY-P", "poncho": "203/XY-P", "scream": "288/SM-P",
    "munch": "288/SM-P", "stamp box": "227/S-P", "cramorant": "226/S-P",
    "umbreon vmax": "095/069", "moonbreon": "095/069", "giratina v": "111/100",
    "lugia v": "110/098", "rayquaza vmax": "083/067", "gengar vmax": "020/019",
    "lillie": "397/SM-P", "extra battle": "397/SM-P", "acerola": "395/SM-P",
    "guzma": "396/SM-P", "latias": "105/095", "magikarp": "080/073",
    "greninja": "090/066", "charizard ex": "349/190", "van gogh": "085"
}

def get_live_fx_rates():
    usd_hkd, jpy_hkd = 7.83, 0.0491
    try:
        res = cffi_req.get("https://open.er-api.com/v6/latest/USD", timeout=8)
        if res.status_code == 200:
            rates = res.json().get("rates", {})
            hkd_per_usd = float(rates.get("HKD", 7.83))
            jpy_per_usd = float(rates.get("JPY", 159.4))
            usd_hkd = round(hkd_per_usd, 4)
            jpy_hkd = round(hkd_per_usd / jpy_per_usd, 5)
    except Exception:
        pass
    return usd_hkd, jpy_hkd

def get_ebay_oauth_token(client_id: str, client_secret: str) -> str:
    auth_str = f"{client_id}:{client_secret}"
    b64_auth = base64.b64encode(auth_str.encode("utf-8")).decode("utf-8")
    headers = {
        "Content-Type": "application/x-www-form-urlencoded",
        "Authorization": f"Basic {b64_auth}"
    }
    data = {
        "grant_type": "client_credentials",
        "scope": "https://api.ebay.com/oauth/api_scope"
    }
    res = cffi_req.post(
        "https://api.ebay.com/identity/v1/oauth2/token",
        headers=headers,
        data=data,
        timeout=15
    )
    res.raise_for_status()
    return res.json()["access_token"]

def is_japanese_psa10(title: str) -> bool:
    t = title.lower()
    if "psa 10" not in t and "psa10" not in t:
        return False
    banned = [
        "english", "chinese", "korean", "thai", "indonesian",
        "bgs", "cgc", "sgc", "tag", "raw", "proxy", "custom",
        "reprint", "metal", "sticker", "empty", "box", "pack", "lot", "bundle"
    ]
    if any(w in t for w in banned):
        return False
    jp_markers = ["japanese", "japan", "jpn", "jp", "sm-p", "s-p", "sv-p", "xy-p", "bw-p", "promo"]
    has_jp_code = bool(re.search(r"\b\d{1,4}/(?:sm-p|s-p|sv-p|xy-p|bw-p|0\d{2}|1\d{2})\b", t))
    return any(m in t for m in jp_markers) or has_jp_code or any(kw in t for kw in KEYWORD_TO_CODE)

def extract_search_key(title: str) -> str:
    code_match = re.search(r"\b(\d{1,4}/(?:SM-P|S-P|SV-P|XY-P|BW-P|\d{3}))\b", title, re.IGNORECASE)
    if code_match:
        return code_match.group(1).upper()
    t_lower = title.lower()
    for kw, mapped_code in KEYWORD_TO_CODE.items():
        if kw in t_lower:
            return mapped_code
    cleaned = re.sub(r"\[.*?\]|\(.*?\)", " ", title)
    noise = r"\b(?:PSA|10|GEM|MINT|POKEMON|CARD|JAPANESE|JAPAN|JPN|JP|HOLO|PROMO|FULL|ART|SR|SAR|UR|AR|CHR|CSR|20\d{2})\b"
    cleaned = re.sub(noise, " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"[^a-zA-Z0-9\s/-]", " ", cleaned)
    words = [w for w in cleaned.split() if len(w) > 1]
    return " ".join(words[:3])

def get_snkrdunk_price(session, search_key: str, jpy_to_hkd: float):
    if not search_key:
        return 0.0, 0
    try:
        q = urllib.parse.quote(f"{search_key} PSA10")
        url = f"https://snkrdunk.com/en/search/result?keyword={q}"
        res = session.get(url, timeout=15)
        if res.status_code == 200:
            jpy_matches = re.findall(r'"(?:lastSoldPrice|minPrice|psa10MinPrice)":\s*(\d{5,7})', res.text)
            if not jpy_matches:
                jpy_matches = [m.replace(",", "") for m in re.findall(r"(?:¥|JPY)\s*([\d,]{5,9})", res.text)]
            valid = [int(p) for p in jpy_matches if 40000 <= int(p) <= 3000000]
            if valid:
                ref_jpy = int(sum(valid[:2]) / len(valid[:2]))
                return round(ref_jpy * jpy_to_hkd, 0), ref_jpy
    except Exception:
        pass
    return 0.0, 0

def load_previous_alerted_ids() -> set:
    try:
        if os.path.exists("deals_data.json"):
            with open("deals_data.json", "r", encoding="utf-8") as f:
                old_data = json.load(f)
                return set(old_data.get("alerted_ids", []))
    except Exception:
        pass
    return set()

def send_discord_alerts(new_deals: list, scan_time_str: str, is_test: bool = False):
    webhook_url = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
    if not webhook_url:
        print("Notice: DISCORD_WEBHOOK_URL secret is empty or not set.")
        return
    if not new_deals:
        return

    embeds = []
    for d in new_deals[:5]:
        epn_url = (
            f"https://www.ebay.com/itm/{d['ebay_item_id']}"
            f"?mkcid=1&mkrid=711-53200-19255-0&siteid=0"
            f"&campid={EPN_CAMPAIGN_ID}&customid=slabradar&toolid=10001&mkevt=1"
        )
        total_cost = int(d["ebay_current_hkd"] + d["ebay_shipping_hkd"])
        urgency_tag = "URGENT (<2H)" if d["hours_left"] <= 2.0 else f"T-{d['hours_left']}h"

        embed = {
            "title": f"+{d['spread_pct']}% NET (+HK${int(d['spread_hkd']):,}) | {d['series']}",
            "description": f"**[{d['card_name']}]({epn_url})**",
            "url": epn_url,
            "color": 1096065,
            "fields": [
                {
                    "name": "eBay Ask + Ship",
                    "value": f"HK${int(d['ebay_current_hkd']):,} (+HK${int(d['ebay_shipping_hkd']):,})\nTotal: **HK${total_cost:,}**",
                    "inline": True
                },
                {
                    "name": "SNKRDUNK Comp",
                    "value": f"HK${int(d['snkr_last_sold_hkd']):,}\n(¥{int(d['snkr_last_sold_jpy']):,})",
                    "inline": True
                },
                {
                    "name": "Expiry / Bids",
                    "value": f"**{urgency_tag}** · {d['bids_count']} bids",
                    "inline": True
                }
            ],
            "footer": {
                "text": f"SLABRADAR ARBITRAGE TERMINAL · {scan_time_str}"
            }
        }
        embeds.append(embed)

    header_text = (
        "**[TEST ALERT] SLABRADAR Discord Webhook Connected Successfully**"
        if is_test else
        f"**New JP PSA 10 Arbitrage Signal ({len(new_deals)} detected)**"
    )

    payload = {
        "username": "SLABRADAR // Arbitrage Desk",
        "content": header_text,
        "embeds": embeds
    }

    res = cffi_req.post(webhook_url, json=payload, timeout=15)
    if res.status_code in (200, 204):
        print(f"Discord Webhook sent {len(embeds)} alert(s) successfully (HTTP {res.status_code}).")
    else:
        raise RuntimeError(f"Discord Webhook failed with HTTP {res.status_code}: {res.text}")

def scan_and_export():
    hk_tz = timezone(timedelta(hours=8))
    now_hk_str = datetime.now(hk_tz).strftime("%Y-%m-%d %H:%M HKT")

    # 若手動開啟 TEST_DISCORD=true，直接發送模擬測試卡片驗證 Webhook
    if os.environ.get("TEST_DISCORD", "").strip().lower() == "true":
        print("Running in TEST_DISCORD mode...")
        sample_deal = [{
            "card_name": "[TEST] 2018 Pokemon Japanese Yokohama's Pikachu Promo 282/SM-P PSA 10",
            "series": "JP PSA 10 · 282/SM-P",
            "ebay_item_id": "377651849662",
            "ebay_current_hkd": 5380,
            "ebay_shipping_hkd": 150,
            "bids_count": 11,
            "hours_left": 1.4,
            "snkr_last_sold_hkd": 6850,
            "snkr_last_sold_jpy": 139500,
            "spread_hkd": 1080,
            "spread_pct": 19.5
        }]
        send_discord_alerts(sample_deal, now_hk_str, is_test=True)
        return

    client_id = os.environ.get("EBAY_CLIENT_ID", "").strip()
    client_secret = os.environ.get("EBAY_CLIENT_SECRET", "").strip()
    if not client_id or not client_secret:
        print("Notice: EBAY_CLIENT_ID / EBAY_CLIENT_SECRET not configured yet.")
        return

    usd_to_hkd, jpy_to_hkd = get_live_fx_rates()
    now_utc = datetime.now(timezone.utc)
    print(f"Live FX -> 1 USD = {usd_to_hkd} HKD | 100 JPY = {round(jpy_to_hkd * 100, 2)} HKD")

    token = get_ebay_oauth_token(client_id, client_secret)
    print("eBay OAuth2 Token Acquired Successfully.")

    api_headers = {
        "Authorization": f"Bearer {token}",
        "X-EBAY-C-MARKETPLACE-ID": "EBAY_US"
    }
    min_usd = int(MIN_EBAY_BID_HKD / usd_to_hkd)
    params = {
        "q": "psa 10 pokemon",
        "category_ids": "183454",
        "filter": f"buyingOptions:{{AUCTION}},price:[{min_usd}..],priceCurrency:USD",
        "sort": "endingSoonest",
        "limit": "200"
    }

    res = cffi_req.get(
        "https://api.ebay.com/buy/browse/v1/item_summary/search",
        headers=api_headers,
        params=params,
        timeout=20
    )
    res.raise_for_status()
    summaries = res.json().get("itemSummaries", [])
    print(f"Step 1: Retrieved {len(summaries)} live auctions from official eBay Browse API.")

    candidates = []
    for item in summaries:
        title = item.get("title", "")
        if not is_japanese_psa10(title):
            continue

        end_str = item.get("itemEndDate", "")
        if not end_str:
            continue
        end_dt = datetime.fromisoformat(end_str.replace("Z", "+00:00"))
        hours_left = round((end_dt - now_utc).total_seconds() / 3600.0, 1)
        if not (0 < hours_left <= MAX_HOURS_LEFT):
            continue

        bid_val = float((item.get("currentBidPrice") or item.get("price") or {}).get("value", 0))
        ebay_hkd = round(bid_val * usd_to_hkd, 0)
        if ebay_hkd < MIN_EBAY_BID_HKD:
            continue

        ship_opts = item.get("shippingOptions") or []
        ship_usd = float(ship_opts[0].get("shippingCost", {}).get("value", 0)) if ship_opts else 0
        ship_hkd = round(ship_usd * usd_to_hkd, 0) if ship_usd > 0 else SHIPPING_HKD

        raw_id = item.get("itemId", "")
        id_m = re.search(r"v1\|(\d+)\|", raw_id)
        clean_id = id_m.group(1) if id_m else raw_id

        img_url = (item.get("image") or {}).get("imageUrl", "")
        if img_url.startswith("http://"):
            img_url = img_url.replace("http://", "https://", 1)

        candidates.append({
            "raw_title": title,
            "search_key": extract_search_key(title),
            "image_url": img_url,
            "ebay_item_id": clean_id,
            "ebay_current_hkd": ebay_hkd,
            "ebay_shipping_hkd": ship_hkd,
            "bids_count": int(item.get("bidCount", 0)),
            "hours_left": hours_left
        })

    print(f"Step 1 Filtered: {len(candidates)} JP PSA 10 auctions (<=24h) passed.")

    session = cffi_req.Session(impersonate="chrome124")
    auction_deals = []
    market_insights = []
    snkr_cache = {}

    for c in candidates:
        key = c["search_key"]
        if key not in snkr_cache:
            snkr_cache[key] = get_snkrdunk_price(session, key, jpy_to_hkd)
            time.sleep(0.6)

        snkr_hkd, snkr_jpy = snkr_cache[key]
        total_cost = c["ebay_current_hkd"] + c["ebay_shipping_hkd"]
        snkr_net = snkr_hkd * 0.965 if snkr_hkd > 0 else 0
        spread_hkd = round(snkr_net - total_cost, 0) if snkr_hkd > 0 else 0
        spread_pct = round((spread_hkd / total_cost) * 100, 1) if (snkr_hkd > 0 and total_cost > 0) else 0

        if (snkr_hkd >= MIN_SNKR_VALUE_HKD or c["ebay_current_hkd"] >= MIN_SNKR_VALUE_HKD) and spread_pct >= MIN_SPREAD_PCT:
            auction_deals.append({
                "card_name": c["raw_title"][:75],
                "series": f"JP PSA 10 · {key}",
                "image_url": c["image_url"],
                "ebay_item_id": c["ebay_item_id"],
                "ebay_current_hkd": c["ebay_current_hkd"],
                "ebay_shipping_hkd": c["ebay_shipping_hkd"],
                "bids_count": c["bids_count"],
                "hours_left": c["hours_left"],
                "ebay_last_sold_avg_hkd": round(snkr_hkd * 0.92, 0),
                "snkr_last_sold_hkd": snkr_hkd,
                "snkr_last_sold_jpy": snkr_jpy,
                "spread_hkd": spread_hkd,
                "spread_pct": spread_pct
            })

        market_insights.append({
            "card_name": c["raw_title"][:65],
            "series": key,
            "image_url": c["image_url"],
            "ebay_item_id": c["ebay_item_id"],
            "ebay_avg_30d_hkd": c["ebay_current_hkd"],
            "snkr_avg_30d_hkd": snkr_hkd,
            "snkr_avg_30d_jpy": snkr_jpy,
            "historical_spread_pct": spread_pct,
            "search_query": f"T-{c['hours_left']}h · {key}"
        })

    auction_deals.sort(key=lambda x: x["spread_pct"], reverse=True)

    prev_alerted = load_previous_alerted_ids()
    new_deals_to_alert = [d for d in auction_deals if d["ebay_item_id"] not in prev_alerted]
    send_discord_alerts(new_deals_to_alert, now_hk_str)

    current_deal_ids = [d["ebay_item_id"] for d in auction_deals]
    payload = {
        "last_updated": now_hk_str,
        "rates": {"usd_to_hkd": usd_to_hkd, "jpy_to_hkd": jpy_to_hkd},
        "alerted_ids": current_deal_ids,
        "auction_deals": auction_deals,
        "market_insights": market_insights
    }

    with open("deals_data.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(f"Done [{now_hk_str}]: {len(auction_deals)} deals found ({len(new_deals_to_alert)} newly alerted), {len(market_insights)} comps logged.")

if __name__ == "__main__":
    scan_and_export()
