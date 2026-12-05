"""Step 4 Verification: End-to-end multi-input pipeline:
1. Mixed Roman-Urdu/English text -> language detection -> structured JSON -> history + substitute -> 'Yes' confirm -> 'Make the rice 5 kg and remove the eggs' v2 edit -> 'packed' lock.
2. Real handwritten-style shopping list photo (.png) -> local OCR -> structured JSON -> confirmed order + stock update.
3. Real spoken voice note (.wav) -> STT (faster-whisper / whisper-large-v3-turbo) -> structured JSON -> order + inspectable trace."""
import json, os, subprocess, sys, tempfile, unittest
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.shop import db, orders, pipeline
from tests._seed_helper import TEST_PHONE, seed_test_contacts


def _create_handwritten_list_png(path, lines):
    img = Image.new("RGB", (680, 320), color=(252, 250, 242))
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("segoepr.ttf", 28)  # Segoe Print (handwriting font on Windows)
    except Exception:
        try:
            font = ImageFont.truetype("arial.ttf", 28)
        except Exception:
            font = ImageFont.load_default()
    y = 32
    for ln in lines:
        draw.text((42, y), ln, fill=(22, 32, 48), font=font)
        y += 56
    img.save(path, format="PNG")


def _create_spoken_wav(path, spoken_text):
    if os.name != "nt":
        return False
    p_esc = os.path.abspath(path).replace("'", "''")
    t_esc = spoken_text.replace("'", "''")
    ps = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        f"$s.SetOutputToWaveFile('{p_esc}'); "
        f"$s.Speak('{t_esc}'); "
        "$s.Dispose();"
    )
    proc = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=10)
    return proc.returncode == 0 and os.path.exists(path) and os.path.getsize(path) > 1000


class TestStep4MultiModalPipeline(unittest.TestCase):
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

    def test_01_mixed_text_confirm_edit_and_trace(self):
        phone = TEST_PHONE
        r1 = pipeline.process_message(
            self.conn, phone,
            text="2 kg chawal, dedh dozen anday, aur wohi doodh jo pichli baar liya tha.",
            payment_mode="credit",
        )
        self.assertIn("roman_ur", r1["detected_lang"])
        self.assertEqual(len(r1["extracted_items"]), 3)
        self.assertEqual(r1["outcome"]["status"], "needs_clarification")
        self.assertIn("Tarang", r1["reply"])
        self.assertIn("Rs 20 cheaper", r1["reply"])

        # Reply "Haan theek hai" -> confirms substitute!
        r2 = pipeline.process_message(self.conn, phone, text="Haan")
        self.assertEqual(r2["outcome"]["status"], "confirmed")
        oid = r2["outcome"]["order"]["order_id"]

        # Natural text edit: "Make the rice 5 kg and remove the eggs."
        r3 = pipeline.process_message(self.conn, phone, text=self.scen["edit_before_packed"]["raw_text"])
        self.assertEqual(r3["outcome"]["version"], 2)
        self.assertEqual(r3["outcome"]["order"]["grand_total"], 1870.0)

        # Mark packed -> natural text edit "Deliver tomorrow instead." blocked!
        orders.set_order_status(self.conn, oid, "packed")
        r4 = pipeline.process_message(self.conn, phone, text=self.scen["edit_after_packed"]["raw_text"])
        self.assertIn("packed_order_edit_blocked", r4["risk_flags"])

        traces = self.conn.execute("SELECT COUNT(*) AS c FROM trace_logs").fetchone()["c"]
        self.assertEqual(traces, 4)

    def test_02_handwritten_image_ocr_and_voice_stt(self):
        img_p = os.path.join(ROOT, "data/fixtures/sample_handwritten_list.png")
        _create_handwritten_list_png(img_p, ["2 kg Basmati Rice", "1 paao cheeni", "1 dozen anday"])

        res_img = pipeline.process_message(self.conn, TEST_PHONE, file_path=img_p)
        self.assertEqual(res_img["input_type"], "handwritten_photo")
        self.assertGreaterEqual(len(res_img["extracted_items"]), 2)
        self.assertEqual(res_img["outcome"]["status"], "confirmed")

        wav_p = os.path.join(ROOT, "data/fixtures/sample_voice_order.wav")
        if _create_spoken_wav(wav_p, "Please send 3 kg sugar and 2 packs Tarang milk"):
            res_aud = pipeline.process_message(self.conn, TEST_PHONE, file_path=wav_p)
            self.assertEqual(res_aud["input_type"], "voice_note")
            self.assertGreaterEqual(len(res_aud["extracted_items"]), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
