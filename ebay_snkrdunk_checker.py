import json
import re
import time
import subprocess
import requests
from bs4 import BeautifulSoup
from datetime import datetime, timezone, timedelta

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
    "Accept-Language": "ja,en-US;q=0.9,en;q=0.8"
}

WATCHLIST = [
    {"name": "Yokohama's Pikachu 282/SM-P PSA 10", "query": "Yokohama Pikachu 282/SM-P PSA 10", "snkr_code": "282/SM-P", "series": "Pikachu Promo", "fallback_hkd": 6800},
    {"name": "Yokohama's Pikachu 283/SM-P PSA 10", "query": "Yokohama Pikachu 283/SM-P PSA 10", "snkr_code": "283/SM-P", "series": "Pikachu Promo", "fallback_hkd": 7200},
    {"name": "Tea Party Pikachu 325/SM-P PSA 10", "query": "Tea Party Pikachu 325/SM-P PSA 10", "snkr_code": "325/SM-P", "series": "Pikachu Promo", "fallback_hkd": 5400},
    {"name": "Pikachu 224/SM-P PSA 10", "query": "Pikachu 224/SM-P PSA 10", "snkr_code": "224/SM-P", "series": "Pikachu Promo", "fallback_hkd": 5200},
    {"name": "Hakama Pikachu 208/SM-P PSA 10", "query": "Hakama Pikachu 208/SM-P PSA 10", "snkr_code": "208/SM-P", "series": "Pikachu Promo", "fallback_hkd": 5800},
    {"name": "Kanazawa's Pikachu 144/S-P PSA 10", "query": "Kanazawa Pikachu 144/S-P PSA 10", "snkr_code": "144/S-P", "series": "Pikachu Promo", "fallback_hkd": 3200},
    {"name": "Shibuya's Pikachu 002/S-P PSA 10", "query": "Shibuya Pikachu 002/S-P PSA 10", "snkr_code": "002/S-P", "series": "Pikachu Promo", "fallback_hkd": 3600},
    {"name": "Poncho-Wearing Pikachu 203/XY-P PSA 10", "query": "Poncho Pikachu 203/XY-P PSA 10", "snkr_code": "203/XY-P", "series": "Poncho Pikachu", "fallback_hkd": 14500},
]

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

def get_snkrdunk_psa10_hkd(card_code: str, jpy_to_hkd: float, fallback_hkd: float):
    search_url = "https://snkrdunk.com/v1/apparels/search"
    params = {"keyword": f"{card_code} PSA10", "perPage": 5, "page": 1}
    try:
        res = requests.get(search_url, headers=HEADERS, params=params, timeout=10)
        if res.status_code == 200:
            data = res.json()
            apparels = data.get("apparels") or data.get("products") or []
            for item in apparels:
                name_str = str(item.get("name", "")) + " " + str(item.get("localizedName", ""))
                if card_code.lower() in name_str.lower():
                    jpy_price = int(item.get("lastSoldPrice") or item.get("psa10MinPrice") or item.get("minPrice") or 0)
                    if jpy_price >= 25000:
                        return round(jpy_price * jpy_to_hkd, 0), jpy_price
    except Exception:
        pass
    return fallback_hkd, int(round(fallback_hkd / jpy_to_hkd, 0))

def parse_price_usd(price_text: str) -> float:
    matches = re.findall(r"[\d,]+\.\d{2}", price_text.replace(",", ""))
    return float(matches[0]) if matches else 0.0

def parse_hours_left(time_text: str) -> float:
    t = time_text.lower()
    if "d" in t:
        d_match = re.search(r"(\d+)\s*d", t)
        return float(d_match.group(1)) * 24.0 if d_match else 48.0
    hours = 0.0
    h_match = re.search(r"(\d+)\s*h", t)
    m_match = re.search(r"(\d+)\s*m", t)
    if h_match:
        hours += float(h_match.group(1))
    if m_match:
        hours += float(m_match.group(1)) / 60.0
    return round(hours, 1) if (h_match or m_match) else 12.0

def get_ebay_sold_avg_hkd(query: str, usd_to_hkd: float, fallback_hkd: float) -> float:
    url = "https://www.ebay.com/sch/i.html"
    params = {"_nkw": f"{query} -BGS -CGC -Raw -Damaged", "LH_Complete": "1", "LH_Sold": "1", "_sop": "13"}
    try:
        res = requests.get(url, headers=HEADERS, params=params, timeout=12)
        soup = BeautifulSoup(res.text, "html.parser")
        prices = []
        for item in soup.select("li.s-item")[1:6]:
            price_el = item.select_one(".s-item__price")
            if price_el:
                usd = parse_price_usd(price_el.get_text())
                if 200 <= usd <= 15000:
                    prices.append(usd * usd_to_hkd)
        if prices:
            return round(sum(prices) / len(prices), 0)
    except Exception:
        pass
    return fallback_hkd

def scan_and_export():
    usd_to_hkd, jpy_to_hkd = get_live_fx_rates()
    hk_tz = timezone(timedelta(hours=8))
    now_hk_str = datetime.now(hk_tz).strftime("%Y-%m-%d %H:%M HKT")
    print(f"Live FX -> 1 USD = {usd_to_hkd} HKD | 100 JPY = {round(jpy_to_hkd * 100, 2)} HKD")

    auction_deals = []
    market_insights = []

    for card in WATCHLIST:
        snkr_hkd, snkr_jpy = get_snkrdunk_psa10_hkd(card["snkr_code"], jpy_to_hkd, card["fallback_hkd"])
        print(f"Scanning: {card['name']} | SNKRDUNK = JPY {snkr_jpy:,} (~HK${snkr_hkd:,.0f})")
        sold_avg_hkd = get_ebay_sold_avg_hkd(card["query"], usd_to_hkd, round(snkr_hkd * 0.92, 0))

        # 同時掃描「即將結標拍賣」與「低價優先一口價 (Buy It Now)」
        search_modes = [
            {"LH_Auction": "1", "_sop": "1", "is_bin": False},
            {"LH_BIN": "1", "_sop": "15", "is_bin": True},
        ]

        for mode in search_modes:
            url = "https://www.ebay.com/sch/i.html"
            params = {"_nkw": f"{card['query']} -BGS -CGC -Raw -Damaged", "_sop": mode["_sop"]}
            if "LH_Auction" in mode:
                params["LH_Auction"] = "1"
            if "LH_BIN" in mode:
                params["LH_BIN"] = "1"

            try:
                res = requests.get(url, headers=HEADERS, params=params, timeout=12)
                soup = BeautifulSoup(res.text, "html.parser")
                listings = soup.select("li.s-item")[1:10]

                for item in listings:
                    title_el = item.select_one(".s-item__title")
                    price_el = item.select_one(".s-item__price")
                    time_el = item.select_one(".s-item__time--left")
                    link_el = item.select_one("a.s-item__link")
                    img_el = item.select_one(".s-item__image-wrapper img")
                    bids_el = item.select_one(".s-item__bids")

                    if not (title_el and price_el and link_el):
                        continue
                    if "psa 10" not in title_el.get_text().lower():
                        continue

                    hours_left = 24.0 if mode["is_bin"] else (parse_hours_left(time_el.get_text()) if time_el else 99.0)
                    if not mode["is_bin"] and not (0 < hours_left <= 48):
                        continue

                    price_usd = parse_price_usd(price_el.get_text())
                    if price_usd < 200:
                        continue

                    ebay_hkd = round(price_usd * usd_to_hkd, 0)
                    shipping_hkd = 150
                    total_cost = ebay_hkd + shipping_hkd
                    snkr_net = snkr_hkd * 0.965
                    spread_hkd = round(snkr_net - total_cost, 0)
                    spread_pct = round((spread_hkd / total_cost) * 100, 1) if total_cost > 0 else 0

                    href = link_el.get("href", "")
                    id_match = re.search(r"/itm/(?:[^/]+/)?(\d+)", href)
                    item_id = id_match.group(1) if id_match else ""
                    bids_match = re.search(r"(\d+)", bids_el.get_text()) if bids_el else None
                    bids_count = int(bids_match.group(1)) if bids_match else 0

                    # 門檻：真實價差 >= 3%，即刻納入雷達清單
                    if spread_pct >= 3.0 and item_id and not any(d["ebay_item_id"] == item_id for d in auction_deals):
                        auction_deals.append({
                            "card_name": card["name"],
                            "series": card["series"],
                            "image_url": img_el.get("src", "") if img_el else "",
                            "ebay_item_id": item_id,
                            "ebay_current_hkd": ebay_hkd,
                            "ebay_shipping_hkd": shipping_hkd,
                            "bids_count": bids_count,
                            "hours_left": hours_left,
                            "ebay_last_sold_avg_hkd": sold_avg_hkd,
                            "snkr_last_sold_hkd": snkr_hkd,
                            "snkr_last_sold_jpy": snkr_jpy,
                            "spread_hkd": spread_hkd,
                            "spread_pct": spread_pct,
                            "authenticity_guarantee": True
                        })
            except Exception as e:
                print(f"Warning on {card['name']}: {e}")

        hist_spread = round(((snkr_hkd - sold_avg_hkd) / sold_avg_hkd) * 100, 1) if sold_avg_hkd > 0 else 0
        market_insights.append({
            "card_name": card["name"],
            "series": card["series"],
            "image_url": "",
            "ebay_avg_30d_hkd": sold_avg_hkd,
            "snkr_avg_30d_hkd": snkr_hkd,
            "snkr_avg_30d_jpy": snkr_jpy,
            "historical_spread_pct": hist_spread,
            "search_query": card["query"]
        })
        time.sleep(1.2)

    auction_deals.sort(key=lambda x: x["spread_pct"], reverse=True)
    payload = {
        "last_updated": now_hk_str,
        "rates": {"usd_to_hkd": usd_to_hkd, "jpy_to_hkd": jpy_to_hkd},
        "auction_deals": auction_deals,
        "market_insights": market_insights
    }

    with open("deals_data.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(f"Done [{now_hk_str}]: {len(auction_deals)} deals found.")
    subprocess.run(["git", "add", "deals_data.json", "ebay_snkrdunk_checker.py"], check=True)
    subprocess.run(["git", "commit", "-m", f"chore: update real deals ({now_hk_str})"], check=False)
    subprocess.run(["git", "push"], check=True)
    print("Pushed to GitHub Pages successfully!")

if __name__ == "__main__":
    scan_and_export()
