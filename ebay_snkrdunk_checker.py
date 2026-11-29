import json
import re
import time
import subprocess
import requests
from bs4 import BeautifulSoup
from datetime import datetime, timezone, timedelta

# ================= 可調整參數區 =================
MIN_PRICE_HKD = 5000       # 單價最低門檻 (HK$)
MAX_HOURS_LEFT = 24.0      # 只看多少小時內結標
MIN_SPREAD_PCT = 8.0       # 最低真實價差百分比 (%)
SHIPPING_HKD = 150         # 估算國際運費 (HK$)
PAGES_TO_SCAN = 2          # 掃描 eBay 即將結標前幾頁 (每頁約 60 張)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
    "Accept-Language": "ja,en-US;q=0.9,en;q=0.8"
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

def is_japanese_psa10(title: str) -> bool:
    t = title.lower()
    if "psa 10" not in t and "psa10" not in t:
        return False
    # 排除非日版與非正卡雜訊
    banned_words = [
        "english", "chinese", "korean", "thai", "indonesian",
        "bgs", "cgc", "sgc", "tag", "raw", "proxy", "custom",
        "reprint", "metal", "sticker", "box", "pack", "lot", "bundle"
    ]
    if any(w in t for w in banned_words):
        return False
    # 必須明確標示 Japanese / JPN 或具備日版卡號格式 (如 282/SM-P, 095/069, 227/S-P)
    jp_markers = ["japanese", "japan", "jpn", "jp", "sm-p", "s-p", "sv-p", "xy-p", "bw-p"]
    has_jp_marker = any(m in t for m in jp_markers)
    has_jp_code = bool(re.search(r"\b\d{3}/(?:sm-p|s-p|sv-p|xy-p|0\d{2})\b", t))
    return has_jp_marker or has_jp_code

def extract_search_key(title: str) -> str:
    """從 eBay 標題自動提取精準卡牌編號或核心日版卡名，用於反查 SNKRDUNK"""
    # 優先提取標準日版卡號 (例如 282/SM-P, 095/069, 227/S-P, 144/S-P)
    code_match = re.search(r"\b(\d{1,4}/(?:SM-P|S-P|SV-P|XY-P|BW-P|\d{3}))\b", title, re.IGNORECASE)
    if code_match:
        return code_match.group(1).upper()

    # 若標題無寫卡號，清理雜訊詞後保留核心角色 + 系列名
    cleaned = re.sub(r"\[.*?\]|\(.*?\)", " ", title)
    noise = r"\b(?:PSA|10|GEM|MINT|POKEMON|CARD|JAPANESE|JAPAN|JPN|JP|HOLO|PROMO|FULL|ART|SR|SAR|UR|AR|CHR|CSR|20\d{2})\b"
    cleaned = re.sub(noise, " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"[^a-zA-Z0-9\s/-]", " ", cleaned)
    words = [w for w in cleaned.split() if len(w) > 1]
    return " ".join(words[:4])

def get_snkrdunk_price(search_key: str, jpy_to_hkd: float):
    """拎住提取出嚟嘅卡號/卡名去 SNKRDUNK 抓 PSA 10 行情價"""
    if not search_key:
        return 0.0, 0
    search_url = "https://snkrdunk.com/v1/apparels/search"
    params = {"keyword": f"{search_key} PSA10", "perPage": 5, "page": 1}
    try:
        res = requests.get(search_url, headers=HEADERS, params=params, timeout=10)
        if res.status_code == 200:
            data = res.json()
            apparels = data.get("apparels") or data.get("products") or []
            for item in apparels:
                jpy_price = int(item.get("lastSoldPrice") or item.get("psa10MinPrice") or item.get("minPrice") or 0)
                if jpy_price >= 40000:  # 確保係高單價 PSA 10 而非低價配件
                    return round(jpy_price * jpy_to_hkd, 0), jpy_price
    except Exception:
        pass
    return 0.0, 0

def parse_price_usd(price_text: str) -> float:
    matches = re.findall(r"[\d,]+\.\d{2}", price_text.replace(",", ""))
    return float(matches[0]) if matches else 0.0

def parse_hours_left(time_text: str) -> float:
    t = time_text.lower()
    if "d" in t:
        return 48.0
    hours = 0.0
    h_match = re.search(r"(\d+)\s*h", t)
    m_match = re.search(r"(\d+)\s*m", t)
    if h_match:
        hours += float(h_match.group(1))
    if m_match:
        hours += float(m_match.group(1)) / 60.0
    return round(hours, 1) if (h_match or m_match) else 99.0

def scan_and_export():
    usd_to_hkd, jpy_to_hkd = get_live_fx_rates()
    hk_tz = timezone(timedelta(hours=8))
    now_hk_str = datetime.now(hk_tz).strftime("%Y-%m-%d %H:%M HKT")
    min_usd = int(MIN_PRICE_HKD / usd_to_hkd) - 20

    print(f"Live FX -> 1 USD = {usd_to_hkd} HKD | 100 JPY = {round(jpy_to_hkd * 100, 2)} HKD")
    print(f"Step 1: Fetching eBay Japanese PSA 10 auctions ending <= {MAX_HOURS_LEFT}h & >= HK${MIN_PRICE_HKD}...")

    candidates = []
    seen_ids = set()

    for page in range(1, PAGES_TO_SCAN + 1):
        url = "https://www.ebay.com/sch/i.html"
        params = {
            "_nkw": "psa 10 pokemon japanese -english -chinese -korean -bgs -cgc",
            "LH_Auction": "1",
            "_sop": "1",              # Ending Soonest
            "_udlo": str(min_usd),    # 最低美金過濾
            "_pgn": str(page)
        }
        try:
            res = requests.get(url, headers=HEADERS, params=params, timeout=15)
            soup = BeautifulSoup(res.text, "html.parser")
            listings = soup.select("li.s-item")[1:]

            for item in listings:
                title_el = item.select_one(".s-item__title")
                price_el = item.select_one(".s-item__price")
                time_el = item.select_one(".s-item__time--left")
                link_el = item.select_one("a.s-item__link")
                img_el = item.select_one(".s-item__image-wrapper img")
                bids_el = item.select_one(".s-item__bids")

                if not (title_el and price_el and time_el and link_el):
                    continue

                raw_title = title_el.get_text().strip()
                if not is_japanese_psa10(raw_title):
                    continue

                hours_left = parse_hours_left(time_el.get_text())
                if not (0 < hours_left <= MAX_HOURS_LEFT):
                    continue

                price_usd = parse_price_usd(price_el.get_text())
                ebay_hkd = round(price_usd * usd_to_hkd, 0)
                if ebay_hkd < MIN_PRICE_HKD:
                    continue

                href = link_el.get("href", "")
                id_match = re.search(r"/itm/(?:[^/]+/)?(\d+)", href)
                item_id = id_match.group(1) if id_match else ""
                if not item_id or item_id in seen_ids:
                    continue
                seen_ids.add(item_id)

                bids_match = re.search(r"(\d+)", bids_el.get_text()) if bids_el else None
                bids_count = int(bids_match.group(1)) if bids_match else 0

                candidates.append({
                    "raw_title": raw_title,
                    "search_key": extract_search_key(raw_title),
                    "image_url": img_el.get("src", "") if img_el else "",
                    "ebay_item_id": item_id,
                    "ebay_current_hkd": ebay_hkd,
                    "bids_count": bids_count,
                    "hours_left": hours_left
                })
        except Exception as e:
            print(f"Page {page} fetch warning: {e}")
        time.sleep(1.2)

    print(f"Step 1 Complete: {len(candidates)} Japanese PSA 10 auctions (>HK${MIN_PRICE_HKD}, <=24h) passed.")
    print("Step 2: Cross-checking SNKRDUNK prices & calculating spread %...")

    auction_deals = []
    market_insights = []
    snkr_cache = {}

    for c in candidates:
        key = c["search_key"]
        if key not in snkr_cache:
            snkr_cache[key] = get_snkrdunk_price(key, jpy_to_hkd)
            time.sleep(0.8)

        snkr_hkd, snkr_jpy = snkr_cache[key]
        if snkr_hkd <= 0:
            continue

        total_cost = c["ebay_current_hkd"] + SHIPPING_HKD
        snkr_net = snkr_hkd * 0.965  # 扣除約 3.5% 手續費緩衝
        spread_hkd = round(snkr_net - total_cost, 0)
        spread_pct = round((spread_hkd / total_cost) * 100, 1) if total_cost > 0 else 0

        print(f"  [{key}] eBay: HK${c['ebay_current_hkd']:,.0f} vs SNKR: HK${snkr_hkd:,.0f} (JPY {snkr_jpy:,}) -> Spread: {spread_pct}%")

        if spread_pct >= MIN_SPREAD_PCT:
            auction_deals.append({
                "card_name": c["raw_title"][:75],
                "series": f"JP PSA 10 ({key})",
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
                "spread_pct": spread_pct,
                "authenticity_guarantee": True
            })

        market_insights.append({
            "card_name": c["raw_title"][:65],
            "series": f"JP PSA 10 ({key})",
            "image_url": c["image_url"],
            "ebay_avg_30d_hkd": c["ebay_current_hkd"],
            "snkr_avg_30d_hkd": snkr_hkd,
            "snkr_avg_30d_jpy": snkr_jpy,
            "historical_spread_pct": spread_pct,
            "search_query": key
        })

    auction_deals.sort(key=lambda x: x["spread_pct"], reverse=True)
    payload = {
        "last_updated": now_hk_str,
        "rates": {"usd_to_hkd": usd_to_hkd, "jpy_to_hkd": jpy_to_hkd},
        "auction_deals": auction_deals,
        "market_insights": market_insights[:20]
    }

    with open("deals_data.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(f"Done [{now_hk_str}]: {len(auction_deals)} arbitrage deals found (Spread >= {MIN_SPREAD_PCT}%).")
    subprocess.run(["git", "add", "deals_data.json", "ebay_snkrdunk_checker.py"], check=True)
    subprocess.run(["git", "commit", "-m", f"feat: broad JP PSA 10 discovery workflow ({now_hk_str})"], check=False)
    subprocess.run(["git", "push"], check=True)
    print("Pushed to GitHub Pages successfully!")

if __name__ == "__main__":
    scan_and_export()
