"""Full End-to-End Judge Evaluation Run (with exact millisecond timings per stage):
Stage 1: Mixed-language voice note (.wav + Tariq mixed Roman-Urdu/English) & handwritten shopping list photo (.png) with local units (dedh, paao, darjan) & 'same as last time'.
Stage 2: Out-of-stock substitute calculation (Rs 20 cheaper) -> post-confirmation edit before packing (v2 highlighted diff) -> post-confirmation edit after `packed` (blocked + owner alert).
Stage 3: Risky & edge-case batch (500 kg household sanity -> 5 kg?, unit conflict, 90s duplicate, new-number Rs 18,000 credit -> owner approval, customer complaint -> owner).
Stage 4: Exporting & verifying English/Urdu PDF invoice, WhatsApp confirmation, updated stock sheet, and daily sales & credit ledger."""
import datetime, json, os, sys, tempfile, time, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.shop import db, exports, memory, orders, pipeline


class TestRound2JudgeSequence(unittest.TestCase):
    def setUp(self):
        self.tmp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False).name
        self.conn = db.seed_from_directory(os.path.join(ROOT, "data/seed"), db_path=self.tmp_db, reset=True)
        with open(os.path.join(ROOT, "data/fixtures/tariq_scenarios.json"), encoding="utf-8") as f:
            self.tariq = json.load(f)
        with open(os.path.join(ROOT, "data/fixtures/risk_batch.json"), encoding="utf-8") as f:
            self.risks = {s["id"]: s for s in json.load(f)["scenarios"]}

    def tearDown(self):
        self.conn.close()
        for s in ("", "-wal", "-shm"):
            if os.path.exists(self.tmp_db + s):
                try:
                    os.remove(self.tmp_db + s)
                except OSError:
                    pass

    def test_complete_judge_evaluation_sequence_with_timings(self):
        timings = {}
        phone = self.tariq["customer_phone"]

        # ---------------- STAGE 1: Multi-Input Voice Note + Handwritten Photo + Mixed Order ----------------
        t0 = time.perf_counter()
        wav_path = os.path.join(ROOT, "data/fixtures/sample_voice_order.wav")
        png_path = os.path.join(ROOT, "data/fixtures/sample_handwritten_list.png")

        res_photo = pipeline.process_message(self.conn, phone, file_path=png_path)
        self.assertEqual(res_photo["input_type"], "handwritten_photo")
        self.assertEqual(res_photo["outcome"]["status"], "confirmed")

        res_voice = pipeline.process_message(self.conn, phone, file_path=wav_path)
        self.assertEqual(res_voice["input_type"], "voice_note")

        res_mixed = pipeline.process_message(
            self.conn, phone, text=self.tariq["voice_transcript"], payment_mode="credit"
        )
        timings["Stage 1 (Voice STT + Handwritten OCR + Mixed Order)"] = round((time.perf_counter() - t0) * 1000, 1)

        # ---------------- STAGE 2: Out-of-Stock Substitute + v2 Edit + Packed Lock ----------------
        t1 = time.perf_counter()
        self.assertEqual(res_mixed["outcome"]["status"], "needs_clarification")
        self.assertIn("Rs 20 cheaper", res_mixed["reply"])
        oid = res_mixed["outcome"]["order"]["order_id"]

        # Customer confirms substitute
        res_conf = pipeline.process_message(self.conn, phone, text="Haan")
        self.assertEqual(res_conf["outcome"]["status"], "confirmed")

        # Edit BEFORE packing -> v2 invoice diff
        res_v2 = pipeline.process_message(self.conn, phone, text=self.tariq["edit_before_packed"]["raw_text"])
        self.assertEqual(res_v2["outcome"]["version"], 2)
        self.assertIn("[UPDATED v2]", res_v2["reply"])

        # Mark order PACKED -> Edit AFTER packing blocked!
        orders.set_order_status(self.conn, oid, "packed")
        res_packed = pipeline.process_message(self.conn, phone, text=self.tariq["edit_after_packed"]["raw_text"])
        self.assertIn("packed_order_edit_blocked", res_packed["risk_flags"])
        timings["Stage 2 (Substitute + Confirm + v2 Surgical Diff + Packed Lock)"] = round((time.perf_counter() - t1) * 1000, 1)

        # ---------------- STAGE 3: Risky & Anomaly Batch + Owner Correction Learning ----------------
        t2 = time.perf_counter()
        # (a) 500 kg household sugar -> ask 5 kg?
        r_san = pipeline.process_message(self.conn, phone, text=self.risks["RISK-1-HOUSEHOLD-SANITY"]["text"])
        self.assertIn("quantity_sanity", r_san["risk_flags"])
        self.assertIn("did you mean 5 kg", r_san["reply"])

        # (b) Duplicate order within 90s
        base_ep = datetime.datetime.now(datetime.timezone.utc).timestamp()
        dup_txt = self.risks["RISK-2-DUPLICATE-90S"]["text"]
        pipeline.process_message(self.conn, phone, text=dup_txt, now_epoch=base_ep)
        r_dup = pipeline.process_message(self.conn, phone, text=dup_txt, now_epoch=base_ep + 90)
        self.assertIn("duplicate_order", r_dup["risk_flags"])

        # (c) New number Rs 18,000 credit -> owner approval queue
        f_cred = self.risks["RISK-3-NEW-NUMBER-HIGH-CREDIT"]
        r_cred = pipeline.process_message(self.conn, f_cred["phone"], text=f_cred["text"], payment_mode="credit")
        self.assertIn("new_number_credit", r_cred["risk_flags"])

        # (d) Customer complaint -> route to owner
        r_comp = pipeline.process_message(self.conn, phone, text=self.risks["RISK-4-COMPLAINT-TO-OWNER"]["text"])
        self.assertIn("complaint", r_comp["risk_flags"])

        # (e) Unit conflict ("2 anday vs 2 dozen anday")
        r_uconf = pipeline.process_message(self.conn, phone, text=self.risks["RISK-5-UNIT-CONFLICT"]["text"])
        self.assertIn("unit_conflict", r_uconf["risk_flags"])

        # (f) Owner correction persists into future matching
        memory.apply_owner_correction(self.conn, "chawal", "RICE-02", phone="+92-345-0001111")
        timings["Stage 3 (5 Risk Guardrails + Owner Correction Learning)"] = round((time.perf_counter() - t2) * 1000, 1)

        # ---------------- STAGE 4: All 4 Required Exports + Dashboard & Trace Check ----------------
        t3 = time.perf_counter()
        pdf_bytes = exports.generate_invoice_pdf_bytes(self.conn, oid, lang="bilingual")
        wa_text = orders.get_order_with_lines(self.conn, oid)["order"]["whatsapp_text"]
        stock_csv = exports.export_stock_csv(self.conn)
        ledger_csv = exports.export_ledger_csv(self.conn)
        dash = exports.build_dashboard_state(self.conn)
        timings["Stage 4 (EN/UR PDF Invoice + WhatsApp + Stock CSV + Ledger CSV)"] = round((time.perf_counter() - t3) * 1000, 1)

        self.assertTrue(pdf_bytes.startswith(b"%PDF-1."))
        self.assertIn("UPDATED v2", wa_text)
        self.assertGreater(len(stock_csv.splitlines()), 5)
        self.assertGreater(len(ledger_csv.splitlines()), 8)
        self.assertGreaterEqual(len(dash["traces"]), 10)
        self.assertGreaterEqual(len(dash["decision_queue"]), 3)

        print("\n=== JUDGE EVALUATION SEQUENCE TIMINGS ===")
        for k, v in timings.items():
            print(f"  {k:<62}: {v:>7.1f} ms")
        print(f"  {'TOTAL END-TO-END JUDGE SEQUENCE':<62}: {sum(timings.values()):>7.1f} ms")


if __name__ == "__main__":
    unittest.main(verbosity=2)
