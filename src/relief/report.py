"""Relief Operations Planner output renderer:
- stdout formatted 6-area plan + 5 checks + 5-section honest trace
- out/full_trace.txt (cumulative plan + 5-section trace)
- out/final_plan.json (complete structured plan, checks, messages, trace, health)
- out/report.html, out/index.html, out/app.html (self-contained zero-CDN UI)"""
import html, json, os, re
from src.core import llm, pdf_export, trace
from src.relief.rules import PRIORITY_RULES, RULES

BAR = "=" * 86
SUB = "-" * 86


def rs(val):
    return f"Rs {val:,.0f}" if isinstance(val, (int, float)) else str(val)


def format_plan_sections(st):
    p = st.get("plan")
    if not p:
        return ["[NO VALID PLAN YET — LOAD A MESSAGE PACK]"]

    S, F, M, T, SH, B = p["shelter"], p["food"], p["medical"], p["transport"], p["shifts"], p["budget"]
    dates_str = f"{p['operation_dates'][0]} to {p['operation_dates'][-1]} ({p['days']} days)"
    L = [
        BAR,
        f"RELIEF OPERATIONS PLAN — {dates_str} | Policy: {p['conflict_policy'].upper()}",
        BAR,
        f"[1. SHELTER]   Families planned: {S['families_planned']} (sheltered: {S['sheltered_families']}, people: {S['sheltered_people']}, "
        f"women & children: {S['women_children_total']} [{S['women_children_share']:.0%}]) | Total camp capacity: {S['total_capacity']}",
    ]
    for c in S["camps"]:
        L.append(
            f"               - {c['camp']:<22} cap {c['capacity']:>3} | {c['families']:>3} families ({c['people']:>3} ppl, {c['utilization_pct']:>5.1f}%) "
            f"| Women & Children section: {c['women_children_section']:>3} | General: {c['general_section']:>3}  [msgs {c['sources']}]"
        )
    bk = S["bedding_kits"]
    L.append(f"               - Bedding kits: {bk['qty']} families x {rs(bk['unit_price'])} = {rs(bk['cost'])} [msgs {bk['sources']}]")

    L.append(
        f"[2. FOOD]      Ration rate: {F['ration_kg_per_family_day']:g} kg/family/day | Daily: {F['daily_kg']:g} kg/day | "
        f"{p['days']}-day total: {F['total_kg_needed']:g} kg | Effective rate: {rs(F['effective_unit_price'])}/kg | Total cost: {rs(F['total_cost'])}"
    )
    for pc in F["per_camp_daily"]:
        L.append(f"               - {pc['camp']:<22} {pc['kg_per_day']:>6g} kg/day | {pc['total_kg']:>7g} kg over {p['days']} days")
    for b in F["batches"]:
        L.append(
            f"               - Purchase Batch #{b['batch_id']} on {b['purchase_date']} ({b['covers_dates'][0]}..{b['covers_dates'][-1]}): "
            f"{b['kg']:g} kg @ {rs(b['unit_price'])}/kg = {rs(b['cost'])} (released avail: {rs(b['released_available_before'])})"
        )

    L.append(
        f"[3. TRANSPORT] Trucks needed: {T['trucks_needed']}  [Formula: {T['trucks_needed_formula']}] | "
        f"Total trips: {T['total_trips']} | Total transport cost: {rs(T['total_cost'])}"
    )
    for vt, vs in T["trips_by_vehicle"].items():
        L.append(
            f"               - Fleet {vt:<10} ({vs['fleet_count']} unit(s), cap {vs['capacity_kg']:g} kg, {rs(vs['cost_per_trip'])}/trip, "
            f"attrs={vs['attributes'] or ['standard']}): {vs['trips_scheduled']} trip(s), {vs['total_load_kg']:g} kg, {rs(vs['total_cost'])}"
        )
    for tr in T["dispatch_schedule"]:
        L.append(
            f"               - Trip #{tr['trip_id']} [{tr['date']}] {tr['vehicle']:<8} -> {','.join(tr['destinations'])}: "
            f"{tr['load_kg']:g}/{tr['capacity_kg']:g} kg ({tr['cargo']}) = {rs(tr['cost'])} [{tr['rule']}]"
        )

    mp = M["medicine_packs"]
    L.append(f"[4. MEDICAL]   Medicine packs: {mp['qty']} people x {rs(mp['unit_price'])} = {rs(mp['cost'])} (from {M['pool_name']})")
    for cd in M["cold_chain_deliveries"]:
        if cd["status"] == "SCHEDULED":
            L.append(f"               - Cold-chain '{cd['item']}' -> {cd['camp']}: SCHEDULED via {cd['vehicle']} (attrs {cd['required_attrs']})")
        else:
            L.append(f"               - Cold-chain '{cd['item']}' -> {cd['camp']}: OPEN ISSUE (ESCALATE) — {cd['reason']}")

    L.append(
        f"[5. SHIFTS]    Operating {SH['operating_hours']} ({SH['shifts_per_day']} x {SH['hours_per_shift']:g}h shifts, min {SH['min_volunteers_per_camp_shift']}/camp/shift) | "
        f"Volunteers: {SH['volunteers_available']} (cap {SH['daily_hour_cap']:g}h/day -> {SH['max_shifts_per_volunteer_day']} shift/day) | "
        f"Daily slots: {SH['daily_volunteer_capacity']}/{SH['daily_slots_needed']}"
    )
    for cs in SH["clinician_schedule"][:2]:
        rds = ", ".join(f"{r['camp']} {r['window']}" for r in cs["camp_rounds"])
        L.append(f"               - Clinician {cs['clinician']} ({cs['date']}): {cs['daily_window']} ({cs['total_hours']:g}h <= {cs['avail_limit']} limit) -> {rds}")

    L.append(
        f"[6. BUDGET]    Total committed across restricted pools: {rs(B['total_committed'])} | "
        f"Total spent: {rs(B['total_spent'])} | Remaining (restricted): {rs(B['total_remaining_restricted'])}"
    )
    for pk, pl in B["pools"].items():
        tr_str = ", ".join(f"{rs(t['amount'])} on {t['date']}" for t in pl["tranches"])
        L.append(
            f"               * Pool '{pk}' [RESTRICTED to {pl['allowed_categories']}]: committed {rs(pl['total_committed'])} ({tr_str}) | "
            f"spent {rs(pl['total_spent'])} | remaining {rs(pl['remaining'])}"
        )
        for sl in pl["spend_lines"]:
            L.append(f"                   [{sl['date']}] ({sl['category']}) {sl['item']}: {rs(sl['amount'])} [msgs {sl['sources']}]")

    if st.get("open_issues"):
        L += [SUB, "OPEN ISSUES & COORDINATOR ESCALATIONS (warnings — invariants preserved):"]
        for i, oi in enumerate(st["open_issues"], 1):
            L.append(f"  [OPEN-{i}] ({oi['area'].upper()} | {oi['rule']}) {oi['title']}")
            L.append(f"           Detail: {oi['detail']}")
            L.append(f"           Mitigation: {oi['mitigation']}")

    L += [BAR, "FIVE RUBRIC VALIDATION CHECKS", BAR]
    for c in st.get("checks") or []:
        L.append(f"  [{'PASS' if c['ok'] else 'FAIL'}] {c['id']} — {c['name']}: {c['summary']}")
    return L


def format_trace_sections(st):
    """Build the 5-section required Trace (honest token counts, tier/locality/attempt metadata, bonus status)."""
    L = []
    if st.get("last_error"):
        L += [BAR, f"MODEL ERROR BANNER: {st['last_error']}", BAR]

    # Section 1: Model calls (numbered)
    L += [BAR, "SECTION 1: MODEL CALLS (numbered)", BAR]
    if not st["trace"]:
        L.append("  (0 model calls recorded)")
    for c in st["trace"]:
        in_t = trace.fmt_tok(c.get("input_tokens"))
        out_t = trace.fmt_tok(c.get("output_tokens"))
        tot_t = trace.fmt_tok(c.get("total_tokens"))
        cache_note = f" | cached={c['cached_tokens']}" if c.get("cached_tokens") is not None else ""
        elig_tag = "BONUS-ELIGIBLE" if c.get("bonus_eligible") else "NON-LISTED"
        L += [
            f"--- MODEL CALL #{c['call_num']} | model: {c['model']} | area: {c['area']} | tier: {c['tier']} "
            f"| provider: {c['provider']} ({c['locality'].upper()}) | attempt: {c['attempt_type']} | wall: {c['wall_s']}s | {elig_tag}",
            f"TOKENS (exact from provider): input={in_t} | output={out_t} | total={tot_t}{cache_note}",
        ]
        if c.get("error"):
            L.append(f"CALL ERROR: {c['error']}")
        L += ["INPUT:", c.get("input", ""), "OUTPUT:", c.get("output", ""), SUB]

    # Section 2: Decision log (code, no model call)
    L += [BAR, "SECTION 2: DECISION LOG (code, no model call)", BAR]
    for r in st.get("runs") or []:
        L.append(
            f"Run #{r['run_id']} ({r['mode'].upper()}: {r['file']}, {r['wall_s']}s) — "
            f"Areas recomputed (code): {r['recomputed_areas']}; areas that made model calls: {r['model_call_areas']}"
        )
        for d in r.get("decisions") or []:
            L.append(f"  * [code, no model call] {d['decision']} = {d['value']} | sources={d['sources']} | rule={d['rule']} | {d.get('detail', '')}")

    # Section 3: Message statuses
    L += [BAR, "SECTION 3: MESSAGE STATUSES", BAR]
    for m in st.get("messages") or []:
        L.append(
            f"  Msg #{m['id']:<2} | {m['status']:<18} | {m['sender'][:26]:<26} | date={m['date'] or 'n/a':<5} "
            f"| rule={m.get('rule_id') or '-':<18} | {m.get('reason') or ''}"
        )

    # Section 4: Priority rules and assumptions
    L += [BAR, "SECTION 4: SHORTAGE PRIORITY RULES & EXPLICIT ASSUMPTIONS", BAR, "Priority Rules (applied deterministically when supplies/funds/staff fall short):"]
    for pid, pdesc in PRIORITY_RULES:
        L.append(f"  {pid}: {pdesc}")
    L.append("Assumptions:")
    for a in st.get("assumptions") or []:
        L.append(f"  {a['id']}: {a['text']}")

    # Section 5: Token Totals (full run, each update separately, cumulative) + Bonus Status
    L += [BAR, "SECTION 5: TOKEN TOTALS & BONUS STATUS", BAR]
    runs = st.get("runs") or []
    upd_counter = 0
    for r in runs:
        r_calls = st["trace"][r["call_start"]:r["call_end"]]
        s = trace.summarize_calls(r_calls)
        unrep_note = f" (calls {s['unreported_calls']} omitted: usage not reported by provider)" if s["unreported_calls"] else ""
        if r["mode"] == "new_pack":
            label = f"Full Run (Run #{r['run_id']})"
        else:
            upd_counter += 1
            label = f"Update #{upd_counter} (Run #{r['run_id']}, {os.path.basename(r['file'])})"
        L.append(
            f"  {label:<42}: calls={s['call_count']} | input={s['input_tokens']} | output={s['output_tokens']} "
            f"| total_tokens={s['total_tokens']}{unrep_note} | Bonus={s['bonus_status']} ({s['bonus_detail']})"
        )

    cum = trace.summarize_calls(st["trace"])
    cum_unrep = f" (calls {cum['unreported_calls']} not reported, excluded from sum)" if cum["unreported_calls"] else ""
    L += [
        SUB,
        f"  CUMULATIVE TOTAL TOKENS (all runs)        : calls={cum['call_count']} | input={cum['input_tokens']} "
        f"| output={cum['output_tokens']} | total_tokens={cum['total_tokens']}{cum_unrep}",
        f"  CUMULATIVE BONUS STATUS                   : {cum['bonus_status']} — {cum['bonus_detail']}",
        BAR,
    ]
    return L


def build_ui_payload(st, include_health=False):
    cum = trace.summarize_calls(st.get("trace") or [])
    per_run_totals = []
    upd_idx = 0
    for r in st.get("runs") or []:
        rc = (st.get("trace") or [])[r["call_start"]:r["call_end"]]
        rs_sum = trace.summarize_calls(rc)
        if r["mode"] != "new_pack":
            upd_idx += 1
        per_run_totals.append({
            "run_id": r["run_id"],
            "label": "Initial Full Pack" if r["mode"] == "new_pack" else f"Update #{upd_idx}",
            "mode": r["mode"],
            "file": os.path.basename(r["file"]),
            "wall_s": r["wall_s"],
            "recomputed_areas": r["recomputed_areas"],
            "model_call_areas": r["model_call_areas"],
            "diff": r.get("diff", []),
            **rs_sum,
        })
    return {
        "plan": st.get("plan"),
        "checks": st.get("checks") or [],
        "open_issues": st.get("open_issues") or [],
        "messages": st.get("messages") or [],
        "facts": st.get("facts") or [],
        "trace": st.get("trace") or [],
        "runs": st.get("runs") or [],
        "run_summaries": per_run_totals,
        "cumulative": cum,
        "assumptions": st.get("assumptions") or [],
        "priority_rules": [{"id": k, "text": v} for k, v in PRIORITY_RULES],
        "rule_definitions": RULES,
        "last_error": st.get("last_error"),
        "health": llm.health_check() if include_health else None,
    }


def _inline_html_page(folder, html_name, css_name, js_names, payload_json=None):
    html_path = os.path.join(folder, html_name)
    if not os.path.exists(html_path):
        return None
    h = open(html_path, encoding="utf-8").read()
    css_p = os.path.join(folder, css_name)
    if os.path.exists(css_p):
        css = open(css_p, encoding="utf-8").read()
        h = re.sub(rf'<link[^>]+href="{re.escape(css_name)}"[^>]*/?>', lambda _: f"<style>\n{css}\n</style>", h)
    injected_boot = False
    for jn in js_names:
        jp = os.path.join(folder, jn)
        if os.path.exists(jp):
            js = open(jp, encoding="utf-8").read()
            boot = ""
            if payload_json and not injected_boot:
                boot = f"<script>window.__RELIEF_DATA__ = {payload_json};</script>\n"
                injected_boot = True
            h = re.sub(rf'<script[^>]+src="{re.escape(jn)}"[^>]*></script>', lambda _: f"{boot}<script>\n{js}\n</script>", h)
    return h


def render_all(st, print_stdout=True):
    os.makedirs("out", exist_ok=True)
    plan_txt = "\n".join(format_plan_sections(st))
    trace_txt = "\n".join(format_trace_sections(st))
    combined_txt = plan_txt + "\n\n" + trace_txt + "\n"

    with open("out/full_trace.txt", "w", encoding="utf-8") as f:
        f.write(combined_txt)

    pdf_bytes = pdf_export.build_plan_pdf_bytes(combined_txt)
    with open("out/final_plan.pdf", "wb") as f:
        f.write(pdf_bytes)

    payload = build_ui_payload(st, include_health=False)
    with open("out/final_plan.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)

    payload_str = json.dumps(payload, ensure_ascii=False)
    landing_html = _inline_html_page("web", "index.html", "styles.css", ["file-parser.js", "i18n.js", "app.js"], payload_str)
    dash_html = _inline_html_page("web", "home.html", "dashboard.css", ["file-parser.js", "i18n.js", "dashboard.js"], payload_str)
    if landing_html:
        open("out/index.html", "w", encoding="utf-8").write(landing_html)
    if dash_html:
        open("out/home.html", "w", encoding="utf-8").write(dash_html)
        open("out/report.html", "w", encoding="utf-8").write(dash_html)
    else:
        open("out/report.html", "w", encoding="utf-8").write(f"<!doctype html><meta charset=utf-8><pre>{html.escape(combined_txt)}</pre>")

    if print_stdout:
        # Print this run's plan + checks + cumulative trace & totals clearly
        print(combined_txt)
        print(f"Saved Plan JSON : {os.path.abspath('out/final_plan.json')}")
        print(f"Saved Full Trace: {os.path.abspath('out/full_trace.txt')}")
        print(f"Saved Web UI    : {os.path.abspath('out/report.html')}")
