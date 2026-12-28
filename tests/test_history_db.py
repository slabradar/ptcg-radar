import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import history_db as h

DEALS = {"generated_at": "2026-12-28T12:00:00+08:00", "rates": {"usd_to_hkd": 7.84, "jpy_to_hkd": 0.0484},
 "closing_watchlist": {"1": {"ebay_item_id": "111", "search_key": "#217", "card_name": "Umbreon",
   "marketplace_id": "EBAY_GB", "item_end_time": "2026-12-28T15:00:00+00:00", "snkr_ref_hkd": 5000,
   "snkr_price_type": "SOLD", "snkr_sold_hkd": 5000, "snkr_ask_hkd": 5500}},
 "auction_deals": [{"ebay_item_id": "222", "search_key": "347/190", "card_name_full": "Mew SAR full title",
   "marketplace_id": "EBAY_US", "listing_type": "BIN", "ebay_current_hkd": 4000, "ebay_shipping_hkd": 100,
   "snkr_ref_hkd": 5000, "snkr_price_type": "SOLD", "pool_tier": "scored_bin", "fx_usd_hkd": 7.84}],
 "closed_outcomes": [{"ebay_item_id": "333", "search_key": "020/019", "card_name": "Ho-Oh", "outcome": "sold",
   "price_final_hkd": 6000, "snkr_ref_hkd": 7000, "snkr_price_type": "SOLD",
   "price_1h_before_end_hkd": 5500, "price_1h_bids": 20, "item_end_time": "2026-12-28T03:00:00+00:00"}]}

def test_rows():
    a, b = h.build_rows(DEALS, {"222": [{"ts": "2026-12-28T00:00:00Z", "total_hkd": 3900, "bids": 0},
                                         {"ts": "2026-12-28T03:00:00Z", "total_hkd": 4100, "bids": 0}]})
    assert len(a) == 3 and len(b) == 2
    by = {r["ebay_item_id"]: r for r in a}
    assert by["111"]["normalized_search_key"] == "217" and by["111"]["ebay_site"] == "UK"
    assert by["111"]["close_hour_hkt"] == 23
    assert by["222"]["first_seen_price_hkd"] == 3900 and by["222"]["total_cost_hkd"] == 4100
    assert by["333"]["status"] == "sold" and by["333"]["price_1h_before_end_hkd"] == 5500
    assert all(r["is_stale"] == 0 for r in b)

def test_lit_escapes():
    assert h.lit("o'clock") == "'o''clock'" and h.lit(None) == "NULL"

def test_failure_is_decoupled(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["history_db.py", "sync", "--root", "/nonexistent"])
    assert h.main() == 0
