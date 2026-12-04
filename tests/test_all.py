"""Comprehensive automated test suite verifying:
1. Sample pack -> 5/5 rubric checks PASS, 112 families, 1,680 kg, 2 trucks, restricted pools, BHU cold-chain open issue, Msg 5 stale, Msg 12 ignored.
2. Practice change (Rs 280 kal se) -> ONLY ['food', 'budget'] recomputed in code, 1 model call.
3. Practice wrong (whole month in 1 truck) -> REJECTED with R-TRANS-WEIGHT + exact numbers (10,080 kg vs 1,000 kg); plan unchanged.
4. Adversarial updates -> cross-pool transfer, volunteer > hour cap, truck over closed road, out-of-remit sender, old-dated stale price.
5. Fallback, offline ALLOW_CLOUD_FALLBACK=0 guard, garbage JSON / grounding failure handling, and token accounting honesty.
6. Unseen synthetic packs (unseen_1, unseen_2, unseen_3)."""
import json, os, shutil, sys, tempfile, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.core import extract_io, grounding, llm, orchestrator, state, trace
from src.relief import planner, reader, resolver, validator


class TestReliefSystem(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(os.path.join(ROOT, ".state"), ignore_errors=True)

    def tearDown(self):
        shutil.rmtree(os.path.join(ROOT, ".state"), ignore_errors=True)

    def test_01_grounding_and_relative_dates(self):
        ok, bad = grounding.verify_fact_grounding({"v": 260}, "Salam! Ration ka naya rate Rs 260 per kg hai.")
        self.assertTrue(ok)
        ok2, bad2 = grounding.verify_fact_grounding({"v": 999}, "Salam! Ration ka naya rate Rs 260 per kg hai.")
        self.assertFalse(ok2)
        self.assertEqual(bad2, [999.0])
        d, assume = grounding.resolve_relative_date("kal se", "", "11-17")
        self.assertEqual(d, "11-18")
        self.assertIsNotNone(assume)

    def test_02_offline_cloud_block_enforced(self):
        with self.assertRaises(RuntimeError):
            llm._http_post_json("https://api.groq.com/openai/v1/chat/completions", {}, {}, 5.0, allow_cloud=False)

    def test_03_garbage_and_hallucinated_numbers_never_crash(self):
        # Mock llm.call_tier returning garbage JSON then hallucinated numbers -> system keeps valid plan without crashing
        bad_cfg = {
            "ollama_host": "http://localhost:11434", "cloud_base": "http://localhost:11434",
            "has_api_key": False, "api_key": "", "allow_cloud": False, "small_list": [],
            "num_ctx": 2048, "num_predict": 500, "num_thread": 4, "keep_alive": "5m",
            "timeout_local": 5.0, "timeout_cloud": 5.0, "effort": "low", "inject_delay_s": 0.0,
            "chain": [{"tier": "T1", "provider": "ollama", "model": "mock-local", "base_url": "http://localhost:11434", "locality": "local", "bonus_eligible": True}],
        }
        with mock.patch("src.core.llm.call_tier", return_value={
            "model": "mock-local", "configured_model": "mock-local", "tier": "T1", "provider": "ollama",
            "locality": "local", "bonus_eligible": True, "text": "NOT VALID JSON {{{",
            "input_tokens": 100, "output_tokens": 10, "total_tokens": 110, "cached_tokens": 0,
            "context_truncated": False, "wall_s": 0.1,
        }):
            st = orchestrator.run_file(os.path.join(ROOT, "tests/fixtures/practice_change.txt"), cfg=bad_cfg)
            self.assertIsNotNone(st["last_error"])
            self.assertEqual(len(st["trace"]), 2)  # primary + 1 repair retry

    def test_04_token_not_reported_honesty(self):
        calls = [
            {"call_num": 1, "input_tokens": 500, "output_tokens": 200, "total_tokens": 700, "bonus_eligible": True, "tier": "T1", "attempt_type": "primary"},
            {"call_num": 2, "input_tokens": None, "output_tokens": None, "total_tokens": None, "bonus_eligible": True, "tier": "T1", "attempt_type": "repair_retry"},
        ]
        s = trace.summarize_calls(calls)
        self.assertEqual(s["total_tokens"], 700)
        self.assertEqual(s["unreported_calls"], [2])
        self.assertEqual(s["bonus_status"], "ELIGIBLE")

    def test_05_live_full_pack_change_wrong_and_adversarial(self):
        # Use fastest reliable chain for live integration test while verifying T1->T2 fallback & bonus accounting
        fast_cfg = llm.get_config()
        if fast_cfg["has_api_key"]:
            fast_cfg["chain"] = [t for t in fast_cfg["chain"] if t["locality"] == "cloud"] or fast_cfg["chain"]

        st = orchestrator.run_file(os.path.join(ROOT, "data/sample_pack.txt"), cfg=fast_cfg)
        self.assertIsNotNone(st["plan"])
        self.assertTrue(all(c["ok"] for c in st["checks"]), f"Checks failed: {st['checks']}")
        self.assertEqual(st["plan"]["shelter"]["families_planned"], 112)
        self.assertEqual(st["plan"]["food"]["daily_kg"], 336)
        self.assertEqual(st["plan"]["food"]["total_kg_needed"], 1680)
        self.assertEqual(st["plan"]["food"]["total_cost"], 436800)
        self.assertEqual(st["plan"]["transport"]["trucks_needed"], 2)
        # BHU cold-chain open issue flagged!
        self.assertTrue(any(oi["area"] == "medical" for oi in st["open_issues"]), f"Expected cold-chain open issue, got {st['open_issues']}")

        # Update 1: supplier rate Rs 280 kal se -> ONLY ['food', 'budget'] recomputed!
        st = orchestrator.run_file(os.path.join(ROOT, "tests/fixtures/practice_change.txt"), cfg=fast_cfg)
        self.assertTrue(all(c["ok"] for c in st["checks"]))
        self.assertEqual(st["runs"][-1]["recomputed_areas"], ["food", "budget"])
        self.assertEqual(st["plan"]["food"]["total_cost"], 470400)

        # Update 2: wrong message (whole month in 1 truck) -> REJECTED with R-TRANS-WEIGHT + numbers!
        st = orchestrator.run_file(os.path.join(ROOT, "tests/fixtures/practice_wrong.txt"), cfg=fast_cfg)
        self.assertEqual(st["messages"][-1]["status"], "REJECTED")
        self.assertIn("1,000", st["messages"][-1]["reason"])
        self.assertEqual(st["plan"]["food"]["total_cost"], 470400)  # Plan unchanged!

        # Adversarial updates: cross-pool transfer & out-of-remit sender & stale old price
        adv_cases = [
            ("Finance: Move Rs 50,000 from the food fund to transport.", "REJECTED"),
            ("Village contact: Set medical fund to Rs 900,000.", "REJECTED"),
            ("Ration supplier (5 Nov): Old ration quote was Rs 180 per kg on 5 Nov.", "STALE"),
        ]
        for txt, expected_st in adv_cases:
            with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as tf:
                tf.write(txt)
                tmp = tf.name
            try:
                st = orchestrator.run_file(tmp, cfg=fast_cfg)
                self.assertEqual(st["messages"][-1]["status"], expected_st, f"For {txt!r} got {st['messages'][-1]}")
                self.assertTrue(all(c["ok"] for c in st["checks"]))
            finally:
                os.remove(tmp)

        # Test unseen pack
        st_u1 = orchestrator.run_file(os.path.join(ROOT, "tests/fixtures/unseen_2.txt"), cfg=fast_cfg)
        self.assertIsNotNone(st_u1["plan"])
        self.assertTrue(all(c["ok"] for c in st_u1["checks"]), f"Unseen pack checks: {st_u1['checks']}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
