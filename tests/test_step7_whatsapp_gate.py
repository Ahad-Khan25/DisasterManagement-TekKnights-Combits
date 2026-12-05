"""Step 7 Verification: Strict WhatsApp number + active-account gate for every stakeholder role."""
import os, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.shop import db, pipeline, whatsapp_validator as wv
from tests._seed_helper import TEST_PHONE, seed_test_contacts


class TestStep7WhatsappGate(unittest.TestCase):
    def setUp(self):
        self.tmp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False).name
        self.conn = db.seed_from_directory(os.path.join(ROOT, "data/seed"), db_path=self.tmp_db, reset=True)
        seed_test_contacts(self.conn)
        self.dir = {r["role"] + "|" + r["whatsapp_status"]: dict(r) for r in self.conn.execute("SELECT * FROM whatsapp_directory").fetchall()}

    def tearDown(self):
        self.conn.close()
        for s in ("", "-wal", "-shm"):
            if os.path.exists(self.tmp_db + s):
                try:
                    os.remove(self.tmp_db + s)
                except OSError:
                    pass

    def test_syntax_validation(self):
        bad = {
            "": "EMPTY_PHONE_NUMBER",
            "abc-123": "INVALID_PHONE_CHARACTERS",
            "0300-12345": "INVALID_PK_LENGTH",
            "0290-1234567": "INVALID_MOBILE_CARRIER",
            "0300-1111111": "BOGUS_PHONE_DIGITS",
            "051-2345678": "LANDLINE_NOT_SUPPORTED",
            "12345": "UNRECOGNIZED_NUMBER_FORMAT",
        }
        for raw, code in bad.items():
            r = wv.validate_and_normalize_whatsapp_number(raw)
            self.assertFalse(r["valid"], raw)
            self.assertEqual(r["error_code"], code, raw)

        for raw in ("03009876543", "+923009876543", "0092 300 9876543", TEST_PHONE):
            r = wv.validate_and_normalize_whatsapp_number(raw)
            self.assertTrue(r["valid"], raw)
            self.assertEqual(r["formatted_phone"], TEST_PHONE)

    def test_account_gate_all_roles_and_pipeline_block(self):
        # Every seeded active stakeholder role passes the gate
        for row in self.conn.execute("SELECT * FROM whatsapp_directory WHERE whatsapp_status='active'").fetchall():
            res = wv.verify_whatsapp_participant(self.conn, row["phone"], expected_role=row["role"])
            self.assertTrue(res["ok"], row["phone"])
            self.assertEqual(res["role"], row["role"])

        # Provider without WhatsApp is hard-blocked
        no_wa = self.conn.execute("SELECT * FROM whatsapp_directory WHERE whatsapp_status='no_whatsapp'").fetchone()
        blocked = wv.verify_whatsapp_participant(self.conn, no_wa["phone"], expected_role="provider")
        self.assertFalse(blocked["ok"])
        self.assertEqual(blocked["error_code"], "NO_WHATSAPP_ACCOUNT")

        # Pipeline refuses to process orders from invalid or non-WhatsApp numbers (0 tokens, risk event logged)
        r1 = pipeline.process_message(self.conn, "0300-1111111", text="2 kg cheeni")
        self.assertTrue(r1["blocked_whatsapp"])
        self.assertIn("invalid_whatsapp_number", r1["risk_flags"])

        r2 = pipeline.process_message(self.conn, no_wa["phone"], text="2 kg cheeni", sender_role="provider")
        self.assertTrue(r2["blocked_whatsapp"])
        self.assertIn("no_whatsapp_account", r2["risk_flags"])

        open_risks = self.conn.execute(
            "SELECT COUNT(*) AS c FROM risk_events WHERE risk_type IN ('invalid_whatsapp_number','no_whatsapp_account')"
        ).fetchone()["c"]
        self.assertEqual(open_risks, 2)
        orders_made = self.conn.execute("SELECT COUNT(*) AS c FROM orders WHERE msg_hash NOT LIKE 'seed-%'").fetchone()["c"]
        self.assertEqual(orders_made, 0)

        # Owner flips a customer to 'no_whatsapp' -> their next message is blocked
        cust = self.conn.execute("SELECT phone FROM customers LIMIT 1").fetchone()["phone"]
        db.upsert_stakeholder_directory(self.conn, [{"phone": cust, "name": "x", "role": "customer", "whatsapp_status": "no_whatsapp"}])
        r3 = pipeline.process_message(self.conn, cust, text="2 kg cheeni")
        self.assertTrue(r3["blocked_whatsapp"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
