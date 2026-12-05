"""Step 3 Verification: Customer Memory, Purchase-History Ranking, Owner Corrections,
Real-Time +/- Line & Stock Editing, Highlighted v2 Post-Confirm Diffs, and `packed` Edit Lock."""
import json, os, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.shop import db, matcher, memory, orders
from tests._seed_helper import TEST_PHONE, seed_test_contacts


class TestStep3MemoryAndOrders(unittest.TestCase):
    def setUp(self):
        self.tmp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False).name
        self.conn = db.seed_from_directory(os.path.join(ROOT, "data/seed"), db_path=self.tmp_db, reset=True)
        seed_test_contacts(self.conn)
        with open(os.path.join(ROOT, "data/fixtures/order_scenarios.json"), encoding="utf-8") as f:
            self.scen = json.load(f)

    def tearDown(self):
        self.conn.close()
        for s in ("", "-wal", "-shm"):
            if os.path.exists(self.tmp_db + s):
                try:
                    os.remove(self.tmp_db + s)
                except OSError:
                    pass

    def test_customer_end_to_end_memory_substitute_v2_edit_realtime_and_packed_lock(self):
        phone = TEST_PHONE

        # 1. Mixed voice note items: "2 kg chawal, dedh dozen anday, aur wohi doodh jo pichli baar liya tha."
        res = orders.create_or_draft_order(
            self.conn, phone, self.scen["extracted_items"], raw_text=self.scen["voice_transcript"], payment_mode="credit"
        )
        # Must ask ONE clear question: Olper's out of stock -> Tarang Rs 20 cheaper
        self.assertEqual(res["status"], "needs_clarification")
        self.assertIn("Olper's Milk", res["question"])
        self.assertIn("Tarang", res["question"])
        self.assertIn("Rs 20 cheaper", res["question"])

        # Verify 'chawal' resolved to RICE-01 from customer's purchase history (without asking!) and 'dedh dozen' = 1.5 dozen EGG-01
        by_sku = {l["sku"]: l for l in res["lines"]}
        self.assertIn("RICE-01", by_sku)
        self.assertEqual(by_sku["RICE-01"]["qty"], 2.0)
        self.assertEqual(by_sku["EGG-01"]["qty"], 1.5)

        # 2. Customer accepts Tarang substitute -> order becomes CONFIRMED & deducts stock!
        oid = res["order"]["order_id"]
        conf = orders.resolve_pending_clarification(self.conn, oid, accepted=True)
        self.assertEqual(conf["status"], "confirmed")
        # 2*320 (640) + 1.5*360 (540) + 1*270 (270) = Rs 1,450
        self.assertEqual(conf["order"]["grand_total"], 1450.0)
        cat_after = {c["sku"]: c for c in db.get_catalog(self.conn)}
        self.assertEqual(cat_after["RICE-01"]["stock_qty"], 43.0)  # 45 - 2
        self.assertEqual(cat_after["EGG-01"]["stock_qty"], 13.5)   # 15 - 1.5
        self.assertEqual(cat_after["MILK-02"]["stock_qty"], 23.0)  # 24 - 1

        # 3. Post-confirm edit BEFORE packing: "Make the rice 5 kg and remove the eggs." -> v2 highlighted diff, MILK-02 untouched!
        ed = self.scen["edit_before_packed"]
        v2 = orders.apply_post_confirm_edit(self.conn, oid, ed["ops"], raw_text=ed["raw_text"])
        self.assertTrue(v2["ok"])
        self.assertEqual(v2["version"], 2)
        # 5*320 (1600) + 1*270 (270) = Rs 1,870; EGG-01 1.5 dozen restored to stock (15.0)!
        self.assertEqual(v2["order"]["grand_total"], 1870.0)
        tags = {l["sku"]: l["change_tag"] for l in v2["lines"]}
        self.assertEqual(tags["RICE-01"], "updated")
        self.assertEqual(tags["EGG-01"], "removed")
        self.assertEqual(tags["MILK-02"], "unchanged")
        cat_v2 = {c["sku"]: c for c in db.get_catalog(self.conn)}
        self.assertEqual(cat_v2["RICE-01"]["stock_qty"], 40.0)  # 45 - 5
        self.assertEqual(cat_v2["EGG-01"]["stock_qty"], 15.0)   # restored!
        self.assertIn("[UPDATED v2]", v2["whatsapp_text"])

        # 4. Real-time +/- quantity stepper (+5 kg RICE-01 -> hits 10 kg bulk rule Rs 300/kg!)
        rt = orders.adjust_order_line_realtime(self.conn, oid, "RICE-01", delta_qty=5.0)
        self.assertTrue(rt["ok"])
        self.assertEqual(rt["order"]["grand_total"], 3270.0)  # 10*300 (3000) + 270

        # 5. Owner marks order PACKED -> subsequent edit ("Deliver tomorrow instead") is BLOCKED & alerts owner!
        orders.set_order_status(self.conn, oid, "packed")
        ed_late = self.scen["edit_after_packed"]
        blocked = orders.apply_post_confirm_edit(self.conn, oid, ed_late["ops"], raw_text=ed_late["raw_text"])
        self.assertFalse(blocked["ok"])
        self.assertTrue(blocked["blocked_packed"])
        self.assertIn("PACKED", blocked["owner_warning"])

    def test_ambiguous_item_asks_for_new_customer_and_learns_owner_correction(self):
        # Brand-new customer asking for "chawal" -> RICE-01 (320) vs RICE-02 (270) prices differ -> asks question!
        m_new = matcher.match_item_to_sku(self.conn, "+92-333-1112233", "chawal")
        self.assertIsNotNone(m_new["ambiguous_price_question"])

        # Owner corrects "chawal" -> RICE-02 for this customer -> next query resolves directly to RICE-02 without asking!
        memory.apply_owner_correction(self.conn, "chawal", "RICE-02", phone="+92-333-1112233", wrong_sku="RICE-01")
        m_learned = matcher.match_item_to_sku(self.conn, "+92-333-1112233", "chawal")
        self.assertEqual(m_learned["matched_sku"], "RICE-02")
        self.assertEqual(m_learned["resolved_by"], "owner_correction")
        self.assertIsNone(m_learned["ambiguous_price_question"])

    def test_brand_new_customer_sample_order_end_to_end(self):
        from src.shop import pipeline
        new_phone = "+92-328-1000001"
        db.upsert_customers(self.conn, [{"phone": new_phone, "name": "Walk-in Customer"}])
        res = pipeline.process_message(self.conn, new_phone, text="2 kg chawal, dedh dozen anday, aur 1 pack doodh.")
        self.assertEqual(res["outcome"]["status"], "needs_clarification")
        oid = res["outcome"]["order"]["order_id"]

        # Step through every pending option (substitute + brand selection) until confirmed!
        for _ in range(4):
            bundle = orders.get_order_with_lines(self.conn, oid)
            if bundle["order"]["status"] == "confirmed":
                break
            ctx = json.loads(bundle["order"]["pending_context_json"] or "{}")
            opts = (ctx.get("primary") or {}).get("options") or []
            self.assertTrue(len(opts) >= 1)
            orders.resolve_pending_clarification(self.conn, oid, accepted=True, choice=opts[0])

        final_bundle = orders.get_order_with_lines(self.conn, oid)
        self.assertEqual(final_bundle["order"]["status"], "confirmed")
        self.assertGreater(final_bundle["order"]["grand_total"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
