import os
import json
import re
import time
import base64
import html as html_lib
import urllib.parse
from datetime import datetime, timezone, timedelta
from curl_cffi import requests as cffi_req
from price_snapshots import (
    build_snapshot_row,
    closing_fields_for_item,
    record_snapshots_safely,
)

# ================= 實戰套利參數區（高單價佣金優先 + SOLD/ASK 分開標示 + 自動翻頁版） =================
ENABLE_THREADS_AUTO_POST = False
# SNKR 參考價保留兩類並分開標示：SOLD = 最新已售價，ASK = 最低掛盤。
# ASK 只係掛盤參考，唔可以包裝成 Last Sold；前端/Discord/Threads 都要寫明類型。
ALLOW_SNKR_ASK_REFERENCE = True
ALLOW_SNKR_ASK_FALLBACK = ALLOW_SNKR_ASK_REFERENCE  # 向後兼容舊名
BANNED_EBAY_ITEM_IDS = {
    "287775485832",               # 假卡黑名單（Luigi Pikachu 296/XY-P）
    "960317362740",               # 可疑 BIN 人手拎起（2026-12-16 Lau 拍板）：
                                  # Pretend Team Skull Pikachu 013/SM-P PSA 10，
                                  # BIN US$8,500（市價約 US$12,600，平約 39%）、
                                  # 9 張存貨、賣家 feedback 約 85。Mapping 無錯，
                                  # 係 listing 本身可疑（釣魚/盜相/假 slab/唔出貨）。
                                  # BANNED 同時擋 candidate、watchlist、history。
    "377724940761",               # 疑似假 slab 人手拎走（2026-12-21 Lau 拍板）：
                                  # Charizard CD Promo No.006 PSA 10，
                                  # cert 88633078 label 數字字型同 PSA 官方
                                  # 掃描唔同（賣家相數字闊圓、官方窄直）；
                                  # 標題 *Read Description*、condition
                                  # Ungraded。拍賣 US$2,275、24 bids，
                                  # 2026-12-22 04:12 HKT 截標。
    "206773723609",               # 低 feedback 賣家人手拎走（2026-12-23 Lau 拍板）：
                                  # Umbreon VMAX 095/069 PSA 10，賣家
                                  # feedback 7／81.8%、0 出價、深折，
                                  # 同賣家另有 Poncho 同 cert 重複盤。
                                  # 2026-12-24 02:56 HKT 截標。
    "227680561345",               # variant 錯配人手拎走（2026-12-30 審計，
                                  # Lau 批准）：Gengar 094/165 SV2a 拍賣，
                                  # PSA label 無 MASTER BALL 字樣，
                                  # 配咗 Master Ball Mirror SNKR
                                  # apparels/128212 ¥167,800 SOLD 價。
    "820541299927",               # 同上 BIN：標題明寫 Monball Mirror、
                                  # label REVERSE HOLO，唔係 Master Ball，
                                  # 同樣配咗 apparels/128212 價。
    "920057271304",               # edition 錯配人手拎走（2027-01-02
                                  # 審計，Lau 批准）：Rayquaza 077/093
                                  # EBB BIN，PSA label 明寫 1ST ED.，
                                  # 標題無寫 edition，配咗 unlimited
                                  # SNKR apparels/408140 ¥258,000 ASK
                                  # 價顯示 8.06 折，實際貴過 1ED 市價。
    "128278024422",               # variant 未核實人手拎走（2026-12-31
                                  # 審計，Lau 批准）：Vaporeon 016/080
                                  # 1ED BIN，標題/label 無 Mirror 明示，
                                  # 配咗 Mirror 1ED apparels/558728
                                  # ¥138,000 SOLD 價（6.00 折不可信）。
}
MIN_SNKR_VALUE_HKD = 3000         # 最低 SNKRDUNK 市值門檻 (HK$)
MIN_EBAY_BID_HKD = 2500           # 提高 eBay 最低門檻，過濾低佣金平卡
HIGH_VALUE_PRIORITY_HKD = 7500    # 高單價專線門檻 (約 US$960，對應 SNKR ~HK$10,000+)
MAX_HOURS_LEFT = 24.0
WATCHLIST_MAX_HOURS = 24.0
MAX_EBAY_PAGES = 3                # eBay 拍賣自動翻頁上限（每頁最多 200 件，超過 24h 自動停）
# 統一折數定義：discount_pct = (SNKR 參考價 - eBay 連運費總成本) / SNKR 參考價 * 100
# 即「低過 SNKR 幾多 %」，同歷史 edge_pct、前端 offPct 一致。
# spread_pct 欄位保留舊名兼容，但數值改用呢個定義。
MIN_DISCOUNT_PCT = 8.0
MAX_BIN_DISCOUNT_PCT = 40.0
MAX_AUCTION_DISCOUNT_PCT = 45.0
# 可疑深折 BIN 組合閘（2026-12-16 Pretend Team Skull Pikachu 事件）：
# BIN 價係最終價，唔同拍賣現價會升返；高單價 BIN 平過 SNKR >=30%
# 本身已罕有，再加「多數量」或「低 feedback」就係釣魚/假 slab 典型
# pattern。唔淨收緊 MAX_BIN_DISCOUNT_PCT：35% 硬上限會連大賣家真
# 標錯價 35-40% 一齊殺，組合閘只擋 pattern 吻合嗰啲。
SUSPECT_BIN_MIN_DISCOUNT_PCT = 30.0
SUSPECT_BIN_MIN_EBAY_HKD = 7500      # 同 HIGH_VALUE_PRIORITY_HKD 一致
SUSPECT_BIN_MIN_QUANTITY = 3          # PSA 10 每張 cert 唯一，高價卡多數量本身可疑
SUSPECT_BIN_MAX_FEEDBACK_SCORE = 100  # feedback score 低過呢個當新/細賣家
MIN_THREADS_DISCOUNT_PCT = 15.0
MIN_SPREAD_PCT = MIN_DISCOUNT_PCT
MAX_BIN_SPREAD_PCT = MAX_BIN_DISCOUNT_PCT
MAX_AUCTION_SPREAD_PCT = MAX_AUCTION_DISCOUNT_PCT
MIN_THREADS_SPREAD_PCT = MIN_THREADS_DISCOUNT_PCT
MAX_THREADS_PER_RUN = 2
MAX_THREADS_PER_DAY = 2
SHIPPING_HKD = 150  # 運費未知時嘅估算值，必須配合 shipping_estimated/shipping_unknown 標示
EPN_ENABLED = True  # Reactivated 2026-12-30 at EPN Quality Team request for traffic validation.
EPN_CAMPAIGN_ID = "5339265301"
EPN_CUSTOM_ID = "slabradar"
SITE_URL = "https://slab-radar.com"
MAX_HISTORICAL_ITEMS = 300        # 放寬歷史上限至 300 單，方便日後統計低水常客
MAX_CLOSED_OUTCOMES = 1000       # 完整結標結果上限（包括高過參考價、未售出、核實失敗）
ALERT_TTL_SECONDS = 48 * 3600
MAX_SNKR_LOOKUPS = 500  # 2026-12-19: BIN 20k+ band 後 candidates 增加、cap 420 最新一輪 skipped 51；加到 500 睇 SNKR 有無 429 先再加
HIGH_VALUE_NOTIFY_HKD = 50000  # 2026-12-19 Lau 定：連運費 ≥HK$50,000 入選照上網站，Discord 標記通知人手 double check（唔 hold）
THREADS_API_BASE = "https://graph.threads.net/v1.0"

PROMO_SUFFIX_RE_STR = r"SM-P|S-P|SV-P|XY-P|BW-P|M-P|DPT-P|DP-P|ADV-P|PCG-P|L-P|P|PLAY|T"  # DPT-P 唔加會將「DPT-P PROMO #035」誤抽做 035/P

KEYWORD_TO_CODE = {
    "tea party": "325/SM-P",
    "kyoto pikachu": "325/SM-P",
    "hakama": "208/SM-P",
    "kanazawa": "144/S-P",
    "shibuya": "002/S-P",
    "yokohama pikachu": "282/SM-P",
    # Mario/Luigi 各有兩版（293/294、295/296），淨寫名分唔清邊版，
    # 舊 mapping 一律當全圖版會用錯價（294 約 293 嘅 3-4 倍）。
    # 只認寫明 full art 嘅標題；無寫版嘅 fail-closed 唔入，唔估。
    "mario pikachu full art": "294/XY-P",
    "luigi pikachu full art": "296/XY-P",
    "munch pikachu": "288/SM-P",
    "scream pikachu": "288/SM-P",
    "shiny rayquaza poncho": "231/XY-P",
    "moonbreon": "095/069",
    "extra battle lillie": "397/SM-P",
    "20th anniversary pikachu": "224/SM-P",
    "poncho wearing pikachu 203": "203/XY-P",
    "megatouhoku": "088/SM-P",
    "tohoku pikachu": "088/SM-P",
    "maiko-han pikachu": "221/XY-P",
    "maiko han pikachu": "221/XY-P",
    "cd promo charizard": "NO.006",
    "cd promo blastoise": "NO.009",
    "cd promo venusaur": "NO.003",
    "skytree rayquaza": "232/XY-P",
    "all nippon airways pikachu": "004/P",
    "ana pikachu 2001": "004/P",
}

# 2026-12-21 NO_CODE 熱門大卡（Lau 拍板第 1 批）：標題無卡號，
# 靠「卡名＋稀有度（＋系列）」鎖定單一款先 map，逐張已核 SNKR。
# - Mega Charizard X ex SAR：M2 110/080（apparels/704401）；
#   M2a 223/193 係 MA 唔係 SAR，SAR 字眼已可分辨。
# - Mega Gengar ex SAR：M2a 240/193（apparels/724996）；
#   M2a 230/193 係 MA，SAR 字眼已可分辨。
# - Lillie's Determination SAR：M1L 091/063（apparels/663637）；
#   M2a 175/193 係普通版無 SAR，SAR＋Mega Brave 鎖死。
# - Team Rocket's Mewtwo ex SAR 有兩版同係 SAR，唔可以裸名 map：
#   SV10 125/098（apparels/568902，PSA10 約 ¥92,000）同
#   M2a 237/193 重印（apparels/730958，PSA10 約 ¥19,000），
#   必須標題寫明系列先分版，冇寫 fail-closed。Destined Rivals 係
#   美版系列名，唔可以當日版 SV10 證據，唔放入規則。
# - Celebi & Venusaur GX Special Art：SM9 097/095 SR:SA
#   （apparels/127727）；普通 SR 係 096/095，所以必須寫明
#   Special Art／SA 先 map，裸 SR fail-closed。
HOT_CARD_RULES = [
    (re.compile(r"mega\s+charizard\s+x\s+ex\b.*\b(?:sar|special\s+art\s+rare)\b|\b(?:sar|special\s+art\s+rare)\b.*mega\s+charizard\s+x\s+ex\b", re.IGNORECASE), "110/080"),
    (re.compile(r"mega\s+gengar\s+ex\b.*\b(?:sar|special\s+art\s+rare)\b|\b(?:sar|special\s+art\s+rare)\b.*mega\s+gengar\s+ex\b", re.IGNORECASE), "240/193"),
    (re.compile(r"lillie(?:'s|’s)?\s+determination\b.*\bsar\b.*\bmega\s+brave\b|\bmega\s+brave\b.*lillie(?:'s|’s)?\s+determination\b.*\bsar\b", re.IGNORECASE), "091/063"),
    (re.compile(r"(?:team\s+)?rocket(?:'s|’s)?\s+mewtwo\s+ex\b.*\bsar\b.*\b(?:sv10|glory\s+of\s+team\s+rocket)\b|\b(?:sv10|glory\s+of\s+team\s+rocket)\b.*(?:team\s+)?rocket(?:'s|’s)?\s+mewtwo\s+ex\b.*\bsar\b", re.IGNORECASE), "125/098"),
    (re.compile(r"(?:team\s+)?rocket(?:'s|’s)?\s+mewtwo\s+ex\b.*\bsar\b.*\b(?:m2a|mega\s+dream)\b|\b(?:m2a|mega\s+dream)\b.*(?:team\s+)?rocket(?:'s|’s)?\s+mewtwo\s+ex\b.*\bsar\b", re.IGNORECASE), "237/193"),
    (re.compile(r"celebi\s*&\s*venusaur\s+gx\b.*\b(?:special\s+art|sa)\b|\b(?:special\s+art|sa)\b.*celebi\s*&\s*venusaur\s+gx\b", re.IGNORECASE), "097/095"),
]

# 多卡組合 reject（2026-12-21 NO_CODE 第 5 類）：一 listing 賣多張，
# SNKR 單卡價唔適用。唔好用裸 \bset\b（Base Set 等系列名會誤殺），
# 只擋 sequential/pair 同明確多卡 set 講法。
MULTI_CARD_RE = re.compile(
    r"\b(?:sequential|pair|\d+\s*-?\s*card\s+(?:promo\s+)?set|"
    r"(?:card|promo|complete|full)\s+set|(?<!base )set\s+\d{2,3}(?!/)\b|set\b[^0-9]*\d{2,3}\s+\d{2,3}|\d+set)\b",
    re.IGNORECASE,
)

PLAY_PROMO_NAME_TO_CODE = {
    "articuno ex": "010/PLAY",
    "zapdos ex": "011/PLAY",
    "moltres ex": "012/PLAY",
    "espeon gold star": "024/PLAY",
    "umbreon gold star": "025/PLAY",
}

SET_TO_DENOM = {
    # 熱門 set：標題只有 #xxx + set 名時補返分母（Pikachu/Charizard/
    # Umbreon/Mew 熱門款集中喺呢啲 set）。例：#095 Eevee Heroes -> 095/069
    # Moonbreon、#201 Pokemon Card 151 -> 201/165 Charizard SAR、
    # #134 Ruler of the Black Flame -> 134/108 Charizard SAR、
    # #217 Terastal Fest -> 217/187 Umbreon SAR、#212 VSTAR Universe
    # -> 212/172 Charizard VSTAR SAR、#347 Shiny Treasure -> 347/190 Mew SAR。
    "eevee heroes": "069",
    "pokemon card 151": "165",
    "ruler of the black flame": "108",
    "terastal fest": "187",
    "terastal festival": "187",
    "shiny treasure": "190",
    "vstar universe": "172",
    "star birth": "100",
    "fusion arts": "100",
    "super electric breaker": "106",
    "paradise dragona": "064",
    "inferno x": "080",
    "split earth": "088",
    "the town on no map": "092",
    "town on no map": "092",
    "wind from the sea": "087",
    "expedition": "128",
    "base expansion pack": "128",
    "mysterious mountains": "088",
    "mcdonald's": "018",
    "mcdonalds": "018",
    "mcdonald": "018",
    "gold sky silver ocean": "106",
    "reviving legends": "080",
    "advent of arceus": "090",
    "megalocannon": "076",
    "soulsilver collection": "070",
    "xy starter pack": "072",
    "theater limited vs": "018",
    "japanese vs": "141",
    "japanese web": "048",
    "holon research tower": "086",
    "clash at the summit": "080",
    "pokemon scramble": "016",
    "charizard half deck": "016",
}

EN_TO_JP_NAME = {
    "pikachu": "ピカチュウ", "charizard": "リザードン", "umbreon": "ブラッキー",
    # 熱門名變體：SNKR 標題用完整名，淨用物種名 substring 都配到，
    # 但完整名可以擋走同號唔同卡（例 Mario 293 vs 普通 Pikachu 同號段）。
    "mario pikachu": "マリオピカチュウ", "luigi pikachu": "ルイージピカチュウ",
    "ash's pikachu": "サトシのピカチュウ",
    "mega charizard x": "メガリザードンX", "mega charizard y": "メガリザードンY",
    "radiant charizard": "かがやくリザードン",
    "ancient mew": "古代ミュウ", "shining mew": "ひかるミュウ",
    "espeon": "エーフィ", "sylveon": "ニンフィア", "glaceon": "グレイシア",
    "leafeon": "リーフィア", "vaporeon": "シャワーズ", "jolteon": "サンダース",
    "flareon": "ブースター", "eevee": "イーブイ", "giratina": "ギラティナ",
    "lugia": "ルギア", "rayquaza": "レックウザ", "gengar": "ゲンガー",
    "mewtwo": "ミュウツー", "mew": "ミュウ", "lillie": "リーリエ",
    "acerola": "アセロラ", "misty": "カスミ", "erika": "エリカ",
    "cynthia": "シロナ", "sabrina": "ナツメ", "blaine": "カツラ",
    "brock": "タケシ", "lt. surge": "マチス", "lt surge": "マチス",
    "koga": "キョウ", "marnie": "マリィ",
    "iono": "ナンジャモ", "gardenia": "ナタネ", "mars": "マーズ", "cyrus": "アカギ", "candice": "スズナ", "volkner": "デンジ", "lisia": "ルチア", "serena": "セレナ",
    "skyla": "フウロ", "bianca": "ベル", "sonia": "ソニア",
    "nessa": "ルリナ", "caitlin": "カトレア", "irida": "カイ",
    "guzma": "グズマ", "giovanni": "サカキ", "latias": "ラティアス",
    "latios": "ラティオス", "magikarp": "コイキング", "gyarados": "ギャラドス",
    "greninja": "ゲッコウガ", "dragonite": "カイリュー", "blastoise": "カメックス",
    "venusaur": "フシギバナ", "charmander": "ヒトカゲ", "squirtle": "ゼニガメ",
    "bulbasaur": "フシギダネ", "suicune": "スイクン", "entei": "エンテイ",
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
    "starmie": "スターミー", "porygon-z": "ポリゴンZ", "porygon": "ポリゴン", "ditto": "メタモン",
    "braixen": "テールナー", "piplup": "ポッチャマ", "blissey": "ハピナス",
    "kingdra": "キングドラ", "ampharos": "デンリュウ", "hoopa": "フーパ",
    "roaring moon": "トドロクツキ", "raging bolt": "タケルライコ", "hydreigon": "サザンドラ",
    "vileplume": "ラフレシア", "regice": "レジアイス", "octillery": "オクタン",
    "weezing": "マタドガス", "magneton": "レアコイル", "exeggutor": "ナッシー",
    "arbok": "アーボック", "electrode": "マルマイン", "mudkip": "ミズゴロウ",
    "wartortle": "カメール", "dewgong": "ジュゴン",
    # 2026-12-15 NO_CODE 審計補：以下名之前無對照，#xxx tier1 直接擋走
    "growlithe": "ガーディ", "wigglytuff": "プクリン", "infernape": "ゴウカザル",
    "hitmonchan": "エビワラー", "sceptile": "ジュカイン", "shuppet": "カゲボウズ",
    "raichu": "ライチュウ", "feraligatr": "オーダイル", "krookodile": "ワルビアル",
    "torterra": "ドダイトス", "empoleon": "エンペルト", "bagon": "タツベイ",
    "wailord": "ホエルオー", "regigigas": "レジギガス", "honchkrow": "ドンカラス",
    "pichu": "ピチュー", "muk": "ベトベトン", "minun": "マイナン",
    "gliscor": "グライオン", "altaria": "チルタリス", "diancie": "ディアンシー",
    "lunatone": "ルナトーン", "azelf": "アグノム", "weedle": "ビードル",
    "sneasel": "ニューラ", "electivire": "エレキブル", "reuniclus": "ランクルス",
    "gallade": "エルレイド", "quilava": "マグマラシ", "typhlosion": "バクフーン",
    "shaymin": "シェイミ", "nidorino": "ニドリーノ", "porygon2": "ポリゴン2",
    "charmeleon": "リザード", "ivysaur": "フシギソウ", "pidgeot": "ピジョット",
    "nidoqueen": "ニドクイン", "nidoking": "ニドキング", "clefable": "ピクシー",
    "vulpix": "ロコン", "jigglypuff": "プリン", "golbat": "ゴルバット",
    "oddish": "ナゾノクサ", "diglett": "ディグダ", "meowth": "ニャース",
    "golduck": "ゴルダック", "primeape": "オコリザル", "growlithe ex": "ガーディ",
    # 2026-12-16 SNKR miss 修復補名表：無日文名對照會即刻 fail-closed 計 miss
    "dawn": "ヒカリ", "may": "ハルカ", "rosa": "メイ", "hilda": "トウコ",
    "korrina": "コルニ", "wally": "ミツル", "steven": "ダイゴ", "wallace": "ミクリ",
    "archie": "アオギリ", "maxie": "マツブサ", "lusamine": "ルザミーネ",
    "gladion": "グラジオ", "plumeria": "プルメリ", "olivia": "ライチ",
    "lana": "スイレン", "kiawe": "カキ", "mallow": "マオ", "illima": "イリマ",
    "dragapult": "ドラパルト", "toxtricity": "ストリンダー", "kabutops": "カブトプス",
    "omastar": "オムスター", "dragonair": "ハクリュー", "dratini": "ミニリュウ",
    "togetic": "トゲチック", "bellossom": "キレイハナ", "azumarill": "マリルリ",
    "sudowoodo": "ウソッキー", "politoed": "ニョロトノ", "quagsire": "ヌオー",
    "murkrow": "ヤミカラス", "misdreavus": "ムウマ", "wobbuffet": "ソーナンス",
    "steelix": "ハガネール", "heracross": "ヘラクロス", "ursaring": "リングマ",
    "houndoom": "ヘルガー",     "kingdra ex": "キングドラ", "porygon-z gx": "ポリゴンZ",
    # 2026-12-21 P1b NO_JP_NAME：支援者/物品卡無物種名，補日文卡名 alias。
    # 只補名表，配對仍要卡號+日文名核對，配唔到照 fail-closed。
    "switch": "ポケモンいれかえ", "moomoo milk": "モーモーミルク",
    "teammates": "なかまたち", "team mates": "なかまたち",
    "gym badge": "ジムバッジ", "rescue stretcher": "レスキューストレッチャー",
    "vs seeker": "バトルサーチャー", "judge": "ジャッジ",
    "professor's research": "博士の研究", "boss's orders": "ボスの指令",
    "marnie's pride": "マリィのプライド", "quick ball": "クイックボール",
    "ultra ball": "ハイパーボール", "rare candy": "ふしぎなアメ",
    "choice belt": "こだわりベルト", "air balloon": "ふうせん",
    "cape of toughness": "タフネスマント", "training court": "トレーニングコート",
    "faba": "ザオボー",
    "pokegear": "ポケギア", "pokégear": "ポケギア",
    "energy switch": "エネルギーつけかえ", "energy retrieval": "エネルギー回収",
    "super rod": "すごいつりざお", "ordinary rod": "ふつうのつりざお",
    "escape rope": "あなぬけのヒモ", "crushing hammer": "クラッシュハンマー",
    "enhanced hammer": "改造ハンマー", "field blower": "フィールドブロアー",
    "guzma": "グズマ", "acerola's premonition": "アセロラの予感",
}

# 2026-12-16 名表補齊：jp_names.json = PokéAPI 物種英日名全表（1,025 隻）
# + 手工訓練家表（185 個）。手寫 EN_TO_JP_NAME 優先（覆寫檔案值），
# 檔案唔存在/壞咗就退回手寫表，唔好令成輪 scan 死。
JP_NAMES_PATH = "jp_names.json"
TRAINER_EN_NAMES = {
    "dawn", "may", "rosa", "hilda", "korrina", "wally", "steven", "wallace",
    "archie", "maxie", "lusamine", "gladion", "plumeria", "olivia", "lana",
    "kiawe", "mallow", "illima", "sabrina", "blaine", "brock", "lt. surge",
    "lt surge", "koga", "misty", "erika", "giovanni", "cynthia", "lillie",
    "acerola", "marnie", "iono", "gardenia", "mars", "cyrus", "candice",
    "volkner", "lisia", "serena", "skyla", "bianca", "sonia", "nessa",
    "caitlin", "irida", "guzma",
}


def _load_jp_names_file() -> None:
    try:
        with open(JP_NAMES_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return
    for section in ("species", "trainers"):
        for en_name, jp_name in (data.get(section) or {}).items():
            EN_TO_JP_NAME.setdefault(str(en_name).lower(), jp_name)
            if section == "trainers":
                TRAINER_EN_NAMES.add(str(en_name).lower())


_load_jp_names_file()
SORTED_EN_TO_JP = sorted(EN_TO_JP_NAME.items(), key=lambda x: len(x[0]), reverse=True)
# 名表大咗（220 -> 1,400+），逐個名 regex 掃標題太慢：
# 一條 alternation regex 一次過搵齊，再按長度優先揀（同舊行為一致）。
_EN_NAME_RE = re.compile(
    r"\b(" + "|".join(re.escape(en) for en, _ in SORTED_EN_TO_JP) + r")\b"
)

OLD_BACK_SET_RE = re.compile(
    r"\b(?:gym\s*[12]?|challenge\s+from\s+the\s+darkness|leaders\s+stadium|"
    r"neo(?:\s+(?:genesis|discovery|revelation|destiny))?|premium\s+file|"
    r"cd\s+promo|corocoro|vending|southern\s+islands|game\s*boy|"
    r"team\s+rocket|rocket|jungle|fossil|base\s+set|basic|old\s+back|pmcg|199[6-9]|2000)\b",
    re.IGNORECASE,
)

MODERN_ERA_RE = re.compile(
    r"\b(?:201\d|202\d|sv\d*[a-z]?|sv-p|swsh|s\d+[a-z]?|sm\d+|xy\d*|151|yu\s+nagaba|star\s+birth|vstar|vmax|gx|ex)\b",
    re.IGNORECASE,
)

OLD_BACK_PREFIX_RULES = [
    (re.compile(r"\bdark\b", re.IGNORECASE), "わるい", "DARK"),
    (re.compile(r"\bshining\b", re.IGNORECASE), "ひかる", "SHINING"),
    (re.compile(r"\blight\b", re.IGNORECASE), "やさしい", "LIGHT"),
    (re.compile(r"\brocket(?:'s|’s)\b", re.IGNORECASE), "ロケット団の", "ROCKETS"),
    (re.compile(r"\bblaine(?:'s|’s)?\b", re.IGNORECASE), "カツラの", "BLAINE"),
    (re.compile(r"\bsabrina(?:'s|’s)?\b", re.IGNORECASE), "ナツメの", "SABRINA"),
    (re.compile(r"\berika(?:'s|’s)?\b", re.IGNORECASE), "エリカの", "ERIKA"),
    (re.compile(r"\bmisty(?:'s|’s)?\b", re.IGNORECASE), "カスミの", "MISTY"),
    (re.compile(r"\bbrock(?:'s|’s)?\b", re.IGNORECASE), "タケシの", "BROCK"),
    (re.compile(r"\blt\.?\s*surge(?:'s|’s)?\b", re.IGNORECASE), "マチスの", "SURGE"),
    (re.compile(r"\bkoga(?:'s|’s)?\b", re.IGNORECASE), "キョウの", "KOGA"),
    (re.compile(r"\bgiovanni(?:'s|’s)?\b", re.IGNORECASE), "サカキの", "GIOVANNI"),
]
ALL_OLD_BACK_JP_PREFIXES = tuple(r[1] for r in OLD_BACK_PREFIX_RULES)

OLD_BACK_SET_RULES = [
    (re.compile(r"\b(?:cd\s+promo|trade\s+please|pmcg-p)\b", re.IGNORECASE), "PMCG-P", "プロモ", "PMCG-P"),
    (re.compile(r"\b(?:premium\s+file\s*2|neo\s*2\s+promo|neop2)\b", re.IGNORECASE), "NEOP2", "プレミアムファイル2", "NEOP2"),
    (re.compile(r"\b(?:premium\s+file\s*3|neo\s*3\s+promo|neop3)\b", re.IGNORECASE), "NEOP3", "プレミアムファイル3", "NEOP3"),
    (re.compile(r"\b(?:premium\s+file(?:\s*1)?|neop1)\b", re.IGNORECASE), "NEOP1", "プレミアムファイル", "NEOP1"),
    (re.compile(r"\bcorocoro\b", re.IGNORECASE), "", "コロコロ", "COROCORO"),
    (re.compile(r"\bvending\b", re.IGNORECASE), "", "拡張シート", "VENDING"),
    (re.compile(r"\bsouthern\s+islands\b", re.IGNORECASE), "", "サザンアイランド", "SOUTHERN"),
    (re.compile(r"\b(?:game\s*boy|gb\s+promo)\b", re.IGNORECASE), "", "GB", "GB"),
    (re.compile(r"\b(?:challenge\s+from\s+the\s+darkness|gym\s*2|pmcg-g2)\b", re.IGNORECASE), "PMCG-G2", "", "PMCG-G2"),
    (re.compile(r"\b(?:leaders\s+stadium|gym\s*1|pmcg-g1)\b", re.IGNORECASE), "PMCG-G1", "", "PMCG-G1"),
    (re.compile(r"\b(?:neo\s+genesis|neo1)\b", re.IGNORECASE), "NEO1", "", "NEO1"),
    (re.compile(r"\b(?:neo\s+discovery|neo2)\b", re.IGNORECASE), "NEO2", "", "NEO2"),
    (re.compile(r"\b(?:neo\s+revelation|neo3)\b", re.IGNORECASE), "NEO3", "", "NEO3"),
    (re.compile(r"\b(?:neo\s+destiny|neo4)\b", re.IGNORECASE), "NEO4", "", "NEO4"),
    (re.compile(r"\b(?:team\s+rocket|pmcg4)\b", re.IGNORECASE), "PMCG4", "", "PMCG4"),
    (re.compile(r"\b(?:fossil|pmcg3)\b", re.IGNORECASE), "PMCG3", "", "PMCG3"),
    (re.compile(r"\b(?:jungle|pmcg2)\b", re.IGNORECASE), "PMCG2", "", "PMCG2"),
    (re.compile(r"\b(?:base\s+set|pmcg1|basic)\b", re.IGNORECASE), "PMCG1", "", "PMCG1"),
]

NO_RARITY_EN_RE = re.compile(r"\bno\s+(?:rarity|symbol)\b", re.IGNORECASE)
NO_RARITY_JP_RE = re.compile(r"(?:マークなし|初版)")

BANNED_TITLE_RE = re.compile(
    r"\b(?:english|chinese|korean|thai|indonesian|"
    r"raw|proxy|custom|reprint|metal|sticker|empty|"
    r"booster\s+box|sealed\s+box|empty\s+box|display\s+box|"
    r"booster\s+pack|sealed\s+pack|foil\s+pack|"
    r"lot|bundle|set\s+of|"
    r"one\s+piece|op0\d|op1\d|eb0\d|prb0\d|luffy|boa\s+hancock|roronoa\s+zoro|"
    r"yugioh|yu-gi-oh|weiss|digimon|dragon\s+ball|union\s+arena|lorcana)\b",
    re.IGNORECASE,
)

SNKR_NOISE_BAN_RE = re.compile(
    r"(?:連番|まとめ|枚組|枚セット|オリパ|福袋|空箱|未開封BOX|未開封ボックス|シュリンク|サプライ|"
    r"ケース割れ|ヒビ|傷あり|汚れ|凹み|訳あり|ジャンク|PSA\s*10\s*(?:候補|相当|狙い|級|ではあり|ではな)|素体|未鑑定)",
    re.IGNORECASE,
)
SNKR_SOLD_TEXT_RE = re.compile(
    r"(?:\bSOLD(?:\s*OUT)?\b|売り切れ|売却済|販売終了|取引完了|出品終了|成約済)",
    re.IGNORECASE,
)
SNKR_SOLD_HTML_RE = re.compile(
    r"(?:class|alt|aria-label|data-[a-z0-9_-]+)=[\"'][^\"']*(?<![a-z])(?:is[_-]?)?sold"
    r"(?:out|badge|label|icon|overlay|banner|mark|tag|item|status|card|[\s_\"'-])"
    r"|/sold(?:[_-]?out)?\.(?:svg|png|webp|jpg)",
    re.IGNORECASE,
)
SNKR_1ED_RE = re.compile(r"(?:^|[^A-Z0-9])(?:1ED|1ST\s*EDITION)(?:$|[^A-Z0-9])", re.IGNORECASE)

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
            m_itm = re.search(r"/itm/(?:[^/?#]+/)?(\d{9,15})", s_url)
            if m_itm:
                return m_itm.group(1)
            m_param = re.search(r"[?&]item=(\d{9,15})", s_url)
            if m_param:
                return m_param.group(1)
    return ""


def build_ebay_itm_url(item_id: str, raw_url: str | None = None, with_epn: bool = True) -> str:
    clean_id = extract_clean_ebay_item_id(item_id, raw_url)
    if clean_id and clean_id.isdigit():
        if with_epn and EPN_ENABLED:
            return (
                f"https://www.ebay.com/itm/{clean_id}"
                f"?mkcid=1&mkrid=711-53200-19255-0&siteid=0"
                f"&campid={EPN_CAMPAIGN_ID}&customid={EPN_CUSTOM_ID}&toolid=10001&mkevt=1"
            )
        return f"https://www.ebay.com/itm/{clean_id}?nordt=true&orig_cvip=true"
    raw = (raw_url or "").strip()
    if raw and not EPN_ENABLED:
        raw = re.sub(r"([?&])(?:mkcid|mkrid|siteid|campid|customid|toolid|mkevt)=[^&#]*&?", r"\1", raw)
        raw = raw.replace("?&", "?").rstrip("?&")
    return raw


def format_threads_sold_post(
    index_label: str, card_label: str, sold_hkd: int, sold_usd: float,
    snkr_hkd: int, edge_pct: float, edge_hkd: int, status_text: str,
) -> str:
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


def format_iso_with_tz(dt: datetime) -> str:
    """ISO 8601 連時區字串；naive datetime 當 UTC 處理，唔好輸出冇時區嘅時間。"""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat(timespec="seconds")


def parse_item_end_time(raw) -> datetime | None:
    """解析 eBay itemEndDate（ISO 8601）；攞唔到／格式唔啱就回傳 None，唔好作時間。"""
    if not raw or not isinstance(raw, str):
        return None
    try:
        parsed = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


# Task 3B §4.1 NO_CODE shadow 分類：只用嚟量度認唔出卡號嘅盤係咩形態，
# 唔參與入選判斷（入選照舊 strict -> Tier 1 -> 掉，fail-closed 不變）。
# Metadata 只存分類計數（＋價錢分桶計數），唔存原始 listing／標題／item id。
NO_CODE_CLASSES = (
    "BARE_NUMBER_NO_HASH",
    "HASH_NO_JP_NAME",
    "SET_NAME_ONLY",
    "NAME_ONLY",
    "MULTI_OR_SET",
    "OTHER",
)
# 價錢分桶跟現有門檻尺度：入選下限 HK$2,500、高價單卡 HK$10,000+。
# 用 lt_5000 而唔係 2500_4999，門檻將來改咗分桶名都唔會講大話。
NO_CODE_PRICE_BUCKETS = ("hkd_lt_5000", "hkd_5000_9999", "hkd_10000_plus")


def build_scan_metadata(
    *,
    generated_at: str,
    ebay_auction_summaries: int,
    ebay_bin_summaries: int,
    candidates: int,
    skipped_no_code: int,
    skipped_ambiguous_old_back: int,
    no_code_by_class: dict | None = None,
    no_code_price_buckets_by_class: dict | None = None,
    snkr_candidate_lookups: int,
    snkr_lookup_hits: int,
    snkr_skipped_over_cap: int,
    snkr_http_stats: dict,
    snkr_miss_reasons: dict | None = None,
    card_mapping_total: int = 0,
    card_mapping_new: int = 0,
    auction_deals: list,
    historical_deals: list,
    watchlist_count: int,
    closed_outcomes: list | None = None,
    fx_meta: dict,
) -> dict:
    """今輪掃描嘅可得數字。只記錄程式真係數到嘅嘢，數唔到嘅唔會出現喺度。"""
    # NO_CODE 分類計數正規化：固定六類＋三個價錢桶齊出（零都出），
    # 之後逐輪對數唔使處理缺 key；未知 class／bucket 一律唔入 metadata。
    raw_by_class = no_code_by_class if isinstance(no_code_by_class, dict) else {}
    raw_buckets = (
        no_code_price_buckets_by_class
        if isinstance(no_code_price_buckets_by_class, dict) else {}
    )
    return {
        "generated_at": generated_at,
        "ebay_auction_summaries": ebay_auction_summaries,
        "ebay_bin_summaries": ebay_bin_summaries,
        "candidates": candidates,
        "skipped_no_code": skipped_no_code,
        "no_code_by_class": {
            cls: int(raw_by_class.get(cls) or 0) for cls in NO_CODE_CLASSES
        },
        "no_code_price_buckets_by_class": {
            cls: {
                bucket: int((raw_buckets.get(cls) or {}).get(bucket) or 0)
                if isinstance(raw_buckets.get(cls), dict) else 0
                for bucket in NO_CODE_PRICE_BUCKETS
            }
            for cls in NO_CODE_CLASSES
        },
        "skipped_ambiguous_old_back": skipped_ambiguous_old_back,
        "snkr_candidate_lookups": snkr_candidate_lookups,
        "snkr_lookup_hits": snkr_lookup_hits,
        "snkr_lookup_misses": max(0, snkr_candidate_lookups - snkr_lookup_hits),
        "snkr_miss_reasons": dict(snkr_miss_reasons or {}),
        "card_mapping_total": card_mapping_total,
        "card_mapping_new_this_scan": card_mapping_new,
        "snkr_skipped_over_cap": snkr_skipped_over_cap,
        "snkr_lookup_cap": MAX_SNKR_LOOKUPS,
        "snkr_http_stats": dict(snkr_http_stats or {}),
        "active_deals": len(auction_deals),
        "active_sold": sum(1 for d in auction_deals if d.get("snkr_price_type") != "ASK"),
        "active_ask": sum(1 for d in auction_deals if d.get("snkr_price_type") == "ASK"),
        "active_auction": sum(1 for d in auction_deals if d.get("listing_type") != "BIN"),
        "active_bin": sum(1 for d in auction_deals if d.get("listing_type") == "BIN"),
        "historical_deals": len(historical_deals),
        "closed_outcomes": len(closed_outcomes or []),
        "closed_sold_below_ref": sum(1 for d in (closed_outcomes or []) if d.get("outcome") == "sold" and d.get("below_snkr_ref") is True),
        "closed_sold_at_or_above_ref": sum(1 for d in (closed_outcomes or []) if d.get("outcome") == "sold" and d.get("below_snkr_ref") is False),
        "closed_unsold": sum(1 for d in (closed_outcomes or []) if d.get("outcome") == "unsold"),
        "closed_verification_failed": sum(1 for d in (closed_outcomes or []) if d.get("outcome") == "verification_failed"),
        "watchlist_count": watchlist_count,
        "fx": dict(fx_meta or {}),
    }


def get_live_fx_rates_with_meta():
    fx_to_hkd = {
        "HKD": 1.0, "USD": 7.83, "JPY": 0.0491,
        "AUD": 5.10, "GBP": 9.95, "EUR": 8.25, "CAD": 5.55
    }
    fx_meta = {
        "source": "hardcoded_fallback",
        "is_fallback": True,
        "fetched_at": format_iso_with_tz(datetime.now(timezone.utc)),
        "usd_to_hkd": fx_to_hkd["USD"],
        "jpy_to_hkd": fx_to_hkd["JPY"],
    }
    try:
        res = cffi_req.get("https://open.er-api.com/v6/latest/USD", timeout=8)
        if res.status_code == 200:
            rates = res.json().get("rates", {})
            if rates.get("HKD") and rates.get("JPY"):
                hkd_per_usd = float(rates["HKD"])
                fx_to_hkd["USD"] = round(hkd_per_usd, 4)
                missing = []
                for curr in ("JPY", "AUD", "GBP", "EUR", "CAD"):
                    if rates.get(curr):
                        fx_to_hkd[curr] = round(hkd_per_usd / float(rates[curr]), 5)
                    else:
                        missing.append(curr)
                fx_meta.update({
                    "source": "open.er-api.com",
                    # 有貨幣攞唔到而用返硬編碼值，都要講明係部分 fallback。
                    "is_fallback": bool(missing),
                    "usd_to_hkd": fx_to_hkd["USD"],
                    "jpy_to_hkd": fx_to_hkd["JPY"],
                })
    except Exception:
        pass
    return fx_to_hkd["USD"], fx_to_hkd["JPY"], fx_to_hkd, fx_meta


def get_live_fx_rates():
    usd_to_hkd, jpy_to_hkd, fx_to_hkd, _fx_meta = get_live_fx_rates_with_meta()
    return usd_to_hkd, jpy_to_hkd, fx_to_hkd


def get_ebay_oauth_token(client_id: str, client_secret: str) -> str:
    b64_auth = base64.b64encode(f"{client_id}:{client_secret}".encode("utf-8")).decode("utf-8")
    res = cffi_req.post(
        "https://api.ebay.com/identity/v1/oauth2/token",
        headers={"Content-Type": "application/x-www-form-urlencoded", "Authorization": f"Basic {b64_auth}"},
        data={"grant_type": "client_credentials", "scope": "https://api.ebay.com/oauth/api_scope"},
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
    clean_id = extract_clean_ebay_item_id(item_id)
    mkt = marketplace_id or "EBAY_US"
    api_reason = "API_SKIPPED"

    if token and clean_id:
        try:
            api_res = cffi_req.get(
                f"https://api.ebay.com/buy/browse/v1/item/v1|{clean_id}|0",
                headers={"Authorization": f"Bearer {token}", "X-EBAY-C-MARKETPLACE-ID": mkt},
                timeout=15
            )
            if api_res.status_code == 200:
                item_data = api_res.json()
                end_str = item_data.get("itemEndDate", "")
                if end_str and datetime.fromisoformat(end_str.replace("Z", "+00:00")) > now_utc:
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

    url = build_ebay_itm_url(clean_id, with_epn=False)
    try:
        res = session.get(url, timeout=15)
        if res.status_code != 200:
            return 0.0, f"{api_reason} -> HTML_HTTP_{res.status_code}"

        raw_html = res.text or ""
        lower_html = raw_html.lower()
        if any(k in lower_html for k in ("pardon our interruption", "splashui/challenge", "verify you are a human")):
            return 0.0, f"{api_reason} -> CAPTCHA_BLOCKED"

        clean_text = re.sub(r"\s+", " ", html_lib.unescape(re.sub(r"<[^>]+>", " ", raw_html)))
        if EBAY_UNSOLD_RE.search(clean_text):
            return 0.0, f"{api_reason} -> ENDED_UNSOLD (HTML)"

        m = EBAY_SOLD_PRICE_RE.search(clean_text)
        if m:
            curr = _map_ebay_currency(m.group(1))
            val = float(m.group(2).replace(",", ""))
            rate = fx_to_hkd.get(curr, fx_to_hkd.get("USD", 7.83))
            return round(val * rate, 0), f"{api_reason} -> SOLD (HTML_TEXT)"

        json_ld_hkd = _parse_json_ld_sold_price(raw_html, clean_text, fx_to_hkd)
        if json_ld_hkd > 0:
            return json_ld_hkd, f"{api_reason} -> SOLD (JSON_LD)"

        title_m = re.search(r"<title[^>]*>(.*?)</title>", raw_html, re.IGNORECASE | re.DOTALL)
        page_title = re.sub(r"\s+", " ", html_lib.unescape(title_m.group(1))).strip()[:55] if title_m else "NO_TITLE"
        return 0.0, f"{api_reason} -> NO_PRICE_FOUND (title={page_title})"
    except Exception as e:
        return 0.0, f"{api_reason} -> HTML_ERR:{type(e).__name__}"


def extract_jp_name_hint(title: str) -> str:
    t = title.lower()
    found = set(_EN_NAME_RE.findall(t))
    pokemon_hit, trainer_hit = "", ""
    for en_name, jp_name in SORTED_EN_TO_JP:
        if en_name in found:
            if en_name in TRAINER_EN_NAMES:
                trainer_hit = trainer_hit or jp_name
            else:
                pokemon_hit = pokemon_hit or jp_name
            if pokemon_hit and trainer_hit:
                break
    return pokemon_hit or trainer_hit


def _match_play_promo_code(title: str) -> str:
    t_lower = (title or "").lower()
    if not re.search(r"\bplay\b", t_lower):
        return ""
    for card_kw, mapped_code in PLAY_PROMO_NAME_TO_CODE.items():
        if re.search(rf"\b{re.escape(card_kw)}\b", t_lower):
            return mapped_code
    return ""


def calc_discount_pct_raw(total_cost_hkd: float, snkr_ref_hkd: float) -> float:
    """未四捨五入折數，門檻比較專用。

    Latios #014 1ED（2026-12-16 審計）：總成本 HK$13,365 / SNKR
    HK$14,520，精確折數 7.95%，低過 8% 門檻；舊寫法先 round 到
    1 位小數變 8.0% 先同門檻比，唔夠平都入選。入選/異常上限/
    suspect 判斷一律用精確值，round 只留俾顯示。"""
    if not snkr_ref_hkd or snkr_ref_hkd <= 0 or total_cost_hkd is None:
        return 0.0
    return ((snkr_ref_hkd - total_cost_hkd) / snkr_ref_hkd) * 100


def calc_discount_pct(total_cost_hkd: float, snkr_ref_hkd: float) -> float:
    """統一折數（顯示用，round 1 位）：低過 SNKR 參考價幾多 %。
    總成本高過參考價時回傳負數。門檻比較唔好用呢個，用 raw 版。"""
    return round(calc_discount_pct_raw(total_cost_hkd, snkr_ref_hkd), 1)


def is_discount_within_cap(listing_type: str, discount_pct: float) -> bool:
    """異常折數上限：太誇張多數係錯配或拍賣現價未成熟，唔出訊號。"""
    cap = MAX_BIN_DISCOUNT_PCT if listing_type == "BIN" else MAX_AUCTION_DISCOUNT_PCT
    return discount_pct <= cap

# 已知賣家標題同相片唔一致嘅 item（2026-12-16 Cynthia/Gardenia 070/066）
KNOWN_MISMATCH_ITEM_IDS = {"820449317747"}

# 已知標題漏寫 edition、逐張審計確認真版嘅 item（item_id -> edition）。
# Charizard G LV.X 002/016（2026-12-16 審計）：標題無寫 1st Edition，
# edition_tag="" 預設 unlimited，配咗 SNKR 再販 product
# （apparels/93202，SOLD ¥600,000）；真卡係 1ED，真 product 係
# apparels/93201。Override 後 edition_tag="1ED"，_edition_compatible
# 只收 1ED tile，remap 返真卡真價，唔收起。其他 listing 標題無寫
# edition 仍然預設 unlimited，唔受影響。
KNOWN_EDITION_OVERRIDES = {
    "307324125548": "1ED",
    # 2026-12-16 11:27 scan 審計：同一病新 listing，圖係 1ED
    # （label 明寫 1ST ED + 卡面 stamp），標題無寫 edition，
    # 配咗再販 apparels/93202 ¥600,000；真 product apparels/93201。
    "117561546964": "1ED",
    # 2026-12-19/20 審計：Omastar δ 027/052 BIN，標題無寫 edition，
    # PSA label 明寫 HOLON PHANTOMS-1ST ED.，配咗再販 apparels/109363
    # SOLD ¥120,000；真 1ED product 係 apparels/109354（已核實）。
    "128226311647": "1ED",
    # 2026-12-21 審計：Machamp 045/080 ミラー，標題無寫 edition，
    # PSA label 明寫 CLASH/SUMMIT-1ST ED. + 卡面 1ED stamp，配咗
    # unlimited ミラー apparels/562459 SOLD ¥180,000；真ミラー 1ED
    # product 係 apparels/108834（已核實，當時無 PSA10 掛盤）。
    # 拍賣已於 2026-12-21 10:25 HKT 截標，override 主要防歷史
    # 紀錄升級時再配錯版。
    "307332176821": "1ED",
    # 2026-12-26 審計：Ditto 064/080 BIN，標題無寫 edition，
    # PSA label 明寫 CLASH/SUMMIT-1ST ED，配咗 unlimited
    # apparels/562531 SOLD ¥130,000；真 1ED product 係
    # apparels/562529（已核實）。盤已落架，override 防歷史再配錯。
    "900197633601": "1ED",
    # 2026-12-26 審計：Infernape 4 LV.X #004，標題無寫 edition，
    # PSA label 明寫 INFERNAPE HALF DK-1ST ED，配咗 unlimited
    # apparels/450124 ASK ¥160,000；真 1ED product 係
    # apparels/450123（已核實）。已截標，override 防歷史再配錯。
    "307339465336": "1ED",
}

# 標題無寫 edition 就分唔清 1ED/unlimited、兩版價差大嘅卡
# （search_key, 日文名）：edition_tag == "" 時 fail-closed，
# 唔再預設 unlimited 用錯版價；逐張審計確認後入上面 override 放行。
# Charizard G LV.X 002/016 已連續兩張賣家漏寫 1ED（見上），
# 預設 unlimited 喺呢張卡證明咗唔安全。標題/aspects 寫明
# 1st Edition 或 Unlimited 嘅 listing 唔受影響。
# Omastar δ 027/052（2026-12-19/20 審計）同病：PCG7 分 1ED
# （apparels/109354）/再販（apparels/109363）兩個 product，
# 賣家標題漏寫 edition 就預設再販、用錯版價同 link。
# Machamp 045/080 ミラー（2026-12-21 審計）同病：L3 分ミラー 1ED
# （apparels/108834）/ミラー unlimited（apparels/562459）兩個
# product，賣家標題漏寫 edition 就預設 unlimited、用錯版價同 link。
AMBIGUOUS_EDITION_KEYS = {
    ("002/016", "リザードン"),
    ("027/052", "オムスター"),
    ("045/080", "カイリキー"),
    # 2026-12-26 審計同病：L3 Ditto 分 1ED（562529）/unlimited
    # （562531，另有 Mirror 兩版），標題漏寫 edition 就配錯版。
    ("064/080", "メタモン"),
    # Pt Infernape Half Deck 分 1ED（450123）/unlimited（450124）；
    # search_key 有 #004 同 004/018 兩種寫法，兩 key 都封。
    ("#004", "ゴウカザル"),
    ("004/018", "ゴウカザル"),
    # 2027-01-02 審計同病：EBB Rayquaza 分 1ED/unlimited
    # （unlimited apparels/408140），標題漏寫 edition 就配錯版；
    # 標題無 BW/XY 標記時靠呢個 key 兜底。
    ("077/093", "レックウザ"),
}

# BW/XY 年代（2010-2016）日版擴充包普遍分 1ED/unlimited 雙版，
# SNKR 係兩個 product、價差可以好大（Rayquaza 077/093 unlimited
# 反而貴過 1ED，預設 unlimited 會誇大折數，唔係保守方向）。
# 標題有 BW/XY 系列標記、但無寫 edition 嘅非 promo 卡：
# fail-closed 唔入選，唔再預設 unlimited（2027-01-02 Lau 批准）。
# 標題/aspects 寫明 1st Edition 或 Unlimited 嘅唔受影響；
# BW-P/XY-P 等 promo 無 edition 之分，唔受影響（search_key 判斷）。
BW_XY_DUAL_EDITION_RE = re.compile(
    r"\b(?:bw[1-9][a-z]?|ebb|xy(?:[1-9]|1[01])[a-z]?|bw|xy)\b"
    r"|black\s*(?:&|and)\s*white|b\s*&\s*w|ex\s+battle\s+boost",
    re.IGNORECASE)


def is_bw_xy_edition_ambiguous(title: str, search_key: str,
                               edition_tag: str) -> bool:
    """BW/XY 雙版系列、edition 未知 -> True（fail-closed）。"""
    if edition_tag:
        return False
    key_up = (search_key or "").upper()
    if (("-P" in key_up) or key_up.endswith(("/PLAY", "/T", "/P"))
            or key_up.startswith("NO.")):
        return False
    if re.search(r"\bpromo\b", title or "", re.IGNORECASE):
        # tier-1 #xxx 寫法嘅 XY-P/BW-P promo（例 #280 XY Promo）：
        # search_key 無 -P 後綴，靠標題 promo 字豁免，promo 無 edition。
        return False
    return bool(BW_XY_DUAL_EDITION_RE.search(title or ""))

# 同號多 variant promo（2026-12-16 審計 4 張 FAIL 之二）：
# 卡號+卡名唔足以分辨，必須標題寫明 variant，先可以配對應
# SNKR product；標題無寫 variant 一律 fail-closed，唔估。
# 每個 variant：(tag, eBay 標題 regex, SNKR 必須出現字串 tuple,
#                SNKR 唔可以出現字串 tuple, SNKR 搜尋加字)
# - 001-003/T：2002 Trainers Magazine Vol.14 版 vs 2009 Expert Deck
#   「PROMO E」版同號（Flareon 001/T 配錯 Expert Deck ¥368,000）。
# - 064/XY-P Pikachu 四個 logo variant：McDonald's / Daiichi Pan
#   （ポケモンパン）/ Marumiya（丸美屋）/ 無 logo 黒いメガサーナイト
#   （Daiichi Pan 版配錯無 logo 版 ¥76,000；真 Daiichi 版
#   SNKR product 係「ポケモンパン」嗰個）。065/XY-P 同理兩版。
_T_PROMO_VARIANTS = (
    ("TRAINERS_MAG",
     r"trainers?\s*(?:magazine|mag\b|vol)|t\s+promo\s+vol|\b2002\b",
     ("トレーナーズ",), ("エキスパートデッキ", "PROMO E"), "トレーナーズマガジン"),
    ("EXPERT_DECK",
     r"expert\s+deck|leafia|metagross|\b2009\b",
     ("エキスパートデッキ",), ("トレーナーズ",), "エキスパートデッキ"),
)
_XY_P_LOGO_VARIANTS = (
    ("DAIICHI_PAN",
     r"daiichi|pok[eé]mon\s+(?:pan|bread)",
     ("ポケモンパン",), ("マクドナルド", "丸美屋", "黒いメガサーナイト"), "ポケモンパン"),
    ("MCDONALDS",
     r"mcdonald",
     ("マクドナルド",), ("ポケモンパン", "丸美屋", "黒いメガサーナイト"), "マクドナルド"),
    ("MARUMIYA",
     r"marumiya",
     ("丸美屋",), ("ポケモンパン", "マクドナルド", "黒いメガサーナイト"), "丸美屋"),
    ("NO_LOGO_GARDEVOIR",
     r"black\s+mega\s+gardevoir|no\s+logo|heated\s+battle|get\s+ready\s+for",
     ("黒いメガサーナイト",), ("ポケモンパン", "マクドナルド", "丸美屋"), "黒いメガサーナイト"),
)
# Arceus LV.X 011/017（2026-12-20 審計）：同一卡號+卡名有兩個
# Pt 構築 deck 版，SNKR 分兩個 product——草&炎 apparels/927950
# （PSA10 最低 ASK ¥400,000）同雷&超 apparels/927951（SOLD
# ¥218,000）。之前無 variant 分辨，兩版 tile 混埋同一個價池，
# Grass & Fire 真卡配咗雷&超價同 link（8.86 折，實際約 4.83 折）。
# 呢張唔係 promo，所以 key 用 (卡號, 日文名)，唔好誤傷其他
# 011/017 卡；標題無寫 deck 名一律 fail-closed，唔估。
_ARCEUS_DECK_VARIANTS = (
    ("GRASS_FIRE",
     r"grass\s*(?:&|and)\s*fire|草\s*&\s*炎",
     ("草&炎",), ("雷&超",), "草&炎"),
    ("LIGHTNING_PSYCHIC",
     r"lightning\s*(?:&|and)\s*psychic|雷\s*&\s*超",
     ("雷&超",), ("草&炎",), "雷&超"),
)
# Gengar 094/165 SV2a（2026-12-30 審計）：同號三個 variant，
# SNKR 分三個 product——普通版／Monster Ball Mirror
# （モンスターボールミラー）／Master Ball Mirror
# （マスターボールミラー，apparels/128212，SOLD ¥167,800）。
# 之前無 variant 分辨，普通／Monball 兩盤都配咗 Master Ball
# 價，折數嚴重低估。標題必須寫明邊版先配對應 product；
# 無寫（包括淨寫 Reverse Holo，Monster/Master 都係）一律
# fail-closed，唔估。key 用 (卡號, 日文名)，唔誤傷同號其他卡。
# 正常 Master Ball 盤標題寫明 Master Ball 照常入選；
# 普通/Monster 版寫明亦照配返自己 product（價多數低過
# 入選門檻，屬正常篩走，唔係誤殺）。
# 次序刻意 MASTER_BALL 放最後：標題寫「Monball (not Master
# Ball)」唔可以俾 master 字眼搶先誤判貴版；調轉 Master 盤
# 寫「not Monster」只會配平版價、保守漏選，唔會誇大折數。
_GENGAR_151_VARIANTS = (
    ("MONSTER_BALL",
     r"monster\s*ball|monball|モンスターボール",
     ("モンスターボール",), ("マスターボール",), "モンスターボールミラー"),
    ("NORMAL",
     r"non[-\s]?holo|regular|base\s+(?:card|version)|通常|ノーマル",
     ("ゲンガー",), ("マスターボール", "モンスターボール", "ミラー"), ""),
    ("MASTER_BALL",
     r"master\s*ball|マスターボール",
     ("マスターボール",), ("モンスターボール",), "マスターボールミラー"),
)
# Vaporeon 016/080 L2（2026-12-31 審計）：同號分 Mirror
# （ミラー，apparels/558728，1ED SOLD ¥138,000）同普通版，
# 再乘 1ED/unlimited 共四個 product，Mirror 同普通版 PSA10
# 價差約 2.5 倍。BIN 128278024422 標題/label 都無 Mirror
# 明示就配咗 Mirror 價，6.00 折不可信。標題必須寫明
# Mirror/Reverse Holo 先配ミラー tile；寫明普通版先配無
# ミラー tile；無寫一律 fail-closed，唔估（同 Gengar 做法）。
# 次序 NORMAL 放先：「Non-Mirror」唔可以俾 mirror 字眼搶先。
_VAPOREON_L2_VARIANTS = (
    ("NORMAL",
     r"non[-\s]?(?:holo|mirror)|regular|base\s+(?:card|version)|通常|ノーマル",
     ("シャワーズ",), ("ミラー",), ""),
    ("MIRROR",
     r"mirror|reverse\s*holo|rev\.?\s*holo|ミラー|リバース",
     ("ミラー",), (), "ミラー"),
)
AMBIGUOUS_PROMO_VARIANTS = {
    ("016/080", "シャワーズ"): _VAPOREON_L2_VARIANTS,
    ("094/165", "ゲンガー"): _GENGAR_151_VARIANTS,
    "001/T": _T_PROMO_VARIANTS,
    "002/T": _T_PROMO_VARIANTS,
    "003/T": _T_PROMO_VARIANTS,
    "064/XY-P": _XY_P_LOGO_VARIANTS,
    # 065/XY-P Hawlucha 得 McDonald's / Daiichi Pan 兩版
    "065/XY-P": _XY_P_LOGO_VARIANTS[:2],
    ("011/017", "アルセウス"): _ARCEUS_DECK_VARIANTS,
}


def _ambiguous_variants(search_key: str, jp_name_hint: str = ""):
    """同號多 variant 表查詢：promo 用卡號做 key，非 promo 同號
    多版卡（Arceus deck）用 (卡號, 日文名)，避免誤傷同號其他卡。"""
    key_up = (search_key or "").upper()
    return (AMBIGUOUS_PROMO_VARIANTS.get((key_up, jp_name_hint or ""))
            or AMBIGUOUS_PROMO_VARIANTS.get(key_up))

# SNKR 外語版 product：SlabRadar 只做日版，SNKR tile 寫明外語版
# 一律唔收。Mew ex 003/SV-P 係簡體中文限定（1,510 張、無日版），
# eBay 標題寫 JPN，SNKR 唯一 product 係【中国語版】，之前照配
# ¥6,800,000 入 JP list（2026-12-16 審計）。
SNKR_NON_JP_RE = re.compile(
    r"(?:中国語版|英語版|韓国語版|繁体字版|簡体字版|\[(?:CN|EN|KR)\])"
)


def extract_promo_variant_tag(title: str, search_key: str,
                              jp_name_hint: str = "") -> str:
    """同號多 variant：由 eBay 標題抽 variant tag，抽唔到回 ""。

    唔喺 AMBIGUOUS_PROMO_VARIANTS 嘅卡回 ""（唔需要分辨）。
    喺表入面但標題無寫 variant 都回 ""，caller 會 fail-closed。
    """
    variants = _ambiguous_variants(search_key, jp_name_hint)
    if not variants:
        return ""
    t = (title or "").lower()
    for tag, title_re, _req, _forbid, _q in variants:
        if re.search(title_re, t):
            return tag
    return ""


def _promo_variant_compatible(search_key: str, promo_variant_tag: str,
                              text: str, jp_name_hint: str = "") -> bool:
    """SNKR tile 必須係標題寫明嗰個 variant：必須字串出現、
    其他 variant 嘅標記唔可以出現。"""
    variants = _ambiguous_variants(search_key, jp_name_hint)
    if not variants:
        return True
    for tag, _title_re, required, forbidden, _q in variants:
        if tag == promo_variant_tag:
            return (any(r in text for r in required)
                    and not any(f in text for f in forbidden))
    return False


def _promo_variant_query_word(search_key: str, promo_variant_tag: str,
                              jp_name_hint: str = "") -> str:
    for tag, _title_re, _req, _forbid, query_word in \
            (_ambiguous_variants(search_key, jp_name_hint) or ()):
        if tag == promo_variant_tag:
            return query_word
    return ""

# 通用 Mirror tile 守衛（2026-12-31 審計，Vaporeon 同病擴大）：
# SNKR tile 寫明ミラー/リバースホロ（Mirror/Reverse Holo 版，
# 價通常貴普通版一截）但 eBay 標題無 Mirror/Reverse Holo
# 明示，嗰個 tile 一律唔收——賣家漏寫就配貴版價，折數假
# 誇大。普通 tile 唔受影響（真 Mirror 盤漏寫只會配普通版
# 保守價或漏選，唔會誇大）。同號多 variant 表（Gengar/
# Vaporeon）仍然更嚴：標題無寫 variant 成張 fail-closed。
SNKR_MIRROR_TILE_RE = re.compile(r"ミラー|リバースホロ")
EBAY_MIRROR_TITLE_RE = re.compile(
    r"mirror|reverse\s*holo|rev\.?\s*holo|ミラー|リバース",
    re.IGNORECASE)


def extract_mirror_tag(title: str) -> str:
    """標題寫明 Mirror/Reverse Holo 回 "MIRROR"，否則 ""。
    「Non-Mirror」係普通版明示，唔算 Mirror。"""
    t = (title or "").lower()
    if re.search(r"non[-\s]?mirror", t):
        return ""
    return "MIRROR" if EBAY_MIRROR_TITLE_RE.search(t) else ""


def _mirror_tile_compatible(mirror_tag: str, text: str) -> bool:
    if SNKR_MIRROR_TILE_RE.search(text or ""):
        return mirror_tag == "MIRROR"
    return True


def snkr_last_sold_values(snkr_price_type: str, snkr_hkd, snkr_jpy):
    """snkr_last_sold_* 只可以裝真 SOLD 價。

    ASK 係最低掛盤，唔係成交；之前 ASK 都將掛盤價抄入
    snkr_last_sold_*，欄名誤導，前端/下游只要誤用呢個欄
    就會將 ASK 當 SOLD 顯示。ASK 一律回 (None, None)，
    參考價只放 snkr_ref_*，類型睇 snkr_price_type。
    """
    if snkr_price_type == "SOLD":
        return snkr_hkd, snkr_jpy
    return None, None


def history_phase1_fields(candidate: dict, *, pool_tier: str,
                          usd_to_hkd: float, jpy_to_hkd: float,
                          snkr_extra: dict | None = None) -> dict:
    """Phase 1 歷史庫欄位（純加欄，唔改入選／顯示／Alert）。

    card_name 繼續係截短顯示名；card_name_full 存完整 eBay title。
    fx 逐行定格今輪匯率，唔好事後用新匯率重算舊價。
    pool_tier 預留分層：watchlist / scored_bin / active。
    snkr_sold_* 同 snkr_ask_* 同時輸出（缺一邊=None，唔估）。
    """
    extra = snkr_extra or {}
    return {
        "card_name_full": candidate.get("raw_title") or "",
        "pool_tier": pool_tier,
        "variant_tag": candidate.get("variant_tag") or "",
        "promo_variant_tag": candidate.get("promo_variant_tag") or "",
        "edition_tag": candidate.get("edition_tag") or "",
        "seller_feedback_score": candidate.get("seller_feedback_score"),
        "seller_feedback_pct": candidate.get("seller_feedback_pct"),
        "fx_usd_hkd": usd_to_hkd,
        "fx_jpy_hkd": jpy_to_hkd,
        "snkr_sold_hkd": extra.get("snkr_sold_hkd"),
        "snkr_sold_jpy": extra.get("snkr_sold_jpy"),
        "snkr_ask_hkd": extra.get("snkr_ask_hkd"),
        "snkr_ask_jpy": extra.get("snkr_ask_jpy"),
    }


def normalize_snkr_price_fields(record: dict) -> dict:
    """舊紀錄欄位遷移（in-place）：ASK 嘅 snkr_last_sold_* 清做 None。

    順序重要：舊 ASK 紀錄如果只有 snkr_last_sold_*（掛盤價抄咗入去）
    而無 snkr_ref_*，先將數值搬去 snkr_ref_* 先清，唔好唔見參考價。
    SOLD 紀錄缺 snkr_last_sold_* 就用 snkr_ref_* 補返（同義）。
    """
    if not isinstance(record, dict):
        return record
    if not record.get("snkr_ref_hkd") and record.get("snkr_last_sold_hkd"):
        record["snkr_ref_hkd"] = record["snkr_last_sold_hkd"]
    if not record.get("snkr_ref_jpy") and record.get("snkr_last_sold_jpy"):
        record["snkr_ref_jpy"] = record["snkr_last_sold_jpy"]
    if record.get("snkr_price_type") == "ASK":
        record["snkr_last_sold_hkd"] = None
        record["snkr_last_sold_jpy"] = None
        record["snkr_last_sold_date"] = None
    elif record.get("snkr_price_type") == "SOLD":
        if not record.get("snkr_last_sold_hkd") and record.get("snkr_ref_hkd"):
            record["snkr_last_sold_hkd"] = record["snkr_ref_hkd"]
        if not record.get("snkr_last_sold_jpy") and record.get("snkr_ref_jpy"):
            record["snkr_last_sold_jpy"] = record["snkr_ref_jpy"]
    return record


def watchlist_snapshot_is_trusted(snap: dict) -> bool:
    """上輪 watchlist snap 可唔可以原封不動延續/結標。

    PR #35 嘅 variant/edition 守衛只擋新 lookup：守衛前已入
    watchlist 嘅錯配 snap（例 Flareon 001/T 2002 Trainers 版
    配咗 2009 Expert Deck apparels/91855 ¥368,000）會俾
    「查唔到價就保留舊 snap」fallback 同結標延續路徑原封
    保留，帶住錯參考價入 closed_outcomes/historical。
    守衛後新寫嘅 snap 帶 promo_variant_tag/edition_tag 標記
    證明配對時已核實；無標記嘅同號多 variant / edition 含糊
    舊 snap 一律唔信，丟棄等今輪 candidate 用守衛重新配對
    （配唔到就唔入，fail-closed，唔好用錯價結標）。
    """
    if not isinstance(snap, dict):
        return False
    cid = extract_clean_ebay_item_id(snap.get("ebay_item_id"), snap.get("ebay_url"))
    if not cid or cid in BANNED_EBAY_ITEM_IDS or cid in KNOWN_MISMATCH_ITEM_IDS:
        return False
    key_up = (snap.get("search_key") or "").upper()
    title = snap.get("card_name") or ""
    variants = _ambiguous_variants(key_up, extract_jp_name_hint(title))
    if variants:
        valid_tags = {tag for tag, *_rest in variants}
        if (snap.get("promo_variant_tag") or "") not in valid_tags:
            return False
    if (key_up, extract_jp_name_hint(title)) in AMBIGUOUS_EDITION_KEYS:
        if cid in KNOWN_EDITION_OVERRIDES:
            return True
        if (snap.get("edition_tag") or "") in ("1ED", "UNLI"):
            return True
        if extract_edition_tag(title) in ("1ED", "UNLI"):
            return True
        return False
    # BW/XY 雙版系列守衛前入 watchlist 嘅 snap：edition 未核實
    # 就唔延續，丟棄等 candidate 用守衛重新判斷（fail-closed）。
    if cid not in KNOWN_EDITION_OVERRIDES and is_bw_xy_edition_ambiguous(
            title, key_up,
            (snap.get("edition_tag") or "") or extract_edition_tag(title)):
        return False
    return True


SET_MARKER_RE = re.compile(
    r"\b(?:sm\d+[a-z]?|s\d+[a-z]?|sv\d+[a-z]?|xy\d+[a-z]?|bw\d+[a-z]?|"
    r"ultra\s+(?:sun|moon)|sun\s*&\s*moon|拡張パック)\b", re.IGNORECASE)

def is_suspect_trainer_bin(title: str, listing_type: str, discount_pct: float) -> bool:
    """Trainer SR 同編號可跨 set 撞卡（例 070/066 SM5S Gardenia vs SM5M Cynthia），
    賣家標題寫錯名時 scanner 無從分辨。BIN 深折（>=30%）+ trainer 名 +
    標題無 set 標記 -> fail-closed 唔上網站，log 低等每日審計睇圖核對。
    拍賣深折係未截標常態，唔受影響；有 set 標記嘅 BIN 唔受影響。"""
    if listing_type != "BIN" or discount_pct < 30:
        return False
    t = (title or "").lower()
    trainer_hit = any(re.search(rf"\b{re.escape(n)}\b", t) for n in
                      ("cynthia", "gardenia", "lillie", "acerola", "marnie", "iono",
                       "misty", "erika", "sabrina", "serena", "skyla", "lisia"))
    return trainer_hit and not SET_MARKER_RE.search(title or "")




def extract_estimated_quantity(item: dict) -> int | None:
    """Browse API estimatedAvailabilities 嘅可用數量；欄位唔存在回 None。

    Summary 未必每個 marketplace 都俾呢個欄位，拎唔到唔可以當 1，
    要回 None 俾閘知道「未知」，唔好誤殺亦唔好扮有數據。"""
    for avail in item.get("estimatedAvailabilities") or []:
        if not isinstance(avail, dict):
            continue
        for field in ("estimatedAvailableQuantity", "estimatedRemainingQuantity"):
            qty = avail.get(field)
            if qty is not None:
                try:
                    return int(qty)
                except (TypeError, ValueError):
                    pass
    return None


def is_suspect_deep_bin(listing_type: str, discount_pct: float,
                        quantity: int | None, seller_feedback_score: int,
                        ebay_hkd: float) -> bool:
    """高單價深折 BIN + (多數量 or 低 feedback) -> fail-closed 唔上網站。

    2026-12-16 實例：Pretend Team Skull Pikachu 013/SM-P，BIN 平約 39%、
    9 張存貨、feedback 約 85、eBay 約 HK$66,300，四個條件全中。
    拍賣唔受影響（現價未截標，深折係常態）；平卡唔受影響（現代卡
    經銷商多數量係正常）；大賣家深折唔受影響（可能係真標錯價，
    嗰啲正係雷達要捉嘅筍盤）。數量未知（None）時只靠 feedback 判斷。"""
    if listing_type != "BIN":
        return False
    if discount_pct < SUSPECT_BIN_MIN_DISCOUNT_PCT:
        return False
    if ebay_hkd < SUSPECT_BIN_MIN_EBAY_HKD:
        return False
    multi_qty = quantity is not None and quantity >= SUSPECT_BIN_MIN_QUANTITY
    low_feedback = (seller_feedback_score or 0) < SUSPECT_BIN_MAX_FEEDBACK_SCORE
    return multi_qty or low_feedback




def build_closed_outcome(snap: dict, final_bid_hkd: float, detail_status: str, closed_date: str, usd_to_hkd: float) -> dict | None:
    """將已離開 active 清單嘅 watchlist 拍賣整理成完整結標結果。

    回傳 None 代表 API 顯示仍在拍賣，caller 應繼續追蹤。
    sold 同 unsold 先算成功核實；其他狀態記 verification_failed，
    唔可以當未售出，亦唔入低水比例分母。
    """
    status = str(detail_status or "")
    if status == "STILL_ACTIVE_IN_API":
        return None
    record = normalize_snkr_price_fields(dict(snap or {}))
    clean_id = extract_clean_ebay_item_id(record.get("ebay_item_id"), record.get("ebay_url"))
    snkr_hkd = float(record.get("snkr_ref_hkd") or record.get("snkr_last_sold_hkd") or 0)
    record.update({
        "ebay_item_id": clean_id,
        "ebay_url": build_ebay_itm_url(clean_id, record.get("ebay_url"), with_epn=False),
        "closed_date": closed_date,
        "outcome_source": status,
        "snkr_ref_hkd": snkr_hkd,
        "snkr_ref_jpy": record.get("snkr_ref_jpy") or record.get("snkr_last_sold_jpy"),
    })
    if final_bid_hkd and final_bid_hkd > 0 and "SOLD" in status:
        final_total = round(float(final_bid_hkd) + float(record.get("ebay_shipping_hkd") or SHIPPING_HKD), 0)
        edge_hkd = round(snkr_hkd - final_total, 0) if snkr_hkd > 0 else 0
        record.update({
            "outcome": "sold",
            "verified_sold": True,
            "verified_outcome": True,
            "below_snkr_ref": bool(snkr_hkd > 0 and final_total < snkr_hkd),
            "ebay_winning_bid_hkd": int(final_bid_hkd),
            "ebay_winning_bid_usd": round(float(final_bid_hkd) / usd_to_hkd, 2) if usd_to_hkd > 0 else 0.0,
            "ebay_last_sold_hkd": final_total,
            "edge_hkd": edge_hkd,
            "edge_pct": calc_discount_pct(final_total, snkr_hkd),
            "sold_source": status,
        })
    elif "ENDED_UNSOLD" in status:
        record.update({
            "outcome": "unsold",
            "verified_sold": False,
            "verified_outcome": True,
            "below_snkr_ref": None,
            "ebay_winning_bid_hkd": 0,
            "ebay_winning_bid_usd": 0.0,
            "ebay_last_sold_hkd": 0,
            "edge_hkd": 0,
            "edge_pct": None,
        })
    else:
        record.update({
            "outcome": "verification_failed",
            "verified_sold": False,
            "verified_outcome": False,
            "below_snkr_ref": None,
            "ebay_winning_bid_hkd": 0,
            "ebay_winning_bid_usd": 0.0,
            "ebay_last_sold_hkd": 0,
            "edge_hkd": 0,
            "edge_pct": None,
        })
    return record


def merge_closed_outcomes(existing: list, new_records: list, cap: int = MAX_CLOSED_OUTCOMES) -> list:
    """新結果放前面，按 eBay item ID 去重；冇 ID 嘅紀錄唔保留。"""
    merged, seen = [], set()
    for record in list(new_records or []) + list(existing or []):
        if not isinstance(record, dict):
            continue
        clean_id = extract_clean_ebay_item_id(record.get("ebay_item_id"), record.get("ebay_url"))
        if not clean_id or clean_id in seen or clean_id in BANNED_EBAY_ITEM_IDS:
            continue
        seen.add(clean_id)
        item = normalize_snkr_price_fields(dict(record))
        item["ebay_item_id"] = clean_id
        merged.append(item)
        if len(merged) >= cap:
            break
    return merged


def summarize_closed_outcomes(outcomes: list) -> dict:
    """真比例分母只計成功核實 sold；unsold 另計，核實失敗唔入分母。"""
    sold = [d for d in (outcomes or []) if d.get("outcome") == "sold"]
    below = [d for d in sold if d.get("below_snkr_ref") is True]
    return {
        "tracked_verified_outcomes": len([d for d in (outcomes or []) if d.get("verified_outcome") is True]),
        "sold": len(sold),
        "sold_below_ref": len(below),
        "sold_at_or_above_ref": len(sold) - len(below),
        "below_ref_rate_pct": round((len(below) / len(sold)) * 100, 1) if sold else None,
        "unsold": len([d for d in (outcomes or []) if d.get("outcome") == "unsold"]),
        "verification_failed": len([d for d in (outcomes or []) if d.get("outcome") == "verification_failed"]),
    }

def extract_shipping_hkd(item: dict, bid_currency: str, fx_to_hkd: dict, fallback_rate: float) -> tuple[float, bool, bool]:
    """
    回傳 (shipping_hkd, shipping_estimated, shipping_unknown)。
    eBay API 有 shippingOptions[].shippingCost.value（包括明確 0 = 免運費）先算已知；
    缺失/無法解析就用 SHIPPING_HKD 估算，並標示 estimated + unknown，唔好當真數。
    """
    ship_opts = item.get("shippingOptions") or []
    if ship_opts and isinstance(ship_opts[0], dict):
        ship_cost_obj = ship_opts[0].get("shippingCost")
        if isinstance(ship_cost_obj, dict) and ship_cost_obj.get("value") is not None:
            try:
                ship_val = float(ship_cost_obj.get("value"))
            except (TypeError, ValueError):
                ship_val = None
            if ship_val is not None and ship_val >= 0:
                ship_curr = str(ship_cost_obj.get("currency") or bid_currency).upper()
                return round(ship_val * fx_to_hkd.get(ship_curr, fallback_rate), 0), False, False
    return float(SHIPPING_HKD), True, True


# 日版專有系列名（英文版同名系列唔用呢啲名）；單靠數字卡號唔算日版證據。
JP_SET_NAME_MARKERS = tuple(
    name for name in SET_TO_DENOM
    if name not in ("expedition", "mcdonald's", "mcdonalds", "mcdonald")
) + (
    "pmcg", "premium file", "cd promo", "corocoro", "vending",
    "game boy promo", "challenge from the darkness",
    "leaders stadium", "trade please",
)


# 已知日版專有 promo 名（無英文版同名卡）：淨寫名都係日版證據，
# 但唔代表分到邊一版——Mario/Luigi 各有兩版，卡號抽取仍然
# fail-closed，淨寫名唔會估版用錯價（見 KEYWORD_TO_CODE 註釋）。
JP_ONLY_PROMO_NAMES = ("mario pikachu", "luigi pikachu")


def is_japanese_psa10(title: str) -> bool:
    t = (title or "").lower()
    if not re.search(r"\bpsa(?:\s+gem\s+m(?:in)?t)?\s*10\b", t) or NON_PSA_GRADER_PATTERN.search(t):
        return False
    if BANNED_TITLE_RE.search(t):
        return False
    if MULTI_CARD_RE.search(t):
        return False

    has_jp_promo = bool(re.search(rf"\b\d{{1,4}}/(?:{PROMO_SUFFIX_RE_STR})\b", t))
    has_promo_series = bool(re.search(r"\b(?:sm-p|s-p|sv-p|xy-p|bw-p|m-p|dp-p|adv-p|pcg-p|l-p)\b", t))
    has_play_match = bool(_match_play_promo_code(title))
    has_keyword_match = any(re.search(rf"\b{re.escape(kw)}\b", t) for kw in KEYWORD_TO_CODE) or any(pat.search(title or "") for pat, _ in HOT_CARD_RULES)
    has_known_jp_promo = any(re.search(rf"\b{re.escape(name)}\b", t) for name in JP_ONLY_PROMO_NAMES)
    has_explicit_jp_word = bool(re.search(r"\b(?:japanese|japan|jpn|jp)\b", t))
    has_jp_set_name = any(marker in t for marker in JP_SET_NAME_MARKERS)
    has_japanese_script = bool(re.search(r"[぀-ヿ一-鿿]", title or ""))

    # 數字卡號（例如 218/203）英文版一樣有，唔可以單獨證明係日版。
    has_jp_evidence = (
        has_explicit_jp_word or has_jp_promo or has_promo_series
        or has_play_match or has_keyword_match or has_jp_set_name
        or has_japanese_script or has_known_jp_promo
    )
    if not has_jp_evidence:
        return False

    return (
        "pokemon" in t or "p.m." in t or "pocket monsters" in t
        or has_jp_promo or has_promo_series or has_play_match
        or bool(extract_jp_name_hint(title))
        or has_keyword_match or has_known_jp_promo
    )


def extract_strict_card_code(title: str) -> str:
    code_match = re.search(rf"\b(\d{{1,4}}/(?:{PROMO_SUFFIX_RE_STR}|\d{{2,3}}))\b", title, re.IGNORECASE)
    if code_match:
        return code_match.group(1).upper()

    for pat, mapped_code in HOT_CARD_RULES:
        if pat.search(title or ""):
            return mapped_code

    # Promo 空格正規化（2026-12-21 NO_CODE 第 4 類）：賣家寫
    # 「393 SM-P」「S-P 189」「DP-P 068」而唔係斜線格式，
    # 號碼齊全只係格式唔啱，正規化做 393/SM-P 先查 SNKR；
    # 之後卡名核對照舊（promo 同號唔同卡要靠名擋）。
    promo_space_m = re.search(
        r"\b(\d{1,4})\s+(SM-P|S-P|SV-P|XY-P|BW-P|M-P|DPT-P|DP-P|ADV-P|PCG-P|L-P)\b",
        title, re.IGNORECASE)
    if promo_space_m:
        return f"{promo_space_m.group(1).zfill(3)}/{promo_space_m.group(2).upper()}"
    promo_rev_m = re.search(
        r"\b(SM-P|S-P|SV-P|XY-P|BW-P|M-P|DPT-P|DP-P|ADV-P|PCG-P|L-P)(?:\s+PROMO)?\s+#?(\d{1,4})\b",
        title, re.IGNORECASE)
    if promo_rev_m:
        return f"{promo_rev_m.group(2).zfill(3)}/{promo_rev_m.group(1).upper()}"

    t_lower = title.lower()
    for kw, mapped_code in KEYWORD_TO_CODE.items():
        if re.search(rf"\b{re.escape(kw)}\b", t_lower):
            return mapped_code

    cleaned_hash = re.sub(r"\bpop\s*#?\d+\b", "", title, flags=re.IGNORECASE)
    hash_m = re.search(r"(?:#|no\.?\s*)0*(\d{1,3})\b", cleaned_hash, re.IGNORECASE)

    if re.search(r"\bplay\b", t_lower) and hash_m:
        return f"{hash_m.group(1).zfill(3)}/PLAY"

    promo_series_m = re.search(r"\b(SM-P|S-P|SV-P|XY-P|BW-P|M-P|DPT-P|DP-P|ADV-P|PCG-P|L-P)\b", title, re.IGNORECASE)
    if promo_series_m and hash_m:
        return f"{hash_m.group(1).zfill(3)}/{promo_series_m.group(1).upper()}"

    if re.search(r"\bp\s+promo\b", t_lower) and hash_m:
        return f"{hash_m.group(1).zfill(3)}/P"

    play_code = _match_play_promo_code(title)
    if play_code:
        return play_code

    if hash_m:
        for set_kw, denom in SET_TO_DENOM.items():
            if set_kw in t_lower:
                return f"{hash_m.group(1).zfill(3)}/{denom}"

    if OLD_BACK_SET_RE.search(cleaned_hash) and not MODERN_ERA_RE.search(cleaned_hash) and hash_m:
        return f"NO.{hash_m.group(1).zfill(3)}"

    return ""


TIER1_REJECT_RE = re.compile(
    r"\b(?:sequential|pair|slab\s+damage|sealed|2-card\s+set|set\s+of\s+\d+|\d+\s*-?\s*card\s+(?:promo\s+)?set|(?:card|promo|complete|full)\s+set|\d+set)\b",
    re.IGNORECASE,
)


def extract_tier1_hash_code(title: str) -> str:
    """第一級放寬：標題只有 #xxx 單號碼（無 /總數）。
    必須同時有日文名對照（extract_jp_name_hint）先入 candidates；
    之後 SNKR 配對再用號碼+日文名+variant/edition 三重核對，
    配到多過一個唔同完整卡號就 fail-closed 掉，唔估。"""
    if TIER1_REJECT_RE.search(title or ""):
        return ""
    if not extract_jp_name_hint(title):
        return ""
    cleaned = re.sub(r"\bpop\s*#?\d+\b", "", title, flags=re.IGNORECASE)
    m = re.search(r"#0*(\d{1,3})\b", cleaned)
    if not m:
        return ""
    return f"#{m.group(1).zfill(3)}"


# MULTI_CARD_RE 喺 is_japanese_psa10 已經擋走一批多卡盤；呢度補返
# 嗰個 regex 冇覆蓋、但仍然係多卡／set 形態嘅講法（set of 3、3 cards…），
# 分類時先認到佢哋係噪音，唔好誤入 BARE／NAME 令放寬評估高估真卡量。
_NO_CODE_MULTI_EXTRA_RE = re.compile(
    r"\bset\s+of\s+\d+\b|\b\d+\s*(?:cards|slabs)\b|\blot\s+of\s+\d+\b"
    r"|\b\d+\s*x\b|\bx\d+\b|\b(?:trio|duo)\b",
    re.IGNORECASE,
)
_NO_CODE_HASH_RE = re.compile(r"#0*\d{1,3}\b(?!\s*/\s*\d)")
_NO_CODE_SLASH_CODE_RE = re.compile(
    rf"\b\d{{1,4}}/(?:{PROMO_SUFFIX_RE_STR}|\d{{2,3}})\b", re.IGNORECASE
)
# 裸數字判定前要剝走唔係卡號嘅數字：PSA 10、pop、年份、HP、價錢、No.xxx。
_NO_CODE_NON_CARD_NUMBER_RES = (
    re.compile(r"\bpop\s*#?\d+\b", re.IGNORECASE),
    re.compile(r"\bpsa(?:\s+gem\s+m(?:in)?t)?\s*10\b", re.IGNORECASE),
    re.compile(r"\bgem\s+mint\s*10\b", re.IGNORECASE),
    re.compile(r"\b(?:19|20)\d{2}\b"),
    re.compile(r"\b\d{1,3}\s*hp\b", re.IGNORECASE),
    re.compile(r"[$£€¥]\s*\d[\d,]*"),
    re.compile(r"\bno\.?\s*\d{1,3}\b", re.IGNORECASE),
)
_NO_CODE_BARE_NUMBER_RE = re.compile(r"(?<![\w#/.])0*\d{1,3}(?![\w/.])")


def classify_no_code(title: str) -> str:
    """Task 3B §4.1 shadow 分類：純函數，只俾 log／metadata 計數用。

    唔參與入選：邊個 class 都照舊掉（fail-closed 不變），分類分錯
    最多令之後嘅放寬評估偏差，唔會令錯卡入候選。互斥、順序判定：
    MULTI_OR_SET 先（噪音唔好污染其他類），跟住 HASH_NO_JP_NAME
    （Tier 1 差一步嗰啲），再 BARE_NUMBER_NO_HASH、SET_NAME_ONLY、
    NAME_ONLY，其餘 OTHER。

    已知限制：set 名只認現有 JP_SET_NAME_MARKERS（唔加新對照表，
    §5 第 4 項未批），表外 set 名會落 NAME_ONLY／OTHER。
    """
    t = title or ""
    t_lower = t.lower()
    if MULTI_CARD_RE.search(t) or _NO_CODE_MULTI_EXTRA_RE.search(t):
        return "MULTI_OR_SET"

    cleaned = re.sub(r"\bpop\s*#?\d+\b", "", t, flags=re.IGNORECASE)
    if _NO_CODE_HASH_RE.search(cleaned):
        # 有 #xxx 但冇日文名對照 = Tier 1 差一步；有日文名都入唔到
        # 係 Tier 1 reject（sealed／slab damage 等），唔係呢類，歸 OTHER。
        return "OTHER" if extract_jp_name_hint(t) else "HASH_NO_JP_NAME"
    if _NO_CODE_SLASH_CODE_RE.search(t):
        # 有完整斜線卡號仲入唔到唔係裸卡號問題，唔好混入其他類。
        return "OTHER"

    has_set_name = any(marker in t_lower for marker in JP_SET_NAME_MARKERS)

    bare_cleaned = t_lower
    for pat in _NO_CODE_NON_CARD_NUMBER_RES:
        bare_cleaned = pat.sub(" ", bare_cleaned)
    # 已知 set 名入面嘅數字唔係裸卡號（例 Pokemon Card 151 個 151）；
    # 剝走 set 名之後仲有獨立數字，先係真裸號（例 Eevee Heroes … 095）。
    for marker in sorted(JP_SET_NAME_MARKERS, key=len, reverse=True):
        if marker in bare_cleaned:
            bare_cleaned = bare_cleaned.replace(marker, " ")
    if _NO_CODE_BARE_NUMBER_RE.search(bare_cleaned):
        return "BARE_NUMBER_NO_HASH"
    if has_set_name:
        return "SET_NAME_ONLY"
    # 日文標題靠片假名認卡名，但「ポケモン」本身唔係卡名，要先剝走。
    katakana = t.replace("ポケットモンスター", " ").replace("ポケモン", " ")
    if extract_jp_name_hint(t) or re.search(r"[ァ-ヶー]{2,}", katakana):
        return "NAME_ONLY"
    return "OTHER"


def no_code_price_bucket(ebay_hkd: float) -> str:
    """NO_CODE 盤 eBay 價（HK$）分桶，只俾 metadata 計數用。"""
    if ebay_hkd >= 10000:
        return "hkd_10000_plus"
    if ebay_hkd >= 5000:
        return "hkd_5000_9999"
    return "hkd_lt_5000"


def extract_old_back_spec(title: str) -> dict | None:
    prefix_jp, prefix_tag = "", ""
    for pat, jp_p, p_tag in OLD_BACK_PREFIX_RULES:
        if pat.search(title):
            prefix_jp, prefix_tag = jp_p, p_tag
            break

    set_code, jp_set_kw, set_tag = "", "", ""
    for pat, s_code, jp_kw, s_tag in OLD_BACK_SET_RULES:
        if pat.search(title):
            set_code, jp_set_kw, set_tag = s_code, jp_kw, s_tag
            break

    no_rarity = bool(NO_RARITY_EN_RE.search(title))

    if not (set_code or jp_set_kw or prefix_jp or no_rarity):
        return None

    display_parts = [p for p in (set_tag, prefix_tag, "NO-RARITY" if no_rarity else "") if p]
    return {
        "set_code": set_code,
        "jp_set_kw": jp_set_kw,
        "prefix": prefix_jp,
        "no_rarity": no_rarity,
        "display_tag": "·".join(display_parts),
        "cache_key": (set_code, jp_set_kw, prefix_jp, no_rarity),
    }


VARIANT_RARITY_TAGS = (
    "VSTAR", "VMAX", "V-UNION", "GX", "EX", "V",
    "SAR", "AR", "SR", "HR", "UR", "CHR", "CSR", "SSR", "RRR",
)


def extract_variant_tags(title: str) -> tuple[str, ...]:
    """抽 eBay 標題寫明嘅 variant/稀有度；SNKR 文字必須相容先可以配對。"""
    t = (title or "").upper()
    tags = []
    for tag in VARIANT_RARITY_TAGS:
        if re.search(rf"(?<![A-Z0-9]){re.escape(tag)}(?![A-Z0-9])", t):
            tags.append(tag)
    return tuple(tags)


def extract_variant_tag(title: str) -> str:
    # 保留舊介面：多個 tag 用 + 連接，同時做 SNKR cache key 一部分。
    return "+".join(extract_variant_tags(title))


def extract_edition_tag(title: str, item: dict | None = None) -> str:
    # 標題優先，其次 eBay item specifics（localizedAspects，如有回傳）。
    # PSA slab label 1ED 會寫 1ST EDITION，賣家通常標題會寫明；
    # 兩處都無寫先當 unlimited（見 _edition_compatible 註釋）。
    aspect_text = " ".join(
        f"{a.get('name', '')} {a.get('value', '')}"
        for a in ((item or {}).get("localizedAspects") or [])
    )
    t = f"{title} {aspect_text}".lower()
    if re.search(r"\b(?:1st(?:\s*ed(?:ition)?)?|first\s+edition|1ed)\b", t):
        return "1ED"
    if re.search(r"\b(?:unlimited|unli)\b", t) or "再販" in t:
        return "UNLI"
    return ""


def _code_matches_text(search_key: str, text: str) -> bool:
    key_up = search_key.upper()
    text_up = text.upper()

    if key_up.startswith("#"):
        # SNKR 文字要出現完整卡號左邊同號碼：043/090、203/XY-P、111/100
        num = key_up[1:].lstrip("0") or "0"
        return bool(re.search(rf"(?<!\d)0*{re.escape(num)}\s*/", text_up))

    if key_up.startswith("NO."):
        num_str = key_up[3:].lstrip("0") or "0"
        padded_3 = num_str.zfill(3)
        if f"NO.{padded_3}" in text_up or f"NO.{num_str}" in text_up:
            return True
        if re.search(rf"\bNO\.?\s*0*{re.escape(num_str)}\b", text_up):
            return True
        return False

    if "/" not in search_key:
        return False
    # 完整卡號精確配對，唔可以用 substring：
    # "035/P" 係 "035/PCG-P" 嘅 substring、"013/P" 係 "013/PLAY" 嘅 substring，
    # 舊寫法 `key_up in text_up` 會將 Porygon-Z 035/P 配去 Raikou 035/PCG-P、
    # Blastoise 013/P 配去 Mew 013/PLAY（2026-12-16 審計）。
    # suffix 後面唔可以再跟英文字母/數字/連字號，即係成個 suffix 要一模一樣。
    if re.search(rf"(?<!\d){re.escape(key_up)}(?![A-Z0-9-])", text_up):
        return True
    left, right = key_up.split("/", 1)
    if "-P" in right or right in ("PLAY", "T", "P"):
        left_clean = left.lstrip("0") or "0"
        promo_adj_re = re.compile(
            rf"(?:(?<!\d)0*{re.escape(left_clean)}\s*[/\-\s]\s*{re.escape(right)}(?![A-Z0-9-])|"
            rf"(?<![A-Z0-9-]){re.escape(right)}\s*[/\-\s#]*0*{re.escape(left_clean)}(?!\d))"
        )
        if promo_adj_re.search(text_up):
            return True
        # eカード promo：卡面編號係 013/P，但 SNKR 標題寫 [e-P 013]，
        # promo_adj 嘅 P 前面係連字號俾 lookbehind 擋走，真卡反而配唔到
        # （Blastoise 013/P，2026-12-16）。只認 E-P 前綴，唔放寬其他 -P。
        if right == "P" and re.search(
            rf"(?<![A-Z0-9])E-P\s*0*{re.escape(left_clean)}(?!\d)", text_up
        ):
            return True
    elif left.isdigit() and right.isdigit():
        if f"{left.zfill(3)}/{right.zfill(3)}" in text_up or f"{int(left)}/{int(right)}" in text_up:
            return True
    return False


def _old_back_compatible(old_back_spec: dict | None, text: str) -> bool:
    if old_back_spec is None:
        return True

    prefix = old_back_spec.get("prefix", "")
    set_code = old_back_spec.get("set_code", "")
    jp_set_kw = old_back_spec.get("jp_set_kw", "")
    no_rarity = bool(old_back_spec.get("no_rarity", False))
    text_up = text.upper()

    if prefix:
        if prefix not in text:
            return False
        for other_p in ALL_OLD_BACK_JP_PREFIXES:
            if other_p != prefix and other_p in text:
                return False
    else:
        if any(p in text for p in ALL_OLD_BACK_JP_PREFIXES):
            return False

    has_no_rarity = bool(NO_RARITY_JP_RE.search(text))
    if no_rarity != has_no_rarity:
        return False

    if set_code:
        if not re.search(rf"(?<![A-Z0-9-]){re.escape(set_code)}(?![A-Z0-9-])", text_up):
            return False
    elif jp_set_kw:
        if jp_set_kw.upper() not in text_up:
            return False
    else:
        if "プレミアムファイル" in text or "NEOP" in text_up:
            return False
        if prefix != "ひかる" and ("PMCG-P" in text_up or "プロモ" in text):
            return False

    if set_code not in ("NEOP1", "NEOP2", "NEOP3") and jp_set_kw != "コロコロ":
        if "プレミアムファイル" in text or re.search(r"\bNEOP[123]\b", text_up):
            return False

    return True


FORM_VARIANT_TAGS = ("VSTAR", "VMAX", "V-UNION", "GX", "EX", "V")

RARITY_VARIANT_TAGS = ("SAR", "AR", "SR", "HR", "UR", "CHR", "CSR", "SSR", "RRR")

def _variant_compatible(variant_tag: str, text: str) -> bool:
    # 形態 tag（V/VMAX/GX/EX...）必須出現；稀有度 tag SNKR 標題有時唔寫，
    # 唔寫唔擋（避免 variant miss），但寫明另一隻稀有度就係唔同版，
    # fail-closed 唔相容（Lau 2026-12-23：寧漏唔配錯，
    # 例 Mewtwo EX UR 065/059 唔可以配 SR 版）。
    text_up = (text or "").upper()
    all_tags = [t for t in str(variant_tag or "").split("+") if t]
    rarity_tags = [t for t in all_tags if t in RARITY_VARIANT_TAGS]
    if rarity_tags:
        text_rarity = [
            tag for tag in RARITY_VARIANT_TAGS
            if re.search(rf"(?<![A-Z0-9]){re.escape(tag)}(?![A-Z0-9])", text_up)
        ]
        if text_rarity and not set(rarity_tags) & set(text_rarity):
            return False
    tags = [t for t in all_tags if t in FORM_VARIANT_TAGS]
    if tags:
        return all(
            re.search(rf"(?<![A-Z0-9]){re.escape(tag)}(?![A-Z0-9])", text_up)
            for tag in tags
        )
    return not any(
        re.search(rf"(?<![A-Z0-9]){tag}(?![A-Z0-9])", text_up)
        for tag in ("VSTAR", "VMAX")
    )


def _edition_compatible(edition_tag: str, is_promo_or_no: bool, text: str) -> bool:
    # ASK floor 只限同一 edition：1ED 對 1ED、unlimited 對 unlimited，
    # 唔可以拎平版掛盤壓貴版成交價（Lau 2026-12-15 更正：
    # Giratina #051 拍賣嗰張係 unlimited，¥193,980 係 1ED 掛盤，唔適用）。
    # edition_tag == ""（標題/aspects 無寫）預設 unlimited：
    # 1ED slab label 有 1ST EDITION 字樣、賣家一般會寫入標題，
    # 無寫多數真係 unlimited；風險係賣家漏寫 1ED 時會用 unlimited 參考價，
    # 屬保守方向（unlimited 通常平過或等於 1ED，唔會誇大折數嘅反方向要留意個別卡）。
    if is_promo_or_no:
        return True
    has_1ed = bool(SNKR_1ED_RE.search(text))
    if edition_tag == "1ED":
        return has_1ed
    # "UNLI" 同 ""（未知，預設 unlimited）都只收無 1ED 標記嘅 SNKR listing
    return not has_1ed


def _select_robust_active_floor(prices: list[int]) -> int:
    if not prices:
        return 0
    s = sorted(prices)
    # 最低兩個掛盤互相印證（相差 <=10%）就信最低嗰個，唔好俾
    # median 掉走：Mewtwo EX SR 055/052 1ED（2026-12-20 審計）
    # ASK 有 ¥496,800/¥498,000 兩個真低盤，但其餘掛盤去到
    # ¥777,777–¥1,500,000，median ¥777,777 x 0.65 = ¥505,555，
    # 舊邏輯將兩個最低真盤當 outlier 掉走，floor 變 ¥528,000，
    # 折數誇大約 0.45 折，而且每輪 scan 都重現、唔會自然修正。
    # 單一孤低盤（第二低貴好多）仍然行下面 median 守衛。
    if len(s) >= 2 and s[1] <= s[0] * 1.10:
        return s[0]
    if len(s) >= 3:
        median = s[len(s) // 2]
        valid = [p for p in s if p >= median * 0.65]
        if valid:
            return valid[0]
    return s[0]


def _select_snkr_reference(
    sold_prices: list[int], active_floor_jpy: int = 0,
    allow_ask_reference: bool = ALLOW_SNKR_ASK_REFERENCE,
) -> tuple[int, str]:
    """
    揀 SNKR 參考價並回傳類型：SOLD = 最新已售價，ASK = 最低掛盤。
    sold_prices 同 active_floor_jpy 入到嚟之前已經過 _edition_compatible
    同一 edition 篩選；有 SOLD 時 active_floor_jpy 必須係同 product
    掛盤並已過 ASK 合理性檢查（PR #120），唔可以跨 product 混池。
    Lau 2027-01-01 方案 A：參考價 = min(SOLD, 同版 ASK)，用邊個
    標邊個。舊 SOLD 優先會出假折數（Groudon SOLD ¥370,000 顯示
    6.17 折，同版 ASK ¥238,000 計約 9.60 折）；min 方向保守，
    寧漏邊緣盤都唔誇大。ASK 等於 SOLD 時標 SOLD（真成交優先）。
    """
    if not sold_prices:
        if allow_ask_reference and active_floor_jpy > 0:
            return active_floor_jpy, "ASK"
        return 0, ""

    chosen = sold_prices[0]
    if len(sold_prices) >= 3:
        sample = sorted(sold_prices[:5])
        median = sample[len(sample) // 2]
        if chosen < median * 0.60 or chosen > median * 1.65:
            chosen = median

    if allow_ask_reference and 0 < active_floor_jpy < chosen:
        return active_floor_jpy, "ASK"
    return chosen, "SOLD"


# 舊名保留，避免其他呼叫點一次過改晒。
_select_robust_last_sold = _select_snkr_reference


def _parse_snkr_jp_search_html(
    html: str, search_key: str, jp_name_hint: str, variant_tag: str,
    edition_tag: str, jpy_to_hkd: float, old_back_spec: dict | None = None,
    diag: dict | None = None, promo_variant_tag: str = "",
    extra: dict | None = None, mirror_tag: str = ""
):
    # extra（Phase 1）：同時回傳 sold+ask 兩組價，唔改 reference 揀價。
    # diag：miss 原因分類計數（邊一關擋走），俾 SNKR_MISS log 用
    def _bump(reason):
        if diag is not None:
            diag[reason] = diag.get(reason, 0) + 1
    blocks = re.split(r"<a\b", html)
    key_up = search_key.upper()
    is_tier1_hash = key_up.startswith("#")
    is_promo = ("-P" in key_up) or key_up.endswith("/PLAY") or key_up.endswith("/T") or key_up.endswith("/P")
    is_no_code = key_up.startswith("NO.")

    exact_sold_jpy, exact_active_jpy = [], []
    promo_sold_jpy, promo_active_jpy = [], []
    tier1_matched_codes = set()
    # 配對到嘅 SNKR product link：(price_jpy, is_sold, is_exact, product_url)
    # 價錢經 _edition_compatible 篩版，link 必須跟返同一版 product，
    # 唔可以俾搜尋頁（兩版混埋、1ED listing 多數排前面）俾人撳錯版。
    matched_links = []
    # variant 表已證明係 Mirror 版（Master/Monster Ball、
    # Vaporeon MIRROR）就當標題有 Mirror 明示，唔重複擋。
    eff_mirror_tag = mirror_tag or (
        "MIRROR" if promo_variant_tag in
        ("MASTER_BALL", "MONSTER_BALL", "MIRROR") else "")

    for raw_b in blocks[1:]:
        end_idx = raw_b.find("</a>")
        chunk = raw_b[:end_idx] if end_idx != -1 else raw_b[:1500]
        if "¥" not in chunk and "&yen;" not in chunk and "￥" not in chunk:
            continue

        has_sold_html = bool(SNKR_SOLD_HTML_RE.search(chunk))

        clean = re.sub(r"\s+", " ", html_lib.unescape(re.sub(r"<[^>]+>", " ", chunk))).strip()
        if SNKR_NOISE_BAN_RE.search(clean):
            continue

        price_matches = re.findall(r"(?:¥|￥)\s*([\d,]{4,11})", clean)
        if not price_matches:
            continue
        if not re.search(r"PSA\s*10", clean, re.IGNORECASE):
            continue
        if re.search(r"PSA\s*[1-9]\b(?!0)", clean, re.IGNORECASE):
            continue
        if not _code_matches_text(search_key, clean):
            _bump("code_mismatch")
            continue
        _bump("code_match")
        if SNKR_NON_JP_RE.search(clean):
            # 外語版 product（例 Mew ex 003/SV-P【中国語版】）唔係日版，唔收
            _bump("non_jp_reject")
            continue
        if not _promo_variant_compatible(search_key, promo_variant_tag, clean, jp_name_hint):
            _bump("promo_variant_reject")
            continue
        if not _mirror_tile_compatible(eff_mirror_tag, clean):
            # Mirror tile 但標題無 Mirror 明示：配貴版價風險，唔收
            _bump("mirror_reject")
            continue
        if is_no_code and not _old_back_compatible(old_back_spec, clean):
            _bump("old_back_reject")
            continue
        if not _variant_compatible(variant_tag, clean):
            _bump("variant_reject")
            continue
        if not _edition_compatible(edition_tag, (is_promo or is_no_code), clean):
            _bump("edition_reject")
            continue

        # 卡名一致性檢查（包括 promo）：SNKR listing 日文名要同 eBay 標題
        # 對照名吻合先收，唔吻合 fail-closed 掉，唔估。
        # 舊寫法 promo 豁免卡名檢查，配錯 suffix 嘅 Raikou/Mew 都照入 promo pool。
        name_ok = bool(jp_name_hint and jp_name_hint in clean)
        if not name_ok:
            _bump("name_reject")
            continue
        _bump("full_match")

        if is_tier1_hash:
            # 記低配到嘅完整卡號；多過一個唔同卡號 = 撞版，成批掉
            for full in re.findall(r"(?<!\d)(\d{3}/(?:\d{3}|[A-Z]{1,3}-P))(?![A-Z0-9-])", clean.upper()):
                if full.split("/")[0].lstrip("0") == key_up[1:].lstrip("0"):
                    tier1_matched_codes.add(full)

        is_sold = has_sold_html or bool(SNKR_SOLD_TEXT_RE.search(clean))
        p_jpy = int(price_matches[-1].replace(",", ""))
        if not (3000 <= p_jpy <= 30000000):
            continue

        if name_ok:
            (exact_sold_jpy if is_sold else exact_active_jpy).append(p_jpy)
        elif is_promo:
            (promo_sold_jpy if is_sold else promo_active_jpy).append(p_jpy)
        else:
            continue
        # 真實 SNKR HTML 嘅 product tile href 係絕對 URL：
        # href="https://snkrdunk.com/apparels/<id>/used/<listing_id>"
        # 唔係相對路徑；之前 regex 只認 href="/apparels/..."，
        # 真 HTML 全部 0 match，28 張全部 fallback 搜尋 link。
        # 只搜尋 anchor 開頭 tag（第一個 ">" 之前），
        # 避免捉到後面 tile 嘅 href 俾錯版 product。
        opening_tag = raw_b.split(">", 1)[0]
        href_m = re.search(
            r'href="(?:https://snkrdunk\.com)?(/apparels/\d+)(?:/used/\d+)?[^"]*"',
            opening_tag,
        )
        if href_m:
            matched_links.append(
                (p_jpy, is_sold, name_ok, f"https://snkrdunk.com{href_m.group(1)}")
            )

    if is_tier1_hash and len(tier1_matched_codes) != 1:
        _bump("tier1_ambiguous" if len(tier1_matched_codes) > 1 else "tier1_no_full_code")
        return 0.0, 0, "", "", None

    def _pick_link(ref_jpy, p_type, want_exact):
        # 揀返出參考價嗰張 listing 嘅 product；揀唔到就回 ""，
        # caller 先 fallback 搜尋 link，唔好亂俾另一版 product。
        want_sold = p_type == "SOLD"
        for price, sold, exact, url in matched_links:
            if exact == want_exact and sold == want_sold and price == ref_jpy:
                return url
        for price, sold, exact, url in matched_links:
            if exact == want_exact and sold == want_sold:
                return url
        return ""

    exact_floor = _select_robust_active_floor(exact_active_jpy)
    # 方案 A 要用同 product ASK 同 SOLD 比較，唔論 extra 有冇傳入
    # 都要計（舊版只喺 extra 唔係 None 先計，參考價用跨池 floor）。
    sold_jpy, _t = _select_snkr_reference(exact_sold_jpy, 0)
    # ASK 只可以嚟自出 SOLD 參考價嗰個 product：之前 sold/active
    # 跨 product 混池，Vaporeon 016/080 SOLD 係 Mirror 版
    # ¥138,000，ASK ¥49,800 卻係普通版 product 嘅掛盤（Mirror
    # 版根本無 PSA10 掛牌），兩欄唔同卡（2026-12-31 審計）。
    # 揀唔到 SOLD product link 時 ASK 一律 None，唔估。
    ask_jpy = exact_floor
    if sold_jpy:
        sold_url = _pick_link(sold_jpy, "SOLD", True)
        same_product_asks = [
            price for price, sold, exact, url in matched_links
            if exact and not sold and sold_url and url == sold_url
        ]
        ask_jpy = _select_robust_active_floor(same_product_asks)
        # 合理性檢查：同 product ASK 低過 SOLD 一半以上，
        # 多數係捉錯 condition/raw 價（Gengar Master Ball
        # ASK ¥7,990 vs SOLD ¥167,800、頁面實際 ¥177,777 起），
        # 丟棄唔輸出，唔好俾下游誤用 min(SOLD, ASK) 爆價。
        if ask_jpy and ask_jpy < sold_jpy * 0.5:
            _bump("ask_sanity_reject")
            ask_jpy = 0
    if extra is not None:
        extra.update({
            "snkr_sold_jpy": sold_jpy or None,
            "snkr_sold_hkd": round(sold_jpy * jpy_to_hkd, 0) if sold_jpy else None,
            "snkr_ask_jpy": ask_jpy or None,
            "snkr_ask_hkd": round(ask_jpy * jpy_to_hkd, 0) if ask_jpy else None,
        })
    if exact_sold_jpy or ask_jpy > 0:
        # ask_jpy 有 SOLD 時係同 product+合理性檢查後嘅數，
        # 無 SOLD 時係 exact_floor（行為不變）。
        ref_jpy, p_type = _select_robust_last_sold(exact_sold_jpy, ask_jpy)
        if p_type == "ASK" and exact_sold_jpy:
            _bump("ref_ask_below_sold")
        if ref_jpy > 0:
            return (round(ref_jpy * jpy_to_hkd, 0), ref_jpy, p_type,
                    _pick_link(ref_jpy, p_type, True))

    # 無卡名吻合嘅 promo pool fallback 已移除：配唔到同名同號就回 0，
    # 張卡唔上網站，好過用錯卡價（fail-closed）。
    return 0.0, 0, "", "", None


_SNKR_SOLD_DATE_CACHE = {}

def _snkr_sold_date_from_used_items(items, ref_jpy):
    """SNKR 無 soldAt 欄位；已售 listing 嘅 updatedAt 係最後交易狀態
    更新時間（鑑定中/到着待ち/取引完了），係公開數據入面最接近
    成交日嘅時間戳。只揀 PSA10、已售、價錢同參考價吻合嗰筆；
    吻合唔到回 None，唔估。回傳 JST 日期 YYYY-MM-DD。"""
    for it in items or []:
        if it.get("wearCount") != "tradingCardSingleConditionPSA10":
            continue
        if not it.get("isDisplaySold"):
            continue
        if int(it.get("price") or 0) != int(ref_jpy or 0):
            continue
        raw = it.get("updatedAt") or ""
        try:
            dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        except ValueError:
            continue
        return dt.astimezone(timezone(timedelta(hours=9))).strftime("%Y-%m-%d")
    return None

def fetch_snkr_last_sold_date(session, product_url, ref_jpy, http_stats=None):
    """由 /v1/apparels/{id}/used 拎已售 PSA10 listing 日期，fail-safe。"""
    m = re.search(r"/apparels/(\d+)", product_url or "")
    if not m or not ref_jpy:
        return None
    cache_key = (m.group(1), int(ref_jpy))
    if cache_key in _SNKR_SOLD_DATE_CACHE:
        return _SNKR_SOLD_DATE_CACHE[cache_key]
    date = None
    try:
        res = session.get(
            f"https://snkrdunk.com/v1/apparels/{m.group(1)}/used?page=1&perPage=20",
            timeout=15)
        if http_stats is not None:
            k = f"HTTP_{res.status_code}"
            http_stats[k] = http_stats.get(k, 0) + 1
        if res.status_code == 200:
            date = _snkr_sold_date_from_used_items(
                (res.json() or {}).get("apparelUsedItems"), ref_jpy)
    except Exception:
        date = None
    _SNKR_SOLD_DATE_CACHE[cache_key] = date
    return date


def get_snkrdunk_price(
    session, search_key: str, jp_name_hint: str, variant_tag: str, edition_tag: str,
    jpy_to_hkd: float, old_back_spec: dict | None = None, http_stats: dict | None = None,
    diag: dict | None = None, promo_variant_tag: str = "",
    extra: dict | None = None, mirror_tag: str = ""
):
    def _reason(r):
        if diag is not None:
            diag["miss_reason"] = r
    if not search_key:
        return 0.0, 0, "", "", None

    key_up = search_key.upper()
    is_no_code = key_up.startswith("NO.")
    is_tier1_hash = key_up.startswith("#")
    is_promo = ("-P" in key_up) or key_up.endswith("/PLAY") or key_up.endswith("/T") or key_up.endswith("/P")

    if not is_no_code and not is_tier1_hash and "/" not in search_key:
        return 0.0, 0, "", "", None
    if not jp_name_hint:
        # 無日文名對照就無從做卡名一致性檢查，一律 fail-closed（promo 都唔例外）
        _reason("NO_JP_NAME")
        return 0.0, 0, "", "", None
    if is_no_code and old_back_spec is None:
        return 0.0, 0, "", "", None
    if _ambiguous_variants(key_up, jp_name_hint) and not promo_variant_tag:
        # 同號多 variant、標題無寫邊版：配邊個 SNKR product 都係估，
        # fail-closed 等審計，唔好用錯 variant 價（Flareon 001/T、
        # Pikachu 064/XY-P，2026-12-16 審計；Arceus LV.X 011/017
        # 草&炎/雷&超 deck 版，2026-12-20 審計）。
        _reason("AMBIGUOUS_PROMO_VARIANT")
        return 0.0, 0, "", "", None
    if (key_up, jp_name_hint) in AMBIGUOUS_EDITION_KEYS and not edition_tag:
        # 標題/aspects 無寫 edition 嘅 Charizard G 002/016：
        # 預設 unlimited 已兩次配錯 1ED 真卡，fail-closed 等審計 override。
        _reason("EDITION_AMBIGUOUS")
        return 0.0, 0, "", "", None

    queries = []
    if is_no_code:
        num_part = search_key.split(".", 1)[1]
        padded_3 = num_part.zfill(3)
        norm_key = f"NO.{padded_3}"
        ob_prefix = old_back_spec.get("prefix", "")
        ob_set = old_back_spec.get("set_code", "")
        ob_jp_kw = old_back_spec.get("jp_set_kw", "")
        ob_no_rarity = old_back_spec.get("no_rarity", False)
        full_jp_name = f"{ob_prefix}{jp_name_hint}".strip()

        if ob_no_rarity:
            queries.append(f"No.{padded_3} {full_jp_name} マークなし".strip())
        if ob_set:
            queries.append(f"{ob_set} No.{padded_3} {full_jp_name}".strip())
        if ob_jp_kw:
            queries.append(f"No.{padded_3} {full_jp_name} {ob_jp_kw}".strip())
        queries.append(f"No.{padded_3} {full_jp_name}".strip())
        if ob_prefix:
            queries.append(f"{full_jp_name} 旧裏".strip())
    elif is_tier1_hash:
        norm_key = search_key
        num = search_key[1:]
        queries.append(f"{num} {jp_name_hint}")
        if variant_tag:
            queries.append(f"{num} {jp_name_hint} {variant_tag.split('+')[0]}")
    else:
        left, right = search_key.split("/", 1)
        norm_key = f"{left.zfill(3)}/{right.zfill(3)}" if (left.isdigit() and right.isdigit()) else search_key
        if jp_name_hint:
            promo_q = _promo_variant_query_word(search_key, promo_variant_tag, jp_name_hint)
            if promo_q:
                # 同號多 variant：加 variant 日文字先搵得返真 product
                # （例 Daiichi Pan -> ポケモンパン、Trainers Mag -> トレーナーズマガジン）
                queries.append(f"{norm_key} {jp_name_hint} {promo_q}")
            queries.append(f"{norm_key} {jp_name_hint}")
            if not is_promo and edition_tag == "1ED":
                queries.append(f"{norm_key} {jp_name_hint} 1ED")
            elif not is_promo and edition_tag == "UNLI":
                queries.append(f"{norm_key} {jp_name_hint} 再販")
        queries.append(f"{norm_key}")
        if is_promo:
            queries.append(f"{right} {left} {jp_name_hint}".strip() if jp_name_hint else f"{right} {left}")
            if right == "P":
                # SNKR eカード promo 標題格式 [e-P 013]，用呢個 query 先搵得返真 product
                queries.append(f"e-P {left} {jp_name_hint}".strip())

    for q_str in dict.fromkeys(queries):
        url = (
            f"https://snkrdunk.com/search?keywords={urllib.parse.quote(q_str)}"
            f"&brandIds=pokemon&itemConditions=psa_10&sort=latest"
        )
        try:
            res = session.get(url, timeout=15)
            code_key = f"HTTP_{res.status_code}"
            if http_stats is not None:
                http_stats[code_key] = http_stats.get(code_key, 0) + 1
            if res.status_code == 200:
                hkd_p, jpy_p, price_type, product_url = _parse_snkr_jp_search_html(
                    res.text or "", norm_key, jp_name_hint, variant_tag,
                    edition_tag, jpy_to_hkd, old_back_spec=old_back_spec, diag=diag,
                    promo_variant_tag=promo_variant_tag, extra=extra,
                    mirror_tag=mirror_tag
                )
                if hkd_p > 0:
                    # link 跟返配對嗰版 product；捉唔到 href 先 fallback
                    # 搜尋 link（兩版混埋，唔好過錯版 product）。
                    return hkd_p, jpy_p, product_url or url, price_type, None
        except Exception as e:
            if http_stats is not None:
                err_key = f"ERR_{type(e).__name__}"
                http_stats[err_key] = http_stats.get(err_key, 0) + 1
    # miss 分類：邊一關擋走晒，決定修名表/suffix/variant 定 SNKR 真係無卡
    if diag is not None and "miss_reason" not in diag:
        if diag.get("tier1_ambiguous"):
            _reason("TIER1_AMBIGUOUS")
        elif diag.get("full_match"):
            _reason("PRICE_OR_TIER1")  # 配到但價錢範圍/tier1 完整卡號問題
        elif diag.get("edition_reject") and not diag.get("name_reject"):
            _reason("EDITION_ONLY")
        elif diag.get("non_jp_reject") and not diag.get("name_reject"):
            _reason("NON_JP_SNKR")
        elif diag.get("promo_variant_reject") and not diag.get("name_reject"):
            _reason("PROMO_VARIANT_ONLY")
        elif diag.get("variant_reject") and not diag.get("name_reject"):
            _reason("VARIANT_ONLY")
        elif diag.get("name_reject"):
            _reason("NAME_MISMATCH")
        elif diag.get("code_match"):
            _reason("OLD_BACK_OR_OTHER")
        else:
            _reason("NO_SNKR_LISTING")  # SNKR 搜尋無同號 listing：無卡或 suffix 格式唔同
    return 0.0, 0, "", "", None


def load_existing_state() -> dict:
    try:
        if os.path.exists("deals_data.json"):
            with open("deals_data.json", "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception:
        pass
    return {}


def save_payload(payload: dict, path: str = "deals_data.json") -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


# ================= 自建 card mapping（2026-12-16 第一期：只記錄，唔用嚟查價） =================
# 每輪成功配對（卡號+日文名+variant+edition+舊背 -> SNKR product 頁）永久記低，
# 見過一次唔再 miss 第二次。只記 product 頁（/apparels/），搜尋頁 fallback 唔記，
# 避免將未驗證配對寫入 database。查價仍然行原本搜尋配對，mapping 唔影響入選。
CARD_MAPPING_PATH = "card_mapping.json"


def load_card_mapping() -> dict:
    try:
        with open(CARD_MAPPING_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("cards"), dict):
            if not isinstance(data.get("negative_cache"), dict):
                data["negative_cache"] = {}
            return data
    except Exception:
        pass
    return {"version": 1, "cards": {}, "negative_cache": {}}


def save_card_mapping(mapping: dict) -> None:
    with open(CARD_MAPPING_PATH, "w", encoding="utf-8") as f:
        json.dump(mapping, f, ensure_ascii=False, indent=1, sort_keys=True)


def record_card_mapping(mapping: dict, key: str, jp_hint: str, variant_tag: str,
                        edition_tag: str, old_back_cache_key, snkr_url: str,
                        price_type: str, seen_at: str) -> bool:
    """記錄一次成功配對。回傳 True = 新卡（之前未見過）。"""
    if not snkr_url or "/apparels/" not in snkr_url:
        return False
    map_key = "|".join([key, jp_hint or "", variant_tag or "",
                        edition_tag or "", str(old_back_cache_key or "")])
    cards = mapping.setdefault("cards", {})
    entry = cards.get(map_key)
    if entry is None:
        cards[map_key] = {
            "search_key": key,
            "jp_name": jp_hint,
            "variant": variant_tag or "",
            "edition": edition_tag or "",
            "old_back": str(old_back_cache_key or ""),
            "snkr_url": snkr_url,
            "last_price_type": price_type,
            "first_seen": seen_at,
            "last_seen": seen_at,
            "hit_count": 1,
        }
        return True
    entry["snkr_url"] = snkr_url
    entry["last_price_type"] = price_type
    entry["last_seen"] = seen_at
    entry["hit_count"] = int(entry.get("hit_count") or 0) + 1
    return False


# ================= SNKR negative cache（2026-12-21 P2b） =================
# NO_SNKR_LISTING（搜尋確認無同號 listing）嘅 card_key 記入 card_mapping.json
# 嘅 negative_cache，TTL 4 日內跳過 lookup，慳 cap 額度同減 429 風險。
# 只記「確認冇」：HTTP 錯誤/429 嗰輪唔記（可能係暫時故障）；過期自動重查，
# SNKR 之後上架都唔會永久漏。唔硬配近似款，護欄不變。
NEGATIVE_CACHE_TTL_DAYS = 4


def negative_cache_key(key, jp_hint, variant_tag, edition_tag, ob_cache, promo_v_tag) -> str:
    return "|".join([key or "", jp_hint or "", variant_tag or "",
                     edition_tag or "", str(ob_cache or ""), promo_v_tag or ""])


def _parse_iso_dt(value):
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def is_negative_cached(mapping: dict, neg_key: str, now_dt) -> bool:
    entry = (mapping.get("negative_cache") or {}).get(neg_key)
    if not entry:
        return False
    expires = _parse_iso_dt(entry.get("expires_at") if isinstance(entry, dict) else entry)
    return bool(expires and expires > now_dt)


def record_negative_cache(mapping: dict, neg_key: str, now_dt,
                          ttl_days: int = NEGATIVE_CACHE_TTL_DAYS) -> None:
    cache = mapping.setdefault("negative_cache", {})
    # 順手清過期，檔案唔好無限大
    for k in [k for k, v in cache.items()
              if not is_negative_cached(mapping, k, now_dt)]:
        del cache[k]
    cache[neg_key] = {
        "recorded_at": now_dt.isoformat(),
        "expires_at": (now_dt + timedelta(days=ttl_days)).isoformat(),
    }


def _notify_safely(label: str, notify_fn):
    """通知失敗只記錄，唔可以阻數據保存/發布。"""
    try:
        return notify_fn()
    except Exception as e:
        print(f"{label} notification failed (non-blocking, data already saved): {e}")
        return []


def _deal_total_hkd(d) -> float:
    return (d.get("ebay_current_hkd") or 0) + (d.get("ebay_shipping_hkd") or 0)


def send_discord_alerts(new_deals: list, scan_time_str: str, is_test: bool = False) -> list:
    """回傳真係成功送出嘅 eBay item ids（最多頭 5 張）；失敗時 raise，畀 caller 安全處理。"""
    webhook_url = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
    if not webhook_url or not new_deals:
        return []

    sent_deals = new_deals[:5]
    embeds = []
    for d in sent_deals:
        epn_url = d.get("ebay_url") or build_ebay_itm_url(d["ebay_item_id"], with_epn=True)
        fallback_q = urllib.parse.quote(f"{d.get('search_key', '')}")
        snkr_url = d.get("snkr_url") or f"https://snkrdunk.com/search?keywords={fallback_q}&brandIds=pokemon&itemConditions=psa_10&sort=latest"
        total_cost = int(d["ebay_current_hkd"] + d["ebay_shipping_hkd"])
        is_bin = d.get("listing_type") == "BIN"
        type_label = "BUY IT NOW" if is_bin else (f"URGENT ({d['hours_left']}h)" if d["hours_left"] <= 2.0 else f"T-{d['hours_left']}h · {d['bids_count']} bids")
        seller_str = f"{d.get('seller_feedback_pct', '—')}% ({d.get('seller_feedback_score', 0)})"
        is_ask = d.get("snkr_price_type") == "ASK"
        snkr_field_name = "SNKRDUNK 最低掛盤 (ASK)" if is_ask else "SNKRDUNK 最新已售價 (SOLD)"
        snkr_ref_hkd = d.get("snkr_ref_hkd") or d.get("snkr_last_sold_hkd") or 0
        snkr_ref_jpy = d.get("snkr_ref_jpy") or d.get("snkr_last_sold_jpy") or 0
        shipping_note = "（運費估算/未確認）" if d.get("shipping_unknown") else ""

        high_value_flag = "⚠️ HK$50,000+ 高價卡已上網站，請人手 double check 真偽/配對 | " if total_cost >= HIGH_VALUE_NOTIFY_HKD else ""
        embeds.append({
            "title": f"{high_value_flag}[{'一口價' if is_bin else '拍賣現價·未截標'}] 低過 SNKR {d['spread_pct']}% (平 HK${int(d['spread_hkd']):,}) | {d['series']}",
            "description": f"**[{d['card_name']}]({epn_url})**\n[核對 SNKRDUNK 日本站成交及掛盤 ↗]({snkr_url})",
            "url": epn_url,
            "color": 3447003 if is_bin else 1096065,
            "fields": [
                {"name": "eBay 現價 + 運費估算", "value": f"HK${int(d['ebay_current_hkd']):,} (+HK${int(d['ebay_shipping_hkd']):,}{shipping_note})\n總成本估算: **HK${total_cost:,}**", "inline": True},
                {"name": snkr_field_name, "value": f"HK${int(snkr_ref_hkd):,}\n(¥{int(snkr_ref_jpy):,})", "inline": True},
                {"name": "Status / Seller", "value": f"**{type_label}**\nSeller: {seller_str}", "inline": True}
            ],
            "footer": {"text": f"SLABRADAR · 折數 = 低過 SNKR 參考價 % · {scan_time_str}"}
        })

    payload = {
        "username": "SLABRADAR // Arbitrage Desk",
        "content": "**[TEST ALERT] SLABRADAR Discord Webhook Connected Successfully**" if is_test else f"**New JP PSA 10 Arbitrage Signal ({len(new_deals)} detected)**",
        "embeds": embeds
    }
    res = cffi_req.post(webhook_url, json=payload, timeout=15)
    if res.status_code in (200, 204):
        print(f"Discord Webhook sent {len(embeds)} alert(s) successfully.")
        return [d["ebay_item_id"] for d in sent_deals]
    raise RuntimeError(f"Discord Webhook failed with HTTP {res.status_code}: {res.text}")


def _create_and_publish_threads_media(user_id: str, token: str, payload: dict) -> str:
    create_res = cffi_req.post(f"{THREADS_API_BASE}/{user_id}/threads", data=payload, timeout=20)
    if create_res.status_code not in (200, 201):
        raise RuntimeError(f"Threads container creation failed ({create_res.status_code}): {create_res.text}")
    creation_id = create_res.json().get("id")
    if not creation_id:
        raise RuntimeError(f"Threads container missing id: {create_res.text}")
    time.sleep(3)
    pub_res = cffi_req.post(f"{THREADS_API_BASE}/{user_id}/threads_publish", data={"creation_id": creation_id, "access_token": token}, timeout=20)
    if pub_res.status_code not in (200, 201):
        raise RuntimeError(f"Threads publish failed ({pub_res.status_code}): {pub_res.text}")
    return pub_res.json().get("id", "")


def post_single_thread(user_id: str, token: str, deal: dict, is_test: bool = False) -> str:
    total_cost = int(deal["ebay_current_hkd"] + deal["ebay_shipping_hkd"])
    snkr_hkd = int(deal.get("snkr_ref_hkd") or deal.get("snkr_last_sold_hkd") or 0)
    snkr_label = "SNKRDUNK 最低掛盤 (ASK)" if deal.get("snkr_price_type") == "ASK" else "SNKRDUNK 最新已售價 (SOLD)"
    mode_line = "🛒 類型：一口價 Buy It Now" if deal.get("listing_type") == "BIN" else f"⏳ 拍賣現價 · 未截標，剩餘 {deal['hours_left']} 小時（{deal['bids_count']} 出價）"
    shipping_note = "（運費估算/未確認）" if deal.get("shipping_unknown") else ""
    prefix = "【測試出文】" if is_test else "【日版 PSA 10 價差雷達】"
    text = (
        f"{prefix} {deal['card_name']}\n"
        f"🏷️ 卡號：{deal.get('search_key') or deal['series']}\n"
        f"{mode_line}\n"
        f"💰 eBay 連運費估算約：HK${total_cost:,}{shipping_note}\n"
        f"🇯🇵 {snkr_label}：約 HK${snkr_hkd:,}\n"
        f"📉 現價低過 SNKR 參考價約：{deal['spread_pct']}%\n\n"
        f"完整比價與即時盤源見留言 👇\n"
        f"#PokemonTCG #PSA10 #寶可夢卡牌 #日版卡 #SlabRadar"
    )[:495]

    container_payload = {"access_token": token, "text": text}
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
            target_url = f"{SITE_URL}/?q={urllib.parse.quote(search_key, safe='/-.')}" if search_key else SITE_URL
            _create_and_publish_threads_media(user_id, token, {
                "access_token": token,
                "media_type": "TEXT",
                "text": f"🔍 直接定位此卡比價與即時連結：\n{target_url}\n（數據僅供市場研究與收藏參考，實際成交以官方平台為準）",
                "reply_to_id": post_id
            })
        except Exception as reply_err:
            print(f"Threads reply skipped/failed (non-blocking): {reply_err}")
    return post_id


def send_threads_alerts(deals: list, remaining_quota: int = MAX_THREADS_PER_DAY, is_test: bool = False) -> list:
    user_id = os.environ.get("THREADS_USER_ID", "").strip()
    token = os.environ.get("THREADS_ACCESS_TOKEN", "").strip()
    if not user_id or not token or not deals:
        return []
    if not is_test and remaining_quota <= 0:
        return []

    limit = 1 if is_test else min(MAX_THREADS_PER_RUN, remaining_quota)
    target_deals = deals[:1] if is_test else [d for d in deals if float(d.get("spread_pct", 0)) >= MIN_THREADS_SPREAD_PCT][:limit]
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


def fetch_ebay_listings(
    token: str, marketplace_id: str, currency: str, min_price: int,
    listing_type: str, query: str, limit: int = 200,
    max_pages: int = MAX_EBAY_PAGES, now_utc: datetime | None = None,
    max_price: int | None = None, sort: str | None = None
):
    all_items = []
    pages_to_fetch = max_pages if listing_type == "AUCTION" else 1

    for page in range(pages_to_fetch):
        price_range = f"{min_price}..{max_price}" if max_price else f"{min_price}.."
        params = {
            "q": query,
            "category_ids": "183454",
            "aspect_filter": "categoryId:183454,Professional Grader:{Professional Sports Authenticator (PSA)}",
            "filter": f"buyingOptions:{{{'AUCTION' if listing_type == 'AUCTION' else 'FIXED_PRICE'}}},price:[{price_range}],priceCurrency:{currency}",
            "sort": sort or ("endingSoonest" if listing_type == "AUCTION" else "newlyListed"),
            "limit": str(limit),
            "offset": str(page * limit)
        }
        res = cffi_req.get(
            "https://api.ebay.com/buy/browse/v1/item_summary/search",
            headers={"Authorization": f"Bearer {token}", "X-EBAY-C-MARKETPLACE-ID": marketplace_id},
            params=params,
            timeout=20
        )
        res.raise_for_status()
        items = res.json().get("itemSummaries", [])
        if not items:
            break

        for it in items:
            it["_marketplace_id"] = marketplace_id
        all_items.extend(items)

        if len(items) < limit:
            break

        if listing_type == "AUCTION" and now_utc is not None:
            last_end_str = items[-1].get("itemEndDate", "")
            if last_end_str:
                try:
                    last_end_dt = datetime.fromisoformat(last_end_str.replace("Z", "+00:00"))
                    if (last_end_dt - now_utc).total_seconds() / 3600.0 > MAX_HOURS_LEFT:
                        break
                except Exception:
                    pass

        if page < pages_to_fetch - 1:
            time.sleep(0.2)

    return all_items


def scan_and_export():
    hk_tz = timezone(timedelta(hours=8))
    now_hk_dt = datetime.now(hk_tz)
    now_hk_str = now_hk_dt.strftime("%Y-%m-%d %H:%M HKT")
    generated_at = format_iso_with_tz(now_hk_dt)
    now_date_str = now_hk_dt.strftime("%Y-%m-%d")
    now_mmdd_str = now_hk_dt.strftime("%m/%d")
    now_ts = int(time.time())

    sample_deal = {
        "card_name": "[TEST] 2018 Pokemon Japanese Yokohama's Pikachu Promo 282/SM-P PSA 10",
        "series": "JP PSA 10 · 282/SM-P",
        "search_key": "282/SM-P",
        "ebay_url": build_ebay_itm_url("377651849662", with_epn=True),
        "snkr_url": "https://snkrdunk.com/search?keywords=282%2FSM-P%20%E3%83%94%E3%82%AB%E3%83%81%E3%83%A5%E3%82%A6&brandIds=pokemon&itemConditions=psa_10&sort=latest",
        "snkr_price_type": "SOLD",
        "listing_type": "AUCTION",
        "image_url": "",
        "ebay_item_id": "377651849662",
        "ebay_current_hkd": 5380,
        "ebay_shipping_hkd": 150,
        "shipping_estimated": True,
        "shipping_unknown": True,
        "bids_count": 11,
        "hours_left": 1.4,
        "item_end_time": None,
        "seller_feedback_pct": 99.6,
        "seller_feedback_score": 428,
        "snkr_ref_hkd": 6850,
        "snkr_ref_jpy": 139500,
        "snkr_last_sold_hkd": 6850,
        "snkr_last_sold_jpy": 139500,
        "spread_hkd": 1320,
        "spread_pct": 19.3
    }

    if os.environ.get("TEST_THREADS", "").strip().lower() == "true":
        send_threads_alerts([sample_deal], is_test=True)
        return
    if os.environ.get("TEST_DISCORD", "").strip().lower() == "true":
        send_discord_alerts([sample_deal], now_hk_str, is_test=True)
        return

    client_id = os.environ.get("EBAY_CLIENT_ID", "").strip()
    client_secret = os.environ.get("EBAY_CLIENT_SECRET", "").strip()
    if not client_id or not client_secret:
        print("Notice: EBAY_CLIENT_ID / EBAY_CLIENT_SECRET not configured yet.")
        return

    old_state = load_existing_state()
    alerted_history = {k: v for k, v in old_state.get("alerted_history", {}).items() if isinstance(v, (int, float)) and (now_ts - v) < ALERT_TTL_SECONDS}
    threads_posted_history = {k: v for k, v in old_state.get("threads_posted_history", {}).items() if isinstance(v, (int, float)) and (now_ts - v) < ALERT_TTL_SECONDS}

    prev_watchlist = {}
    for raw_k, snap in (old_state.get("closing_watchlist") or {}).items():
        # ASK watchlist 保留並標示類型，唔再靜靜丟棄。
        if not isinstance(snap, dict):
            continue
        cid = extract_clean_ebay_item_id(snap.get("ebay_item_id") or raw_k, snap.get("ebay_url"))
        if cid and cid not in BANNED_EBAY_ITEM_IDS:
            snap["ebay_item_id"] = cid
            if not watchlist_snapshot_is_trusted(snap):
                # 守衛前錯配/未核實 variant·edition 嘅舊 snap：唔延續、
                # 唔結標入歷史。今輪仲係 candidate 嘅會用守衛重新配對。
                print(f"  ! Untrusted legacy watchlist snap dropped: {cid} {snap.get('search_key')} {snap.get('snkr_url')}")
                continue
            snap["ebay_url"] = build_ebay_itm_url(cid, snap.get("ebay_url"), with_epn=True)
            normalize_snkr_price_fields(snap)
            snap.setdefault("shipping_estimated", bool(snap.get("shipping_unknown")))
            snap.setdefault("shipping_unknown", False)
            prev_watchlist[cid] = snap

    raw_historical_deals = []
    for h in old_state.get("historical_deals", []):
        if h.get("verified_sold") is True:
            cid = extract_clean_ebay_item_id(h.get("ebay_item_id"), h.get("ebay_url"))
            if cid in BANNED_EBAY_ITEM_IDS:
                continue
            if cid:
                h["ebay_item_id"] = cid
                h["ebay_url"] = build_ebay_itm_url(cid, h.get("ebay_url"), with_epn=False)
            raw_historical_deals.append(h)

    closed_outcomes = merge_closed_outcomes(old_state.get("closed_outcomes") or [], [])
    closed_outcome_ids = {extract_clean_ebay_item_id(d.get("ebay_item_id")) for d in closed_outcomes}

    usd_to_hkd, jpy_to_hkd, fx_to_hkd, fx_meta = get_live_fx_rates_with_meta()
    now_utc = datetime.now(timezone.utc)
    print(f"Live FX -> 1 USD = {usd_to_hkd} HKD | 100 JPY = {round(jpy_to_hkd * 100, 2)} HKD | 1 AUD = {round(fx_to_hkd['AUD'], 4)} HKD | 1 GBP = {round(fx_to_hkd['GBP'], 4)} HKD")

    token = get_ebay_oauth_token(client_id, client_secret)
    min_usd = int(MIN_EBAY_BID_HKD / usd_to_hkd)
    min_aud = int(MIN_EBAY_BID_HKD / fx_to_hkd["AUD"])
    min_gbp = int(MIN_EBAY_BID_HKD / fx_to_hkd["GBP"])

    high_min_usd = int(HIGH_VALUE_PRIORITY_HKD / usd_to_hkd)
    high_min_aud = int(HIGH_VALUE_PRIORITY_HKD / fx_to_hkd["AUD"])
    high_min_gbp = int(HIGH_VALUE_PRIORITY_HKD / fx_to_hkd["GBP"])

    auction_summaries = fetch_ebay_listings(token, "EBAY_US", "USD", min_usd, "AUCTION", "pokemon (japanese,jpn,jp) psa 10", limit=200, max_pages=MAX_EBAY_PAGES, now_utc=now_utc)
    bin_summaries = fetch_ebay_listings(token, "EBAY_US", "USD", min_usd, "BIN", "pokemon (japanese,jpn,jp) psa 10", limit=100, max_pages=1, now_utc=now_utc)

    # BIN 分價位段補掃：newlyListed 只睇到最新 100，舊 BIN／平 BIN 入唔到。
    # 每段 sort=price（平到貴），段內最平嗰批最有機會低水；dedupe 之後先入 candidates。
    # 段界用 HKD 換算：HK$2.5k–5k / 5k–10k / 10k–20k / 20k+（無上限）。
    # 20k+ 段專掃高價 BIN 最平 100 張：high-value BIN 線只睇最新 100，
    # 舊掛盤永遠入唔到，呢段補返嗰個漏位。
    for lo_hkd, hi_hkd in [(2500, 5000), (5000, 10000), (10000, 20000), (20000, None)]:
        band_label = f"HK${lo_hkd}-{hi_hkd}" if hi_hkd else f"HK${lo_hkd}+"
        try:
            band = fetch_ebay_listings(
                token, "EBAY_US", "USD", int(lo_hkd / usd_to_hkd), "BIN",
                "pokemon (japanese,jpn,jp) psa 10", limit=100, max_pages=1,
                now_utc=now_utc,
                max_price=int(hi_hkd / usd_to_hkd) if hi_hkd else None,
                sort="price",
            )
            bin_summaries.extend(band)
            print(f"  + BIN price band {band_label}: {len(band)} items")
        except Exception as e:
            print(f"  ! BIN price band {band_label} skipped: {e}")

    extra_sources = [
        ("EBAY_US (HIGH-VALUE >=HK$7.5k ALL)", "EBAY_US", "USD", high_min_usd, "AUCTION", "psa 10", 200),
        ("EBAY_US (HIGH-VALUE BIN >=HK$7.5k)", "EBAY_US", "USD", high_min_usd, "BIN", "psa 10", 100),
        ("EBAY_US (promo-suffix no-jp title)", "EBAY_US", "USD", min_usd, "AUCTION", "(sm-p,s-p,sv-p,xy-p,bw-p,dp-p,adv-p,pcg-p) psa 10", 150),
        ("EBAY_US (no-pokemon title >=HK$2.5k)", "EBAY_US", "USD", min_usd, "AUCTION", "(japanese,jpn,jp) psa 10", 100),
        ("EBAY_AU (AU high-value >=HK$7.5k)", "EBAY_AU", "AUD", high_min_aud, "AUCTION", "psa 10", 150),
        ("EBAY_AU (AU auctions)", "EBAY_AU", "AUD", min_aud, "AUCTION", "(japanese,jpn,jp) psa 10", 150),
        ("EBAY_AU (AU BIN)", "EBAY_AU", "AUD", min_aud, "BIN", "(japanese,jpn,jp) psa 10", 50),
        ("EBAY_GB (UK high-value >=HK$7.5k)", "EBAY_GB", "GBP", high_min_gbp, "AUCTION", "psa 10", 150),
        ("EBAY_GB (UK auctions)", "EBAY_GB", "GBP", min_gbp, "AUCTION", "(japanese,jpn,jp) psa 10", 150),
        ("EBAY_GB (UK BIN)", "EBAY_GB", "GBP", min_gbp, "BIN", "(japanese,jpn,jp) psa 10", 50),
    ]
    for label, mkt, curr, mp, ltype, q_str, lim in extra_sources:
        try:
            extra_items = fetch_ebay_listings(token, mkt, curr, mp, ltype, q_str, limit=lim, max_pages=MAX_EBAY_PAGES, now_utc=now_utc)
            (auction_summaries if ltype == "AUCTION" else bin_summaries).extend(extra_items)
            print(f"  + Extra fetch [{label}]: {len(extra_items)} items")
        except Exception as e:
            print(f"  ! Extra fetch [{label}] skipped: {e}")

    print(f"Step 1: Retrieved {len(auction_summaries)} auction entries + {len(bin_summaries)} Buy It Now entries (pre-dedupe).")

    candidates, active_ids, seen_ids = [], set(), set()
    skipped_no_code, skipped_ambiguous_old_back = 0, 0
    # Task 3B §4.1 shadow 計數：只數分類同價錢桶，唔存原始 listing，
    # 唔影響下面入選判斷（邊個 class 都照舊 continue 掉）。
    no_code_by_class = {cls: 0 for cls in NO_CODE_CLASSES}
    no_code_price_buckets_by_class = {
        cls: {bucket: 0 for bucket in NO_CODE_PRICE_BUCKETS}
        for cls in NO_CODE_CLASSES
    }

    for listing_type, items in [("AUCTION", auction_summaries), ("BIN", bin_summaries)]:
        for item in items:
            title = item.get("title", "")
            if not is_japanese_psa10(title):
                continue

            clean_id = extract_clean_ebay_item_id(item.get("itemId", ""), item.get("itemWebUrl", ""))
            if not clean_id or clean_id in seen_ids or clean_id in BANNED_EBAY_ITEM_IDS:
                continue
            seen_ids.add(clean_id)
            active_ids.add(clean_id)

            hours_left = None
            end_dt = parse_item_end_time(item.get("itemEndDate", ""))
            item_end_time = format_iso_with_tz(end_dt) if end_dt else None
            if listing_type == "AUCTION":
                if end_dt is None:
                    continue
                hours_left = round((end_dt - now_utc).total_seconds() / 3600.0, 1)
                if not (0 < hours_left <= MAX_HOURS_LEFT):
                    continue

            p_data = (item.get("currentBidPrice") if listing_type == "AUCTION" else item.get("price")) or item.get("price") or {}
            bid_curr = p_data.get("currency", "USD").upper()
            rate_hkd = fx_to_hkd.get(bid_curr, usd_to_hkd)
            ebay_hkd = round(float(p_data.get("value", 0)) * rate_hkd, 0)
            if ebay_hkd < MIN_EBAY_BID_HKD:
                continue

            s_key = extract_strict_card_code(title)
            if not s_key:
                s_key = extract_tier1_hash_code(title)
            if not s_key:
                skipped_no_code += 1
                no_code_class = classify_no_code(title)
                no_code_by_class[no_code_class] += 1
                no_code_price_buckets_by_class[no_code_class][
                    no_code_price_bucket(ebay_hkd)
                ] += 1
                # Temporary audit log: inspect titles the strict card-code
                # extractor rejects, to tell real cards from noise before
                # widening the extractor. Grep "NO_CODE" in the run log.
                # class= 係 Task 3B §4.1 shadow 分類，同 metadata 計數對照。
                print(
                    "NO_CODE\t"
                    f"class={no_code_class}\t"
                    f"{listing_type}\t"
                    f"item_id={clean_id}\t"
                    f"price={bid_curr} {p_data.get('value', 0)}"
                    f" (~HK${ebay_hkd:,.0f})\t"
                    f"ends={item_end_time or '-'}\t"
                    f"title={title}"
                )
                continue

            ob_spec = None
            if s_key.upper().startswith("NO."):
                ob_spec = extract_old_back_spec(title)
                if ob_spec is None:
                    skipped_ambiguous_old_back += 1
                    continue

            ship_hkd, shipping_estimated, shipping_unknown = extract_shipping_hkd(
                item, bid_curr, fx_to_hkd, rate_hkd
            )

            img_url = (item.get("image") or {}).get("imageUrl", "")
            if img_url.startswith("http://"):
                img_url = img_url.replace("http://", "https://", 1)

            seller = item.get("seller") or {}
            candidates.append({
                "raw_title": title,
                "search_key": s_key,
                "old_back_spec": ob_spec,
                "jp_name_hint": extract_jp_name_hint(title),
                "variant_tag": extract_variant_tag(title),
                "promo_variant_tag": extract_promo_variant_tag(
                    title, s_key, extract_jp_name_hint(title)),
                "mirror_tag": extract_mirror_tag(title),
                "edition_tag": KNOWN_EDITION_OVERRIDES.get(clean_id) or extract_edition_tag(title, item),
                "listing_type": listing_type,
                "marketplace_id": item.get("_marketplace_id", "EBAY_US"),
                "image_url": img_url,
                "ebay_item_id": clean_id,
                "ebay_url": build_ebay_itm_url(clean_id, item.get("itemWebUrl", ""), with_epn=True),
                "ebay_current_hkd": ebay_hkd,
                "ebay_shipping_hkd": ship_hkd,
                "shipping_estimated": shipping_estimated,
                "shipping_unknown": shipping_unknown,
                "bids_count": int(item.get("bidCount", 0)),
                "hours_left": hours_left,
                "item_end_time": item_end_time,
                "estimated_quantity": extract_estimated_quantity(item),
                "seller_feedback_pct": float(seller.get("feedbackPercentage", 0) or 0),
                "seller_feedback_score": int(seller.get("feedbackScore", 0) or 0)
            })

    # SNKR lookup 優先次序（cap 撞爆時尾段先俾擋，所以排前面要係最唔想漏嘅）：
    # 1) 上輪 watchlist（要延續追蹤結標）2) 12 小時內截標拍賣（就截標先）
    # 3) 高價 HK$10,000+（eBay 連運費計，貴先）
    # 4) BIN 平先（分價位段補掃入嚟嘅平 BIN，之前排尾段俾 cap 擋晒）
    # 5) 其餘拍賣按截標時間
    # 高價 tier 放 12 小時拍賣之後：就截標嗰批錯過今輪可能已經結標、冇得追；
    # 高價 BIN 同 12 小時外拍賣下一輪（約 30 分鐘後）仲查得返，唔應該擠走就截標嗰批。
    # 但高價排喺平 BIN 同其餘拍賣之前，cap 真係截斷嗰陣先截低價，唔截高價。
    def _snkr_priority(c):
        is_auction = c["listing_type"] == "AUCTION"
        hours = c["hours_left"] or 99.0
        total_hkd = c["ebay_current_hkd"] + c["ebay_shipping_hkd"]
        if is_auction and hours <= 12:
            bucket, secondary = 1, hours
        elif total_hkd >= 10000:
            bucket, secondary = 2, -total_hkd
        elif not is_auction:
            bucket, secondary = 3, c["ebay_current_hkd"]
        else:
            bucket, secondary = 4, hours
        return (c["ebay_item_id"] not in prev_watchlist, bucket, secondary)
    candidates.sort(key=_snkr_priority)
    print(f"Step 2: {len(candidates)} strict-coded candidates passed filters ({skipped_no_code} skipped no code, {skipped_ambiguous_old_back} skipped ambiguous old-back).")

    session = cffi_req.Session(impersonate="chrome124")
    auction_deals, new_watchlist, snkr_cache, scored_preview = [], {}, {}, []
    snkr_extra_cache = {}
    snapshot_rows = []
    snkr_http_stats = {}
    snkr_miss_reasons = {}
    snkr_skipped_over_cap = 0
    snkr_negative_skipped = 0
    snkr_real_lookups = 0
    card_mapping = load_card_mapping()
    card_mapping_new = 0

    historical_deals = []
    for h in raw_historical_deals:
        normalize_snkr_price_fields(h)
        h.setdefault("shipping_estimated", bool(h.get("shipping_unknown")))
        h.setdefault("shipping_unknown", False)
        if h.get("snkr_price_type") == "ASK":
            h_title = h.get("card_name", "")
            h_key = h.get("search_key") or extract_strict_card_code(h_title)
            h_key_up = (h_key or "").upper()
            h_ob_spec = extract_old_back_spec(h_title) if h_key_up.startswith("NO.") else None
            h_jp = extract_jp_name_hint(h_title)
            h_v = extract_variant_tag(h_title)
            h_is_promo_or_no = ("-P" in h_key_up) or h_key_up.endswith("/PLAY") or h_key_up.endswith("/T") or h_key_up.endswith("/P") or h_key_up.startswith("NO.")
            h_ed = "" if h_is_promo_or_no else (
                KNOWN_EDITION_OVERRIDES.get(str(h.get("ebay_item_id") or ""))
                or extract_edition_tag(h_title)
                or ("1ED" if "1ED" in (h.get("series") or "").upper() else ""))

            if is_bw_xy_edition_ambiguous(h_title, h_key or "", h_ed):
                # BW/XY 雙版、edition 未知：唔用預設 unlimited 價
                # 升級歷史紀錄，保留原 ASK 紀錄唔郁。
                historical_deals.append(h)
                continue
            new_hkd, new_jpy, new_url, new_type, new_sold_date = get_snkrdunk_price(
                session, h_key, h_jp, h_v, h_ed, jpy_to_hkd,
                old_back_spec=h_ob_spec, http_stats=snkr_http_stats,
                promo_variant_tag=extract_promo_variant_tag(h_title, h_key or "", h_jp),
                mirror_tag=extract_mirror_tag(h_title)
            )
            time.sleep(0.35)

            sold_total = float(h.get("ebay_last_sold_hkd", 0) or 0)
            if new_hkd > 0 and new_type == "SOLD" and new_hkd > sold_total:
                new_edge_hkd = round(new_hkd - sold_total, 0)
                new_edge_pct = round((new_edge_hkd / new_hkd) * 100, 1)
                win_bid_hkd = int(h.get("ebay_winning_bid_hkd") or sold_total)
                win_bid_usd = float(h.get("ebay_winning_bid_usd") or (round(win_bid_hkd / usd_to_hkd, 2) if usd_to_hkd > 0 else 0.0))
                h.update({
                    "snkr_ref_hkd": new_hkd,
                    "snkr_ref_jpy": new_jpy,
                    "snkr_last_sold_hkd": new_hkd,
                    "snkr_last_sold_jpy": new_jpy,
                    "snkr_last_sold_date": fetch_snkr_last_sold_date(session, new_url, new_jpy, http_stats=snkr_http_stats),
                    "snkr_url": new_url or h.get("snkr_url", ""),
                    "snkr_price_type": "SOLD",
                    "edge_hkd": new_edge_hkd,
                    "edge_pct": new_edge_pct,
                    "threads_sold_post": format_threads_sold_post(
                        f"#{len(historical_deals) + 1:03d}",
                        f"{h_title} ({h_key}) PSA 10",
                        win_bid_hkd, win_bid_usd, int(new_hkd), new_edge_pct, int(new_edge_hkd),
                        f"已於 {(h.get('closed_date') or now_date_str)[5:].replace('-', '/')} 結標"
                    )
                })
                historical_deals.append(h)
                print(f"  ✓ Upgraded historical ASK -> SOLD [{h_key}]: eBay HK${int(sold_total):,} vs SNKR SOLD HK${int(new_hkd):,} (-{new_edge_pct}%)")
            else:
                # 升級唔到 SOLD 就保留 ASK 參考並清楚標示，唔好靜靜丟棄歷史紀錄。
                historical_deals.append(h)
                print(f"  - Kept historical ASK [{h_key}]: no qualifying SNKR Last Sold (got {new_type or 'NONE'} HK${int(new_hkd):,} vs eBay HK${int(sold_total):,})")
        else:
            historical_deals.append(h)

    existing_hist_ids = {extract_clean_ebay_item_id(h.get("ebay_item_id")) for h in historical_deals}
    new_closed_outcomes = []
    for raw_watch_id, snap in prev_watchlist.items():
        clean_watch_id = extract_clean_ebay_item_id(snap.get("ebay_item_id") or raw_watch_id)
        if clean_watch_id and clean_watch_id not in active_ids and clean_watch_id not in closed_outcome_ids:
            final_bid_hkd, detail_status = fetch_ebay_final_sold_price(
                token, session, clean_watch_id, snap.get("marketplace_id", "EBAY_US"), fx_to_hkd, now_utc
            )
            time.sleep(0.5)
            outcome = build_closed_outcome(snap, final_bid_hkd, detail_status, now_date_str, usd_to_hkd)
            if outcome is None:
                snap["ebay_item_id"] = clean_watch_id
                snap["ebay_url"] = build_ebay_itm_url(clean_watch_id, snap.get("ebay_url"), with_epn=True)
                new_watchlist[clean_watch_id] = snap
                continue

            # 結標摘要永久保留 -12h/-2h/-1h/-10m 快照價（缺失=null），
            # raw snapshot 30 日後 prune 都唔會唔見。Fail-safe，唔影響 outcome。
            outcome.update(closing_fields_for_item(
                clean_watch_id,
                end_time=snap.get("item_end_time"),
                final_total_hkd=outcome.get("ebay_last_sold_hkd"),
            ))

            new_closed_outcomes.append(outcome)
            closed_outcome_ids.add(clean_watch_id)
            if outcome["outcome"] == "sold":
                snkr_hkd = float(outcome.get("snkr_ref_hkd") or 0)
                final_total_hkd = float(outcome.get("ebay_last_sold_hkd") or 0)
                if outcome.get("below_snkr_ref") and clean_watch_id not in existing_hist_ids:
                    # historical_deals 維持舊定義：只放低過參考價嘅成交，避免復盤數字被高價成交污染。
                    hist = dict(outcome)
                    hist["threads_sold_post"] = format_threads_sold_post(
                        f"#{len(historical_deals) + 1:03d}",
                        f"{snap.get('card_name', '')} ({snap.get('search_key', '')}) PSA 10",
                        int(final_bid_hkd), float(outcome.get("ebay_winning_bid_usd") or 0),
                        int(snkr_hkd), float(outcome.get("edge_pct") or 0), int(outcome.get("edge_hkd") or 0),
                        f"已於 {now_mmdd_str} 結標"
                    )
                    historical_deals.insert(0, hist)
                    existing_hist_ids.add(clean_watch_id)
                    print(f"  ✓ Verified sold below SNKR [{snap.get('search_key')}] ({detail_status}): total HK${int(final_total_hkd):,} vs SNKR HK${int(snkr_hkd):,} (-{outcome.get('edge_pct')}%)")
                else:
                    print(f"  ✓ Verified sold at/above SNKR [{snap.get('search_key')}]: total HK${int(final_total_hkd):,} vs SNKR HK${int(snkr_hkd):,} ({outcome.get('edge_pct')}%)")
            elif outcome["outcome"] == "unsold":
                print(f"  ○ Verified unsold [{snap.get('search_key')}]: {detail_status}")
            else:
                print(f"  ? Closed outcome verification failed [{snap.get('search_key')}]: {detail_status}")
    closed_outcomes = merge_closed_outcomes(closed_outcomes, new_closed_outcomes)
    closed_summary = summarize_closed_outcomes(closed_outcomes)
    print(f"Closed outcomes: {closed_summary}")

    for c in candidates:
        key = c["search_key"]
        key_up = key.upper()
        if (c["ebay_item_id"] not in KNOWN_EDITION_OVERRIDES
                and is_bw_xy_edition_ambiguous(
                    c["raw_title"], key, c["edition_tag"])):
            # BW/XY 雙版系列、標題無寫 edition：預設 unlimited
            # 已證明會配錯版誇大折數（Rayquaza 077/093，
            # 2027-01-02 審計），fail-closed 唔查價唔入選，
            # 亦唔入 watchlist。寫明 edition 嘅盤唔受影響。
            snkr_miss_reasons["EDITION_AMBIGUOUS_BWXY"] = (
                snkr_miss_reasons.get("EDITION_AMBIGUOUS_BWXY", 0) + 1)
            print(f"SNKR_MISS\treason=EDITION_AMBIGUOUS_BWXY\tkey={key}"
                  f"\ttitle={c['raw_title']}")
            continue
        ob_spec = c["old_back_spec"]
        jp_hint, v_tag, ed_tag = c["jp_name_hint"], c["variant_tag"], c["edition_tag"]
        promo_v_tag = c.get("promo_variant_tag", "")
        is_promo_or_no = ("-P" in key_up) or key_up.endswith("/PLAY") or key_up.endswith("/T") or key_up.endswith("/P") or key_up.startswith("NO.")
        eff_ed_tag = "" if is_promo_or_no else ed_tag
        ob_cache = ob_spec["cache_key"] if ob_spec else None
        # 同號多 variant 唔可以共用 cache：Daiichi Pan 同無 logo 版
        # 係唔同 product 唔同價，共用會俾錯 variant 價。
        mirror_tag = c.get("mirror_tag", "")
        cache_key = (key, jp_hint, v_tag, eff_ed_tag, ob_cache, promo_v_tag, mirror_tag)

        if cache_key not in snkr_cache:
            neg_key = negative_cache_key(key, jp_hint, v_tag, eff_ed_tag, ob_cache, promo_v_tag)
            if is_negative_cached(card_mapping, neg_key, now_utc):
                # TTL 內確認過 SNKR 冇呢款：跳過 lookup，唔食 cap 額度
                snkr_cache[cache_key] = (0.0, 0, "", "", None)
                snkr_extra_cache[cache_key] = {}
                snkr_negative_skipped += 1
            elif snkr_real_lookups >= MAX_SNKR_LOOKUPS:
                snkr_skipped_over_cap += 1
                continue
            else:
                snkr_real_lookups += 1
                _diag = {}
                _http_before = dict(snkr_http_stats)
                _extra = {}
                snkr_cache[cache_key] = get_snkrdunk_price(
                    session, key, jp_hint, v_tag, eff_ed_tag, jpy_to_hkd,
                    old_back_spec=ob_spec, http_stats=snkr_http_stats, diag=_diag,
                    promo_variant_tag=promo_v_tag, extra=_extra,
                    mirror_tag=mirror_tag
                )
                snkr_extra_cache[cache_key] = _extra
                if snkr_cache[cache_key][0] <= 0:
                    _r = _diag.get("miss_reason", "UNKNOWN")
                    snkr_miss_reasons[_r] = snkr_miss_reasons.get(_r, 0) + 1
                    print(f"SNKR_MISS\treason={_r}\tkey={key}\thint={jp_hint or '-'}\tvariant={v_tag or '-'}\tedition={eff_ed_tag or 'unknown'}\ttitle={c['raw_title']}")
                    if _r == "NO_SNKR_LISTING":
                        # HTTP 錯誤/429 嗰輪唔記 negative（可能暫時故障）
                        _http_bad = any(
                            snkr_http_stats.get(k, 0) > _http_before.get(k, 0)
                            for k in snkr_http_stats
                            if k.startswith("ERR_") or (k.startswith("HTTP_") and k != "HTTP_200"))
                        if not _http_bad:
                            record_negative_cache(card_mapping, neg_key, now_utc)
                elif record_card_mapping(card_mapping, key, jp_hint,
                                         "+".join(t for t in (v_tag, promo_v_tag) if t),
                                         eff_ed_tag,
                                         ob_cache, snkr_cache[cache_key][2],
                                         snkr_cache[cache_key][3], generated_at):
                    card_mapping_new += 1
                time.sleep(0.35)

        snkr_hkd, snkr_jpy, snkr_url, snkr_price_type, snkr_sold_date = snkr_cache[cache_key]
        snkr_extra = snkr_extra_cache.get(cache_key) or {}
        if snkr_price_type == "SOLD" and snkr_hkd >= MIN_SNKR_VALUE_HKD and calc_discount_pct_raw(c["ebay_current_hkd"] + c["ebay_shipping_hkd"], snkr_hkd) >= 0:
            snkr_sold_date = fetch_snkr_last_sold_date(session, snkr_url, snkr_jpy, http_stats=snkr_http_stats)
        total_cost = c["ebay_current_hkd"] + c["ebay_shipping_hkd"]
        spread_hkd = round(snkr_hkd - total_cost, 0) if snkr_hkd > 0 else 0
        # 統一定義：低過 SNKR 參考價幾多 %（同歷史 edge_pct / 前端一致）
        spread_pct = calc_discount_pct(total_cost, snkr_hkd) if snkr_hkd > 0 else 0
        # 門檻比較用精確折數，唔可以用 round 咗嘅顯示值（7.95% -> 8.0% 誤入選）
        spread_pct_raw = calc_discount_pct_raw(total_cost, snkr_hkd) if snkr_hkd > 0 else 0
        discount_within_cap = is_discount_within_cap(c["listing_type"], spread_pct_raw)
        if snkr_hkd > 0 and spread_pct > 0 and not discount_within_cap:
            print(
                f"  ! Anomaly discount skipped [{c['listing_type']}] {key}: "
                f"{spread_pct}% below SNKR {snkr_price_type} "
                f"(eBay total HK${int(total_cost):,} vs SNKR HK${int(snkr_hkd):,})"
            )

        extra_tag = ob_spec["display_tag"] if ob_spec else eff_ed_tag
        if snkr_hkd > 0:
            scored_preview.append((spread_pct, key, jp_hint, extra_tag, c["listing_type"], total_cost, snkr_hkd, snkr_jpy, snkr_price_type))

        # 已知錯配要喺入 watchlist 之前擋，唔好淨係擋 active：
        # 入咗 watchlist 會帶錯參考價延續到結標/歷史。
        known_mismatch = c["ebay_item_id"] in KNOWN_MISMATCH_ITEM_IDS
        last_sold_hkd, last_sold_jpy = snkr_last_sold_values(
            snkr_price_type, snkr_hkd, snkr_jpy)
        if not known_mismatch and c["listing_type"] == "AUCTION" and c["hours_left"] <= WATCHLIST_MAX_HOURS:
            if snkr_hkd >= MIN_SNKR_VALUE_HKD and discount_within_cap:
                raw_diff_hkd = round(snkr_hkd - total_cost, 0)
                new_watchlist[c["ebay_item_id"]] = {
                    "card_name": c["raw_title"][:70],
                    "series": f"{key} · {extra_tag}" if extra_tag else key,
                    "search_key": key,
                    "ebay_url": c["ebay_url"],
                    "snkr_url": snkr_url,
                    "snkr_price_type": snkr_price_type,
                    "marketplace_id": c["marketplace_id"],
                    "image_url": c["image_url"],
                    "ebay_item_id": c["ebay_item_id"],
                    "ebay_shipping_hkd": c["ebay_shipping_hkd"],
                    "shipping_estimated": c["shipping_estimated"],
                    "shipping_unknown": c["shipping_unknown"],
                    "item_end_time": c.get("item_end_time"),
                    "ebay_last_sold_hkd": total_cost,
                    "snkr_ref_hkd": snkr_hkd,
                    "snkr_ref_jpy": snkr_jpy,
                    "snkr_last_sold_hkd": last_sold_hkd,
                    "snkr_last_sold_jpy": last_sold_jpy,
                "snkr_last_sold_date": snkr_sold_date if snkr_price_type == "SOLD" else None,
                    # 標記配對時已過 variant/edition 守衛，下輪
                    # watchlist_snapshot_is_trusted 先會延續呢張 snap。
                    "promo_variant_tag": promo_v_tag,
                    "mirror_tag": mirror_tag,
                    "edition_tag": eff_ed_tag,
                    "edge_hkd": raw_diff_hkd,
                    "edge_pct": calc_discount_pct(total_cost, snkr_hkd),
                    "bids_count": c["bids_count"],
                    **history_phase1_fields(
                        {**c, "edition_tag": eff_ed_tag},
                        pool_tier="watchlist",
                        usd_to_hkd=usd_to_hkd, jpy_to_hkd=jpy_to_hkd,
                        snkr_extra=snkr_extra),
                    "closed_date": now_date_str
                }
            elif snkr_hkd == 0 and c["ebay_item_id"] in prev_watchlist:
                # prev_watchlist 已過 watchlist_snapshot_is_trusted，
                # 查唔到價（SNKR 暫時 miss）保留已核實 snap 延續追蹤。
                new_watchlist[c["ebay_item_id"]] = prev_watchlist[c["ebay_item_id"]]

        if not discount_within_cap:
            continue

        if known_mismatch:
            print(f"  ! Known title/photo mismatch skipped: {c['ebay_item_id']} {key}")
            continue
        if is_suspect_trainer_bin(c["raw_title"], c["listing_type"], spread_pct_raw):
            print(f"  ! Suspect trainer BIN held for image audit: {key} {spread_pct}% {c['raw_title'][:60]}")
            continue
        if is_suspect_deep_bin(c["listing_type"], spread_pct_raw,
                               c.get("estimated_quantity"),
                               c["seller_feedback_score"],
                               c["ebay_current_hkd"]):
            print(
                f"  ! Suspect deep BIN held: {key} {spread_pct}% "
                f"qty={c.get('estimated_quantity')} "
                f"feedback={c['seller_feedback_score']} "
                f"eBay HK${int(c['ebay_current_hkd']):,} {c['raw_title'][:60]}"
            )
            continue
        # Price snapshot：watchlist 拍賣（唔使夠 8% 先入，先影到搶爆走勢）
        # + 已評分 BIN。唔影 no-code/無 SNKR/異常折數，避免 repo 爆炸。
        if snkr_hkd >= MIN_SNKR_VALUE_HKD and discount_within_cap and (
            c["listing_type"] == "BIN" or c["hours_left"] <= WATCHLIST_MAX_HOURS
        ):
            snapshot_rows.append(build_snapshot_row(
                c, observed_at=now_hk_dt,
                snkr_ref_hkd=snkr_hkd, snkr_ref_jpy=snkr_jpy,
                snkr_price_type=snkr_price_type,
                snkr_sold_date=snkr_sold_date if snkr_price_type == "SOLD" else None,
                pool_tier="scored_bin" if c["listing_type"] == "BIN" else "watchlist",
                fx_usd_hkd=usd_to_hkd, fx_jpy_hkd=jpy_to_hkd,
                snkr_extra=snkr_extra,
            ))
        if snkr_hkd >= MIN_SNKR_VALUE_HKD and spread_pct_raw >= MIN_DISCOUNT_PCT:
            auction_deals.append({
                "card_name": c["raw_title"][:75],
                "series": f"JP PSA 10 · {key} · {extra_tag}" if extra_tag else f"JP PSA 10 · {key}",
                "search_key": key,
                "ebay_url": c["ebay_url"],
                "snkr_url": snkr_url,
                "snkr_price_type": snkr_price_type,
                "marketplace_id": c["marketplace_id"],
                "listing_type": c["listing_type"],
                "image_url": c["image_url"],
                "ebay_item_id": c["ebay_item_id"],
                "ebay_current_hkd": c["ebay_current_hkd"],
                "ebay_shipping_hkd": c["ebay_shipping_hkd"],
                "shipping_estimated": c["shipping_estimated"],
                "shipping_unknown": c["shipping_unknown"],
                "bids_count": c["bids_count"],
                "hours_left": c["hours_left"],
                "item_end_time": c.get("item_end_time"),
                "estimated_quantity": c.get("estimated_quantity"),
                "seller_feedback_pct": c["seller_feedback_pct"],
                "seller_feedback_score": c["seller_feedback_score"],
                "snkr_ref_hkd": snkr_hkd,
                "snkr_ref_jpy": snkr_jpy,
                "snkr_last_sold_hkd": last_sold_hkd,
                "snkr_last_sold_jpy": last_sold_jpy,
                "snkr_last_sold_date": snkr_sold_date if snkr_price_type == "SOLD" else None,
                "spread_hkd": spread_hkd,
                "spread_pct": spread_pct,
                **history_phase1_fields(
                    {**c, "edition_tag": eff_ed_tag},
                    pool_tier="active",
                    usd_to_hkd=usd_to_hkd, jpy_to_hkd=jpy_to_hkd,
                    snkr_extra=snkr_extra),
            })

    snkr_hits = sum(1 for v in snkr_cache.values() if v[0] > 0)
    print(f"Step 3: SNKRDUNK JP matched {snkr_hits}/{snkr_real_lookups} strict queries ({snkr_negative_skipped} negative-cache skipped). HTTP stats: {snkr_http_stats}")
    # mapping 先存，之後 fail-closed return 都唔會唔見今輪學到嘅配對
    save_card_mapping(card_mapping)
    print(f"Card mapping: {len(card_mapping.get('cards') or {})} cards known (+{card_mapping_new} new this scan).")

    # Fail-safe：snapshot 寫入失敗只出 WARN，唔影響 scan/alert/site。
    record_snapshots_safely(snapshot_rows, now=now_hk_dt)

    if snkr_real_lookups > 0 and snkr_hits == 0:
        print("[FAIL-CLOSED] SNKRDUNK returned 0 matches across all queries. Keeping existing deals_data.json unchanged.")
        return

    if scored_preview:
        scored_preview.sort(key=lambda x: x[0], reverse=True)
        print("Top 5 matched comps:")
        for sp, k, jh, ed, lt, tc, sk, sj, pt in scored_preview[:5]:
            print(f"  - [{lt}] {k}{f' {ed}' if ed else ''} ({jh}): eBay HK${int(tc):,} vs SNKR [{pt}] HK${int(sk):,} (¥{int(sj):,}) -> 低過 SNKR {sp:.1f}%")

    auction_deals.sort(key=lambda x: x["spread_pct"], reverse=True)
    historical_deals = historical_deals[:MAX_HISTORICAL_ITEMS]

    payload = {
        "last_updated": now_hk_str,
        "generated_at": generated_at,
        "scan_metadata": build_scan_metadata(
            generated_at=generated_at,
            ebay_auction_summaries=len(auction_summaries),
            ebay_bin_summaries=len(bin_summaries),
            candidates=len(candidates),
            skipped_no_code=skipped_no_code,
            skipped_ambiguous_old_back=skipped_ambiguous_old_back,
            no_code_by_class=no_code_by_class,
            no_code_price_buckets_by_class=no_code_price_buckets_by_class,
            snkr_candidate_lookups=snkr_real_lookups,
            snkr_lookup_hits=snkr_hits,
            snkr_skipped_over_cap=snkr_skipped_over_cap,
            snkr_http_stats=snkr_http_stats,
            snkr_miss_reasons=snkr_miss_reasons,
            card_mapping_total=len(card_mapping.get("cards") or {}),
            card_mapping_new=card_mapping_new,
            auction_deals=auction_deals,
            historical_deals=historical_deals,
            watchlist_count=len(new_watchlist),
            closed_outcomes=closed_outcomes,
            fx_meta=fx_meta,
        ),
        "rates": {"usd_to_hkd": usd_to_hkd, "jpy_to_hkd": jpy_to_hkd},
        "alerted_history": alerted_history,
        "threads_posted_history": threads_posted_history,
        "closing_watchlist": new_watchlist,
        "auction_deals": auction_deals,
        "historical_deals": historical_deals,
        "closed_outcomes": closed_outcomes,
        "closed_outcome_summary": closed_summary
    }
    # 先保存數據，通知失敗唔可以令成輪掃描唔發布。
    save_payload(payload)

    # HK$50,000+ 照上網站唔 hold；log 逐張列明 + Discord 排頭標記，通知 Lau 人手 double check。
    for d in auction_deals:
        if _deal_total_hkd(d) >= HIGH_VALUE_NOTIFY_HKD:
            print(f"HIGH_VALUE_50K selected (already on site, manual double-check): {d.get('card_name')} | {d.get('series')} | total HK${int(_deal_total_hkd(d)):,} | spread {d.get('spread_pct')}% | item {d.get('ebay_item_id')}")
    new_deals_to_alert = [d for d in auction_deals if d["ebay_item_id"] not in alerted_history]
    # 高價排頭，確保入到 Discord 每輪頭 5 張，唔會俾平卡擠走通知。
    new_deals_to_alert.sort(key=lambda d: -_deal_total_hkd(d) if _deal_total_hkd(d) >= HIGH_VALUE_NOTIFY_HKD else 0)
    sent_discord_ids = _notify_safely(
        "Discord", lambda: send_discord_alerts(new_deals_to_alert, now_hk_str)
    )
    if sent_discord_ids:
        for item_id in sent_discord_ids:
            alerted_history[item_id] = now_ts
        save_payload(payload)

    if ENABLE_THREADS_AUTO_POST:
        today_posted_count = sum(
            1 for ts in threads_posted_history.values()
            if isinstance(ts, (int, float)) and datetime.fromtimestamp(ts, tz=hk_tz).strftime("%Y-%m-%d") == now_date_str
        )
        posted_thread_ids = _notify_safely(
            "Threads",
            lambda: send_threads_alerts(
                [d for d in auction_deals if d["ebay_item_id"] not in threads_posted_history],
                remaining_quota=max(0, MAX_THREADS_PER_DAY - today_posted_count),
                is_test=False
            ),
        )
        if posted_thread_ids:
            for item_id in posted_thread_ids:
                threads_posted_history[item_id] = now_ts
            save_payload(payload)
    else:
        print("Threads auto-post is currently paused (ENABLE_THREADS_AUTO_POST = False).")

    print(f"Done [{now_hk_str}]: {len(auction_deals)} active deals, {len(historical_deals)} historical comps, {len(closed_outcomes)} closed outcomes, {len(new_watchlist)} watching for close.")


if __name__ == "__main__":
    scan_and_export()
