import os
import json
import re
import time
import base64
import html as html_lib
import urllib.parse
from datetime import datetime, timezone, timedelta
from curl_cffi import requests as cffi_req

# ================= 實戰套利參數區 =================
ENABLE_THREADS_AUTO_POST = False  # 暫停 Threads 自動出文；日後重啟改成 True 即可
MIN_SNKR_VALUE_HKD = 1500         # SNKRDUNK 最低掛盤價值門檻 (HK$1,500+)
MIN_EBAY_BID_HKD = 1200           # eBay 當前出價/一口價最低門檻 (HK$)
MAX_HOURS_LEFT = 24.0             # 拍賣剩餘時間窗口 (小時)
WATCHLIST_MAX_HOURS = 24.0        # 截標前快照追蹤窗口 (小時)，同步監察全部 24h 內截標拍賣
MIN_SPREAD_PCT = 8.0              # 網頁/Discord 套利訊號最低價差 (%)
MAX_BIN_SPREAD_PCT = 65.0         # 一口價異常價差熔斷上限 (%)
MIN_THREADS_SPREAD_PCT = 15.0     # Threads 公開出 Post 最低價差 (%)
MAX_THREADS_PER_RUN = 2           # 單次掃描最多自動出幾多篇 Threads Post
MAX_THREADS_PER_DAY = 2           # 每日（HKT 同一日）Threads 出文總上限
SHIPPING_HKD = 150                # eBay 無標示運費時嘅預設估算 (HK$)
EPN_CAMPAIGN_ID = "5339265301"
EPN_CUSTOM_ID = "slabradar"
SITE_URL = "https://ptcg-radar.pages.dev"
MAX_HISTORICAL_ITEMS = 30         # 第二區最多保留最近 30 張 eBay 歷史低水卡款
ALERT_TTL_SECONDS = 48 * 3600     # 48 小時防重複推播窗口（Discord & Threads 共用）
MAX_SNKR_LOOKUPS = 140            # 單次最多向 SNKRDUNK 查詢幾多組獨立卡號
THREADS_API_BASE = "https://graph.threads.net/v1.0"

KEYWORD_TO_CODE = {
    "tea party": "325/SM-P",
    "kyoto pikachu": "325/SM-P",
    "hakama": "208/SM-P",
    "kanazawa": "144/S-P",
    "shibuya": "002/S-P",
    "yokohama pikachu": "282/SM-P",
    "mario pikachu": "294/XY-P",
    "luigi pikachu": "296/XY-P",
    "moonbreon": "095/069",
    "extra battle lillie": "397/SM-P",
    "20th anniversary pikachu": "224/SM-P",
    "poncho wearing pikachu 203": "203/XY-P",
    "megatouhoku": "088/SM-P",
    "tohoku pikachu": "088/SM-P",
}

# 必須同時包含 "play" 字眼先對應 PLAY Promo，防止誤中普通卡包版
PLAY_PROMO_NAME_TO_CODE = {
    "articuno ex": "010/PLAY",
    "zapdos ex": "011/PLAY",
    "moltres ex": "012/PLAY",
    "espeon gold star": "024/PLAY",
    "umbreon gold star": "025/PLAY",
}

EN_TO_JP_NAME = {
    "pikachu": "ピカチュウ", "charizard": "リザードン", "umbreon": "ブラッキー",
    "espeon": "エーフィ", "sylveon": "ニンフィア", "glaceon": "グレイシア",
    "leafeon": "リーフィア", "vaporeon": "シャワーズ", "jolteon": "サンダース",
    "flareon": "ブースター", "eevee": "イーブイ", "giratina": "ギラティナ",
    "lugia": "ルギア", "rayquaza": "レックウザ", "gengar": "ゲンガー",
    "mewtwo": "ミュウツー", "mew": "ミュウ", "lillie": "リーリエ",
    "acerola": "アセロラ", "misty": "カスミ", "erika": "エリカ",
    "cynthia": "シロナ", "sabrina": "ナツメ", "blaine": "カツラ",
    "brock": "タケシ", "lt. surge": "マチス", "lt surge": "マチス",
    "koga": "キョウ", "marnie": "マリィ",
    "iono": "ナンジャモ", "lisia": "ルチア", "serena": "セレナ",
    "skyla": "フウロ", "bianca": "ベル", "sonia": "ソニア",
    "nessa": "ルリナ", "caitlin": "カトレア", "irida": "カイ",
    "guzma": "グズマ", "giovanni": "サカキ", "latias": "ラティアス",
    "latios": "ラティオス", "magikarp": "コイキング", "gyarados": "ギャラドス",
    "greninja": "ゲッコウガ", "dragonite": "カイリュー", "blastoise": "カメックス",
    "venusaur": "フシギバナ", "suicune": "スイクン", "entei": "エンテイ",
    "raikou": "ライコウ", "ho-oh": "ホウオウ", "arceus": "アルセウス",
    "dialga": "ディアルガ", "palkia": "パルキア", "mimikyu": "ミミッキュ",
    "snorlax": "カビゴン", "garchomp": "ガブリアス", "blaziken": "バシャーモ",
    "gardevoir": "サーナイト", "celebi": "セレビィ", "jirachi": "ジラーチ",
    "darkrai": "ダークライ", "cramorant": "ウッウ", "psyduck": "コダック",
    "rowlet": "モクロー", "tyranitar": "バンギラス", "scizor": "ハッサム",
    "lucario": "ルカリオ", "machamp": "カイリキー", "aerodactyl": "プテラ",
    "moltres": "ファイヤー", "zapdos": "サンダー", "articuno": "フリーザー",
    "alakazam": "フーディン", "kangaskhan": "ガルーラ", "slowbro": "ヤドラン",
    "slowpoke": "ヤドン", "gastly": "ゴース", "haunter": "ゴースト",
    "metagross": "メタグロス", "salamence": "ボーマンダ", "kyogre": "カイオーガ",
    "groudon": "グラードン", "deoxys": "デオキシス", "zekrom": "ゼクロム",
    "reshiram": "レシラム", "solgaleo": "ソルガレオ", "lunala": "ルナアーラ",
    "zeraora": "ゼラオラ", "zacian": "ザシアン", "zamazenta": "ザマゼンタ",
    "koraidon": "コライドン", "miraidon": "ミライドン", "milotic": "ミロカロス",
    "absol": "アブソル", "togepi": "トゲピー", "clefairy": "ピッピ",
    "lapras": "ラプラス", "arcanine": "ウインディ", "ninetales": "キュウコン",
    "starmie": "スターミー", "porygon": "ポリゴン", "ditto": "メタモン",
    "braixen": "テールナー", "piplup": "ポッチャマ", "blissey": "ハピナス",
    "kingdra": "キングドラ", "ampharos": "デンリュウ", "hoopa": "フーパ",
    "roaring moon": "トドロクツキ", "raging bolt": "タケルライコ", "hydreigon": "サザンドラ"
}

SORTED_EN_TO_JP = sorted(EN_TO_JP_NAME.items(), key=lambda x: len(x[0]), reverse=True)

OLD_BACK_SET_RE = re.compile(
    r"\b(?:gym\s*[12]?|challenge\s+from\s+the\s+darkness|leaders\s+stadium|"
    r"neo(?:\s+(?:genesis|discovery|revelation|destiny))?|"
    r"team\s+rocket|jungle|fossil|base\s+set|old\s+back|pmcg|199[6-9]|2000)\b",
    re.IGNORECASE,
)

SNKR_BUNDLE_BAN_RE = re.compile(
    r"(?:連番|まとめ|枚組|枚セット|オリパ|福袋)",
    re.IGNORECASE
)

SNKR_1ED_RE = re.compile(
    r"(?:^|[^A-Z0-9])(?:1ED|1ST\s*EDITION)(?:$|[^A-Z0-9])",
    re.IGNORECASE
)

# 攔截次級／非 PSA 評級公司及 AUTO 簽名分級（支援單獨出現、連數字如 TCC10/AUTO9、或斜線如 PGS/PSA）
NON_PSA_GRADER_PATTERN = re.compile(
    r"\b("
    r"bgs|beckett|cgc|csg|sgc|ars|ace|tag|pcg|pgs|tcc|gma|hga|mnt|ksa|ags|isa|deg|"
    r"aog|graad|egs|pca|cga|ccc|gsg|pgc|ap\s*grading|"
    r"auto|autograph|signed|"
    r"non[\s-]?psa|not\s+psa|like\s+psa|psa\?"
    r")(\s*[\d\.]+|/|\\|\b)",
    re.IGNORECASE,
)

EBAY_SOLD_PRICE_RE = re.compile(
    r"(?:Winning\s+bid|Sold\s+for)\s*:?\s*(US\s*\$|AU\s*\$|C\s*\$|HK\s*\$|GBP|£|EUR|€|\$)\s*([\d,]+(?:\.\d{1,2})?)",
    re.IGNORECASE,
)

EBAY_UNSOLD_RE = re.compile(
    r"(?:0\s+bids|Ended\s+without\s+a\s+winner|Reserve\s+not\s+met|was\s+ended\s+by\s+the\s+seller)",
    re.IGNORECASE,
)

JSON_LD_SCRIPT_RE = re.compile(
    r"<script[^>]*type=[\"']application/ld\+json[\"'][^>]*>(.*?)</script>",
    re.IGNORECASE | re.DOTALL,
)


def extract_clean_ebay_item_id(raw_id: str | None, raw_url: str | None = None) -> str:
    """從 eBay Browse API itemId（如 v1|377651849662|0）或 itemWebUrl 抽出純數字商品編號"""
    if raw_id:
        s_id = str(raw_id).strip()
        m_v1 = re.search(r"v1\|(\d{9,15})\|", s_id)
        if m_v1:
            return m_v1.group(1)
        if s_id.isdigit():
            return s_id
        m_num = re.search(r"\b(\d{10,15})\b", s_id)
        if m_num:
            return m_num.group(1)

    if raw_url:
        s_url = str(raw_url).strip()
        if not re.search(r"ebay\.[^/]+/p/", s_url, re.IGNORECASE):
            m_itm = re.search(r"/itm/(?:[^/?#]+\/)?(\d{9,15})", s_url)
            if m_itm:
                return m_itm.group(1)
            m_param = re.search(r"[?&]item=(\d{9,15})", s_url)
            if m_param:
                return m_param.group(1)

    return ""


def build_ebay_itm_url(item_id: str, raw_url: str | None = None, with_epn: bool = True) -> str:
    """強制產生標準 /itm/<id> 連結，避免落入 /p/ Catalog 產品目錄頁"""
    clean_id = extract_clean_ebay_item_id(item_id, raw_url)
    if clean_id and clean_id.isdigit():
        if with_epn:
            return (
                f"https://www.ebay.com/itm/{clean_id}"
                f"?mkcid=1&mkrid=711-53200-19255-0&siteid=0"
                f"&campid={EPN_CAMPAIGN_ID}&customid={EPN_CUSTOM_ID}&toolid=10001&mkevt=1"
            )
        return f"https://www.ebay.com/itm/{clean_id}"
    return (raw_url or "").strip()


def format_threads_sold_post(
    index_label: str,
    card_label: str,
    sold_hkd: int,
    sold_usd: float,
    snkr_hkd: int,
    edge_pct: float,
    edge_hkd: int,
    status_text: str,
) -> str:
    """按定稿格式產生 Threads 已結標紀錄貼文文字"""
    usd_str = f"{sold_usd:,.0f}" if float(sold_usd).is_integer() else f"{sold_usd:,.2f}"
    return (
        "幫你搵低水 PTCG！\n"
        f"✅ eBay 結標紀錄｜{index_label}\n"
        f"卡款：{card_label}\n"
        f"成交價：HK${int(sold_hkd):,}（US${usd_str}）\n"
        f"SNKR：HK${int(snkr_hkd):,}\n"
        f"價差：-{abs(float(edge_pct)):.0f}%（平 HK${abs(int(edge_hkd)):,}）\n"
        f"狀態：{status_text}"
    )


def get_live_fx_rates():
    fx_to_hkd = {
        "HKD": 1.0, "USD": 7.83, "JPY": 0.0491,
        "AUD": 5.10, "GBP": 9.95, "EUR": 8.25, "CAD": 5.55
    }
    try:
        res = cffi_req.get("https://open.er-api.com/v6/latest/USD", timeout=8)
        if res.status_code == 200:
            rates = res.json().get("rates", {})
            hkd_per_usd = float(rates.get("HKD", 7.83))
            fx_to_hkd["USD"] = round(hkd_per_usd, 4)
            for curr in ("JPY", "AUD", "GBP", "EUR", "CAD"):
                if rates.get(curr):
                    fx_to_hkd[curr] = round(hkd_per_usd / float(rates[curr]), 5)
    except Exception:
        pass
    return fx_to_hkd["USD"], fx_to_hkd["JPY"], fx_to_hkd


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


def _map_ebay_currency(symbol: str) -> str:
    s = re.sub(r"\s+", "", (symbol or "").upper())
    if s in ("US$", "$", "USD"):
        return "USD"
    if s in ("AU$", "AUD"):
        return "AUD"
    if s in ("C$", "CAD"):
        return "CAD"
    if s in ("HK$", "HKD"):
        return "HKD"
    if s in ("£", "GBP"):
        return "GBP"
    if s in ("€", "EUR"):
        return "EUR"
    return "USD"


def _extract_offer_from_json_ld_node(node):
    """遞迴搜尋 JSON-LD 物件內嘅 offers 價錢、貨幣與庫存狀態"""
    if isinstance(node, list):
        for item in node:
            found = _extract_offer_from_json_ld_node(item)
            if found:
                return found
        return None

    if not isinstance(node, dict):
        return None

    offers = node.get("offers")
    if isinstance(offers, list) and offers:
        offers = offers[0]
    if isinstance(offers, dict):
        raw_price = offers.get("price") or offers.get("lowPrice")
        raw_curr = offers.get("priceCurrency") or "USD"
        avail = str(offers.get("availability") or "")
        if raw_price is not None:
            try:
                val = float(str(raw_price).replace(",", ""))
                if val > 0:
                    return val, str(raw_curr).upper(), avail
            except ValueError:
                pass

    for v in node.values():
        if isinstance(v, (dict, list)):
            found = _extract_offer_from_json_ld_node(v)
            if found:
                return found
    return None


def _parse_json_ld_sold_price(raw_html: str, clean_text: str, fx_to_hkd: dict) -> float:
    """從 eBay 網頁內嵌 JSON-LD 抽取已結束拍賣價格（僅限確認已截標頁面）"""
    page_marked_ended = bool(
        re.search(r"(?:Winning\s+bid|Sold\s+for|Bidding\s+has\s+ended|This\s+listing\s+has\s+ended)", clean_text, re.IGNORECASE)
    )
    for match in JSON_LD_SCRIPT_RE.finditer(raw_html or ""):
        script_body = html_lib.unescape(match.group(1)).strip()
        if not script_body:
            continue
        try:
            data = json.loads(script_body)
        except Exception:
            continue

        offer = _extract_offer_from_json_ld_node(data)
        if not offer:
            continue

        price_val, curr, avail = offer
        avail_ended = any(k in avail.lower() for k in ("outofstock", "soldout", "discontinued"))
        if page_marked_ended or avail_ended:
            rate = fx_to_hkd.get(curr, fx_to_hkd.get("USD", 7.83))
            return round(price_val * rate, 0)

    return 0.0


def fetch_ebay_final_sold_price(token: str, session, item_id: str, marketplace_id: str, fx_to_hkd: dict, now_utc: datetime):
    """
    三層補抓已截標拍賣真實成交價：
    1) eBay Browse API getItem
    2) HTML 頁面 Winning bid / Sold for 文字
    3) HTML 內嵌 JSON-LD (application/ld+json)
    回傳 (final_bid_hkd, detail_status)
    """
    clean_id = extract_clean_ebay_item_id(item_id)
    mkt = marketplace_id or "EBAY_US"
    api_reason = "API_SKIPPED"

    # 第一層：eBay 官方 getItem API
    if token and clean_id:
        try:
            api_res = cffi_req.get(
                f"https://api.ebay.com/buy/browse/v1/item/v1|{clean_id}|0",
                headers={
                    "Authorization": f"Bearer {token}",
                    "X-EBAY-C-MARKETPLACE-ID": mkt
                },
                timeout=15
            )
            if api_res.status_code == 200:
                item_data = api_res.json()
                end_str = item_data.get("itemEndDate", "")
                ended_ok = True
                if end_str:
                    end_dt = datetime.fromisoformat(end_str.replace("Z", "+00:00"))
                    ended_ok = end_dt <= now_utc

                if not ended_ok:
                    return 0.0, "STILL_ACTIVE_IN_API"

                bid_count = int(item_data.get("bidCount", 0) or 0)
                if bid_count == 0:
                    return 0.0, "ENDED_UNSOLD (API: 0 bids)"

                p_obj = item_data.get("currentBidPrice") or item_data.get("price") or {}
                val = float(p_obj.get("value", 0) or 0)
                curr = (p_obj.get("currency") or "USD").upper()
                if val > 0:
                    rate = fx_to_hkd.get(curr, fx_to_hkd.get("USD", 7.83))
                    return round(val * rate, 0), f"SOLD (API_GET_ITEM, {bid_count} bids)"
                api_reason = "API_200_NO_PRICE"
            else:
                err_code = ""
                try:
                    errs = api_res.json().get("errors") or []
                    if errs:
                        err_code = f":{errs[0].get('errorId', '')}"
                except Exception:
                    pass
                api_reason = f"API_HTTP_{api_res.status_code}{err_code}"
        except Exception as e:
            api_reason = f"API_ERR:{type(e).__name__}"

    # 第二層 & 第三層：HTML 頁面 + JSON-LD
    url = build_ebay_itm_url(clean_id, with_epn=False)
    try:
        res = session.get(url, timeout=15)
        if res.status_code != 200:
            return 0.0, f"{api_reason} -> HTML_HTTP_{res.status_code}"

        raw_html = res.text or ""
        lower_html = raw_html.lower()
        if (
            "pardon our interruption" in lower_html
            or "splashui/challenge" in lower_html
            or "verify you are a human" in lower_html
        ):
            return 0.0, f"{api_reason} -> CAPTCHA_BLOCKED"

        clean_text = html_lib.unescape(re.sub(r"<[^>]+>", " ", raw_html))
        clean_text = re.sub(r"\s+", " ", clean_text)

        if EBAY_UNSOLD_RE.search(clean_text):
            return 0.0, f"{api_reason} -> ENDED_UNSOLD (HTML)"

        # 第二層：直接匹配 Winning bid / Sold for
        m = EBAY_SOLD_PRICE_RE.search(clean_text)
        if m:
            curr = _map_ebay_currency(m.group(1))
            val = float(m.group(2).replace(",", ""))
            rate = fx_to_hkd.get(curr, fx_to_hkd.get("USD", 7.83))
            return round(val * rate, 0), f"{api_reason} -> SOLD (HTML_TEXT)"

        # 第三層：JSON-LD 結構化資料解析
        json_ld_hkd = _parse_json_ld_sold_price(raw_html, clean_text, fx_to_hkd)
        if json_ld_hkd > 0:
            return json_ld_hkd, f"{api_reason} -> SOLD (JSON_LD)"

        title_m = re.search(r"<title[^>]*>(.*?)</title>", raw_html, re.IGNORECASE | re.DOTALL)
        page_title = re.sub(r"\s+", " ", html_lib.unescape(title_m.group(1))).strip()[:55] if title_m else "NO_TITLE"
        return 0.0, f"{api_reason} -> NO_PRICE_FOUND (title={page_title})"
    except Exception as e:
        return 0.0, f"{api_reason} -> HTML_ERR:{type(e).__name__}"


def extract_jp_name_hint(title: str) -> str:
    """從英文標題抽出對應日文寶可夢／訓練家名稱（若同時有訓練家與寶可夢如 Sabrina's Alakazam，優先取寶可夢名）"""
    t = title.lower()
    trainer_names = {"sabrina", "blaine", "brock", "lt. surge", "lt surge", "koga", "misty", "erika", "giovanni", "cynthia", "lillie", "acerola", "marnie", "iono"}
    pokemon_hit = ""
    trainer_hit = ""
    for en_name, jp_name in SORTED_EN_TO_JP:
        if re.search(rf"\b{re.escape(en_name)}\b", t):
            if en_name in trainer_names:
                if not trainer_hit:
                    trainer_hit = jp_name
            else:
                if not pokemon_hit:
                    pokemon_hit = jp_name
    return pokemon_hit or trainer_hit


def _match_play_promo_code(title: str) -> str:
    """僅當標題同時包含 'play' 與指定 PLAY Promo 角色全名時先回傳對應編號，防止誤中普通版"""
    t_lower = (title or "").lower()
    if not re.search(r"\bplay\b", t_lower):
        return ""
    for card_kw, mapped_code in PLAY_PROMO_NAME_TO_CODE.items():
        if re.search(rf"\b{re.escape(card_kw)}\b", t_lower):
            return mapped_code
    return ""


def is_japanese_psa10(title: str) -> bool:
    t = (title or "").lower()
    if not re.search(r"\bpsa\s*10\b", t):
        return False
    if NON_PSA_GRADER_PATTERN.search(t):
        return False
    banned = [
        "english", "chinese", "korean", "thai", "indonesian",
        "raw", "proxy", "custom",
        "reprint", "metal", "sticker", "empty", "box", "pack", "lot", "bundle", "set of",
        "one piece", "op0", "op1", "eb0", "prb0", "luffy", "boa hancock", "roronoa zoro",
        "yugioh", "yu-gi-oh", "weiss", "digimon", "dragon ball", "union arena", "lorcana"
    ]
    if any(w in t for w in banned):
        return False

    jp_markers = ["japanese", "japan", "jpn", "jp", "sm-p", "s-p", "sv-p", "xy-p", "bw-p", "m-p", "promo", "pmcg"]
    has_jp_promo = bool(re.search(r"\b\d{1,4}/(?:sm-p|s-p|sv-p|xy-p|bw-p|m-p|play)\b", t))
    has_jp_code = bool(re.search(r"\b\d{1,4}/(?:sm-p|s-p|sv-p|xy-p|bw-p|m-p|play|\d{2,3})\b", t))
    cleaned_hash = re.sub(r"\bpop\s*#?\d+\b", "", title or "", flags=re.IGNORECASE)
    has_hash_num = bool(re.search(r"(?:#|no\.?\s*)0*\d{1,3}\b", cleaned_hash, re.IGNORECASE))
    has_play_match = bool(_match_play_promo_code(title))

    if not (
        any(m in t for m in jp_markers)
        or has_jp_code
        or has_play_match
        or (has_hash_num and any(m in t for m in ("japanese", "japan", "jpn", "jp", "pmcg")))
        or any(re.search(rf"\b{re.escape(kw)}\b", t) for kw in KEYWORD_TO_CODE)
    ):
        return False

    is_pkmn = (
        "pokemon" in t
        or "p.m." in t
        or "pocket monsters" in t
        or has_jp_promo
        or has_play_match
        or bool(extract_jp_name_hint(title))
        or any(re.search(rf"\b{re.escape(kw)}\b", t) for kw in KEYWORD_TO_CODE)
    )
    return is_pkmn


def extract_strict_card_code(title: str) -> str:
    code_match = re.search(r"\b(\d{1,4}/(?:SM-P|S-P|SV-P|XY-P|BW-P|M-P|PLAY|\d{2,3}))\b", title, re.IGNORECASE)
    if code_match:
        return code_match.group(1).upper()

    t_lower = title.lower()
    for kw, mapped_code in KEYWORD_TO_CODE.items():
        if re.search(rf"\b{re.escape(kw)}\b", t_lower):
            return mapped_code

    play_code = _match_play_promo_code(title)
    if play_code:
        return play_code

    # 支援舊裏及單編號卡 #65 / #020 / No.65 -> NO.065 / NO.020（排除 POP 數字與 4 位數年份）
    cleaned_hash = re.sub(r"\bpop\s*#?\d+\b", "", title, flags=re.IGNORECASE)
    if OLD_BACK_SET_RE.search(cleaned_hash):
        no_m = re.search(r"(?:#|no\.?\s*)0*(\d{1,3})\b", cleaned_hash, re.IGNORECASE)
        if no_m:
            return f"NO.{no_m.group(1).zfill(3)}"

    hash_m = re.search(r"#\s*0*(\d{1,3})\b", cleaned_hash)
    if hash_m:
        return f"NO.{hash_m.group(1).zfill(3)}"

    return ""


def extract_variant_tag(title: str) -> str:
    t = title.upper()
    for tag in ("VSTAR", "VMAX", "GX"):
        if re.search(rf"\b{tag}\b", t):
            return tag
    return ""


def extract_edition_tag(title: str) -> str:
    """區分舊世代日版卡初版 (1ED) 與再販 (UNLI)，防止跨版本錯價"""
    t = title.lower()
    if re.search(r"\b(?:1st(?:\s*ed(?:ition)?)?|first\s+edition|1ed)\b", t):
        return "1ED"
    if re.search(r"\b(?:unlimited|unli)\b", t) or "再販" in t:
        return "UNLI"
    return ""


def _code_matches_text(search_key: str, text: str) -> bool:
    key_up = search_key.upper()
    text_up = text.upper()

    # NO.020 / NO.065 格式：同時匹配舊裏 No.065 與現代無分母標題如 020/072
    if key_up.startswith("NO."):
        num_str = key_up[3:].lstrip("0") or "0"
        padded_3 = num_str.zfill(3)
        if f"NO.{padded_3}" in text_up or f"NO.{num_str}" in text_up:
            return True
        if re.search(rf"\bNO\.?\s*0*{re.escape(num_str)}\b", text_up):
            return True
        if re.search(rf"\b0*{re.escape(num_str)}/\d{{2,3}}\b", text_up):
            return True
        return False

    if "/" not in search_key:
        return False
    if key_up in text_up:
        return True
    left, right = key_up.split("/", 1)
    if "-P" in right or right == "PLAY":
        left_clean = left.lstrip("0") or "0"
        if right in text_up and (left in text_up or re.search(rf"\b0*{re.escape(left_clean)}\b", text_up)):
            return True
    elif left.isdigit() and right.isdigit():
        padded = f"{left.zfill(3)}/{right.zfill(3)}"
        unpadded = f"{int(left)}/{int(right)}"
        if padded in text_up or unpadded in text_up:
            return True
    return False


def _variant_compatible(variant_tag: str, text: str) -> bool:
    text_up = text.upper()
    if variant_tag:
        return variant_tag in text_up
    for heavy_tag in ("VSTAR", "VMAX"):
        if heavy_tag in text_up:
            return False
    return True


def _edition_compatible(edition_tag: str, is_promo_or_no: bool, text: str) -> bool:
    """非 Promo/單編號卡嚴格隔離 1ED 初版與無 1ED（再販/現代卡）掛盤"""
    if is_promo_or_no:
        return True
    has_1ed = bool(SNKR_1ED_RE.search(text))
    if edition_tag == "1ED":
        return has_1ed
    return not has_1ed


def _parse_snkr_jp_search_html(html: str, search_key: str, jp_name_hint: str, variant_tag: str, edition_tag: str, jpy_to_hkd: float):
    blocks = re.split(r"<a\b", html)
    key_up = search_key.upper()
    is_promo = ("-P" in key_up) or key_up.endswith("/PLAY")
    is_no_code = key_up.startswith("NO.")
    exact_psa10_jpy = []
    promo_fallback_jpy = []

    for raw_b in blocks[1:]:
        end_idx = raw_b.find("</a>")
        chunk = raw_b[:end_idx] if end_idx != -1 else raw_b[:1200]
        if "¥" not in chunk and "&yen;" not in chunk:
            continue

        clean = html_lib.unescape(re.sub(r"<[^>]+>", " ", chunk))
        clean = re.sub(r"\s+", " ", clean).strip()

        if SNKR_BUNDLE_BAN_RE.search(clean):
            continue

        price_matches = re.findall(r"(?:¥|￥)\s*([\d,]{4,9})", clean)
        if not price_matches:
            continue
        if not re.search(r"PSA\s*10", clean, re.IGNORECASE):
            continue
        if re.search(r"PSA\s*[1-9]\b(?!0)", clean, re.IGNORECASE):
            continue
        if not _code_matches_text(search_key, clean):
            continue
        if not _variant_compatible(variant_tag, clean):
            continue
        if not _edition_compatible(edition_tag, (is_promo or is_no_code), clean):
            continue

        name_ok = bool(jp_name_hint and jp_name_hint in clean)
        if not is_promo and not name_ok:
            continue

        for pm in price_matches:
            p_jpy = int(pm.replace(",", ""))
            if not (3000 <= p_jpy <= 5000000):
                continue
            if name_ok:
                exact_psa10_jpy.append(p_jpy)
            elif is_promo:
                promo_fallback_jpy.append(p_jpy)

    chosen = exact_psa10_jpy if exact_psa10_jpy else (promo_fallback_jpy if is_promo else [])
    if chosen:
        ref_jpy = min(chosen)
        return round(ref_jpy * jpy_to_hkd, 0), ref_jpy

    return 0.0, 0


def get_snkrdunk_price(session, search_key: str, jp_name_hint: str, variant_tag: str, edition_tag: str, jpy_to_hkd: float):
    if not search_key:
        return 0.0, 0, ""

    key_up = search_key.upper()
    is_no_code = key_up.startswith("NO.")
    is_promo = ("-P" in key_up) or key_up.endswith("/PLAY")

    if not is_no_code and "/" not in search_key:
        return 0.0, 0, ""
    if (not is_promo) and (not jp_name_hint):
        return 0.0, 0, ""

    queries = []
    if is_no_code:
        num_part = search_key.split(".", 1)[1]
        padded_3 = num_part.zfill(3)
        norm_key = f"NO.{padded_3}"
        # 同時搜舊裏 No.065 與現代卡 020 + 日文名
        queries.append(f"No.{padded_3} {jp_name_hint}".strip())
        queries.append(f"{padded_3} {jp_name_hint}".strip())
        queries.append(f"No.{int(num_part)} {jp_name_hint}".strip())
    else:
        left, right = search_key.split("/", 1)
        norm_key = f"{left.zfill(3)}/{right.zfill(3)}" if (left.isdigit() and right.isdigit()) else search_key

        if jp_name_hint:
            queries.append(f"{norm_key} {jp_name_hint}")
            if not is_promo and edition_tag == "1ED":
                queries.append(f"{norm_key} {jp_name_hint} 1ED")
            elif not is_promo and edition_tag == "UNLI":
                queries.append(f"{norm_key} {jp_name_hint} 再販")
        queries.append(f"{norm_key}")

        if is_promo:
            q_promo = f"{right} {left} {jp_name_hint}".strip() if jp_name_hint else f"{right} {left}"
            queries.append(q_promo)

    for q_str in dict.fromkeys(queries):
        url = (
            f"https://snkrdunk.com/search?keywords={urllib.parse.quote(q_str)}"
            f"&brandIds=pokemon&itemConditions=psa_10&isSaleOnly=true"
        )
        try:
            res = session.get(url, timeout=15)
            if res.status_code == 200:
                hkd_p, jpy_p = _parse_snkr_jp_search_html(
                    res.text or "", norm_key, jp_name_hint, variant_tag, edition_tag, jpy_to_hkd
                )
                if hkd_p > 0:
                    return hkd_p, jpy_p, url
        except Exception:
            pass

    return 0.0, 0, ""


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
        epn_url = d.get("ebay_url") or build_ebay_itm_url(d["ebay_item_id"], with_epn=True)
        fallback_q = urllib.parse.quote(f"{d.get('search_key', '')}")
        snkr_url = d.get("snkr_url") or f"https://snkrdunk.com/en/search?keywords={fallback_q}&brandIds=pokemon&itemConditions=psa_10&isSaleOnly=true"
        total_cost = int(d["ebay_current_hkd"] + d["ebay_shipping_hkd"])
        is_bin = d.get("listing_type") == "BIN"
        type_label = "BUY IT NOW" if is_bin else (f"URGENT ({d['hours_left']}h)" if d["hours_left"] <= 2.0 else f"T-{d['hours_left']}h · {d['bids_count']} bids")
        seller_str = f"{d.get('seller_feedback_pct', '—')}% ({d.get('seller_feedback_score', 0)})"

        embed = {
            "title": f"[{'一口價' if is_bin else '拍賣'}] +{d['spread_pct']}% (+HK${int(d['spread_hkd']):,}) | {d['series']}",
            "description": f"**[{d['card_name']}]({epn_url})**\n[核對 SNKRDUNK 在售最低掛盤 ↗]({snkr_url})",
            "url": epn_url,
            "color": 3447003 if is_bin else 1096065,
            "fields": [
                {
                    "name": "eBay Price + Ship",
                    "value": f"HK${int(d['ebay_current_hkd']):,} (+HK${int(d['ebay_shipping_hkd']):,})\nTotal: **HK${total_cost:,}**",
                    "inline": True
                },
                {
                    "name": "SNKRDUNK Lowest Ask",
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
        f"🇯🇵 SNKRDUNK 最低掛盤：約 HK${snkr_hkd:,}\n"
        f"📉 估算價差：+{spread_pct}%\n\n"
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
                f"{SITE_URL}/?q={urllib.parse.quote(search_key, safe='/-.')}"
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


def fetch_ebay_listings(token: str, marketplace_id: str, currency: str, min_price: int, listing_type: str, query: str, limit: int = 200):
    api_headers = {
        "Authorization": f"Bearer {token}",
        "X-EBAY-C-MARKETPLACE-ID": marketplace_id
    }
    if listing_type == "AUCTION":
        params = {
            "q": query,
            "category_ids": "183454",
            "aspect_filter": "categoryId:183454,Professional Grader:{Professional Sports Authenticator (PSA)}",
            "filter": f"buyingOptions:{{AUCTION}},price:[{min_price}..],priceCurrency:{currency}",
            "sort": "endingSoonest",
            "limit": str(limit)
        }
    else:
        params = {
            "q": query,
            "category_ids": "183454",
            "aspect_filter": "categoryId:183454,Professional Grader:{Professional Sports Authenticator (PSA)}",
            "filter": f"buyingOptions:{{FIXED_PRICE}},price:[{min_price}..],priceCurrency:{currency}",
            "sort": "newlyListed",
            "limit": str(limit)
        }

    res = cffi_req.get(
        "https://api.ebay.com/buy/browse/v1/item_summary/search",
        headers=api_headers,
        params=params,
        timeout=20
    )
    res.raise_for_status()
    items = res.json().get("itemSummaries", [])
    for it in items:
        it["_marketplace_id"] = marketplace_id
    return items


def scan_and_export():
    hk_tz = timezone(timedelta(hours=8))
    now_hk_dt = datetime.now(hk_tz)
    now_hk_str = now_hk_dt.strftime("%Y-%m-%d %H:%M HKT")
    now_date_str = now_hk_dt.strftime("%Y-%m-%d")
    now_mmdd_str = now_hk_dt.strftime("%m/%d")
    now_ts = int(time.time())

    sample_deal = {
        "card_name": "[TEST] 2018 Pokemon Japanese Yokohama's Pikachu Promo 282/SM-P PSA 10",
        "series": "JP PSA 10 · 282/SM-P",
        "search_key": "282/SM-P",
        "ebay_url": build_ebay_itm_url("377651849662", with_epn=True),
        "snkr_url": "https://snkrdunk.com/search?keywords=282%2FSM-P%20%E3%83%94%E3%82%AB%E3%83%81%E3%83%A5%E3%82%A6&brandIds=pokemon&itemConditions=psa_10&isSaleOnly=true",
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
        "spread_hkd": 1320,
        "spread_pct": 23.9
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

    prev_watchlist = {}
    for raw_k, snap in (old_state.get("closing_watchlist") or {}).items():
        cid = extract_clean_ebay_item_id(snap.get("ebay_item_id") or raw_k, snap.get("ebay_url"))
        if cid:
            snap["ebay_item_id"] = cid
            snap["ebay_url"] = build_ebay_itm_url(cid, snap.get("ebay_url"), with_epn=True)
            prev_watchlist[cid] = snap

    historical_deals = []
    for h in old_state.get("historical_deals", []):
        if h.get("verified_sold") is True:
            cid = extract_clean_ebay_item_id(h.get("ebay_item_id"), h.get("ebay_url"))
            if cid:
                h["ebay_item_id"] = cid
                h["ebay_url"] = build_ebay_itm_url(cid, h.get("ebay_url"), with_epn=False)
            historical_deals.append(h)

    usd_to_hkd, jpy_to_hkd, fx_to_hkd = get_live_fx_rates()
    now_utc = datetime.now(timezone.utc)
    print(
        f"Live FX -> 1 USD = {usd_to_hkd} HKD | 100 JPY = {round(jpy_to_hkd * 100, 2)} HKD | "
        f"1 AUD = {round(fx_to_hkd['AUD'], 4)} HKD | 1 GBP = {round(fx_to_hkd['GBP'], 4)} HKD"
    )

    token = get_ebay_oauth_token(client_id, client_secret)
    min_usd = int(MIN_EBAY_BID_HKD / usd_to_hkd)
    min_aud = int(MIN_EBAY_BID_HKD / fx_to_hkd["AUD"])
    min_gbp = int(MIN_EBAY_BID_HKD / fx_to_hkd["GBP"])

    auction_summaries = fetch_ebay_listings(token, "EBAY_US", "USD", min_usd, "AUCTION", "pokemon (japanese,jpn,jp) psa 10", limit=200)
    bin_summaries = fetch_ebay_listings(token, "EBAY_US", "USD", min_usd, "BIN", "pokemon (japanese,jpn,jp) psa 10", limit=100)

    extra_sources = [
        ("EBAY_US (no-pokemon title)", "EBAY_US", "USD", min_usd, "AUCTION", "(japanese,jpn,jp) psa 10", 100),
        ("EBAY_AU (AU auctions)", "EBAY_AU", "AUD", min_aud, "AUCTION", "(japanese,jpn,jp) psa 10", 200),
        ("EBAY_AU (AU BIN)", "EBAY_AU", "AUD", min_aud, "BIN", "(japanese,jpn,jp) psa 10", 50),
        ("EBAY_GB (UK auctions)", "EBAY_GB", "GBP", min_gbp, "AUCTION", "pokemon (japanese,jpn,jp) psa 10", 150),
        ("EBAY_GB (UK BIN)", "EBAY_GB", "GBP", min_gbp, "BIN", "pokemon (japanese,jpn,jp) psa 10", 50),
    ]
    for label, mkt, curr, mp, ltype, q_str, lim in extra_sources:
        try:
            extra_items = fetch_ebay_listings(token, mkt, curr, mp, ltype, q_str, limit=lim)
            if ltype == "AUCTION":
                auction_summaries.extend(extra_items)
            else:
                bin_summaries.extend(extra_items)
            print(f"  + Extra fetch [{label}]: {len(extra_items)} items")
        except Exception as e:
            print(f"  ! Extra fetch [{label}] skipped: {e}")

    print(f"Step 1: Retrieved {len(auction_summaries)} auction entries + {len(bin_summaries)} Buy It Now entries (pre-dedupe).")

    candidates = []
    active_ids = set()
    seen_ids = set()
    skipped_no_code = 0

    for listing_type, items in [("AUCTION", auction_summaries), ("BIN", bin_summaries)]:
        for item in items:
            title = item.get("title", "")
            if not is_japanese_psa10(title):
                continue

            raw_id = item.get("itemId", "")
            raw_web_url = item.get("itemWebUrl", "")
            clean_id = extract_clean_ebay_item_id(raw_id, raw_web_url)
            if not clean_id or clean_id in seen_ids:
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
            p_data = price_obj or item.get("price") or {}
            bid_val = float(p_data.get("value", 0))
            bid_curr = p_data.get("currency", "USD").upper()
            rate_hkd = fx_to_hkd.get(bid_curr, usd_to_hkd)
            ebay_hkd = round(bid_val * rate_hkd, 0)
            if ebay_hkd < MIN_EBAY_BID_HKD:
                continue

            s_key = extract_strict_card_code(title)
            if not s_key:
                skipped_no_code += 1
                continue

            ship_opts = item.get("shippingOptions") or []
            ship_cost_obj = ship_opts[0].get("shippingCost", {}) if ship_opts else {}
            ship_val = float(ship_cost_obj.get("value", 0))
            ship_curr = ship_cost_obj.get("currency", bid_curr).upper()
            ship_hkd = round(ship_val * fx_to_hkd.get(ship_curr, rate_hkd), 0) if ship_val > 0 else SHIPPING_HKD

            img_url = (item.get("image") or {}).get("imageUrl", "")
            if img_url.startswith("http://"):
                img_url = img_url.replace("http://", "https://", 1)

            seller = item.get("seller") or {}
            fb_pct = float(seller.get("feedbackPercentage", 0) or 0)
            fb_score = int(seller.get("feedbackScore", 0) or 0)

            candidates.append({
                "raw_title": title,
                "search_key": s_key,
                "jp_name_hint": extract_jp_name_hint(title),
                "variant_tag": extract_variant_tag(title),
                "edition_tag": extract_edition_tag(title),
                "listing_type": listing_type,
                "marketplace_id": item.get("_marketplace_id", "EBAY_US"),
                "image_url": img_url,
                "ebay_item_id": clean_id,
                "ebay_url": build_ebay_itm_url(clean_id, raw_web_url, with_epn=True),
                "ebay_current_hkd": ebay_hkd,
                "ebay_shipping_hkd": ship_hkd,
                "bids_count": int(item.get("bidCount", 0)),
                "hours_left": hours_left,
                "seller_feedback_pct": fb_pct,
                "seller_feedback_score": fb_score
            })

    candidates.sort(key=lambda c: (
        c["ebay_item_id"] not in prev_watchlist,
        c["listing_type"] != "AUCTION",
        c["hours_left"] or 99.0
    ))
    print(f"Step 2: {len(candidates)} strict-coded candidates passed filters ({skipped_no_code} skipped without card code).")

    session = cffi_req.Session(impersonate="chrome124")
    auction_deals = []
    new_watchlist = {}
    snkr_cache = {}
    scored_preview = []

    # 三層補抓剛截標拍賣嘅真實成交價，並印出具體診斷原因
    existing_hist_ids = {extract_clean_ebay_item_id(h.get("ebay_item_id")) for h in historical_deals}
    for raw_watch_id, snap in prev_watchlist.items():
        clean_watch_id = extract_clean_ebay_item_id(snap.get("ebay_item_id") or raw_watch_id)
        if clean_watch_id and clean_watch_id not in active_ids and clean_watch_id not in existing_hist_ids:
            mkt_id = snap.get("marketplace_id", "EBAY_US")
            final_bid_hkd, detail_status = fetch_ebay_final_sold_price(
                token, session, clean_watch_id, mkt_id, fx_to_hkd, now_utc
            )
            time.sleep(0.5)
            if detail_status == "STILL_ACTIVE_IN_API":
                snap["ebay_item_id"] = clean_watch_id
                snap["ebay_url"] = build_ebay_itm_url(clean_watch_id, snap.get("ebay_url"), with_epn=True)
                new_watchlist[clean_watch_id] = snap
                continue

            if final_bid_hkd > 0 and "SOLD" in detail_status:
                ship_hkd = snap.get("ebay_shipping_hkd", SHIPPING_HKD)
                final_total_hkd = round(final_bid_hkd + ship_hkd, 0)
                snkr_hkd = snap.get("snkr_last_sold_hkd", 0)
                if snkr_hkd > final_total_hkd:
                    edge_hkd = round(snkr_hkd - final_total_hkd, 0)
                    edge_pct = round((edge_hkd / snkr_hkd) * 100, 1)
                    sold_usd = round(final_bid_hkd / usd_to_hkd, 2) if usd_to_hkd > 0 else 0.0
                    status_line = f"已於 {now_mmdd_str} 結標"
                    snap["ebay_item_id"] = clean_watch_id
                    snap["ebay_url"] = build_ebay_itm_url(clean_watch_id, snap.get("ebay_url"), with_epn=False)
                    snap["ebay_winning_bid_hkd"] = int(final_bid_hkd)
                    snap["ebay_winning_bid_usd"] = sold_usd
                    snap["ebay_last_sold_hkd"] = final_total_hkd
                    snap["edge_hkd"] = edge_hkd
                    snap["edge_pct"] = edge_pct
                    snap["closed_date"] = now_date_str
                    snap["verified_sold"] = True
                    snap["sold_source"] = detail_status
                    snap["threads_sold_post"] = format_threads_sold_post(
                        index_label=f"#{len(historical_deals) + 1:03d}",
                        card_label=f"{snap.get('card_name', '')} ({snap.get('search_key', '')}) PSA 10",
                        sold_hkd=int(final_bid_hkd),
                        sold_usd=sold_usd,
                        snkr_hkd=int(snkr_hkd),
                        edge_pct=edge_pct,
                        edge_hkd=int(edge_hkd),
                        status_text=status_line,
                    )
                    historical_deals.insert(0, snap)
                    existing_hist_ids.add(clean_watch_id)
                    print(
                        f"  ✓ Verified sold [{snap.get('search_key')}] ({detail_status}): "
                        f"bid HK${int(final_bid_hkd):,} (total HK${int(final_total_hkd):,}) vs SNKR HK${int(snkr_hkd):,} (-{edge_pct}%)"
                    )
                else:
                    print(
                        f"  ✗ Closed above SNKR [{snap.get('search_key')}] ({detail_status}): "
                        f"total HK${int(final_total_hkd):,} vs SNKR HK${int(snkr_hkd):,} (discarded)"
                    )
            else:
                print(f"  - Skipped closed item {clean_watch_id} ({snap.get('search_key')}): {detail_status}")

    for c in candidates:
        key = c["search_key"]
        key_up = key.upper()
        jp_hint = c["jp_name_hint"]
        v_tag = c["variant_tag"]
        ed_tag = c["edition_tag"]
        is_promo_or_no = ("-P" in key_up) or key_up.endswith("/PLAY") or key_up.startswith("NO.")
        eff_ed_tag = "" if is_promo_or_no else ed_tag
        cache_key = (key, jp_hint, v_tag, eff_ed_tag)

        if cache_key not in snkr_cache:
            if len(snkr_cache) >= MAX_SNKR_LOOKUPS:
                continue
            snkr_cache[cache_key] = get_snkrdunk_price(session, key, jp_hint, v_tag, eff_ed_tag, jpy_to_hkd)
            time.sleep(0.35)

        snkr_hkd, snkr_jpy, snkr_url = snkr_cache[cache_key]
        total_cost = c["ebay_current_hkd"] + c["ebay_shipping_hkd"]
        spread_hkd = round(snkr_hkd - total_cost, 0) if snkr_hkd > 0 else 0
        spread_pct = round((spread_hkd / total_cost) * 100, 1) if (snkr_hkd > 0 and total_cost > 0) else 0

        if snkr_hkd > 0:
            scored_preview.append((spread_pct, key, jp_hint, eff_ed_tag, c["listing_type"], total_cost, snkr_hkd, snkr_jpy))

        if c["listing_type"] == "AUCTION" and c["hours_left"] <= WATCHLIST_MAX_HOURS:
            if snkr_hkd >= MIN_SNKR_VALUE_HKD and snkr_hkd > total_cost:
                raw_diff_hkd = round(snkr_hkd - total_cost, 0)
                raw_diff_pct = round((raw_diff_hkd / snkr_hkd) * 100, 1)
                new_watchlist[c["ebay_item_id"]] = {
                    "card_name": c["raw_title"][:70],
                    "series": key,
                    "search_key": key,
                    "ebay_url": c["ebay_url"],
                    "snkr_url": snkr_url,
                    "marketplace_id": c["marketplace_id"],
                    "image_url": c["image_url"],
                    "ebay_item_id": c["ebay_item_id"],
                    "ebay_shipping_hkd": c["ebay_shipping_hkd"],
                    "ebay_last_sold_hkd": total_cost,
                    "snkr_last_sold_hkd": snkr_hkd,
                    "snkr_last_sold_jpy": snkr_jpy,
                    "edge_hkd": raw_diff_hkd,
                    "edge_pct": raw_diff_pct,
                    "closed_date": now_date_str
                }
            elif snkr_hkd == 0 and c["ebay_item_id"] in prev_watchlist:
                new_watchlist[c["ebay_item_id"]] = prev_watchlist[c["ebay_item_id"]]

        if c["listing_type"] == "BIN" and spread_pct > MAX_BIN_SPREAD_PCT:
            continue

        if snkr_hkd >= MIN_SNKR_VALUE_HKD and spread_pct >= MIN_SPREAD_PCT:
            series_str = f"JP PSA 10 · {key} · {eff_ed_tag}" if eff_ed_tag else f"JP PSA 10 · {key}"
            auction_deals.append({
                "card_name": c["raw_title"][:75],
                "series": series_str,
                "search_key": key,
                "ebay_url": c["ebay_url"],
                "snkr_url": snkr_url,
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
    print(f"Step 3: SNKRDUNK JP matched {snkr_hits}/{len(snkr_cache)} strict queries.")
    if scored_preview:
        scored_preview.sort(key=lambda x: x[0], reverse=True)
        print("Top 5 matched comps:")
        for sp, k, jh, ed, lt, tc, sk, sj in scored_preview[:5]:
            ed_disp = f" {ed}" if ed else ""
            print(f"  - [{lt}] {k}{ed_disp} ({jh}): eBay HK${int(tc):,} vs SNKR HK${int(sk):,} (¥{int(sj):,}) -> {sp:+.1f}%")

    auction_deals.sort(key=lambda x: x["spread_pct"], reverse=True)
    historical_deals = historical_deals[:MAX_HISTORICAL_ITEMS]

    new_deals_to_alert = [d for d in auction_deals if d["ebay_item_id"] not in alerted_history]
    send_discord_alerts(new_deals_to_alert, now_hk_str)
    for d in new_deals_to_alert:
        alerted_history[d["ebay_item_id"]] = now_ts

    if ENABLE_THREADS_AUTO_POST:
        today_posted_count = sum(
            1 for ts in threads_posted_history.values()
            if isinstance(ts, (int, float))
            and datetime.fromtimestamp(ts, tz=hk_tz).strftime("%Y-%m-%d") == now_date_str
        )
        remaining_threads_quota = max(0, MAX_THREADS_PER_DAY - today_posted_count)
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

    print(
        f"Done [{now_hk_str}]: {len(auction_deals)} active deals, "
        f"{len(historical_deals)} historical comps, {len(new_watchlist)} watching for close."
    )


if __name__ == "__main__":
    scan_and_export()
