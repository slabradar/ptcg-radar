"""Task 4A: four-tier Bid/JP-Ask label hierarchy (EN + zh homepage)."""
import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("build_en", ROOT / "build_en.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

TOTAL, BENCH = 380, 442  # -14%, $62 gap (proposal worked example)
TIERS = [("bin", "SOLD", 1), ("auction", "SOLD", 2),
         ("bin", "ASK", 3), ("auction", "ASK", 4)]


class TierLabelTest(unittest.TestCase):
    def test_tier_mapping(self):
        for listing, btype, tier in TIERS:
            self.assertEqual(mod.label_tier(btype, listing), tier)
        # Verified sold history keeps L1 strength whatever the basis.
        self.assertEqual(mod.label_tier("SOLD", "sold"), 1)
        self.assertEqual(mod.label_tier("ASK", "sold"), 1)

    def test_en_labels(self):
        self.assertEqual(mod.vs_label(TOTAL, BENCH, "SOLD", "bin"),
                         "vs JP Sold: -14% · BIN")
        self.assertEqual(mod.vs_label(TOTAL, BENCH, "SOLD", "auction"),
                         "Current bid 14% below JP Sold · not final")
        self.assertEqual(mod.vs_label(TOTAL, BENCH, "ASK", "bin"),
                         "14% below JP Ask (asking price, not sold) · BIN")
        l4 = mod.vs_label(TOTAL, BENCH, "ASK", "auction")
        self.assertEqual(l4, "Current bid vs JP Ask (not sold) · not final")
        self.assertNotIn("%", l4)

    def test_zh_labels(self):
        self.assertEqual(mod.vs_label(TOTAL, BENCH, "SOLD", "bin", "zh"),
                         "低於日本成交價 14% · 一口價")
        self.assertEqual(mod.vs_label(TOTAL, BENCH, "SOLD", "auction", "zh"),
                         "現價低於日本成交價 14% · 未截標")
        self.assertEqual(mod.vs_label(TOTAL, BENCH, "ASK", "bin", "zh"),
                         "低於日本掛盤 14%（掛盤價，未成交）· 一口價")
        l4 = mod.vs_label(TOTAL, BENCH, "ASK", "auction", "zh")
        self.assertEqual(l4, "現價對日本掛盤（未成交）· 未截標")
        self.assertNotIn("%", l4)

    def test_save_only_l1_en_and_zh(self):
        for listing, btype, tier in TIERS:
            en = mod.vs_line(btype, BENCH, TOTAL, listing=listing)
            zh = mod.vs_line(btype, BENCH, TOTAL, locale="zh", listing=listing)
            if tier == 1:
                self.assertIn("Save $62", en)
                self.assertIn("<b>", en)
                self.assertIn("平 HK$", zh)
            else:
                self.assertNotIn("Save", en)
                self.assertNotIn("平 HK$", zh)
                self.assertIn('class="saveline muted"', en)
                self.assertIn('class="saveline muted"', zh)
                self.assertNotIn("<b>", en)
                self.assertNotIn("<b>", zh)

    def test_sold_history_keeps_save_and_names_basis(self):
        self.assertIn("Save $62", mod.vs_line("SOLD", BENCH, TOTAL, listing="sold"))
        ask = mod.vs_line("ASK", BENCH, TOTAL, listing="sold")
        self.assertIn("vs JP Ask: -14% · Sold", ask)
        self.assertIn("Save $62", ask)

    def test_no_discount_no_label_any_tier(self):
        for listing, btype, _tier in TIERS:
            for locale in ("en", "zh"):
                self.assertEqual(
                    mod.vs_label(BENCH, BENCH, btype, listing, locale), "")
                self.assertEqual(
                    mod.vs_label(BENCH + 10, BENCH, btype, listing, locale), "")
                self.assertEqual(
                    mod.off_badge(BENCH, BENCH, btype, listing, locale), "")

    def test_pill_tiers_and_ending_soon_gate(self):
        # L1: green % pill. L2-L4: muted status pill, never a %.
        self.assertEqual(mod.off_badge(TOTAL, BENCH, "SOLD", "bin"),
                         '<span class="offbadge">vs JP Sold: -14% · BIN</span>')
        for listing, btype in [("auction", "SOLD"), ("bin", "ASK"),
                               ("auction", "ASK")]:
            for locale in ("en", "zh"):
                pill = mod.off_badge(TOTAL, BENCH, btype, listing, locale)
                self.assertIn('class="offbadge muted"', pill)
                self.assertNotIn("%", pill)
        # EN pill never says "ending soon" (yellow tile marker already
        # does), even inside the 24h gate: L2 "Current bid", L4
        # "Bid · JP Ask" only.
        self.assertEqual(mod.off_badge(TOTAL, BENCH, "SOLD", "auction"),
                         '<span class="offbadge muted">Current bid</span>')
        self.assertEqual(
            mod.off_badge(TOTAL, BENCH, "SOLD", "auction", ends_soon=True),
            '<span class="offbadge muted">Current bid</span>')
        self.assertEqual(mod.off_badge(TOTAL, BENCH, "ASK", "auction"),
                         '<span class="offbadge muted">Bid · JP Ask</span>')
        self.assertEqual(
            mod.off_badge(TOTAL, BENCH, "ASK", "auction", ends_soon=True),
            '<span class="offbadge muted">Bid · JP Ask</span>')
        self.assertIn("JP Ask · not sold",
                      mod.off_badge(TOTAL, BENCH, "ASK", "bin"))

    def test_hub_matrix_ask_wording(self):
        src = (ROOT / "build_en.py").read_text()
        self.assertIn('f"Live listing vs JP Ask · {tag}"', src)
        self.assertNotIn("Live deal ≥8% below JP Ask", src)
        self.assertIn("Live deal ≥8% below JP Sold", src)

    def test_zh_homepage_tiers_and_methodology(self):
        src = (ROOT / "index.html").read_text()
        self.assertIn("const labelTier = isBin ? (isAsk ? 3 : 1) : (isAsk ? 4 : 2);", src)
        self.assertIn("低於日本成交價 ${pctText} · 一口價 · 平 ${fmtMoney(savedHkd)}", src)
        self.assertIn("現價低於日本成交價 ${pctText} · 未截標", src)
        self.assertIn("低於日本掛盤 ${pctText}（掛盤價，未成交）· 一口價", src)
        self.assertIn('"現價對日本掛盤（未成交）· 未截標"', src)
        # Green badge-deal only for L1.
        self.assertIn('labelTier === 1 ? "badge-deal" : "badge-gray"', src)
        self.assertIn("拍賣盤未截標，唔再標示慳幾多", src)


if __name__ == "__main__":
    unittest.main()
