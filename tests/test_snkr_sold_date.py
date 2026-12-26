import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import types
sys.modules.setdefault("curl_cffi", types.SimpleNamespace(requests=types.SimpleNamespace(Session=object)))
from ebay_snkrdunk_checker import _snkr_sold_date_from_used_items, normalize_snkr_price_fields
from price_snapshots import build_snapshot_row
from datetime import datetime, timezone

ITEMS=[
 {"wearCount":"tradingCardSingleConditionPSA10","isDisplaySold":False,"price":700000,"updatedAt":"2026-12-26T03:29:35Z"},
 {"wearCount":"tradingCardSingleConditionPSA10","isDisplaySold":True,"price":700000,"updatedAt":"2026-12-26T06:33:05Z"},
 {"wearCount":"tradingCardSingleConditionPSA9","isDisplaySold":True,"price":700000,"updatedAt":"2026-12-20T00:00:00Z"},
]
def test_matching_sold_psa10_date_jst():
    assert _snkr_sold_date_from_used_items(ITEMS,700000)=="2026-12-26"
def test_no_match_none():
    assert _snkr_sold_date_from_used_items(ITEMS,710000) is None
def test_ask_clears_date():
    r=normalize_snkr_price_fields({"snkr_price_type":"ASK","snkr_last_sold_date":"2026-12-26","snkr_last_sold_hkd":1})
    assert r["snkr_last_sold_date"] is None
def test_snapshot_row_date():
    row=build_snapshot_row({"ebay_item_id":"1"},observed_at=datetime.now(timezone.utc),snkr_sold_date="2026-12-26")
    assert row["snkr_sold_date"]=="2026-12-26"
