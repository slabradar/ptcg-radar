#!/usr/bin/env python3
"""SlabRadar history DB (Phase 2): D1 listing_history + daily_card_snapshot, R2 archive.

Decoupled: reads deals_data.json + data/price_snapshots, writes D1 via REST.
Any failure logs WARN and exits 0 (unless --strict) so scanner/site/Alert unaffected.
Secrets only from env: CLOUDFLARE_ACCOUNT_ID, CLOUDFLARE_API_TOKEN,
SLABRADAR_D1_DATABASE_ID, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY.
"""
import argparse, csv, gzip, hashlib, hmac, io, json, os, re, sys, urllib.request
from datetime import datetime, timezone, timedelta

HKT = timezone(timedelta(hours=8))
SCHEMA_VERSION = 1
BUCKET = os.environ.get("SLABRADAR_R2_BUCKET", "slabradar-history-archive")

A_COLS = """ebay_item_id search_key normalized_search_key card_name_full ebay_site listing_type ebay_url pool_tier
first_seen_at last_seen_at end_time_utc end_time_hkt close_weekday close_hour_hkt
first_seen_price_hkd last_preclose_price_hkd final_close_price_hkd bid_count
shipping_hkd shipping_is_estimated shipping_unknown total_cost_hkd
snkr_ref_price_hkd snkr_ref_jpy snkr_ref_type snkr_ref_date snkr_sold_hkd snkr_ask_hkd
saving_hkd discount_ratio status outcome_source fx_usd_hkd fx_jpy_hkd
seller_feedback_score seller_feedback_pct series edition_tag variant_tag promo_variant_tag
image_url snkr_url price_12h_before_end_hkd price_12h_bids price_2h_before_end_hkd price_2h_bids
price_1h_before_end_hkd price_1h_bids price_10m_before_end_hkd price_10m_bids
backfill_source schema_version updated_at""".split()

B_COLS = """date search_key normalized_search_key card_name_full edition_tag variant_tag
snkr_sold_hkd snkr_sold_date snkr_ask_hkd active_low_water_count observed_at is_stale
fx_jpy_hkd fx_usd_hkd schema_version updated_at""".split()

SCHEMA = [
    """CREATE TABLE IF NOT EXISTS listing_history (%s, PRIMARY KEY (ebay_item_id))""" %
    ", ".join(f"{c} {'TEXT' if c in ('ebay_item_id','search_key','normalized_search_key','card_name_full','ebay_site','listing_type','ebay_url','pool_tier','first_seen_at','last_seen_at','end_time_utc','end_time_hkt','snkr_ref_type','snkr_ref_date','status','outcome_source','seller_feedback_pct','series','edition_tag','variant_tag','promo_variant_tag','image_url','snkr_url','backfill_source','updated_at') else 'REAL'}" for c in A_COLS),
    """CREATE TABLE IF NOT EXISTS daily_card_snapshot (%s, PRIMARY KEY (date, normalized_search_key, edition_tag, variant_tag))""" %
    ", ".join(f"{c} {'TEXT' if c in ('date','search_key','normalized_search_key','card_name_full','edition_tag','variant_tag','snkr_sold_date','observed_at','updated_at') else 'REAL'}" for c in B_COLS),
    "CREATE INDEX IF NOT EXISTS idx_lh_key ON listing_history(normalized_search_key, end_time_utc)",
    "CREATE INDEX IF NOT EXISTS idx_lh_close ON listing_history(close_weekday, close_hour_hkt)",
    "CREATE INDEX IF NOT EXISTS idx_lh_site ON listing_history(ebay_site, status)",
    "CREATE INDEX IF NOT EXISTS idx_dcs_key ON daily_card_snapshot(normalized_search_key, date)",
]

def norm_key(k):
    k = (k or "").strip().upper()
    m = re.match(r"^#0*(\d+)$", k)
    return m.group(1) if m else k

def parse_dt(s):
    if not s: return None
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None

def num(v):
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None

def site(mkt):
    return {"EBAY_US": "US", "EBAY_GB": "UK", "EBAY_AU": "AU"}.get(mkt, mkt)

def base_row(d, pool, status, gen):
    end = parse_dt(d.get("item_end_time"))
    total = num(d.get("ebay_current_hkd"))
    ship = num(d.get("ebay_shipping_hkd"))
    ref = num(d.get("snkr_ref_hkd"))
    final = num(d.get("price_final_hkd")) or num(d.get("ebay_last_sold_hkd"))
    cost = final if status in ("sold", "unsold") and final else (total + ship if total is not None and ship is not None else total)
    return {
        "ebay_item_id": str(d.get("ebay_item_id") or ""), "search_key": d.get("search_key"),
        "normalized_search_key": norm_key(d.get("search_key")),
        "card_name_full": d.get("card_name_full") or d.get("card_name"),
        "ebay_site": site(d.get("marketplace_id")), "listing_type": d.get("listing_type"),
        "ebay_url": (d.get("ebay_url") or "").split("?")[0] or None, "pool_tier": d.get("pool_tier") or pool,
        "first_seen_at": None, "last_seen_at": gen,
        "end_time_utc": end.astimezone(timezone.utc).isoformat() if end else None,
        "end_time_hkt": end.astimezone(HKT).isoformat() if end else None,
        "close_weekday": end.astimezone(HKT).weekday() if end else None,
        "close_hour_hkt": end.astimezone(HKT).hour if end else None,
        "first_seen_price_hkd": None, "last_preclose_price_hkd": None,
        "final_close_price_hkd": final if status in ("sold", "unsold") else None,
        "bid_count": num(d.get("bids_count") or d.get("bid_count")),
        "shipping_hkd": ship, "shipping_is_estimated": 1 if d.get("shipping_estimated") else 0,
        "shipping_unknown": 1 if d.get("shipping_unknown") else 0, "total_cost_hkd": cost,
        "snkr_ref_price_hkd": ref, "snkr_ref_jpy": num(d.get("snkr_ref_jpy")),
        "snkr_ref_type": d.get("snkr_price_type"), "snkr_ref_date": d.get("snkr_last_sold_date"),
        "snkr_sold_hkd": num(d.get("snkr_sold_hkd") or d.get("snkr_last_sold_hkd")),
        "snkr_ask_hkd": num(d.get("snkr_ask_hkd")),
        "saving_hkd": (ref - cost) if ref and cost else num(d.get("spread_hkd") or d.get("edge_hkd")),
        "discount_ratio": (cost / ref) if ref and cost else None,
        "status": status, "outcome_source": d.get("outcome_source"),
        "fx_usd_hkd": num(d.get("fx_usd_hkd")), "fx_jpy_hkd": num(d.get("fx_jpy_hkd")),
        "seller_feedback_score": num(d.get("seller_feedback_score")),
        "seller_feedback_pct": str(d["seller_feedback_pct"]) if d.get("seller_feedback_pct") is not None else None,
        "series": d.get("series"), "edition_tag": d.get("edition_tag") or "",
        "variant_tag": d.get("variant_tag") or "", "promo_variant_tag": d.get("promo_variant_tag"),
        "image_url": d.get("image_url"), "snkr_url": d.get("snkr_url"),
        **{f"price_{t}_before_end_hkd": num(d.get(f"price_{t}_before_end_hkd")) for t in ("12h", "2h", "1h", "10m")},
        **{f"price_{t}_bids": num(d.get(f"price_{t}_bids")) for t in ("12h", "2h", "1h", "10m")},
        "backfill_source": None, "schema_version": SCHEMA_VERSION, "updated_at": gen,
    }

def snapshot_index(root):
    idx = {}
    d = os.path.join(root, "data", "price_snapshots")
    if not os.path.isdir(d): return idx
    for fn in sorted(os.listdir(d)):
        if not fn.endswith(".jsonl"): continue
        with open(os.path.join(d, fn), encoding="utf-8") as f:
            for line in f:
                try: r = json.loads(line)
                except ValueError: continue
                idx.setdefault(str(r.get("item_id")), []).append(r)
    return idx

def build_rows(deals, snaps):
    gen = deals.get("generated_at") or datetime.now(HKT).isoformat()
    rows = {}
    for d in (deals.get("closing_watchlist") or {}).values():
        r = base_row(d, "watchlist", "active", gen); rows[r["ebay_item_id"]] = r
    for d in deals.get("auction_deals") or []:
        r = base_row(d, "active", "active", gen); rows[r["ebay_item_id"]] = r
    for d in deals.get("closed_outcomes") or []:
        st = d.get("outcome") if d.get("outcome") in ("sold", "unsold") else "ended_unknown"
        r = base_row(d, "active", st, gen)
        if r["ebay_item_id"] in rows:  # keep richer active fields
            old = rows[r["ebay_item_id"]]
            r = {k: (v if v is not None else old.get(k)) for k, v in r.items()}
        rows[r["ebay_item_id"]] = r
    for iid, r in rows.items():
        ss = sorted(snaps.get(iid, []), key=lambda x: x.get("ts") or "")
        if ss:
            r["first_seen_at"] = ss[0].get("ts"); r["first_seen_price_hkd"] = num(ss[0].get("total_hkd"))
            r["last_preclose_price_hkd"] = num(ss[-1].get("total_hkd"))
            if r["bid_count"] is None: r["bid_count"] = num(ss[-1].get("bids"))
            if not r["ebay_site"]: r["ebay_site"] = site(ss[-1].get("mkt"))
            if not r["listing_type"]: r["listing_type"] = "BIN" if ss[-1].get("type") == "BIN" else "Auction"
    rows.pop("", None)
    # Table B: only cards observed this scan (active + watchlist)
    today = gen[:10]; active_counts = {}
    for d in deals.get("auction_deals") or []:
        active_counts[norm_key(d.get("search_key"))] = active_counts.get(norm_key(d.get("search_key")), 0) + 1
    brows = {}
    rates = deals.get("rates") or {}
    for d in list((deals.get("closing_watchlist") or {}).values()) + list(deals.get("auction_deals") or []):
        nk = norm_key(d.get("search_key"))
        if not nk: continue
        key = (today, nk, d.get("edition_tag") or "", d.get("variant_tag") or "")
        brows[key] = {
            "date": today, "search_key": d.get("search_key"), "normalized_search_key": nk,
            "card_name_full": d.get("card_name_full") or d.get("card_name"),
            "edition_tag": key[2], "variant_tag": key[3],
            "snkr_sold_hkd": num(d.get("snkr_sold_hkd") or d.get("snkr_last_sold_hkd")),
            "snkr_sold_date": d.get("snkr_last_sold_date"), "snkr_ask_hkd": num(d.get("snkr_ask_hkd")),
            "active_low_water_count": active_counts.get(nk, 0), "observed_at": gen, "is_stale": 0,
            "fx_jpy_hkd": num(d.get("fx_jpy_hkd")) or num(rates.get("jpy_to_hkd")),
            "fx_usd_hkd": num(d.get("fx_usd_hkd")) or num(rates.get("usd_to_hkd")),
            "schema_version": SCHEMA_VERSION, "updated_at": gen}
    return list(rows.values()), list(brows.values())

def export_rows(path):
    rows, skipped = [], 0
    with open(path, encoding="utf-8") as f:
        for d in csv.DictReader(f):
            if str(d.get("suspected_mismatch_flag")).lower() in ("1", "true", "yes"):
                skipped += 1; continue
            end = parse_dt(d.get("end_time_hkt"))
            final, ref = num(d.get("final_price_hkd")), num(d.get("snkr_ref_hkd"))
            st = d.get("outcome") if d.get("outcome") in ("sold", "unsold") else "ended_unknown"
            r = {c: None for c in A_COLS}
            r.update({"ebay_item_id": d.get("item_id"), "search_key": d.get("search_key"),
                "normalized_search_key": norm_key(d.get("search_key")), "card_name_full": d.get("title_raw") or d.get("card_name"),
                "ebay_site": d.get("site"), "listing_type": d.get("listing_type"),
                "ebay_url": (d.get("ebay_url") or "").split("?")[0] or None, "pool_tier": "backfill",
                "first_seen_at": d.get("first_seen_at_hkt"),
                "end_time_utc": end.astimezone(timezone.utc).isoformat() if end else None,
                "end_time_hkt": end.astimezone(HKT).isoformat() if end else None,
                "close_weekday": end.astimezone(HKT).weekday() if end else None,
                "close_hour_hkt": end.astimezone(HKT).hour if end else None,
                "first_seen_price_hkd": num(d.get("first_seen_price_hkd")),
                "price_1h_before_end_hkd": num(d.get("price_1h_before_end_hkd")),
                "final_close_price_hkd": final, "bid_count": num(d.get("bid_count_final")),
                "shipping_hkd": num(d.get("shipping_hkd")),
                "shipping_is_estimated": 1 if str(d.get("is_shipping_estimated")).lower() in ("1", "true") else 0,
                "total_cost_hkd": num(d.get("total_landed_hkd")) or final,
                "snkr_ref_price_hkd": ref, "snkr_ref_jpy": num(d.get("snkr_ref_jpy")),
                "snkr_ref_type": d.get("snkr_ref_type"), "snkr_ref_date": d.get("snkr_ref_updated_at"),
                "saving_hkd": num(d.get("edge_hkd")), "discount_ratio": num(d.get("discount_ratio")),
                "status": st, "outcome_source": d.get("outcome_source"),
                "seller_feedback_score": num(d.get("seller_feedback_score")),
                "seller_feedback_pct": d.get("seller_feedback_pct"), "edition_tag": d.get("edition") or "",
                "variant_tag": "", "snkr_url": d.get("snkr_url"), "backfill_source": "local_export_2026-12-13_23",
                "schema_version": SCHEMA_VERSION, "updated_at": datetime.now(HKT).isoformat()})
            rows.append(r)
    return rows, skipped

class D1:
    def __init__(self):
        self.acct = os.environ["CLOUDFLARE_ACCOUNT_ID"]; self.db = os.environ["SLABRADAR_D1_DATABASE_ID"]
        self.tok = os.environ["CLOUDFLARE_API_TOKEN"]
    def query(self, sql):
        req = urllib.request.Request(
            f"https://api.cloudflare.com/client/v4/accounts/{self.acct}/d1/database/{self.db}/query",
            data=json.dumps({"sql": sql}).encode(),
            headers={"Authorization": f"Bearer {self.tok}", "Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=30) as res:
            body = json.loads(res.read())
        if not body.get("success"):
            raise RuntimeError(f"D1 error: {body.get('errors')}")
        return body["result"][0]["results"]

def lit(v):
    if v is None: return "NULL"
    if isinstance(v, (int, float)): return repr(v)
    return "'" + str(v).replace("'", "''") + "'"

def upsert(d1, table, cols, rows, pk, keep_first=()):
    n = 0
    for i in range(0, len(rows), 40):
        chunk = rows[i:i + 40]
        vals = ",".join("(" + ",".join(lit(r.get(c)) for c in cols) + ")" for r in chunk)
        updates = ",".join(
            f"{c}=COALESCE({table}.{c},excluded.{c})" if c in keep_first else
            f"{c}=COALESCE(excluded.{c},{table}.{c})" for c in cols if c not in pk)
        d1.query(f"INSERT INTO {table} ({','.join(cols)}) VALUES {vals} "
                 f"ON CONFLICT({','.join(pk)}) DO UPDATE SET {updates}")
        n += len(chunk)
    return n

def _same_num(a, b):
    if a is None or b is None:
        return a is None and b is None
    return abs(float(a) - float(b)) < 0.005

def filter_unchanged_closed(d1, rows):
    """Skip closed rows already in D1 with identical outcome fields.

    Every scanner run re-upserts the full closed_outcomes window (1,000 rows
    on 2026-12-29) although almost none change; with 3 secondary indexes that
    is ~4,200 rows_written per run and exhausts the 100k/day free quota in
    ~12 hours. Active rows always write; a row writes again when it first
    closes or its final price / bids / total changes. Reads are cheap
    (5M/day free). Any lookup failure falls back to writing everything.
    """
    closed = [r for r in rows if r["status"] in ("sold", "unsold", "ended_unknown")]
    if not closed:
        return rows
    try:
        existing = {}
        ids = [r["ebay_item_id"] for r in closed]
        for i in range(0, len(ids), 200):
            chunk = ",".join(lit(x) for x in ids[i:i + 200])
            for e in d1.query(
                    "SELECT ebay_item_id,status,final_close_price_hkd,bid_count,"
                    f"total_cost_hkd FROM listing_history WHERE ebay_item_id IN ({chunk})"):
                existing[str(e["ebay_item_id"])] = e
    except Exception as e:
        print(f"history: unchanged-closed lookup failed ({e}); writing all rows")
        return rows
    kept, skipped = [], 0
    for r in rows:
        e = existing.get(r["ebay_item_id"]) if r["status"] in ("sold", "unsold", "ended_unknown") else None
        if (e and e.get("status") == r["status"]
                and _same_num(e.get("final_close_price_hkd"), r.get("final_close_price_hkd"))
                and _same_num(e.get("bid_count"), r.get("bid_count"))
                and _same_num(e.get("total_cost_hkd"), r.get("total_cost_hkd"))):
            skipped += 1
            continue
        kept.append(r)
    print(f"history: skipped {skipped} unchanged closed rows, writing {len(kept)} listing rows")
    return kept

def r2_put(key, data):
    acct, ak, sk = os.environ["CLOUDFLARE_ACCOUNT_ID"], os.environ["R2_ACCESS_KEY_ID"], os.environ["R2_SECRET_ACCESS_KEY"]
    host = f"{acct}.r2.cloudflarestorage.com"; now = datetime.now(timezone.utc)
    amz, day = now.strftime("%Y%m%dT%H%M%SZ"), now.strftime("%Y%m%d")
    payload = hashlib.sha256(data).hexdigest()
    canon = f"PUT\n/{BUCKET}/{key}\n\nhost:{host}\nx-amz-content-sha256:{payload}\nx-amz-date:{amz}\n\nhost;x-amz-content-sha256;x-amz-date\n{payload}"
    scope = f"{day}/auto/s3/aws4_request"
    sts = f"AWS4-HMAC-SHA256\n{amz}\n{scope}\n{hashlib.sha256(canon.encode()).hexdigest()}"
    def sign(k, m): return hmac.new(k, m.encode(), hashlib.sha256).digest()
    sig = hmac.new(sign(sign(sign(sign(("AWS4" + sk).encode(), day), "auto"), "s3"), "aws4_request"), sts.encode(), hashlib.sha256).hexdigest()
    req = urllib.request.Request(f"https://{host}/{BUCKET}/{key}", data=data, method="PUT", headers={
        "x-amz-date": amz, "x-amz-content-sha256": payload,
        "Authorization": f"AWS4-HMAC-SHA256 Credential={ak}/{scope}, SignedHeaders=host;x-amz-content-sha256;x-amz-date, Signature={sig}"})
    with urllib.request.urlopen(req, timeout=60) as res:
        return res.status

def archive(d1, month):
    out = []
    for table, cols, where in [("listing_history", A_COLS, f"substr(COALESCE(end_time_hkt,last_seen_at),1,7)='{month}'"),
                               ("daily_card_snapshot", B_COLS, f"substr(date,1,7)='{month}'")]:
        rows = d1.query(f"SELECT {','.join(cols)} FROM {table} WHERE {where}")
        buf = io.StringIO(); w = csv.DictWriter(buf, fieldnames=cols); w.writeheader(); w.writerows(rows)
        data = gzip.compress(buf.getvalue().encode())
        key = f"{month}/{table}.csv.gz"; status = r2_put(key, data)
        out.append(f"{key}: {len(rows)} rows, {len(data)} bytes, HTTP {status}")
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["sync", "shadow", "backfill", "archive", "verify"])
    ap.add_argument("--root", default="."); ap.add_argument("--export-csv"); ap.add_argument("--month")
    ap.add_argument("--strict", action="store_true")
    a = ap.parse_args()
    try:
        deals = json.load(open(os.path.join(a.root, "deals_data.json"), encoding="utf-8"))
        snaps = snapshot_index(a.root)
        arows, brows = build_rows(deals, snaps)
        print(f"history: listing rows={len(arows)} (active={sum(r['status']=='active' for r in arows)} "
              f"sold={sum(r['status']=='sold' for r in arows)} unsold={sum(r['status']=='unsold' for r in arows)} "
              f"ended_unknown={sum(r['status']=='ended_unknown' for r in arows)}), daily rows={len(brows)}, "
              f"snapshot items={len(snaps)}")
        if a.mode == "shadow":
            print("history: shadow only, no writes"); return 0
        d1 = D1()
        for s in SCHEMA: d1.query(s)
        if a.mode in ("sync", "backfill"):
            if a.mode == "sync":
                arows = filter_unchanged_closed(d1, arows)
            print("history: upserted listing", upsert(d1, "listing_history", A_COLS, arows, ["ebay_item_id"],
                  keep_first=("first_seen_at", "first_seen_price_hkd", "backfill_source")))
            print("history: upserted daily", upsert(d1, "daily_card_snapshot", B_COLS, brows,
                  ["date", "normalized_search_key", "edition_tag", "variant_tag"]))
        if a.mode == "backfill" and a.export_csv:
            erows, skipped = export_rows(a.export_csv)
            print(f"history: export rows={len(erows)} skipped_mismatch={skipped}")
            print("history: upserted export", upsert(d1, "listing_history", A_COLS, erows, ["ebay_item_id"],
                  keep_first=("first_seen_at", "first_seen_price_hkd", "backfill_source")))
        if a.mode == "archive":
            month = a.month or datetime.now(HKT).strftime("%Y-%m")
            for line in archive(d1, month): print("history archive:", line)
        counts = d1.query("SELECT (SELECT COUNT(*) FROM listing_history) a, "
                          "(SELECT COUNT(*) FROM daily_card_snapshot) b, "
                          "(SELECT COUNT(*) FROM listing_history WHERE status='sold') sold, "
                          "(SELECT COUNT(*) FROM listing_history WHERE backfill_source IS NOT NULL) backfilled")
        print("history D1 counts:", counts)
        return 0
    except Exception as e:  # decoupled: never break scanner/site/Alert
        print(f"::warning::history DB failed ({type(e).__name__}: {e}); scanner/site/Alert unaffected")
        return 1 if a.strict else 0

if __name__ == "__main__":
    sys.exit(main())
