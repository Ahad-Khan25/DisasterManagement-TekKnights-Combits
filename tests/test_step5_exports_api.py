"""Step 5 Verification: All 4 Required Exports (EN/UR PDF Invoice, WhatsApp text, Stock CSV, Sales/Credit Ledger CSV)
+ Owner Dashboard Kanban Board, Low-Stock Alerts, and One-Tap Decision Queue."""
import os, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.shop import db, exports, orders, pipeline
from tests._seed_helper import TEST_PHONE, seed_test_contacts


class TestStep5ExportsAndDashboard(unittest.TestCase):
    def setUp(self):
        self.tmp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False).name
        self.conn = db.seed_from_directory(os.path.join(ROOT, "data/seed"), db_path=self.tmp_db, reset=True)
        seed_test_contacts(self.conn)

    def tearDown(self):
        self.conn.close()
        for s in ("", "-wal", "-shm"):
            if os.path.exists(self.tmp_db + s):
                try:
                    os.remove(self.tmp_db + s)
                except OSError:
                    pass

    def test_all_four_exports_and_dashboard_board(self):
        # Create order, confirm substitute, edit to v2
        r1 = pipeline.process_message(
            self.conn, TEST_PHONE,
            text="2 kg chawal, dedh dozen anday, aur wohi doodh jo pichli baar liya tha.",
            payment_mode="credit",
        )
        oid = r1["outcome"]["order"]["order_id"]
        orders.resolve_pending_clarification(self.conn, oid, accepted=True)
        pipeline.process_message(self.conn, TEST_PHONE, text="Make the rice 5 kg and remove the eggs.")

        # 1. Bilingual English/Urdu PDF Invoice
        pdf_bytes = exports.generate_invoice_pdf_bytes(self.conn, oid, lang="bilingual")
        self.assertTrue(pdf_bytes.startswith(b"%PDF-1."))
        self.assertGreater(len(pdf_bytes), 4000)

        # 2. WhatsApp Confirmation Text
        bundle = orders.get_order_with_lines(self.conn, oid)
        wa = bundle["order"]["whatsapp_text"]
        self.assertIn("[UPDATED v2]", wa)
        self.assertIn("Rs 1,870", wa)

        # 3. Live Stock Sheet CSV
        stock_csv = exports.export_stock_csv(self.conn)
        self.assertIn("MILK-01", stock_csv)
        self.assertIn("OUT_OF_STOCK", stock_csv)
        self.assertIn("RICE-01", stock_csv)

        # 4. Daily Sales & Credit Ledger CSV
        ledger_csv = exports.export_ledger_csv(self.conn)
        self.assertIn("DAILY SALES & CREDIT LEDGER", ledger_csv)
        self.assertIn("Regular Test Customer", ledger_csv)
        self.assertIn("3070.0", ledger_csv)  # 1200 initial + 1870 v2 credit order

        # 5. Dashboard state (board, low-stock alerts, traces)
        state = exports.build_dashboard_state(self.conn)
        self.assertEqual(len(state["board"]["confirmed"]), 1)
        self.assertTrue(any(a["sku"] == "MILK-01" and a["severity"] == "OUT_OF_STOCK" for a in state["low_stock_alerts"]))
        self.assertGreaterEqual(len(state["traces"]), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
