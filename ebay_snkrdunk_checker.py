import os
import json
import re
import time
import base64
import urllib.parse
from datetime import datetime, timezone, timedelta
from curl_cffi import requests as cffi_req

# ================= 實戰套利參數區 =================
ENABLE_THREADS_AUTO_POST = False  # 暫停 Threads 自動出文；日後重啟改成 True 即可
MIN_SNKR_VALUE_HKD = 3000         # SNKRDUNK 參考價值門檻 (HK$3,000+)
MIN_EBAY_BID_HKD = 1200           # eBay 當前出價/一口價最低門檻 (HK$)
MAX_HOURS_LEFT = 24.0             # 拍賣剩餘時間窗口 (小時)
MIN_SPREAD_PCT = 8.0              # 網頁/Discord 套利訊號最低淨價差 (%)
MIN_THREADS_SPREAD_PCT = 15.0     # Threads 公開出 Post 最低淨價差 (%)（防洗版/限流）
MAX_THREADS_PER_RUN = 2           # 單次掃描最多自動出幾多篇 Threads Post
MAX_THREADS_PER_DAY = 2           # 每日（HKT 同一日）Threads 出文總上限
SHIPPING_HKD = 150                # 估算國際運費 (HK$)
EPN_CAMPAIGN_ID = "5339265301"
SITE_URL = "https://ptcg-radar.pages.dev"
MAX_HISTORICAL_ITEMS = 30         # 第二區最多保留最近 30 張 eBay 歷史低水卡款
ALERT_TTL_SECONDS = 48 * 3600     # 48 小時防重複推播窗口（Discord & Threads 共用）
THREADS_API_BASE = "https://graph.threads.net/v1.0"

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

def _extract_prices_from_html(html: str, jpy_to_hkd: float, usd_to_hkd: float, ebay_ref_hkd: float):
    """同時從 HTML / Embedded JSON 提取 JPY 與 USD 報價，回傳 (hkd_price, jpy_price, debug_samples)"""
    min_valid_hkd = max(ebay_ref_hkd * 0.60, 1800)
    candidates_hkd_jpy = []
    debug_samples = []

    # 1. 嘗試抓取 JSON 內建日圓欄位
    json_jpy = re.findall(r'"(?:psa10LastSoldPrice|psa10MinPrice|lastSoldPrice|minPrice)":\s*(\d{5,7})', html)
    if json_jpy:
        debug_samples.append(f"json_jpy={json_jpy[:4]}")
        for raw_p in json_jpy:
            p_jpy = int(raw_p)
            if 35000 <= p_jpy <= 3500000:
                p_hkd = p_jpy * jpy_to_hkd
                if p_hkd >= min_valid_hkd:
                    candidates_hkd_jpy.append((p_hkd, p_jpy))

    # 2. 嘗試抓取網頁日圓標價 (¥ / JPY)
    if not candidates_hkd_jpy:
        jpy_matches = [m.replace(",", "") for m in re.findall(r"(?:¥|JPY)\s*([\d,]{5,9})", html)]
        if jpy_matches:
            debug_samples.append(f"html_jpy={jpy_matches[:4]}")
            for raw_p in jpy_matches:
                p_jpy = int(raw_p)
                if 35000 <= p_jpy <= 3500000:
                    p_hkd = p_jpy * jpy_to_hkd
                    if p_hkd >= min_valid_hkd:
                        candidates_hkd_jpy.append((p_hkd, p_jpy))

    # 3. 嘗試抓取英文版美元標價 (US $ / $)
    if not candidates_hkd_jpy:
        usd_matches = [m.replace(",", "") for m in re.findall(r"(?:US\s*\$|USD\s*\$?)\s*([\d,]{3,6})(?:\.\d{2})?", html)]
        if usd_matches:
            debug_samples.append(f"html_usd={usd_matches[:4]}")
            for raw_p in usd_matches:
                p_usd = int(raw_p)
                if 200 <= p_usd <= 25000:
                    p_hkd = p_usd * usd_to_hkd
                    if p_hkd >= min_valid_hkd:
                        p_jpy = int(round(p_hkd / jpy_to_hkd))
                        candidates_hkd_jpy.append((p_hkd, p_jpy))

    if candidates_hkd_jpy:
        top_samples = sorted(candidates_hkd_jpy[:4], key=lambda x: x[0], reverse=True)[:2]
        avg_hkd = round(sum(x[0] for x in top_samples) / len(top_samples), 0)
        avg_jpy = int(sum(x[1] for x in top_samples) / len(top_samples))
        return avg_hkd, avg_jpy, debug_samples

    return 0.0, 0, debug_samples

def get_snkrdunk_price(session, search_key: str, jpy_to_hkd: float, usd_to_hkd: float, ebay_ref_hkd: float = 0, debug: bool = False):
    """抓取 SNKRDUNK 報價（先試日文站 ¥，再試英文站 US$），並附帶首幾張卡嘅診斷輸出"""
    if not search_key:
        return 0.0, 0

    endpoints = [
        ("JP", f"https://snkrdunk.com/search/result?keyword={urllib.parse.quote(search_key)}"),
        ("EN", f"https://snkrdunk.com/en/search/result?keyword={urllib.parse.quote(search_key)}")
    ]

    for tag, url in endpoints:
        try:
            res = session.get(url, timeout=15)
            html = res.text or ""
            title_m = re.search(r"<title>(.*?)</title>", html, re.IGNORECASE | re.DOTALL)
            page_title = title_m.group(1).strip().replace("\n", " ")[:60] if title_m else "NO_TITLE"

            hkd_p, jpy_p, samples = _extract_prices_from_html(html, jpy_to_hkd, usd_to_hkd, ebay_ref_hkd)

            if debug:
                has_cf = any(k in html.lower() for k in ["cloudflare", "attention required", "just a moment", "access denied"])
                has_next = "__NEXT_DATA__" in html or "__NUXT__" in html
                print(
                    f"  [SNKR DEBUG {tag}] key='{search_key}' | HTTP={res.status_code} | len={len(html)} "
                    f"| cf_block={has_cf} | ssr_data={has_next} | title='{page_title}' "
                    f"| raw_samples={samples} -> HKD={hkd_p}"
                )

            if hkd_p > 0:
                return hkd_p, jpy_p
        except Exception as e:
            if debug:
                print(f"  [SNKR DEBUG {tag}] key='{search_key}' | Exception: {e}")

    return 0.0, 0

def load_existing_state() -> dict:
    try:
        if os.path.exists("deals_data.json"):
            with open("deals_data.json", "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception:
        pass
    return {}

def send_discord_alerts(new_deals: list, scan_time_str: str, is_test: bool = False):
    webhook_url = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
    if not webhook_url or not new_deals:
        return

    embeds = []
    for d in new_deals[:5]:
        epn_url = (
            f"https://www.ebay.com/itm/{d['ebay_item_id']}"
            f"?mkcid=1&mkrid=711-53200-19255-0&siteid=0"
            f"&campid={EPN_CAMPAIGN_ID}&customid=slabradar&toolid=10001&mkevt=1"
        )
        snkr_q = urllib.parse.quote(f"{d.get('search_key', '')}")
        snkr_url = f"https://snkrdunk.com/en/search/result?keyword={snkr_q}"
        total_cost = int(d["ebay_current_hkd"] + d["ebay_shipping_hkd"])
        is_bin = d.get("listing_type") == "BIN"
        type_label = "BUY IT NOW" if is_bin else (f"URGENT ({d['hours_left']}h)" if d["hours_left"] <= 2.0 else f"T-{d['hours_left']}h · {d['bids_count']} bids")
        seller_str = f"{d.get('seller_feedback_pct', '—')}% ({d.get('seller_feedback_score', 0)})"

        embed = {
            "title": f"[{'一口價' if is_bin else '拍賣'}] +{d['spread_pct']}% NET (+HK${int(d['spread_hkd']):,}) | {d['series']}",
            "description": f"**[{d['card_name']}]({epn_url})**\n[核對 SNKRDUNK 報價 ↗]({snkr_url})",
            "url": epn_url,
            "color": 3447003 if is_bin else 1096065,
            "fields": [
                {
                    "name": "eBay Price + Ship",
                    "value": f"HK${int(d['ebay_current_hkd']):,} (+HK${int(d['ebay_shipping_hkd']):,})\nTotal: **HK${total_cost:,}**",
                    "inline": True
                },
                {
                    "name": "SNKRDUNK Comp",
                    "value": f"HK${int(d['snkr_last_sold_hkd']):,}\n(¥{int(d['snkr_last_sold_jpy']):,})",
                    "inline": True
                },
                {
                    "name": "Status / Seller",
                    "value": f"**{type_label}**\nSeller: {seller_str}",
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
        print(f"Discord Webhook sent {len(embeds)} alert(s) successfully.")
    else:
        raise RuntimeError(f"Discord Webhook failed with HTTP {res.status_code}: {res.text}")

def _create_and_publish_threads_media(user_id: str, token: str, payload: dict) -> str:
    create_res = cffi_req.post(
        f"{THREADS_API_BASE}/{user_id}/threads",
        data=payload,
        timeout=20
    )
    if create_res.status_code not in (200, 201):
        raise RuntimeError(f"Threads container creation failed ({create_res.status_code}): {create_res.text}")

    creation_id = create_res.json().get("id")
    if not creation_id:
        raise RuntimeError(f"Threads container missing id: {create_res.text}")

    time.sleep(3)

    pub_res = cffi_req.post(
        f"{THREADS_API_BASE}/{user_id}/threads_publish",
        data={"creation_id": creation_id, "access_token": token},
        timeout=20
    )
    if pub_res.status_code not in (200, 201):
        raise RuntimeError(f"Threads publish failed ({pub_res.status_code}): {pub_res.text}")

    return pub_res.json().get("id", "")

def post_single_thread(user_id: str, token: str, deal: dict, is_test: bool = False) -> str:
    total_cost = int(deal["ebay_current_hkd"] + deal["ebay_shipping_hkd"])
    snkr_hkd = int(deal["snkr_last_sold_hkd"])
    spread_pct = deal["spread_pct"]
    is_bin = deal.get("listing_type") == "BIN"

    if is_bin:
        mode_line = "🛒 類型：一口價 Buy It Now"
    else:
        mode_line = f"⏳ 剩餘時間：{deal['hours_left']} 小時（{deal['bids_count']} 出價）"

    prefix = "【測試出文】" if is_test else "【日版 PSA 10 價差雷達】"
    text = (
        f"{prefix} {deal['card_name']}\n"
        f"🏷️ 卡號：{deal.get('search_key') or deal['series']}\n"
        f"{mode_line}\n"
        f"💰 eBay 連運費約：HK${total_cost:,}\n"
        f"🇯🇵 SNKRDUNK 參考價：約 HK${snkr_hkd:,}\n"
        f"📉 估算淨價差：+{spread_pct}%\n\n"
        f"完整比價與即時盤源見留言 👇\n"
        f"#PokemonTCG #PSA10 #寶可夢卡牌 #日版卡 #SlabRadar"
    )[:495]

    container_payload = {
        "access_token": token,
        "text": text
    }
    img_url = (deal.get("image_url") or "").strip()
    if img_url.startswith("https://"):
        container_payload["media_type"] = "IMAGE"
        container_payload["image_url"] = img_url
    else:
        container_payload["media_type"] = "TEXT"

    post_id = _create_and_publish_threads_media(user_id, token, container_payload)

    if post_id:
        time.sleep(3)
        try:
            search_key = (deal.get("search_key") or "").strip()
            target_url = (
                f"{SITE_URL}/?q={urllib.parse.quote(search_key, safe='/-')}"
                if search_key else SITE_URL
            )
            reply_text = (
                f"🔍 直接定位此卡比價與即時連結：\n{target_url}\n"
                f"（數據僅供市場研究與收藏參考，實際成交以官方平台為準）"
            )
            _create_and_publish_threads_media(user_id, token, {
                "access_token": token,
                "media_type": "TEXT",
                "text": reply_text,
                "reply_to_id": post_id
            })
        except Exception as reply_err:
            print(f"Threads reply skipped/failed (non-blocking): {reply_err}")

    return post_id

def send_threads_alerts(deals: list, remaining_quota: int = MAX_THREADS_PER_DAY, is_test: bool = False) -> list:
    user_id = os.environ.get("THREADS_USER_ID", "").strip()
    token = os.environ.get("THREADS_ACCESS_TOKEN", "").strip()

    if not user_id or not token:
        print("Notice: THREADS_USER_ID or THREADS_ACCESS_TOKEN not configured; skipping Threads post.")
        return []

    if not deals:
        return []

    if not is_test and remaining_quota <= 0:
        print(f"Daily Threads limit reached ({MAX_THREADS_PER_DAY}/day); skipping Threads post.")
        return []

    limit = 1 if is_test else min(MAX_THREADS_PER_RUN, remaining_quota)
    target_deals = deals[:1] if is_test else [
        d for d in deals if float(d.get("spread_pct", 0)) >= MIN_THREADS_SPREAD_PCT
    ][:limit]

    if not target_deals:
        print(f"No deals met Threads threshold (>= {MIN_THREADS_SPREAD_PCT}%).")
        return []

    posted_ids = []
    for d in target_deals:
        try:
            post_id = post_single_thread(user_id, token, d, is_test=is_test)
            posted_ids.append(d["ebay_item_id"])
            print(f"Threads post published successfully (post_id={post_id}) for item {d['ebay_item_id']}.")
            time.sleep(2)
        except Exception as e:
            print(f"Threads post failed for item {d.get('ebay_item_id')}: {e}")

    return posted_ids

def fetch_ebay_listings(api_headers: dict, min_usd: int, listing_type: str):
    if listing_type == "AUCTION":
        params = {
            "q": "pokemon japanese psa 10",
            "category_ids": "183454",
            "filter": f"buyingOptions:{{AUCTION}},price:[{min_usd}..],priceCurrency:USD",
            "sort": "endingSoonest",
            "limit": "200"
        }
    else:
        params = {
            "q": "pokemon japanese psa 10",
            "category_ids": "183454",
            "filter": f"buyingOptions:{{FIXED_PRICE}},price:[{min_usd}..],priceCurrency:USD",
            "sort": "newlyListed",
            "limit": "100"
        }

    res = cffi_req.get(
        "https://api.ebay.com/buy/browse/v1/item_summary/search",
        headers=api_headers,
        params=params,
        timeout=20
    )
    res.raise_for_status()
    return res.json().get("itemSummaries", [])

def scan_and_export():
    hk_tz = timezone(timedelta(hours=8))
    now_hk_str = datetime.now(hk_tz).strftime("%Y-%m-%d %H:%M HKT")
    now_date_str = datetime.now(hk_tz).strftime("%Y-%m-%d")
    now_ts = int(time.time())

    sample_deal = {
        "card_name": "[TEST] 2018 Pokemon Japanese Yokohama's Pikachu Promo 282/SM-P PSA 10",
        "series": "JP PSA 10 · 282/SM-P",
        "search_key": "282/SM-P",
        "listing_type": "AUCTION",
        "image_url": "",
        "ebay_item_id": "377651849662",
        "ebay_current_hkd": 5380,
        "ebay_shipping_hkd": 150,
        "bids_count": 11,
        "hours_left": 1.4,
        "seller_feedback_pct": 99.6,
        "seller_feedback_score": 428,
        "snkr_last_sold_hkd": 6850,
        "snkr_last_sold_jpy": 139500,
        "spread_hkd": 1080,
        "spread_pct": 19.5
    }

    if os.environ.get("TEST_THREADS", "").strip().lower() == "true":
        print("Running in TEST_THREADS mode...")
        send_threads_alerts([sample_deal], is_test=True)
        return

    if os.environ.get("TEST_DISCORD", "").strip().lower() == "true":
        print("Running in TEST_DISCORD mode...")
        send_discord_alerts([sample_deal], now_hk_str, is_test=True)
        return

    client_id = os.environ.get("EBAY_CLIENT_ID", "").strip()
    client_secret = os.environ.get("EBAY_CLIENT_SECRET", "").strip()
    if not client_id or not client_secret:
        print("Notice: EBAY_CLIENT_ID / EBAY_CLIENT_SECRET not configured yet.")
        return

    old_state = load_existing_state()
    raw_alert_hist = old_state.get("alerted_history", {})
    alerted_history = {
        k: v for k, v in raw_alert_hist.items()
        if isinstance(v, (int, float)) and (now_ts - v) < ALERT_TTL_SECONDS
    }
    raw_threads_hist = old_state.get("threads_posted_history", {})
    threads_posted_history = {
        k: v for k, v in raw_threads_hist.items()
        if isinstance(v, (int, float)) and (now_ts - v) < ALERT_TTL_SECONDS
    }

    prev_watchlist = old_state.get("closing_watchlist", {})
    historical_deals = old_state.get("historical_deals", [])

    usd_to_hkd, jpy_to_hkd = get_live_fx_rates()
    now_utc = datetime.now(timezone.utc)
    print(f"Live FX -> 1 USD = {usd_to_hkd} HKD | 100 JPY = {round(jpy_to_hkd * 100, 2)} HKD")

    token = get_ebay_oauth_token(client_id, client_secret)
    api_headers = {
        "Authorization": f"Bearer {token}",
        "X-EBAY-C-MARKETPLACE-ID": "EBAY_US"
    }
    min_usd = int(MIN_EBAY_BID_HKD / usd_to_hkd)

    auction_summaries = fetch_ebay_listings(api_headers, min_usd, "AUCTION")
    bin_summaries = fetch_ebay_listings(api_headers, min_usd, "BIN")
    print(f"Step 1: Retrieved {len(auction_summaries)} auctions + {len(bin_summaries)} Buy It Now items.")

    candidates = []
    active_ids = set()
    seen_ids = set()

    for listing_type, items in [("AUCTION", auction_summaries), ("BIN", bin_summaries)]:
        for item in items:
            title = item.get("title", "")
            if not is_japanese_psa10(title):
                continue

            raw_id = item.get("itemId", "")
            id_m = re.search(r"v1\|(\d+)\|", raw_id)
            clean_id = id_m.group(1) if id_m else raw_id
            if clean_id in seen_ids:
                continue
            seen_ids.add(clean_id)
            active_ids.add(clean_id)

            hours_left = None
            if listing_type == "AUCTION":
                end_str = item.get("itemEndDate", "")
                if not end_str:
                    continue
                end_dt = datetime.fromisoformat(end_str.replace("Z", "+00:00"))
                hours_left = round((end_dt - now_utc).total_seconds() / 3600.0, 1)
                if not (0 < hours_left <= MAX_HOURS_LEFT):
                    continue

            price_obj = item.get("currentBidPrice") if listing_type == "AUCTION" else item.get("price")
            bid_val = float((price_obj or item.get("price") or {}).get("value", 0))
            ebay_hkd = round(bid_val * usd_to_hkd, 0)
            if ebay_hkd < MIN_EBAY_BID_HKD:
                continue

            ship_opts = item.get("shippingOptions") or []
            ship_usd = float(ship_opts[0].get("shippingCost", {}).get("value", 0)) if ship_opts else 0
            ship_hkd = round(ship_usd * usd_to_hkd, 0) if ship_usd > 0 else SHIPPING_HKD

            img_url = (item.get("image") or {}).get("imageUrl", "")
            if img_url.startswith("http://"):
                img_url = img_url.replace("http://", "https://", 1)

            seller = item.get("seller") or {}
            fb_pct = float(seller.get("feedbackPercentage", 0) or 0)
            fb_score = int(seller.get("feedbackScore", 0) or 0)

            candidates.append({
                "raw_title": title,
                "search_key": extract_search_key(title),
                "listing_type": listing_type,
                "image_url": img_url,
                "ebay_item_id": clean_id,
                "ebay_current_hkd": ebay_hkd,
                "ebay_shipping_hkd": ship_hkd,
                "bids_count": int(item.get("bidCount", 0)),
                "hours_left": hours_left,
                "seller_feedback_pct": fb_pct,
                "seller_feedback_score": fb_score
            })

    unique_keys = {c["search_key"] for c in candidates if c["search_key"]}
    print(f"Step 2: {len(candidates)} candidates passed JP PSA 10 & time/price filters ({len(unique_keys)} unique keys).")

    existing_hist_ids = {h.get("ebay_item_id") for h in historical_deals}
    for item_id, snap in prev_watchlist.items():
        if item_id not in active_ids and item_id not in existing_hist_ids:
            if snap.get("snkr_last_sold_hkd", 0) > snap.get("ebay_last_sold_hkd", 0):
                snap["closed_date"] = now_date_str
                historical_deals.insert(0, snap)

    session = cffi_req.Session(impersonate="chrome124")
    auction_deals = []
    new_watchlist = {}
    snkr_cache = {}
    debug_counter = 0
    scored_preview = []

    for c in candidates:
        key = c["search_key"]
        if key not in snkr_cache:
            is_debug = debug_counter < 3
            debug_counter += 1
            snkr_cache[key] = get_snkrdunk_price(
                session, key, jpy_to_hkd, usd_to_hkd, c["ebay_current_hkd"], debug=is_debug
            )
            time.sleep(0.5)

        snkr_hkd, snkr_jpy = snkr_cache[key]
        total_cost = c["ebay_current_hkd"] + c["ebay_shipping_hkd"]
        snkr_net = snkr_hkd * 0.965 if snkr_hkd > 0 else 0
        spread_hkd = round(snkr_net - total_cost, 0) if snkr_hkd > 0 else 0
        spread_pct = round((spread_hkd / total_cost) * 100, 1) if (snkr_hkd > 0 and total_cost > 0) else 0

        if snkr_hkd > 0:
            scored_preview.append((spread_pct, key, c["listing_type"], total_cost, snkr_hkd))

        if c["listing_type"] == "AUCTION" and snkr_hkd >= MIN_SNKR_VALUE_HKD and c["hours_left"] <= 3.0 and snkr_hkd > total_cost:
            raw_diff_hkd = round(snkr_hkd - total_cost, 0)
            raw_diff_pct = round((raw_diff_hkd / snkr_hkd) * 100, 1)
            new_watchlist[c["ebay_item_id"]] = {
                "card_name": c["raw_title"][:70],
                "series": key,
                "image_url": c["image_url"],
                "ebay_item_id": c["ebay_item_id"],
                "ebay_last_sold_hkd": total_cost,
                "snkr_last_sold_hkd": snkr_hkd,
                "snkr_last_sold_jpy": snkr_jpy,
                "edge_hkd": raw_diff_hkd,
                "edge_pct": raw_diff_pct,
                "closed_date": now_date_str
            }

        if (snkr_hkd >= MIN_SNKR_VALUE_HKD or c["ebay_current_hkd"] >= MIN_SNKR_VALUE_HKD) and spread_pct >= MIN_SPREAD_PCT:
            auction_deals.append({
                "card_name": c["raw_title"][:75],
                "series": f"JP PSA 10 · {key}",
                "search_key": key,
                "listing_type": c["listing_type"],
                "image_url": c["image_url"],
                "ebay_item_id": c["ebay_item_id"],
                "ebay_current_hkd": c["ebay_current_hkd"],
                "ebay_shipping_hkd": c["ebay_shipping_hkd"],
                "bids_count": c["bids_count"],
                "hours_left": c["hours_left"],
                "seller_feedback_pct": c["seller_feedback_pct"],
                "seller_feedback_score": c["seller_feedback_score"],
                "snkr_last_sold_hkd": snkr_hkd,
                "snkr_last_sold_jpy": snkr_jpy,
                "spread_hkd": spread_hkd,
                "spread_pct": spread_pct
            })

    snkr_hits = sum(1 for v in snkr_cache.values() if v[0] > 0)
    print(f"Step 3: SNKRDUNK matched {snkr_hits}/{len(snkr_cache)} unique keys.")
    if scored_preview:
        scored_preview.sort(key=lambda x: x[0], reverse=True)
        print("Top 5 priced comps preview:")
        for sp, k, lt, tc, sk in scored_preview[:5]:
            print(f"  - [{lt}] {k}: eBay Total HK${int(tc):,} vs SNKR HK${int(sk):,} (Net {sp}%)")

    auction_deals.sort(key=lambda x: x["spread_pct"], reverse=True)
    historical_deals = historical_deals[:MAX_HISTORICAL_ITEMS]

    # 1. Discord 推播
    new_deals_to_alert = [d for d in auction_deals if d["ebay_item_id"] not in alerted_history]
    send_discord_alerts(new_deals_to_alert, now_hk_str)
    for d in new_deals_to_alert:
        alerted_history[d["ebay_item_id"]] = now_ts

    # 2. Threads 自動出 Post（可透過頂部 ENABLE_THREADS_AUTO_POST 開關控制）
    if ENABLE_THREADS_AUTO_POST:
        today_posted_count = sum(
            1 for ts in threads_posted_history.values()
            if isinstance(ts, (int, float))
            and datetime.fromtimestamp(ts, tz=hk_tz).strftime("%Y-%m-%d") == now_date_str
        )
        remaining_threads_quota = max(0, MAX_THREADS_PER_DAY - today_posted_count)
        print(f"Threads daily quota: {today_posted_count}/{MAX_THREADS_PER_DAY} used today ({remaining_threads_quota} remaining).")

        new_deals_for_threads = [d for d in auction_deals if d["ebay_item_id"] not in threads_posted_history]
        posted_thread_ids = send_threads_alerts(
            new_deals_for_threads,
            remaining_quota=remaining_threads_quota,
            is_test=False
        )
        for item_id in posted_thread_ids:
            threads_posted_history[item_id] = now_ts
    else:
        print("Threads auto-post is currently paused (ENABLE_THREADS_AUTO_POST = False).")

    payload = {
        "last_updated": now_hk_str,
        "rates": {"usd_to_hkd": usd_to_hkd, "jpy_to_hkd": jpy_to_hkd},
        "alerted_history": alerted_history,
        "threads_posted_history": threads_posted_history,
        "closing_watchlist": new_watchlist,
        "auction_deals": auction_deals,
        "historical_deals": historical_deals
    }

    with open("deals_data.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(f"Done [{now_hk_str}]: {len(auction_deals)} active deals, {len(historical_deals)} historical comps logged.")

if __name__ == "__main__":
    scan_and_export()
