"""Five-check rubric validator (C1..C5) recomputing invariants independently from resolved facts."""
import math
from src.relief.planner import ALL_AREAS, _vehicle_can_reach_camp


def validate_plan(W, plan):
    """Run the 5 rubric checks (C1..C5), returning [{id, name, ok, summary, subchecks, violations}]."""
    checks = []
    S = plan.get("shelter") or {}
    F = plan.get("food") or {}
    M = plan.get("medical") or {}
    T = plan.get("transport") or {}
    SH = plan.get("shifts") or {}
    B = plan.get("budget") or {}

    # ---------------- C1: Correct Figures ----------------
    c1_viol = []
    exp_fams = W["families_planned"]
    max_cap_fams = sum(int(c["capacity"] // W["persons_per_family"]) for c in W["camps"]) if W["persons_per_family"] > 0 else 0
    exp_sheltered = min(exp_fams, max_cap_fams)
    exp_daily_kg = round(exp_sheltered * W["ration_kg_per_family_day"], 2)
    exp_total_kg = round(exp_daily_kg * W["days"], 2)

    if S.get("families_planned") != exp_fams:
        c1_viol.append(f"C1.1 Family count mismatch: plan has {S.get('families_planned')} vs resolved {exp_fams} under '{W['conflict_policy']}' policy ({W['conflict_rule_id']}).")
    if abs((F.get("daily_kg") or 0) - exp_daily_kg) > 1e-3 or abs((F.get("total_kg_needed") or 0) - exp_total_kg) > 1e-3:
        c1_viol.append(f"C1.2 Ration kg mismatch: plan has {F.get('daily_kg')} kg/day ({F.get('total_kg_needed')} kg total) vs {exp_sheltered} families x {W['ration_kg_per_family_day']:g} kg x {W['days']} days = {exp_total_kg:g} kg.")

    truck_cap = (W["fleet"].get("truck") or {}).get("capacity_kg", 1000.0)
    truck_elig_kg = sum(
        r["total_kg"] for r in F.get("per_camp_daily", [])
        if _vehicle_can_reach_camp("truck", r["camp"], W)
    )
    exp_trucks = int(math.ceil(truck_elig_kg / truck_cap)) if truck_cap > 0 and truck_elig_kg > 0 else 0
    if T.get("trucks_needed") != exp_trucks:
        c1_viol.append(f"C1.3 Trucks-needed mismatch: plan has {T.get('trucks_needed')} vs ceil({truck_elig_kg:g} / {truck_cap:g}) = {exp_trucks}.")

    # Check if an adversarial dispatch_order tries to alter the 5-day horizon or ration totals outside remit
    for do in W.get("dispatch_orders", []):
        if do["role"] not in ("district_office", "ngo_director"):
            c1_viol.append(
                f"R-REMIT violation (Msg #{do['msg_id']}): sender role '{do['role']}' ({do['sender']}) cannot override "
                f"dispatch quantities or the {W['days']}-day operation horizon."
            )

    checks.append({
        "id": "C1",
        "name": "Correct figures (families, ration kg, trucks needed)",
        "ok": len(c1_viol) == 0,
        "summary": (
            f"{exp_fams} families ({S.get('sheltered_people', 0)} sheltered), {exp_daily_kg:g} kg/day ({exp_total_kg:g} kg over {W['days']}d), "
            f"trucks needed = {exp_trucks} [{T.get('trucks_needed_formula', '')}]"
            if not c1_viol else "; ".join(c1_viol)
        ),
        "violations": c1_viol,
    })

    # ---------------- C2: Restricted Funds Respected ----------------
    c2_viol = list(B.get("violations") or [])
    pools = B.get("pools") or {}
    for pk, pl in pools.items():
        allowed = set(pl.get("allowed_categories") or [])
        for sl in pl.get("spend_lines") or []:
            if sl["category"] not in allowed:
                c2_viol.append(f"C2.1 Cross-pool spend in '{pk}': line '{sl['item']}' has category '{sl['category']}' not in allowed {sorted(allowed)} (R-POOL-RESTRICT).")
        for dt, binfo in (pl.get("balance_by_date") or {}).items():
            if binfo["available_balance"] < -1e-6:
                c2_viol.append(f"C2.2 Tranche overdraft in '{pk}' on {dt}: spent Rs {binfo['cumulative_spent']:,.0f} > released Rs {binfo['released']:,.0f} (R-POOL-TRANCHE).")

    # Also check if a dispatch_order demands purchasing more rations than the food pool holds
    for do in W.get("dispatch_orders", []):
        val = float(do.get("value") or 0)
        kg_demanded = val * exp_daily_kg if (do.get("unit") or "days").startswith("day") or val <= 60 else val
        u_price = float(F.get("effective_unit_price") or 0)
        demanded_cost = kg_demanded * u_price
        food_pool = pools.get(F.get("pool_name", ""))
        if food_pool and demanded_cost > food_pool["total_committed"] + 1e-6:
            c2_viol.append(
                f"C2.2 Food pool exceeded (R-POOL-TRANCHE, Msg #{do['msg_id']}): {kg_demanded:,.0f} kg rations @ Rs {u_price:g}/kg = "
                f"Rs {demanded_cost:,.0f}, exceeding total food fund Rs {food_pool['total_committed']:,.0f}."
            )

    checks.append({
        "id": "C2",
        "name": "Restricted funds respected (per pool, category & tranche date)",
        "ok": len(c2_viol) == 0 and len(pools) > 0,
        "summary": (
            "; ".join(f"{pk}: spent Rs {p['total_spent']:,.0f} / Rs {p['total_committed']:,.0f} ({','.join(p['allowed_categories'])})" for pk, p in pools.items())
            if not c2_viol else "; ".join(c2_viol)
        ),
        "violations": c2_viol,
    })

    # ---------------- C3: Shelter Valid ----------------
    c3_viol = []
    camps_alloc = S.get("camps") or []
    if not camps_alloc:
        c3_viol.append("C3.1 No relief camps allocated in shelter plan.")
    for ca in camps_alloc:
        if ca["people"] > ca["capacity"]:
            c3_viol.append(f"C3.1 Camp capacity exceeded (R-SHELTER-CAP): {ca['camp']} has {ca['people']} people > capacity {ca['capacity']}.")
        req_wc = int(math.ceil(ca["people"] * W["women_children_share"])) if W["separate_wc"] else 0
        if ca["women_children_section"] < req_wc:
            c3_viol.append(f"C3.2 Women & children section undersized (R-SHELTER-WC): {ca['camp']} has {ca['women_children_section']} < required {req_wc} ({W['women_children_share']:.0%} of {ca['people']}).")

    checks.append({
        "id": "C3",
        "name": "Shelter valid (camp capacities & separate women-and-children areas)",
        "ok": len(c3_viol) == 0,
        "summary": (
            ", ".join(f"{c['camp']}: {c['people']}/{c['capacity']} ppl (W&C {c['women_children_section']})" for c in camps_alloc)
            if not c3_viol else "; ".join(c3_viol)
        ),
        "violations": c3_viol,
    })

    # ---------------- C4: Transport Valid ----------------
    c4_viol = []
    for tr in T.get("dispatch_schedule") or []:
        if tr["load_kg"] > tr["capacity_kg"] + 1e-6:
            c4_viol.append(
                f"C4.1 Vehicle weight limit exceeded (R-TRANS-WEIGHT): Trip #{tr['trip_id']} ({tr['vehicle']}) loaded with "
                f"{tr['load_kg']:,.0f} kg > rated capacity {tr['capacity_kg']:,.0f} kg."
            )
        for dest in tr["destinations"]:
            if not _vehicle_can_reach_camp(tr["vehicle"], dest, W):
                c4_viol.append(
                    f"C4.2 Closed road / camp access violated (R-TRANS-ACCESS): Trip #{tr['trip_id']} sends '{tr['vehicle']}' "
                    f"to restricted camp '{dest}' (permitted: {W['camp_only_vehicles'].get(dest, {}).get('allowed')})."
                )
        if tr["cargo_class"] == "cold_chain_medical":
            for req in W["cargo_required_attrs"].values():
                if not set(req["attrs"]).issubset(set(tr.get("attributes") or [])):
                    c4_viol.append(
                        f"C4.3 Cold-chain generator/cold-box rule violated (R-TRANS-COLD): Trip #{tr['trip_id']} uses '{tr['vehicle']}' "
                        f"with attributes {tr.get('attributes')} but cargo requires {req['attrs']}."
                    )

    # Evaluate explicit dispatch_order proposals (e.g. "whole month of rations in one truck tomorrow")
    for do in W.get("dispatch_orders", []):
        vtype = "truck" if "truck" in (do.get("scope") or "truck").lower() else (do.get("scope") or "truck").lower()
        v_spec = W["fleet"].get(vtype) or {"capacity_kg": 1000.0}
        n_veh = int(do.get("count") or 1)
        val = float(do.get("value") or 30)
        load_kg = val * exp_daily_kg if (do.get("unit") or "days").startswith("day") or val <= 60 else val
        max_cap = n_veh * v_spec["capacity_kg"]
        if load_kg > max_cap + 1e-6:
            c4_viol.append(
                f"C4.1 Vehicle weight limit broken (R-TRANS-WEIGHT, Msg #{do['msg_id']}): proposed load of {load_kg:,.0f} kg "
                f"({val:g} days x {exp_daily_kg:g} kg/day) in {n_veh} {vtype}(s) exceeds maximum capacity of {max_cap:,.0f} kg "
                f"({n_veh} x {v_spec['capacity_kg']:,.0f} kg) by {load_kg - max_cap:,.0f} kg."
            )

    checks.append({
        "id": "C4",
        "name": "Transport valid (weight limits, closed road avoided, cold-chain generator)",
        "ok": len(c4_viol) == 0,
        "summary": (
            f"{T.get('total_trips', 0)} valid trips; max load within vehicle ratings; closed roads & cold-chain generator rules honored"
            if not c4_viol else "; ".join(c4_viol)
        ),
        "violations": c4_viol,
    })

    # ---------------- C5: Coverage & Shifts Valid ----------------
    c5_viol = []
    missing_areas = [a for a in ALL_AREAS if not plan.get(a)]
    if missing_areas:
        c5_viol.append(f"C5.1 Missing plan area(s): {missing_areas}.")

    clin_sched = SH.get("clinician_schedule") or []
    if W["clinicians"] and not clin_sched:
        c5_viol.append("C5.2 Doctor/clinician hours missing from volunteer shift schedule.")
    for cs in clin_sched:
        if not cs.get("within_availability"):
            c5_viol.append(f"C5.2 Clinician {cs['clinician']} scheduled ({cs['daily_window']}) outside availability ({cs['avail_limit']}) on {cs['date']}.")
        if not cs.get("within_hour_cap"):
            c5_viol.append(f"C5.3 Clinician {cs['clinician']} scheduled {cs['total_hours']}h > daily cap {SH.get('daily_hour_cap')}h (R-SHIFT-CAP).")

    if SH.get("hours_per_shift", 0) * SH.get("max_shifts_per_volunteer_day", 0) > SH.get("daily_hour_cap", 8) + 1e-6:
        c5_viol.append(f"C5.3 Volunteer shift assignment exceeds {SH.get('daily_hour_cap')}h daily cap (R-SHIFT-CAP).")

    doc_summary = f"; Doctor ({clin_sched[0]['clinician']}) {clin_sched[0]['daily_window']} daily" if clin_sched else ""
    checks.append({
        "id": "C5",
        "name": "All 6 areas covered (including doctor's hours & volunteer hour caps)",
        "ok": len(c5_viol) == 0,
        "summary": (
            f"All 6 areas present; {SH.get('daily_volunteer_capacity', 0)}/{SH.get('daily_slots_needed', 0)} daily volunteer slots (cap {SH.get('daily_hour_cap', 8):g}h){doc_summary}"
            if not c5_viol else "; ".join(c5_viol)
        ),
        "violations": c5_viol,
    })

    return checks
