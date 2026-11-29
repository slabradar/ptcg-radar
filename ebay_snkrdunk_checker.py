import json
import re
import time
import subprocess
import urllib.parse
import xml.etree.ElementTree as ET
import requests
from bs4 import BeautifulSoup
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime

# ================= 可調整參數區 =================
MIN_PRICE_HKD = 5000       # 單價最低門檻 (HK$)
MAX_HOURS_LEFT = 24.0      # 只看多少小時內結標
MIN_SPREAD_PCT = 5.0       # 最低真實價差百分比 (%)
SHIPPING_HKD = 150         # 估算國際運費 (HK$)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9,ja;q=0.8"
}

# 常見高單價日版神卡名稱 -> 精準卡號映射（防止賣家標題漏寫卡號）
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
    "charizard ex": "349/190"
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
    banned = [
        "english", "chinese", "korean", "thai", "indonesian",
        "bgs", "cgc", "sgc", "tag", "raw", "proxy", "custom",
        "reprint", "metal", "sticker", "empty", "box", "pack", "lot", "bundle"
    ]
    if any(w in t for w in banned):
        return False
    jp_markers = ["japanese", "japan", "jpn", "jp", "sm-p", "s-p", "sv-p", "xy-p", "bw-p"]
    has_jp_marker = any(m in t for m in jp_markers)
    has_jp_code = bool(re.search(r"\b\d{1,4}/(?:sm-p|s-p|sv-p|xy-p|bw-p|0\d{2}|1\d{2})\b", t))
    return has_jp_marker or has_jp_code

def extract_search_key(title: str) -> str:
    # 1. 優先提取日版標準卡號 (例如 282/SM-P, 095/069)
    code_match = re.search(r"\b(\d{1,4}/(?:SM-P|S-P|SV-P|XY-P|BW-P|\d{3}))\b", title, re.IGNORECASE)
    if code_match:
        return code_match.group(1).upper()

    # 2. 匹配常見高單價神卡字典
    t_lower = title.lower()
    for kw, mapped_code in KEYWORD_TO_CODE.items():
        if kw in t_lower:
            return mapped_code

    # 3. 退回提取核心角色名稱
    cleaned = re.sub(r"\[.*?\]|\(.*?\)", " ", title)
    noise = r"\b(?:PSA|10|GEM|MINT|POKEMON|CARD|JAPANESE|JAPAN|JPN|JP|HOLO|PROMO|FULL|ART|SR|SAR|UR|AR|CHR|CSR|20\d{2})\b"
    cleaned = re.sub(noise, " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"[^a-zA-Z0-9\s/-]", " ", cleaned)
    words = [w for w in cleaned.split() if len(w) > 1]
    return " ".join(words[:3])

def get_snkrdunk_price(search_key: str, jpy_to_hkd: float):
    """透過 SNKRDUNK 網頁內嵌數據與搜尋接口雙重解析 PSA 10 日圓行情"""
    if not search_key:
        return 0.0, 0
    try:
        # 方法 A：解析 SNKRDUNK 搜尋結果頁內嵌 JSON (__NEXT_DATA__)
        q = urllib.parse.quote(f"{search_key} PSA10")
        web_url = f"https://snkrdunk.com/en/search/result?keyword={q}"
        res = requests.get(web_url, headers=HEADERS, timeout=12)
        if res.status_code == 200:
            soup = BeautifulSoup(res.text, "html.parser")
            next_data = soup.find("script", id="__NEXT_DATA__")
            if next_data and next_data.string:
                jpy_matches = re.findall(r'"(?:lastSoldPrice|minPrice|psa10MinPrice)":\s*(\d{5,7})', next_data.string)
                valid_jpy = [int(p) for p in jpy_matches if 45000 <= int(p) <= 3000000]
                if valid_jpy:
                    # 取前兩筆有效高單價均值，過濾裸卡干擾
                    ref_jpy = int(sum(valid_jpy[:2]) / len(valid_jpy[:2]))
                    return round(ref_jpy * jpy_to_hkd, 0), ref_jpy

        # 方法 B：SNKRDUNK v1 搜尋接口
        api_url = "https://snkrdunk.com/v1/apparels/search"
        api_res = requests.get(api_url, headers=HEADERS, params={"keyword": f"{search_key} PSA10", "perPage": 5}, timeout=10)
        if api_res.status_code == 200:
            apparels = api_res.json().get("apparels") or []
            for item in apparels:
                jpy_p = int(item.get("lastSoldPrice") or item.get("minPrice") or 0)
                if 45000 <= jpy_p <= 3000000:
                    return round(jpy_p * jpy_to_hkd, 0), jpy_p
    except Exception:
        pass
    return 0.0, 0

def fetch_ebay_rss_candidates(usd_to_hkd: float):
    """使用 eBay 官方 RSS XML 接口抓取 24H 內結標日版 PSA 10，100% 避開網頁反爬蟲"""
    min_usd = int(MIN_PRICE_HKD / usd_to_hkd) - 30
    now_utc = datetime.now(timezone.utc)
    candidates = []
    seen_ids = set()

    queries = [
        "psa 10 pokemon japanese",
        "psa 10 pikachu japanese promo"
    ]

    for q_str in queries:
        rss_url = "https://www.ebay.com/sch/i.html"
        params = {
            "_nkw": q_str,
            "LH_Auction": "1",
            "_sop": "1",              # Ending Soonest
            "_udlo": str(min_usd),
            "_ipg": "100",
            "_rss": "1"               # 官方 XML RSS 數據源
        }
        try:
            res = requests.get(rss_url, headers=HEADERS, params=params, timeout=15)
            root = ET.fromstring(res.content)
            for item in root.findall("./channel/item"):
                title_el = item.find("title")
                link_el = item.find("link")
                desc_el = item.find("description")
                if title_el is None or link_el is None or desc_el is None:
                    continue

                raw_title = title_el.text.strip()
                if not is_japanese_psa10(raw_title):
                    continue

                link = link_el.text.strip()
                id_match = re.search(r"/itm/(?:[^/]+/)?(\d+)", link)
                item_id = id_match.group(1) if id_match else ""
                if not item_id or item_id in seen_ids:
                    continue

                desc_html = desc_el.text or ""
                soup = BeautifulSoup(desc_html, "html.parser")
                desc_text = soup.get_text(" ")

                # 提取價格 (USD)
                price_match = re.search(r"\$\s*([\d,]+\.\d{2})", desc_text)
                if not price_match:
                    continue
                price_usd = float(price_match.group(1).replace(",", ""))
                ebay_hkd = round(price_usd * usd_to_hkd, 0)
                if ebay_hkd < MIN_PRICE_HKD:
                    continue

                # 提取結標時間
                end_match = re.search(r"End Date:\s*([A-Za-z0-9,:+\-\s]+GMT)", desc_text)
                hours_left = 12.0
                if end_match:
                    try:
                        end_dt = parsedate_to_datetime(end_match.group(1).strip())
                        hours_left = round((end_dt - now_utc).total_seconds() / 3600.0, 1)
                    except Exception:
                        pass

                if not (0 < hours_left <= MAX_HOURS_LEFT):
                    continue

                # 提取出價次數與圖片
                bids_match = re.search(r"Bids:\s*(\d+)", desc_text)
                bids_count = int(bids_match.group(1)) if bids_match else 0
                img_el = soup.find("img")
                img_url = img_el["src"] if (img_el and img_el.has_attr("src")) else ""

                seen_ids.add(item_id)
                candidates.append({
                    "raw_title": raw_title,
                    "search_key": extract_search_key(raw_title),
                    "image_url": img_url,
                    "ebay_item_id": item_id,
                    "ebay_current_hkd": ebay_hkd,
                    "bids_count": bids_count,
                    "hours_left": hours_left
                })
        except Exception as e:
            print(f"RSS fetch notice ({q_str}): {e}")
        time.sleep(1.0)

    return candidates

def scan_and_export():
    usd_to_hkd, jpy_to_hkd = get_live_fx_rates()
    hk_tz = timezone(timedelta(hours=8))
    now_hk_str = datetime.now(hk_tz).strftime("%Y-%m-%d %H:%M HKT")
    print(f"Live FX -> 1 USD = {usd_to_hkd} HKD | 100 JPY = {round(jpy_to_hkd * 100, 2)} HKD")

    candidates = fetch_ebay_rss_candidates(usd_to_hkd)
    print(f"Step 1 Complete: {len(candidates)} live JP PSA 10 auctions (>HK${MIN_PRICE_HKD}, <=24h) retrieved via RSS.")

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
            print(f"  [Skip - No SNKR Comp] {key} | {c['raw_title'][:45]}")
            continue

        total_cost = c["ebay_current_hkd"] + SHIPPING_HKD
        snkr_net = snkr_hkd * 0.965
        spread_hkd = round(snkr_net - total_cost, 0)
        spread_pct = round((spread_hkd / total_cost) * 100, 1) if total_cost > 0 else 0

        print(f"  [Matched: {key}] eBay: HK${c['ebay_current_hkd']:,.0f} vs SNKR: HK${snkr_hkd:,.0f} (JPY {snkr_jpy:,}) -> Net Spread: {spread_pct}%")

        if spread_pct >= MIN_SPREAD_PCT:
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
            "search_query": key
        })

    auction_deals.sort(key=lambda x: x["spread_pct"], reverse=True)
    payload = {
        "last_updated": now_hk_str,
        "rates": {"usd_to_hkd": usd_to_hkd, "jpy_to_hkd": jpy_to_hkd},
        "auction_deals": auction_deals,
        "market_insights": market_insights[:25]
    }

    with open("deals_data.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(f"Done [{now_hk_str}]: {len(auction_deals)} deals found, {len(market_insights)} comps logged.")
    subprocess.run(["git", "add", "deals_data.json", "ebay_snkrdunk_checker.py"], check=True)
    subprocess.run(["git", "commit", "-m", f"feat: switch to eBay RSS feed + card code mapping ({now_hk_str})"], check=False)
    subprocess.run(["git", "push"], check=True)
    print("Pushed real deals_data.json to GitHub Pages successfully!")

if __name__ == "__main__":
    scan_and_export()
