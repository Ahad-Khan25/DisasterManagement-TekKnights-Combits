"""Step 1 Verification: Hybrid DB seeding, local unit normalizer (dedh/paao/darjan),
substitute exact Rs diff, bulk tier pricing, sub-unit pricing, and credit limit checks."""
import os, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.shop import db, pricing, supabase_sync, units
from tests._seed_helper import TEST_PHONE, seed_test_contacts


class TestStep1ShopFoundation(unittest.TestCase):
    def setUp(self):
        self.tmp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False).name
        self.conn = db.seed_from_directory(os.path.join(ROOT, "data/seed"), db_path=self.tmp_db, reset=True)
        seed_test_contacts(self.conn)
        self.cat = {r["sku"]: r for r in db.get_catalog(self.conn)}
        self.all_cat = list(self.cat.values())

    def tearDown(self):
        self.conn.close()
        for s in ("", "-wal", "-shm"):
            if os.path.exists(self.tmp_db + s):
                try:
                    os.remove(self.tmp_db + s)
                except OSError:
                    pass

    def test_local_units_normalization(self):
        q1, u1, _ = units.parse_local_quantity_and_unit("dedh", "dozen", "dedh dozen anday")
        self.assertEqual((q1, u1), (1.5, "dozen"))

        q2, u2, m2 = units.parse_local_quantity_and_unit(1, "paao", "1 paao cheeni")
        self.assertEqual((q2, u2, m2["kg_equiv"]), (250.0, "g", 0.25))
        conv = units.convert_to_sku_unit(q2, u2, self.cat["SUG-01"])
        self.assertEqual((conv["qty_in_base"], conv["billing_unit"]), (0.25, "kg"))

        q3, u3, m3 = units.parse_local_quantity_and_unit("ek", "darjan", "ek darjan anday")
        self.assertEqual((q3, u3, m3["piece_equiv"]), (1.0, "dozen", 12.0))

        # Bare "2 anday" without 'dozen' triggers unit conflict question
        conv_egg = units.convert_to_sku_unit(2, "", self.cat["EGG-01"])
        self.assertTrue(conv_egg["unit_conflict"])

    def test_substitute_exact_price_diff_and_bulk_and_credit(self):
        # Olper's (MILK-01, 0 stock, Rs 290) -> offers Tarang (MILK-02, Rs 270 -> Rs 20 cheaper)
        res = pricing.check_stock_and_find_substitute(self.cat["MILK-01"], 1.0, self.all_cat)
        self.assertFalse(res["in_stock"])
        self.assertEqual(res["substitute"]["sku"], "MILK-02")
        self.assertEqual(res["substitute"]["unit_price_diff"], -20.0)
        self.assertIn("Rs 20 cheaper", res["prompt"])

        # Bulk rule: 10 kg RICE-01 -> Rs 300/kg (Rs 200 discount vs Rs 320)
        p_bulk = pricing.price_line(self.cat["RICE-01"], 10.0)
        self.assertTrue(p_bulk["bulk_applied"])
        self.assertEqual(p_bulk["unit_price_applied"], 300.0)
        self.assertEqual(p_bulk["discount_applied"], 200.0)
        self.assertEqual(p_bulk["line_total"], 3000.0)

        # Seeded test customer: limit 5000, balance 1200 -> 3500 credit OK, 4000 credit exceeds by 200
        cust = db.get_customer(self.conn, TEST_PHONE)
        self.assertTrue(pricing.check_credit_eligibility(cust, 3500.0, "credit")["ok"])
        over = pricing.check_credit_eligibility(cust, 4000.0, "credit")
        self.assertFalse(over["ok"])
        self.assertEqual(over["risk_type"], "credit_limit_exceeded")

        # New unknown number requesting Rs 18,000 on credit -> owner approval
        new_cred = pricing.check_credit_eligibility(None, 18000.0, "credit")
        self.assertTrue(new_cred["requires_owner_approval"])
        self.assertEqual(new_cred["risk_type"], "new_number_credit")
        self.assertIn("hybrid", supabase_sync.sync_status()["mode"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
