import os, sys, tempfile, unittest
from datetime import datetime, timedelta, timezone
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import price_snapshots as ps

HK = timezone(timedelta(hours=8))
END = datetime(2026, 12, 27, 11, 0, tzinfo=HK)

def cand(price=5000, bids=10, ship=47):
    return {"ebay_item_id": "123", "listing_type": "AUCTION", "search_key": "347/190",
            "marketplace_id": "EBAY_US", "ebay_current_hkd": price,
            "ebay_shipping_hkd": ship, "shipping_estimated": False,
            "bids_count": bids, "item_end_time": END.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}

class SnapshotTest(unittest.TestCase):
    def setUp(self): self.dir = tempfile.mkdtemp()
    def row(self, at, **kw):
        return ps.build_snapshot_row(cand(**kw), observed_at=at,
                                     snkr_ref_hkd=6615, snkr_ref_jpy=136500, snkr_price_type="SOLD")
    def test_append_and_dedupe_heartbeat(self):
        t0 = END - timedelta(hours=12)
        s = ps.append_snapshots([self.row(t0)], now=t0, base_dir=self.dir)
        self.assertEqual(s["written"], 1)
        s = ps.append_snapshots([self.row(t0 + timedelta(minutes=30))],
                                now=t0 + timedelta(minutes=30), base_dir=self.dir)
        self.assertEqual((s["written"], s["deduped"]), (0, 1))  # unchanged
        s = ps.append_snapshots([self.row(t0 + timedelta(hours=3))],
                                now=t0 + timedelta(hours=3), base_dir=self.dir)
        self.assertEqual(s["written"], 1)  # heartbeat
        s = ps.append_snapshots([self.row(t0 + timedelta(hours=3, minutes=30), price=5200, bids=14)],
                                now=t0 + timedelta(hours=3, minutes=30), base_dir=self.dir)
        self.assertEqual(s["written"], 1)  # changed
    def test_derive_closing_fields_tolerance_and_missing(self):
        rows = [self.row(END - timedelta(hours=12, minutes=20), price=4800, bids=8),
                self.row(END - timedelta(hours=2, minutes=10), price=5100, bids=15),
                self.row(END - timedelta(minutes=8), price=5335, bids=27)]
        out = ps.derive_closing_fields(rows, end_time=cand()["item_end_time"], final_total_hkd=5382)
        self.assertEqual(out["price_12h_before_end_hkd"], 4847)
        self.assertEqual(out["price_2h_before_end_hkd"], 5147)
        self.assertIsNone(out["price_1h_before_end_hkd"])  # outside ±30m -> null, not invented
        self.assertEqual(out["price_10m_before_end_hkd"], 5382)
        self.assertEqual(out["price_final_hkd"], 5382)
        self.assertEqual(out["price_2h_bids"], 15)
    def test_prune_retention(self):
        old = END - timedelta(days=40)
        ps.append_snapshots([self.row(old)], now=old, base_dir=self.dir)
        s = ps.append_snapshots([self.row(END)], now=END, base_dir=self.dir)
        self.assertEqual(s["pruned_files"], 1)
    def test_failsafe_never_raises(self):
        bad = os.path.join(self.dir, "file-not-dir")
        open(bad, "w").close()
        stats = ps.record_snapshots_safely([self.row(END)], now=END, base_dir=bad)
        self.assertEqual(stats["written"], 0)
        out = ps.closing_fields_for_item("123", end_time=cand()["item_end_time"], base_dir=bad)
        self.assertIsNone(out["price_12h_before_end_hkd"])
    def test_load_item_across_partitions(self):
        ps.append_snapshots([self.row(END - timedelta(hours=12))],
                            now=END - timedelta(hours=12), base_dir=self.dir)
        rows = ps.load_item_snapshots("123", end_time=cand()["item_end_time"], base_dir=self.dir)
        self.assertEqual(len(rows), 1)

if __name__ == "__main__":
    unittest.main(verbosity=2)
