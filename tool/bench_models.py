"""Model Selection Benchmark (tool/bench_models.py) — NOT part of the graded CLI command.
Measures wall time, provider-reported input/output tokens, schema-valid rate, grounding pass rate,
Roman Urdu accuracy, and field-level accuracy against tests/gold/sample_pack.json."""
import json, os, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.core import extract_io, llm
from src.relief import reader
from src.relief.schema import EXTRACTION_JSON_SCHEMA, SYSTEM_PROMPT


def score_sample_pack(msgs, gold):
    exp = gold["expected_counts"]
    facts = [f for m in msgs for f in m["facts"] if f.get("verified")]
    checks = []

    camps = sorted(int(f["value"]) for f in facts if f["kind"] == "camp" and f.get("value") is not None)
    checks.append(("camps_count", len(camps) == exp["camps"]))
    checks.append(("camp_capacities", camps == sorted(exp["camp_capacities"])))

    pops = [int(f["value"]) for f in facts if f["kind"] == "pop" and f.get("value") is not None]
    checks.append(("official_96", exp["official_families"] in pops))
    checks.append(("informal_112", exp["informal_families"] in pops))

    all_vals = {int(f["value"]) for f in facts if isinstance(f.get("value"), (int, float))}
    for key in ("persons_per_family", "women_children_pct", "operation_days", "ration_kg_per_family_day",
                "food_pool_total", "medical_pool_total", "shelter_transport_pool_total",
                "bedding_kit_price", "medicine_pack_price", "ration_old_price", "ration_new_price",
                "volunteers"):
        checks.append((key, exp[key] in all_vals))

    # Roman Urdu messages (#6 new rate 260, #8 road/BHU pickup, #11 112 families)
    m6_vals = {int(f["value"]) for m in msgs if m["local_id"] == 6 for f in m["facts"] if isinstance(f.get("value"), (int, float))}
    m8_has_constraint = any(f["kind"] == "constraint" for m in msgs if m["local_id"] == 8 for f in m["facts"])
    m11_vals = {int(f["value"]) for m in msgs if m["local_id"] == 11 for f in m["facts"] if isinstance(f.get("value"), (int, float))}
    ru_ok = (exp["ration_new_price"] in m6_vals) and m8_has_constraint and (exp["informal_families"] in m11_vals)

    # Msg 12 ignored/request
    m12 = next((m for m in msgs if m["local_id"] == 12), None)
    checks.append(("msg12_non_planning", bool(m12 and (m12["relevance"] in ("request", "irrelevant") or not m12["facts"]))))

    acc = sum(1 for _, ok in checks if ok) / len(checks)
    missed = [name for name, ok in checks if not ok]
    return acc, ru_ok, missed


def discover_candidates():
    cfg = llm.get_config()
    env_models = os.getenv("BENCH_MODELS", "").strip()
    if env_models:
        specs = []
        for idx, item in enumerate(env_models.split(",")):
            prov, mod = item.strip().split(":", 1)
            is_loc = prov == "ollama"
            specs.append({
                "tier": f"T{idx+1}", "provider": prov, "model": mod,
                "base_url": cfg["ollama_host"] if is_loc else cfg["cloud_base"],
                "locality": "local" if is_loc else "cloud", "bonus_eligible": True,
            })
        return specs, llm.health_check()

    hc = llm.health_check()
    specs = []
    for m in hc.get("installed_models", []):
        if "embed" in m.lower():
            continue
        specs.append({
            "tier": "T1", "provider": "ollama", "model": m,
            "base_url": cfg["ollama_host"], "locality": "local", "bonus_eligible": True,
        })
    if cfg["has_api_key"]:
        for cm, elig in [("allam-2-7b", True), ("openai/gpt-oss-20b", False)]:
            specs.append({
                "tier": "T3", "provider": "openai_compat", "model": cm,
                "base_url": cfg["cloud_base"], "locality": "cloud", "bonus_eligible": elig,
            })
    return specs, hc


def bench_one(spec, cfg, gold):
    pack_segs = extract_io.segment_messages(extract_io.extract_file_text(os.path.join(ROOT, "data/sample_pack.txt")))
    upd1_segs = extract_io.segment_messages(extract_io.extract_file_text(os.path.join(ROOT, "tests/fixtures/practice_change.txt")))
    upd2_segs = extract_io.segment_messages(extract_io.extract_file_text(os.path.join(ROOT, "tests/fixtures/practice_wrong.txt")))
    u1_segs = extract_io.segment_messages(extract_io.extract_file_text(os.path.join(ROOT, "tests/fixtures/unseen_1.txt")))

    runs = [("sample_pack", pack_segs, False), ("practice_change", upd1_segs, True), ("practice_wrong", upd2_segs, True), ("unseen_1", u1_segs, False)]
    schema_ok = 0
    ground_ok_facts = 0
    total_facts = 0
    pack_time = 999.0
    upd_time = 999.0
    in_tok = 0
    out_tok = 0
    acc = 0.0
    ru_ok = False
    missed = []
    err_note = ""

    for name, segs, is_upd in runs:
        up = reader._build_user_prompt(segs, "")
        try:
            resp = llm.call_tier(spec, SYSTEM_PROMPT, up, EXTRACTION_JSON_SCHEMA, timeout_override=85.0 if spec["locality"] == "local" else 28.0, cfg=cfg)
            in_tok += resp.get("input_tokens") or 0
            out_tok += resp.get("output_tokens") or 0
            if name == "sample_pack":
                pack_time = resp["wall_s"]
            elif name == "practice_change":
                upd_time = resp["wall_s"]
            msgs, unv_rate, _ = reader.validate_and_normalize(resp["text"], segs, anchor_date="11-17" if is_upd else "")
            schema_ok += 1
            for m in msgs:
                for f in m["facts"]:
                    total_facts += 1
                    if f["verified"]:
                        ground_ok_facts += 1
            if name == "sample_pack":
                acc, ru_ok, missed = score_sample_pack(msgs, gold)
        except Exception as e:
            err_note = str(e)[:90]
            if name == "sample_pack":
                break

    s_rate = schema_ok / len(runs)
    g_rate = (ground_ok_facts / total_facts) if total_facts else 0.0
    gates_pass = (s_rate == 1.0 and acc >= 0.95 and g_rate == 1.0 and pack_time <= 70.0 and upd_time <= 30.0)
    return {
        "model": f"{spec['provider']}:{spec['model']}",
        "locality": spec["locality"],
        "bonus_eligible": spec["bonus_eligible"],
        "pack_s": pack_time,
        "upd_s": upd_time,
        "in_tokens": in_tok,
        "out_tokens": out_tok,
        "schema_valid_rate": round(s_rate * 100, 1),
        "grounding_rate": round(g_rate * 100, 1),
        "sample_acc": round(acc * 100, 1),
        "roman_urdu_ok": ru_ok,
        "gates_pass": gates_pass,
        "missed": missed,
        "error": err_note,
    }


def main():
    cfg = llm.get_config()
    gold = json.load(open(os.path.join(ROOT, "tests/gold/sample_pack.json"), encoding="utf-8"))
    specs, hc = discover_candidates()
    print("=== LOCAL SERVER HEALTH (0 tokens) ===")
    print(json.dumps({"reachable": hc["local_reachable"], "installed": hc["installed_models"], "loaded": hc["loaded_models"]}, indent=2))
    results = []
    for sp in specs:
        print(f"Benchmarking {sp['provider']}:{sp['model']} ({sp['locality']})...", flush=True)
        res = bench_one(sp, cfg, gold)
        results.append(res)
        print(" ->", json.dumps(res))
    print("\n=== BENCHMARK SUMMARY TABLE ===")
    hdr = f"{'Model':<34} {'Loc':<6} {'Pack(s)':>7} {'Upd(s)':>6} {'InTok':>6} {'OutTok':>6} {'Schema%':>7} {'Ground%':>7} {'Acc%':>6} {'RomUrdu':>7} {'GATES':>6}"
    print(hdr)
    print("-" * len(hdr))
    for r in results:
        print(f"{r['model']:<34} {r['locality']:<6} {r['pack_s']:>7.1f} {r['upd_s']:>6.1f} {r['in_tokens']:>6} {r['out_tokens']:>6} "
              f"{r['schema_valid_rate']:>6.1f}% {r['grounding_rate']:>6.1f}% {r['sample_acc']:>5.1f}% {str(r['roman_urdu_ok']):>7} {'PASS' if r['gates_pass'] else 'FAIL':>6}")
    os.makedirs(os.path.join(ROOT, "out"), exist_ok=True)
    json.dump({"health": hc, "results": results}, open(os.path.join(ROOT, "out/bench_results.json"), "w", encoding="utf-8"), indent=2)


if __name__ == "__main__":
    main()
