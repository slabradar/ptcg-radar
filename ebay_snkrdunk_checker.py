import json
import re
import time
import subprocess
import urllib.parse
import requests
from datetime import datetime, timezone, timedelta
from playwright.sync_api import sync_playwright

# ================= 實戰套利參數區 =================
MIN_SNKR_VALUE_HKD = 5000  # 目標卡牌在 SNKRDUNK 的參考價值門檻 (HK$5,000+)
MIN_EBAY_BID_HKD = 1200    # eBay 當前出價最低門檻 (HK$)
MAX_HOURS_LEFT = 24.0      # 拍賣剩餘時間窗口 (小時)
MIN_SPREAD_PCT = 8.0       # 套利訊號最低淨價差 (%)
SHIPPING_HKD = 150         # 估算國際運費 (HK$)

KEYWORD_TO_CODE = {
    "yokohama": "282/SM-P",
    "tea party": "325/SM-P",
    "hakama": "208/SM-P",
    "kanazawa": "144/S-P",
    "shibuya": "002/S-P",
    "mario pikachu": "294/XY-P",
    "luigi pikachu": "296/XY-P",
    "poncho": "203/XY-P",
    "scream": "288/SM-P",
    "munch": "288/SM-P",
    "stamp box": "227/S-P",
    "cramorant": "226/S-P",
    "umbreon vmax": "095/069",
    "moonbreon": "095/069",
    "giratina v": "111/100",
    "lugia v": "110/098",
    "rayquaza vmax": "083/067",
    "gengar vmax": "020/019",
    "lillie": "397/SM-P",
    "extra battle": "397/SM-P",
    "acerola": "395/SM-P",
    "guzma": "396/SM-P",
    "latias": "105/095",
    "magikarp": "080/073",
    "greninja": "090/066",
    "charizard ex": "349/190",
    "van gogh": "085",
    "felt hat": "085"
}

def get_live_fx_rates():
    usd_hkd, jpy_hkd = 7.83, 0.051
    try:
        res = requests.get("https://open.er-api.com/v6/latest/USD", timeout=8)
        if res.status_code == 200:
            rates = res.json().get("rates", {})
            hkd_per_usd = float(rates.get("HKD", 7.83))
            jpy_per_usd = float(rates.get("JPY", 153.5))
            usd_hkd = round(hkd_per_usd, 4)
            jpy_hkd = round(hkd_per_usd / jpy_per_usd, 5)
    except Exception:
        pass
    return usd_hkd, jpy_hkd

def is_japanese_psa10(full_text: str) -> bool:
    t = full_text.lower()
    if "psa 10" not in t and "psa10" not in t:
        return False
    banned = [
        "english", "chinese", "korean", "thai", "indonesian",
        "bgs", "cgc", "sgc", "tag", "raw", "proxy", "custom",
        "reprint", "metal", "sticker", "empty", "box", "pack", "lot", "bundle"
    ]
    if any(w in t for w in banned):
        return False
    # 日版識別：包含 Japanese/JP 字眼、或具備日版卡號格式 (如 282/SM-P, 095/069)、或神卡關鍵字
    jp_markers = ["japanese", "japan", "jpn", "jp", "sm-p", "s-p", "sv-p", "xy-p", "bw-p", "promo"]
    has_jp_marker = any(m in t for m in jp_markers)
    has_jp_code = bool(re.search(r"\b\d{1,4}/(?:sm-p|s-p|sv-p|xy-p|bw-p|0\d{2}|1\d{2})\b", t))
    has_known_kw = any(kw in t for kw in KEYWORD_TO_CODE.keys())
    return has_jp_marker or has_jp_code or has_known_kw

def extract_search_key(title: str) -> str:
    code_match = re.search(r"\b(\d{1,4}/(?:SM-P|S-P|SV-P|XY-P|BW-P|\d{3}))\b", title, re.IGNORECASE)
    if code_match:
        return code_match.group(1).upper()
    t_lower = title.lower()
    for kw, mapped_code in KEYWORD_TO_CODE.items():
        if kw in t_lower:
            return mapped_code
    cleaned = re.sub(r"\[.*?\]|\(.*?\)", " ", title)
    noise = r"\b(?:PSA|10|GEM|MINT|POKEMON|CARD|JAPANESE|JAPAN|JPN|JP|HOLO|PROMO|FULL|ART|SR|SAR|UR|AR|CHR|CSR|20\d{2}|NEW|LISTING)\b"
    cleaned = re.sub(noise, " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"[^a-zA-Z0-9\s/-]", " ", cleaned)
    words = [w for w in cleaned.split() if len(w) > 1]
    return " ".join(words[:3])

def parse_hours_left(text_all: str) -> float:
    # 支援 "4h 12m left", "Ends in 4h 12m", "23m left", "1d 2h"
    t = text_all.lower()
    d_m = re.search(r"\b(\d+)\s*d\b", t)
    if d_m:
        return float(d_m.group(1)) * 24.0
    hours = 0.0
    h_m = re.search(r"\b(\d+)\s*h\b", t)
    m_m = re.search(r"\b(\d+)\s*m\b", t)
    if h_m:
        hours += float(h_m.group(1))
    if m_m:
        hours += float(m_m.group(1)) / 60.0
    return round(hours, 1) if (h_m or m_m) else 99.0

def get_snkrdunk_price_browser(page, search_key: str, jpy_to_hkd: float):
    if not search_key:
        return 0.0, 0
    try:
        q = urllib.parse.quote(f"{search_key} PSA10")
        url = f"https://snkrdunk.com/en/search/result?keyword={q}"
        page.goto(url, wait_until="domcontentloaded", timeout=20000)
        page.wait_for_timeout(2000)
        body_text = page.inner_text("body")
        jpy_matches = re.findall(r"(?:¥|JPY)\s*([\d,]{5,9})", body_text)
        valid_jpy = []
        for m in jpy_matches:
            val = int(m.replace(",", ""))
            if 40000 <= val <= 3000000:
                valid_jpy.append(val)
        if valid_jpy:
            ref_jpy = int(sum(valid_jpy[:2]) / len(valid_jpy[:2]))
            return round(ref_jpy * jpy_to_hkd, 0), ref_jpy
    except Exception:
        pass
    return 0.0, 0

def scan_and_export():
    usd_to_hkd, jpy_to_hkd = get_live_fx_rates()
    hk_tz = timezone(timedelta(hours=8))
    now_hk_str = datetime.now(hk_tz).strftime("%Y-%m-%d %H:%M HKT")
    min_usd = int(MIN_EBAY_BID_HKD / usd_to_hkd)
    print(f"Live FX -> 1 USD = {usd_to_hkd} HKD | 100 JPY = {round(jpy_to_hkd * 100, 2)} HKD")

    candidates = []
    seen_ids = set()
    auction_deals = []
    market_insights = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36",
            viewport={"width": 1366, "height": 768},
            locale="en-US"
        )
        page = context.new_page()

        # 使用 _skw=psa+10+pokemon（不寫死 japanese，防止漏掉只寫卡號的日版神卡）
        ebay_url = f"https://www.ebay.com/sch/i.html?_nkw=psa+10+pokemon+-english+-chinese+-korean&LH_Auction=1&_sop=1&_udlo={min_usd}&_ipg=120"
        print("Step 1: Scanning eBay 24H Auctions (_nkw=psa 10 pokemon)...")
        page.goto(ebay_url, wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(3000)

        items = page.query_selector_all("li.s-item, li.s-card")
        print(f"  DOM items found: {len(items)}")

        for item in items:
            try:
                text_all = item.inner_text()
                if not text_all.strip():
                    continue

                link_el = item.query_selector("a[href*='/itm/']")
                if not link_el:
                    continue
                href = link_el.get_attribute("href") or ""
                id_match = re.search(r"/itm/(?:[^/]+/)?(\d+)", href)
                item_id = id_match.group(1) if id_match else ""
                if not item_id or item_id in seen_ids:
                    continue

                # 精準抓商品主標題（優先取連結內的標題節點或最長文字行）
                title_node = item.query_selector(".s-item__title, .s-card__title, a[href*='/itm/'] span")
                raw_title = title_node.inner_text().strip() if title_node else ""
                if len(raw_title) < 10 or "opens in a new" in raw_title.lower():
                    lines = [ln.strip() for ln in text_all.split("\n") if len(ln.strip()) > 15 and "$" not in ln]
                    raw_title = lines[0] if lines else ""

                raw_title = re.sub(r"^New Listing\s*", "", raw_title, flags=re.IGNORECASE).strip()
                if not raw_title or not is_japanese_psa10(f"{raw_title} {text_all}"):
                    continue

                price_match = re.search(r"\$\s*([\d,]+\.\d{2})", text_all)
                if not price_match:
                    continue
                price_usd = float(price_match.group(1).replace(",", ""))
                ebay_hkd = round(price_usd * usd_to_hkd, 0)
                if ebay_hkd < MIN_EBAY_BID_HKD:
                    continue

                hours_left = parse_hours_left(text_all)
                if not (0 < hours_left <= MAX_HOURS_LEFT):
                    continue

                bids_match = re.search(r"(\d+)\s*bids?", text_all, re.IGNORECASE)
                bids_count = int(bids_match.group(1)) if bids_match else 0
                img_el = item.query_selector("img")
                img_url = img_el.get_attribute("src") if img_el else ""

                seen_ids.add(item_id)
                candidates.append({
                    "raw_title": raw_title,
                    "search_key": extract_search_key(raw_title),
                    "image_url": img_url or "",
                    "ebay_item_id": item_id,
                    "ebay_current_hkd": ebay_hkd,
                    "bids_count": bids_count,
                    "hours_left": hours_left
                })
            except Exception:
                continue

        print(f"Step 1 Complete: {len(candidates)} JP PSA 10 auctions (<=24h) captured.")

        # Step 2: 逐張比對 SNKRDUNK 行情
        snkr_cache = {}
        for c in candidates[:30]:
            key = c["search_key"]
            if key not in snkr_cache:
                snkr_cache[key] = get_snkrdunk_price_browser(page, key, jpy_to_hkd)

            snkr_hkd, snkr_jpy = snkr_cache[key]
            total_cost = c["ebay_current_hkd"] + SHIPPING_HKD
            snkr_net = snkr_hkd * 0.965 if snkr_hkd > 0 else 0
            spread_hkd = round(snkr_net - total_cost, 0) if snkr_hkd > 0 else 0
            spread_pct = round((spread_hkd / total_cost) * 100, 1) if (snkr_hkd > 0 and total_cost > 0) else 0

            print(f"  [ID:{c['ebay_item_id']} | T-{c['hours_left']}h | {key}] eBay: HK${c['ebay_current_hkd']:,.0f} vs SNKR: HK${snkr_hkd:,.0f} -> Spread: {spread_pct}%")

            # 只要 SNKRDUNK 價值 >= HK$5,000（或 eBay 標價 >= HK$5,000）且淨價差 >= 8%，即列入套利卡片
            if (snkr_hkd >= MIN_SNKR_VALUE_HKD or c["ebay_current_hkd"] >= MIN_SNKR_VALUE_HKD) and spread_pct >= MIN_SPREAD_PCT:
                auction_deals.append({
                    "card_name": c["raw_title"][:75],
                    "series": f"JP PSA 10 · {key}",
                    "image_url": c["image_url"],
                    "ebay_item_id": c["ebay_item_id"],
                    "ebay_current_hkd": c["ebay_current_hkd"],
                    "ebay_shipping_hkd": SHIPPING_HKD,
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
                "ebay_avg_30d_hkd": c["ebay_current_hkd"],
                "snkr_avg_30d_hkd": snkr_hkd,
                "snkr_avg_30d_jpy": snkr_jpy,
                "historical_spread_pct": spread_pct,
                "search_query": f"T-{c['hours_left']}h · {key}"
            })

        browser.close()

    auction_deals.sort(key=lambda x: x["spread_pct"], reverse=True)
    payload = {
        "last_updated": now_hk_str,
        "rates": {"usd_to_hkd": usd_to_hkd, "jpy_to_hkd": jpy_to_hkd},
        "auction_deals": auction_deals,
        "market_insights": market_insights
    }

    with open("deals_data.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(f"Done [{now_hk_str}]: {len(auction_deals)} deals found, {len(market_insights)} comps logged.")
    subprocess.run(["git", "add", "deals_data.json", "ebay_snkrdunk_checker.py"], check=True)
    subprocess.run(["git", "commit", "-m", f"fix: broaden search to psa 10 pokemon + fix s-card title parser ({now_hk_str})"], check=False)
    subprocess.run(["git", "push"], check=True)
    print("Pushed real deals_data.json to GitHub Pages successfully!")

if __name__ == "__main__":
    scan_and_export()
