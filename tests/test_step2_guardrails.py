"""Step 2 Verification: Risk & Anomaly Guardrails loaded from data/fixtures/risk_batch.json."""
import datetime, json, os, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.shop import db, guardrails, pricing, supabase_sync


class TestStep2Guardrails(unittest.TestCase):
    def setUp(self):
        self.tmp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False).name
        self.conn = db.seed_from_directory(os.path.join(ROOT, "data/seed"), db_path=self.tmp_db, reset=True)
        self.cat = {r["sku"]: r for r in db.get_catalog(self.conn)}
        with open(os.path.join(ROOT, "data/fixtures/risk_batch.json"), encoding="utf-8") as f:
            self.fixtures = {s["id"]: s for s in json.load(f)["scenarios"]}

    def tearDown(self):
        self.conn.close()
        for s in ("", "-wal", "-shm"):
            if os.path.exists(self.tmp_db + s):
                try:
                    os.remove(self.tmp_db + s)
                except OSError:
                    pass

    def test_all_risk_guardrails_and_single_question_rule(self):
        # 1. Household 500 kg sugar -> "That is 500 kg ... did you mean 5 kg?"
        f1 = self.fixtures["RISK-1-HOUSEHOLD-SANITY"]
        tariq = db.get_customer(self.conn, f1["phone"])
        sanity = guardrails.check_quantity_sanity(self.cat["SUG-01"], 500.0, "kg", tariq)
        self.assertFalse(sanity["ok"])
        self.assertEqual(sanity["risk_type"], f1["expected_risk"])
        self.assertIn(f1["expected_substring"], sanity["question"])

        # 2. Duplicate order within 90 seconds -> flagged!
        f2 = self.fixtures["RISK-2-DUPLICATE-90S"]
        t0 = datetime.datetime(2026, 12, 5, 6, 0, 0, tzinfo=datetime.timezone.utc)
        first_check = guardrails.check_duplicate_order(self.conn, f2["phone"], f2["text"], now_epoch=t0.timestamp())
        self.assertFalse(first_check["is_duplicate"])
        self.conn.execute(
            """INSERT INTO orders (order_id, phone, status, version, subtotal, discount_total, grand_total,
               payment_mode, msg_hash, created_at, updated_at)
               VALUES ('ORD-201', ?, 'confirmed', 1, 640, 0, 640, 'cash', ?, '2026-12-05T06:00:00Z', '2026-12-05T06:00:00Z')""",
            (db.normalize_phone(f2["phone"]), first_check["msg_hash"]),
        )
        self.conn.commit()
        dup_check = guardrails.check_duplicate_order(
            self.conn, f2["phone"], f2["text"], now_epoch=t0.timestamp() + f2["delay_seconds"]
        )
        self.assertTrue(dup_check["is_duplicate"])
        self.assertEqual(dup_check["elapsed_seconds"], 90)
        self.assertIn("90 seconds ago", dup_check["question"])

        # 3. New number asking for Rs 18,000 order on credit -> owner approval queue
        f3 = self.fixtures["RISK-3-NEW-NUMBER-HIGH-CREDIT"]
        unknown_cust = db.get_customer(self.conn, f3["phone"])
        self.assertIsNone(unknown_cust)
        pmode = guardrails.detect_payment_mode(f3["text"])
        self.assertEqual(pmode, "credit")
        p_60kg = pricing.price_line(self.cat["RICE-01"], 60.0)  # 60 * 300 bulk = Rs 18,000
        self.assertEqual(p_60kg["line_total"], f3["expected_total_rs"])
        cred_res = pricing.check_credit_eligibility(unknown_cust, p_60kg["line_total"], pmode)
        self.assertTrue(cred_res["requires_owner_approval"])
        self.assertEqual(cred_res["risk_type"], f3["expected_risk"])

        # 4. Complaint ("Kal wale anday kharab niklay thay") -> route to owner
        f4 = self.fixtures["RISK-4-COMPLAINT-TO-OWNER"]
        comp = guardrails.check_complaint_or_out_of_scope(f4["text"])
        self.assertIsNotNone(comp)
        self.assertTrue(comp["route_to_owner"])
        self.assertEqual(comp["risk_type"], f4["expected_risk"])

        # 5. Intra-message unit conflict ("2 anday" vs "2 dozen anday") + 1-question-at-a-time arbiter
        conflicts = guardrails.check_intra_message_conflicts([
            {"sku": "EGG-01", "item_name": "Farm Fresh Eggs", "raw_qty_display": "2 egg"},
            {"sku": "EGG-01", "item_name": "Farm Fresh Eggs", "raw_qty_display": "2 dozen"},
        ])
        self.assertEqual(len(conflicts), 1)
        primary, deferred = guardrails.select_single_question([
            {"risk_type": "history_confirm", "question": "Confirm last milk?"},
            {"risk_type": "quantity_sanity", "question": sanity["question"]},
            conflicts[0],
        ])
        self.assertEqual(primary["risk_type"], "quantity_sanity")
        self.assertEqual(len(deferred), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
