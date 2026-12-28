"""Append-only price snapshots for SlabRadar tracked listings.

Design goals:
- Never break the scanner: callers use record_snapshots_safely().
- Small repo growth: JSONL partitioned by HKT date, unchanged rows deduped
  (3h heartbeat), raw partitions pruned after RETENTION_DAYS.  The durable
  record is the closing summary derived into closed_outcomes
  (price_12h/2h/1h/10m_before_end), which survives pruning.
- Missing data stays missing: derive_closing_fields returns None outside
  tolerance windows instead of inventing a price.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone

HK_TZ = timezone(timedelta(hours=8))
SNAPSHOT_DIR = os.path.join("data", "price_snapshots")
RETENTION_DAYS = 30
HEARTBEAT_HOURS = 3.0

# label -> (hours before end, tolerance minutes)
CLOSING_POINTS = {
    "12h": (12.0, 180),
    "2h": (2.0, 45),
    "1h": (1.0, 30),
    "10m": (10.0 / 60.0, 15),
}


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_ts(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def build_snapshot_row(candidate: dict, *, observed_at: datetime,
                       snkr_ref_hkd=None, snkr_ref_jpy=None,
                       snkr_price_type=None, snkr_sold_date=None,
                       pool_tier=None, fx_usd_hkd=None, fx_jpy_hkd=None,
                       snkr_extra: dict | None = None) -> dict:
    """One compact row. Short keys keep JSONL small; see 改動清單 for legend."""
    price = float(candidate.get("ebay_current_hkd") or 0)
    shipping = float(candidate.get("ebay_shipping_hkd") or 0)
    return {
        "ts": _iso(observed_at),
        "item_id": str(candidate.get("ebay_item_id") or ""),
        "type": candidate.get("listing_type") or "",
        "key": candidate.get("search_key") or "",
        "mkt": candidate.get("marketplace_id") or "",
        "price_hkd": round(price),
        "ship_hkd": round(shipping),
        "total_hkd": round(price + shipping),
        "ship_est": bool(candidate.get("shipping_estimated")),
        "bids": int(candidate.get("bids_count") or 0),
        "end": candidate.get("item_end_time"),
        "snkr_hkd": round(float(snkr_ref_hkd)) if snkr_ref_hkd else None,
        "snkr_jpy": round(float(snkr_ref_jpy)) if snkr_ref_jpy else None,
        "snkr_type": snkr_price_type or None,
        "snkr_sold_date": snkr_sold_date or None,
        # Phase 1 歷史庫欄位：pool 分層、逐行定格 fx、sold+ask 同時存。
        "pool_tier": pool_tier or None,
        "fx_usd_hkd": fx_usd_hkd,
        "fx_jpy_hkd": fx_jpy_hkd,
        "snkr_sold_hkd": (snkr_extra or {}).get("snkr_sold_hkd"),
        "snkr_sold_jpy": (snkr_extra or {}).get("snkr_sold_jpy"),
        "snkr_ask_hkd": (snkr_extra or {}).get("snkr_ask_hkd"),
        "snkr_ask_jpy": (snkr_extra or {}).get("snkr_ask_jpy"),
    }


def _signature(row: dict):
    return (row.get("price_hkd"), row.get("ship_hkd"), row.get("bids"),
            row.get("snkr_hkd"), row.get("snkr_type"), row.get("end"),
            row.get("snkr_sold_hkd"), row.get("snkr_ask_hkd"))


def _partition_path(base_dir: str, dt: datetime) -> str:
    return os.path.join(base_dir, dt.astimezone(HK_TZ).strftime("%Y-%m-%d") + ".jsonl")


def _read_rows(path: str):
    rows = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue  # tolerate a torn last line
    except OSError:
        pass
    return rows


def _last_by_item(base_dir: str, now: datetime) -> dict:
    last = {}
    for days_ago in (2, 1, 0):
        for row in _read_rows(_partition_path(base_dir, now - timedelta(days=days_ago))):
            if row.get("item_id"):
                last[row["item_id"]] = row
    return last


def prune_partitions(base_dir: str, now: datetime,
                     retention_days: int = RETENTION_DAYS) -> int:
    removed = 0
    cutoff = (now.astimezone(HK_TZ) - timedelta(days=retention_days)).strftime("%Y-%m-%d")
    try:
        names = os.listdir(base_dir)
    except OSError:
        return 0
    for name in names:
        if name.endswith(".jsonl") and name[:-6] < cutoff:
            try:
                os.remove(os.path.join(base_dir, name))
                removed += 1
            except OSError:
                pass
    return removed


def append_snapshots(rows, *, now: datetime, base_dir: str = SNAPSHOT_DIR,
                     retention_days: int = RETENTION_DAYS,
                     heartbeat_hours: float = HEARTBEAT_HOURS) -> dict:
    """Append changed rows only. Returns stats; raises on IO error (caller wraps)."""
    os.makedirs(base_dir, exist_ok=True)
    last = _last_by_item(base_dir, now)
    to_write, deduped = [], 0
    for row in rows:
        if not row.get("item_id"):
            continue
        prev = last.get(row["item_id"])
        if prev and _signature(prev) == _signature(row):
            prev_ts = _parse_ts(prev.get("ts"))
            if prev_ts and (now - prev_ts) < timedelta(hours=heartbeat_hours):
                deduped += 1
                continue
        to_write.append(row)
        last[row["item_id"]] = row
    if to_write:
        with open(_partition_path(base_dir, now), "a", encoding="utf-8") as f:
            for row in to_write:
                f.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
    pruned = prune_partitions(base_dir, now, retention_days)
    return {"written": len(to_write), "deduped": deduped, "pruned_files": pruned}


def record_snapshots_safely(rows, *, now: datetime, base_dir: str = SNAPSHOT_DIR) -> dict:
    """Fail-safe wrapper: snapshot failure must never break scan/alert/site."""
    try:
        stats = append_snapshots(rows, now=now, base_dir=base_dir)
        print(f"Price snapshots: wrote {stats['written']}, deduped {stats['deduped']}, "
              f"pruned {stats['pruned_files']} old partition(s).")
        return stats
    except Exception as exc:  # noqa: BLE001 - deliberate fail-safe
        print(f"[WARN] Price snapshot recording failed ({type(exc).__name__}: {exc}); "
              "scan continues unchanged.")
        return {"written": 0, "deduped": 0, "pruned_files": 0, "error": str(exc)}


def load_item_snapshots(item_id: str, *, end_time, base_dir: str = SNAPSHOT_DIR):
    """Rows for one item from partitions covering end-2d..end (HKT dates)."""
    end_dt = _parse_ts(end_time)
    if end_dt is None:
        return []
    rows = []
    for days_ago in (2, 1, 0):
        for row in _read_rows(_partition_path(base_dir, end_dt - timedelta(days=days_ago))):
            if row.get("item_id") == str(item_id):
                rows.append(row)
    rows.sort(key=lambda r: r.get("ts") or "")
    return rows


def derive_closing_fields(rows, *, end_time, final_total_hkd=None) -> dict:
    """price_X_before_end_hkd from nearest snapshot inside tolerance, else None.

    Also emits *_snapshot_at and *_bids so consumers can judge freshness.
    final_total_hkd is passed through as price_final_hkd for one-stop use.
    """
    end_dt = _parse_ts(end_time)
    out = {}
    parsed = [(_parse_ts(r.get("ts")), r) for r in rows]
    parsed = [(ts, r) for ts, r in parsed if ts is not None]
    for label, (hours, tol_min) in CLOSING_POINTS.items():
        field = f"price_{label}_before_end_hkd"
        out[field] = None
        out[f"price_{label}_snapshot_at"] = None
        out[f"price_{label}_bids"] = None
        if end_dt is None:
            continue
        target = end_dt - timedelta(hours=hours)
        best = None
        for ts, row in parsed:
            delta_min = abs((ts - target).total_seconds()) / 60.0
            if delta_min <= tol_min and (best is None or delta_min < best[0]):
                best = (delta_min, ts, row)
        if best is not None:
            out[field] = best[2].get("total_hkd")
            out[f"price_{label}_snapshot_at"] = best[2].get("ts")
            out[f"price_{label}_bids"] = best[2].get("bids")
    out["price_final_hkd"] = (round(float(final_total_hkd))
                              if final_total_hkd else None)
    return out


def closing_fields_for_item(item_id: str, *, end_time, final_total_hkd=None,
                            base_dir: str = SNAPSHOT_DIR) -> dict:
    """Fail-safe: any error yields all-None fields, never raises."""
    try:
        rows = load_item_snapshots(item_id, end_time=end_time, base_dir=base_dir)
        return derive_closing_fields(rows, end_time=end_time,
                                     final_total_hkd=final_total_hkd)
    except Exception as exc:  # noqa: BLE001
        print(f"[WARN] Snapshot closing-fields failed for {item_id}: {exc}")
        return derive_closing_fields([], end_time=end_time,
                                     final_total_hkd=final_total_hkd)
