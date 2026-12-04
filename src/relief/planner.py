"""Deterministic pure-code planners for all 6 relief areas + dependency graph (ZERO model calls)."""
import itertools, math

ALL_AREAS = ["shelter", "food", "medical", "transport", "shifts", "budget"]

# Area -> downstream areas that must recompute when it changes
AREA_DEPS = {
    "shelter": {"food", "medical", "transport", "shifts", "budget"},
    "food": {"transport", "budget"},
    "medical": {"transport", "budget"},
    "transport": {"budget"},
    "shifts": set(),
    "budget": set(),
}

# Fact kind -> initial affected area(s) for minimal update recomputation
FACT_KIND_AREAS = {
    "camp": {"shelter"},
    "pop": {"shelter"},
    "rate": {"shelter", "food"},
    "horizon": {"shelter", "food", "medical", "transport", "shifts", "budget"},
    "policy": {"shelter", "budget"},
    "pool": {"budget", "food"},
    "tranche": {"budget", "food"},
    "price": {"food", "budget"},  # refined in affected_areas_for_fact() by item category!
    "vehicle": {"transport", "medical", "budget"},
    "staff": {"shifts"},
    "shifts": {"shifts"},
    "clinician": {"shifts", "medical"},
    "constraint": {"transport", "medical", "food", "shifts", "budget"},
    "dispatch_order": {"transport", "food", "budget"},
    "pool_transfer": {"budget"},
}


def affected_areas_for_fact(f):
    """Map a single changed fact to the minimal set of starting areas."""
    k = f.get("kind", "")
    subj = (f.get("subject") or "").lower()
    sc = (f.get("scope") or "").lower()
    if k == "price":
        # Note: supplier ration price change affects food & budget ONLY (unless batch splitting changes transport)
        if "ration" in subj or sc == "food" or "deliv" in subj:
            return {"food", "budget"}
        if "med" in subj or sc == "medical":
            return {"medical", "budget"}
        if "bed" in subj or sc == "shelter":
            return {"shelter", "budget"}
    if k == "rate":
        if "ration" in subj:
            return {"food", "transport", "budget"}
        return {"shelter", "food", "medical", "transport", "shifts", "budget"}
    if k == "constraint":
        u = (f.get("unit") or "").lower()
        if u == "min_order_kg":
            return {"food", "transport", "budget"}
        if u == "curfew":
            return {"shifts"}
        if u == "expires_on":
            return {"food", "budget"}
        return {"transport", "medical", "budget"}
    return set(FACT_KIND_AREAS.get(k, ALL_AREAS))


def expand_deps(initial_areas, price_only=False):
    """Close `initial_areas` over AREA_DEPS. If only unit food price changed and batch count is unchanged, transport need not recompute."""
    if price_only:
        return ["food", "budget"]
    out = set()
    stack = list(initial_areas)
    while stack:
        a = stack.pop()
        if a not in out:
            out.add(a)
            stack.extend(AREA_DEPS.get(a, set()))
    return [a for a in ALL_AREAS if a in out]


def _fmt_h(h):
    hh = int(h)
    mm = int(round((h - hh) * 60))
    return f"{hh:02d}:{mm:02d}"


def plan_shelter(W, decisions, open_issues):
    fams = W["families_planned"]
    ppf = W["persons_per_family"]
    total_people = int(round(fams * ppf))
    wc_share = W["women_children_share"]
    total_wc = int(math.ceil(total_people * wc_share))

    camps = sorted(W["camps"], key=lambda c: (-c["capacity"], c["name"]))
    total_cap = sum(c["capacity"] for c in camps)
    max_fams_by_cap = sum(int(c["capacity"] // ppf) for c in camps) if ppf > 0 else 0

    sheltered_fams = min(fams, max_fams_by_cap)
    unsheltered_fams = max(0, fams - sheltered_fams)
    unsheltered_people = int(round(unsheltered_fams * ppf))

    if unsheltered_fams > 0:
        open_issues.append({
            "area": "shelter",
            "severity": "HIGH",
            "rule": "P3",
            "title": f"Camp capacity shortfall: {unsheltered_fams} families ({unsheltered_people} people) exceed total camp capacity ({total_cap})",
            "detail": f"Displaced demand is {fams} families ({total_people} people) vs total camp capacity {total_cap}. Applied P3 priority: sheltered women & children and vulnerable groups first across {sheltered_fams} family slots.",
            "mitigation": "Request District Relief Office to open overflow tent sector or adjacent school building; escalate to coordinator.",
            "escalate_to_coordinator": True,
        })

    # Largest-remainder proportional allocation of whole families within each camp's people capacity
    allocations = []
    if camps and total_cap > 0 and sheltered_fams > 0:
        quotas = []
        base_sum = 0
        for c in camps:
            max_c_fams = int(c["capacity"] // ppf)
            q = sheltered_fams * (c["capacity"] / total_cap)
            b = min(max_c_fams, int(math.floor(q)))
            quotas.append({"camp": c, "max_fams": max_c_fams, "quota": q, "base": b, "rem": q - math.floor(q)})
            base_sum += b
        rem_to_place = sheltered_fams - base_sum
        for item in sorted(quotas, key=lambda x: (-x["rem"], -x["camp"]["capacity"], x["camp"]["name"])):
            while rem_to_place > 0 and item["base"] < item["max_fams"]:
                item["base"] += 1
                rem_to_place -= 1
                break
        # Second pass if any camp hit max_fams cap
        while rem_to_place > 0:
            progressed = False
            for item in quotas:
                if rem_to_place > 0 and item["base"] < item["max_fams"]:
                    item["base"] += 1
                    rem_to_place -= 1
                    progressed = True
            if not progressed:
                break

        for item in quotas:
            c = item["camp"]
            cf = item["base"]
            cp = int(round(cf * ppf))
            wc_sec = int(math.ceil(cp * wc_share)) if W["separate_wc"] or wc_share > 0 else 0
            gen_sec = max(0, cp - wc_sec)
            allocations.append({
                "camp": c["name"],
                "capacity": c["capacity"],
                "families": cf,
                "people": cp,
                "women_children_section": wc_sec,
                "general_section": gen_sec,
                "separate_wc_kept": wc_sec >= int(math.ceil(cp * wc_share)),
                "utilization_pct": round((cp / c["capacity"]) * 100, 1) if c["capacity"] else 0.0,
                "sources": sorted(set([c["msg_id"]] + W["family_sources"] + W["wc_sources"])),
            })

    bed_info = (W["price_timeline"].get("bedding_kit") or {}).get("latest") or {"price": 0.0, "msg_id": None}
    bedding_unit = float(bed_info["price"])
    bedding_qty = sheltered_fams
    bedding_cost = bedding_qty * bedding_unit
    bed_srcs = sorted({x for x in ([bed_info["msg_id"]] + W["family_sources"]) if x})

    decisions.append({
        "decision": "Allocated displaced families across relief camps",
        "value": f"{sheltered_fams} families ({int(round(sheltered_fams * ppf))} people) across {len(allocations)} camps; bedding Rs {bedding_cost:,.0f}",
        "sources": sorted(set(W["family_sources"] + [c["msg_id"] for c in camps])),
        "rule": "R-SHELTER-CAP, R-SHELTER-WC",
        "detail": ", ".join(f"{a['camp']}: {a['families']} fam / {a['people']} ppl (W&C {a['women_children_section']}, Gen {a['general_section']})" for a in allocations),
    })

    return {
        "families_planned": fams,
        "sheltered_families": sheltered_fams,
        "unsheltered_families": unsheltered_fams,
        "persons_per_family": ppf,
        "total_people_displaced": total_people,
        "sheltered_people": int(round(sheltered_fams * ppf)),
        "women_children_share": wc_share,
        "women_children_total": total_wc,
        "total_capacity": total_cap,
        "camps": allocations,
        "bedding_kits": {"qty": bedding_qty, "unit_price": bedding_unit, "cost": bedding_cost, "sources": bed_srcs},
        "sources": sorted(set(W["family_sources"] + W["ppf_sources"] + W["wc_sources"] + [c["msg_id"] for c in camps])),
        "rule": W["conflict_rule_id"],
    }


def _find_pool_for_category(pools, category):
    # Prefer pure single-category pool first, then multi-category pool
    candidates = [p for p in pools.values() if category in p["allowed_categories"]]
    candidates.sort(key=lambda p: (len(p["allowed_categories"]), p["name"]))
    return candidates[0] if candidates else None


def plan_food(W, shelter_out, decisions, open_issues):
    fams = shelter_out["sheltered_families"]
    rate_kg = W["ration_kg_per_family_day"]
    op_dates = W["op_dates"]
    days = len(op_dates)
    daily_kg = fams * rate_kg
    total_kg_needed = daily_kg * days

    per_camp_daily = [
        {
            "camp": c["camp"],
            "families": c["families"],
            "kg_per_day": round(c["families"] * rate_kg, 2),
            "total_kg": round(c["families"] * rate_kg * days, 2),
        }
        for c in shelter_out["camps"]
    ]

    r_tl = W["price_timeline"].get("ration") or {"by_date": {}, "entries": [], "latest": {"price": 0.0, "msg_id": None}}
    food_pool = _find_pool_for_category(W["pools"], "food")

    # Compute daily cost and group into tranche-feasible purchase batches (Priority P2: fund earliest days first, never skip a middle day)
    daily_schedule = []
    for d in op_dates:
        p_entry = r_tl["by_date"].get(d) or r_tl["latest"]
        u_price = float(p_entry["price"])
        daily_schedule.append({
            "date": d,
            "kg": daily_kg,
            "unit_price": u_price,
            "cost": round(daily_kg * u_price, 2),
            "price_msg_id": p_entry["msg_id"],
            "funded": False,
        })

    batches = []
    cum_spent = 0.0
    day_idx = 0
    tranches = food_pool["tranches"] if food_pool else [{"amount": 0.0, "date": op_dates[0], "msg_id": None}]
    expires_on = food_pool["expires_on"] if food_pool else ""

    # Release dates that fall inside or before the operation window
    batch_anchor_dates = sorted({op_dates[0]} | {t["date"] for t in tranches if op_dates[0] <= t["date"] <= op_dates[-1]})

    for b_idx, b_date in enumerate(batch_anchor_dates):
        if day_idx >= days:
            break
        if expires_on and b_date > expires_on:
            break
        released_so_far = sum(t["amount"] for t in tranches if t["date"] <= b_date)
        avail_now = max(0.0, released_so_far - cum_spent)
        next_b_date = batch_anchor_dates[b_idx + 1] if b_idx + 1 < len(batch_anchor_dates) else None

        batch_days = []
        batch_kg = 0.0
        batch_cost = 0.0
        # Greedily include as many consecutive days as current released funds allow!
        # Note: if Tranche 1 on Day 1 already covers ALL 5 days (e.g. 436,800 <= 500,000), Batch 1 covers Days 1..5 in one batch!
        while day_idx < days:
            ds = daily_schedule[day_idx]
            if batch_cost + ds["cost"] <= avail_now + 1e-6:
                ds["funded"] = True
                batch_days.append(ds["date"])
                batch_kg += ds["kg"]
                batch_cost += ds["cost"]
                day_idx += 1
            else:
                break

        if batch_days:
            min_ord = W.get("min_order_kg") or 0.0
            order_kg = max(batch_kg, min_ord) if min_ord > batch_kg else batch_kg
            extra_kg = order_kg - batch_kg
            if extra_kg > 0:
                u_p = daily_schedule[day_idx - 1]["unit_price"]
                if batch_cost + extra_kg * u_p <= avail_now + 1e-6:
                    batch_cost += extra_kg * u_p
                    batch_kg = order_kg
            cum_spent += batch_cost
            per_camp_batch = {
                c["camp"]: round(c["families"] * rate_kg * len(batch_days), 2)
                for c in shelter_out["camps"]
            }
            batches.append({
                "batch_id": len(batches) + 1,
                "purchase_date": b_date,
                "covers_dates": batch_days,
                "days_covered": len(batch_days),
                "kg": round(batch_kg, 2),
                "unit_price": daily_schedule[day_idx - 1]["unit_price"],
                "cost": round(batch_cost, 2),
                "released_available_before": round(avail_now, 2),
                "per_camp_kg": per_camp_batch,
                "sources": sorted({x for x in ([daily_schedule[day_idx - 1]["price_msg_id"]] + W["ration_sources"] + (food_pool["sources"] if food_pool else [])) if x}),
            })

    unfunded_days = [ds["date"] for ds in daily_schedule if not ds["funded"]]
    if unfunded_days:
        later_tranches = [t for t in tranches if t["date"] > op_dates[0]]
        next_tr_note = f" Next tranche releases on {later_tranches[0]['date']} (Rs {later_tranches[0]['amount']:,.0f})." if later_tranches else ""
        open_issues.append({
            "area": "food",
            "severity": "HIGH",
            "rule": "P2",
            "title": f"Food fund/tranche shortfall for {len(unfunded_days)} day(s): {', '.join(unfunded_days)}",
            "detail": f"Applied P2 chronological food priority: funded earliest {days - len(unfunded_days)} day(s) ({cum_spent:,.0f} Rs) without skipping middle days.{next_tr_note}",
            "mitigation": "Request accelerated tranche release or supplemental food-earmarked grant; never borrow from medical/shelter pools.",
            "escalate_to_coordinator": True,
        })

    deliv_fee = float(((W["price_timeline"].get("delivery") or {}).get("latest") or {}).get("price") or 0.0)
    total_food_cost = round(cum_spent + deliv_fee * len(batches), 2)

    decisions.append({
        "decision": "Computed 5-day ration demand & tranche-aligned purchase schedule",
        "value": f"{daily_kg:g} kg/day, {total_kg_needed:g} kg total, Rs {total_food_cost:,.0f} across {len(batches)} batch(es)",
        "sources": sorted(set(W["ration_sources"] + [e["msg_id"] for e in r_tl["entries"] if e["status"] == "active"] + (food_pool["sources"] if food_pool else []))),
        "rule": "R-STALE-PRICE, R-POOL-TRANCHE, P2",
        "detail": "; ".join(f"Batch #{b['batch_id']} on {b['purchase_date']}: {b['kg']:g} kg @ Rs {b['unit_price']:g} = Rs {b['cost']:,.0f} (covers {b['covers_dates'][0]}..{b['covers_dates'][-1]})" for b in batches),
    })

    return {
        "ration_kg_per_family_day": rate_kg,
        "daily_kg": round(daily_kg, 2),
        "total_kg_needed": round(total_kg_needed, 2),
        "total_kg_funded": round(sum(b["kg"] for b in batches), 2),
        "per_camp_daily": per_camp_daily,
        "price_timeline": r_tl["entries"],
        "effective_unit_price": r_tl["latest"]["price"],
        "delivery_fee_per_batch": deliv_fee,
        "batches": batches,
        "daily_schedule": daily_schedule,
        "unfunded_dates": unfunded_days,
        "total_cost": total_food_cost,
        "pool_name": food_pool["name"] if food_pool else "unassigned_food_pool",
        "sources": sorted(set(W["ration_sources"] + [e["msg_id"] for e in r_tl["entries"]])),
    }


def _vehicle_can_reach_camp(vtype, camp_name, W):
    if camp_name in W["camp_only_vehicles"]:
        allowed = W["camp_only_vehicles"][camp_name]["allowed"]
        if vtype not in allowed:
            return False
    if vtype in W["camp_forbid_vehicles"].get(camp_name, []):
        return False
    return True


def plan_medical(W, shelter_out, decisions, open_issues):
    people = shelter_out["sheltered_people"]
    mp_info = (W["price_timeline"].get("medicine_pack") or {}).get("latest") or {"price": 0.0, "msg_id": None}
    unit_price = float(mp_info["price"])
    med_pool = _find_pool_for_category(W["pools"], "medical")
    avail_med = med_pool["total"] if med_pool else 0.0

    desired_cost = people * unit_price
    if unit_price > 0 and avail_med < desired_cost:
        packs_funded = int(avail_med // unit_price)
        open_issues.append({
            "area": "medical",
            "severity": "HIGH",
            "rule": "P1",
            "title": f"Medical pool shortfall: {packs_funded} of {people} medicine packs funded",
            "detail": f"Medical pool has Rs {avail_med:,.0f} vs Rs {desired_cost:,.0f} needed ({people} x Rs {unit_price:g}). Prioritized women/children & critical cases per P1.",
            "mitigation": "Request emergency medical donor top-up; cross-pool transfer from food/shelter is forbidden.",
            "escalate_to_coordinator": True,
        })
    else:
        packs_funded = people

    med_cost = round(packs_funded * unit_price, 2)

    # Cold-chain analysis against fleet attributes and closed-road/camp access constraints
    cold_deliveries = []
    for item_key, req in W["cargo_required_attrs"].items():
        req_attrs = set(req["attrs"])
        capable_vehicles = [
            v for v in W["fleet"].values()
            if req_attrs.issubset(set(v["attributes"]))
        ]
        for c in shelter_out["camps"]:
            cname = c["camp"]
            reachable_capable = [v["type"] for v in capable_vehicles if _vehicle_can_reach_camp(v["type"], cname, W)]
            if reachable_capable:
                cold_deliveries.append({
                    "item": item_key,
                    "camp": cname,
                    "required_attrs": sorted(req_attrs),
                    "vehicle": reachable_capable[0],
                    "status": "SCHEDULED",
                    "sources": sorted({req["msg_id"], W["fleet"][reachable_capable[0]]["msg_id"]}),
                })
            else:
                acc_rule = W["camp_only_vehicles"].get(cname)
                road_srcs = [r["msg_id"] for r in W["closed_roads"]]
                cap_names = [f"{v['type']} ({','.join(v['attributes'])})" for v in capable_vehicles] or ["none in fleet"]
                only_note = f"{cname} is reachable ONLY by {acc_rule['allowed']} due to closed road" if acc_rule else f"no capable vehicle can reach {cname}"
                issue_detail = (
                    f"{item_key.replace('_', ' ').title()} requires {sorted(req_attrs)} (Msg #{req['msg_id']}), available only on {cap_names}, "
                    f"but {only_note} (Msg #{acc_rule['msg_id'] if acc_rule else 'N/A'}). "
                    f"Direct delivery refused to preserve both R-TRANS-COLD and R-TRANS-ACCESS."
                )
                cold_deliveries.append({
                    "item": item_key,
                    "camp": cname,
                    "required_attrs": sorted(req_attrs),
                    "vehicle": None,
                    "status": "OPEN_ISSUE_ESCALATED",
                    "reason": issue_detail,
                    "sources": sorted({x for x in ([req["msg_id"]] + road_srcs + ([acc_rule["msg_id"]] if acc_rule else [])) if x}),
                })
                open_issues.append({
                    "area": "medical",
                    "severity": "HIGH",
                    "rule": "R-TRANS-COLD, R-TRANS-ACCESS, P1",
                    "title": f"Cold-chain access conflict at {cname.replace('_', ' ').title()} ({item_key.replace('_', ' ')})",
                    "detail": issue_detail,
                    "mitigation": f"Relay powered portable cold-box + generator onto 4x4 pickup at bridgehead transfer point for {cname}, or administer cold-chain doses at reachable camps; ESCALATE TO COORDINATOR.",
                    "escalate_to_coordinator": True,
                })

    decisions.append({
        "decision": "Planned medicine packs & verified cold-chain transport feasibility",
        "value": f"{packs_funded} medicine packs @ Rs {unit_price:g} = Rs {med_cost:,.0f}; {sum(1 for x in cold_deliveries if x['status']=='SCHEDULED')}/{len(cold_deliveries)} camp cold-chain routes direct",
        "sources": sorted({x for x in ([mp_info["msg_id"]] + (med_pool["sources"] if med_pool else []) + [r["msg_id"] for r in W["cargo_required_attrs"].values()]) if x}),
        "rule": "R-POOL-RESTRICT, R-TRANS-COLD, P1",
        "detail": f"Paid strictly from {med_pool['name'] if med_pool else 'medical pool'}. Unreachable cold-chain destinations flagged for coordinator escalation.",
    })

    return {
        "people_covered": packs_funded,
        "medicine_packs": {"qty": packs_funded, "unit_price": unit_price, "cost": med_cost, "sources": [mp_info["msg_id"]] if mp_info["msg_id"] else []},
        "cold_chain_deliveries": cold_deliveries,
        "clinicians": W["clinicians"],
        "total_cost": med_cost,
        "pool_name": med_pool["name"] if med_pool else "unassigned_medical_pool",
    }


def _solve_cheapest_trips(kg_needed, candidate_vehicles):
    """Exact search over small vehicle fleet to carry `kg_needed` at minimum Rupee cost while respecting weight limits.
    First tries single-wave combinations (each physical unit used <= 1 trip); if total single-wave capacity < kg_needed,
    allows multi-wave trips."""
    if kg_needed <= 0:
        return []
    if not candidate_vehicles:
        return None

    total_single_wave = sum(v["avail_count"] * v["capacity_kg"] for v in candidate_vehicles)
    max_mult = 1 if total_single_wave >= kg_needed else int(math.ceil(kg_needed / max(1.0, total_single_wave))) + 2

    ranges = [range(0, v["avail_count"] * max_mult + 1) for v in candidate_vehicles]
    best_choice = None
    best_key = None

    for counts in itertools.product(*ranges):
        cap = sum(n * v["capacity_kg"] for n, v in zip(counts, candidate_vehicles))
        if cap < kg_needed - 1e-6:
            continue
        cost = sum(n * v["cost_per_trip"] for n, v in zip(counts, candidate_vehicles))
        trips = sum(counts)
        # Prefer minimum cost, then fewest total trips, then least excess capacity
        key = (cost, trips, cap - kg_needed)
        if best_key is None or key < best_key:
            best_key = key
            best_choice = counts

    if best_choice is None:
        return None

    trips_out = []
    rem = kg_needed
    # Fill largest capacity vehicles first so every trip load <= vehicle capacity_kg
    paired = sorted(zip(best_choice, candidate_vehicles), key=lambda x: -x[1]["capacity_kg"])
    for n_trips, v in paired:
        for _ in range(n_trips):
            load = round(min(rem, v["capacity_kg"]), 2)
            rem = round(max(0.0, rem - load), 2)
            trips_out.append({
                "vehicle": v["type"],
                "capacity_kg": v["capacity_kg"],
                "load_kg": load,
                "cost": v["cost_per_trip"],
                "attributes": v["attributes"],
            })
    return trips_out


def plan_transport(W, shelter_out, food_out, medical_out, decisions, open_issues, assumptions):
    assumptions.append("A-WEIGHTS: Items without a stated weight in messages (medicine packs, bedding kits, cold-chain vials) are accounted at 0 kg stated weight with volume carried alongside scheduled dispatches.")
    assumptions.append("A-DISPATCH: One vehicle trip may serve multiple co-reachable camps along an open corridor on the same dispatch date.")

    fleet = W["fleet"]
    camps = [c["camp"] for c in shelter_out["camps"]]
    truck_spec = fleet.get("truck")
    truck_cap = truck_spec["capacity_kg"] if truck_spec else 1000.0

    # Determine truck-eligible ration kg (camps reachable by 'truck') vs restricted camps
    truck_reachable_camps = [c for c in camps if _vehicle_can_reach_camp("truck", c, W)]
    restricted_camps = [c for c in camps if c not in truck_reachable_camps]

    total_ration_kg = food_out["total_kg_needed"]
    truck_eligible_kg = sum(
        row["total_kg"] for row in food_out["per_camp_daily"]
        if row["camp"] in truck_reachable_camps
    )
    trucks_needed = int(math.ceil(truck_eligible_kg / truck_cap)) if truck_cap > 0 and truck_eligible_kg > 0 else 0
    trucks_formula = (
        f"ceil({truck_eligible_kg:g} kg truck-eligible [{', '.join(truck_reachable_camps)}] / {truck_cap:g} kg per truck) = {trucks_needed}"
        + (f" (plus restricted-access {total_ration_kg - truck_eligible_kg:g} kg to {', '.join(restricted_camps)} via permitted 4x4 pickup)" if restricted_camps else "")
    )

    dispatch_trips = []
    batches = food_out["batches"] or [{"batch_id": 1, "purchase_date": W["op_dates"][0], "per_camp_kg": {c: 0.0 for c in camps}}]

    for b_idx, batch in enumerate(batches):
        d_date = batch["purchase_date"]
        # Track available physical units in Wave 1 on d_date (accounting for maintenance unavailability)
        avail_units = {}
        for vt, v in fleet.items():
            unavail = W["vehicle_unavailable_dates"].get(vt, {}).get(d_date, 0)
            avail_units[vt] = max(0, v["count"] - unavail)

        # 1. Cold-chain clinical dispatch on Day 1 (or batch date) using generator + cold_box vehicle
        if b_idx == 0:
            sched_cold = [x for x in medical_out["cold_chain_deliveries"] if x["status"] == "SCHEDULED"]
            if sched_cold:
                cv_type = sched_cold[0]["vehicle"]
                cv = fleet[cv_type]
                cold_camps = sorted({x["camp"] for x in sched_cold})
                cold_items = sorted({x["item"] for x in sched_cold})
                dispatch_trips.append({
                    "trip_id": len(dispatch_trips) + 1,
                    "date": d_date,
                    "vehicle": cv_type,
                    "destinations": cold_camps,
                    "cargo": f"Cold-chain ({', '.join(cold_items)}) + medicine packs (0 kg stated weight)",
                    "cargo_class": "cold_chain_medical",
                    "load_kg": 0.0,
                    "capacity_kg": cv["capacity_kg"],
                    "cost": cv["cost_per_trip"],
                    "attributes": cv["attributes"],
                    "rule": "R-TRANS-COLD, P1",
                })
                avail_units[cv_type] = max(0, avail_units.get(cv_type, 0) - 1)

        # 2. Restricted-access camps (camps behind a closed crossing -> permitted vehicle only)
        for rc in restricted_camps:
            rc_kg = batch["per_camp_kg"].get(rc, 0.0)
            allowed_vtypes = [
                vt for vt in fleet
                if _vehicle_can_reach_camp(vt, rc, W) and avail_units.get(vt, 0) >= 0
            ]
            cand = [
                {**fleet[vt], "avail_count": max(1, avail_units.get(vt, 0))}
                for vt in allowed_vtypes if fleet[vt]["capacity_kg"] > 0
            ]
            solved = _solve_cheapest_trips(rc_kg, cand)
            if not solved:
                open_issues.append({
                    "area": "transport",
                    "severity": "HIGH",
                    "rule": "R-TRANS-ACCESS, P4",
                    "title": f"No permitted vehicle available for {rc} on {d_date}",
                    "detail": f"Needed {rc_kg:g} kg to {rc}, but no permitted vehicle is available on {d_date}.",
                    "mitigation": "Reschedule delivery to next available window or deploy 4x4 relay.",
                    "escalate_to_coordinator": True,
                })
            else:
                for st_trip in solved:
                    vt = st_trip["vehicle"]
                    dispatch_trips.append({
                        "trip_id": len(dispatch_trips) + 1,
                        "date": d_date,
                        "vehicle": vt,
                        "destinations": [rc],
                        "cargo": f"Rations ({st_trip['load_kg']:g} kg)" + (" + bedding & standard medicine packs (0 kg stated)" if b_idx == 0 else ""),
                        "cargo_class": "restricted_access_supply",
                        "load_kg": st_trip["load_kg"],
                        "capacity_kg": st_trip["capacity_kg"],
                        "cost": st_trip["cost"],
                        "attributes": st_trip["attributes"],
                        "rule": "R-TRANS-ACCESS, R-TRANS-WEIGHT",
                    })
                    avail_units[vt] = max(0, avail_units.get(vt, 0) - 1)

        # 3. General corridor camps (open-access camps reachable by standard trucks)
        gen_kg = sum(batch["per_camp_kg"].get(gc, 0.0) for gc in truck_reachable_camps)
        if gen_kg > 0:
            # First try remaining idle Wave-1 vehicles; if insufficient, allow full fleet turnaround waves
            wave1_cand = [
                {**fleet[vt], "avail_count": avail_units[vt]}
                for vt in fleet
                if avail_units.get(vt, 0) > 0 and all(_vehicle_can_reach_camp(vt, gc, W) for gc in truck_reachable_camps)
            ]
            wave1_cap = sum(v["avail_count"] * v["capacity_kg"] for v in wave1_cand)
            if wave1_cap >= gen_kg:
                cand = wave1_cand
            else:
                cand = [
                    {**fleet[vt], "avail_count": max(1, fleet[vt]["count"] - W["vehicle_unavailable_dates"].get(vt, {}).get(d_date, 0))}
                    for vt in fleet
                    if all(_vehicle_can_reach_camp(vt, gc, W) for gc in truck_reachable_camps)
                ]
            solved_gen = _solve_cheapest_trips(gen_kg, cand) or []
            for st_trip in solved_gen:
                dispatch_trips.append({
                    "trip_id": len(dispatch_trips) + 1,
                    "date": d_date,
                    "vehicle": st_trip["vehicle"],
                    "destinations": truck_reachable_camps,
                    "cargo": f"Rations ({st_trip['load_kg']:g} kg)" + (" + bedding kits (0 kg stated)" if b_idx == 0 else ""),
                    "cargo_class": "bulk_supply",
                    "load_kg": st_trip["load_kg"],
                    "capacity_kg": st_trip["capacity_kg"],
                    "cost": st_trip["cost"],
                    "attributes": st_trip["attributes"],
                    "rule": "R-TRANS-WEIGHT, P4",
                })

    # Check daily trip cap (e.g. fuel limit in unseen packs)
    if W.get("max_trips_per_day"):
        by_d = {}
        for tr in dispatch_trips:
            by_d.setdefault(tr["date"], []).append(tr)
        for dt, trs in by_d.items():
            if len(trs) > W["max_trips_per_day"]:
                # Spread non-cold bulk trips to next operation day if available
                overflow = trs[W["max_trips_per_day"]:]
                next_d = W["op_dates"][1] if len(W["op_dates"]) > 1 and dt == W["op_dates"][0] else dt
                for otr in overflow:
                    if otr["cargo_class"] == "bulk_supply" and next_d != dt:
                        otr["date"] = next_d
                    else:
                        open_issues.append({
                            "area": "transport",
                            "severity": "MEDIUM",
                            "rule": "P4",
                            "title": f"Fuel/trip cap ({W['max_trips_per_day']} trips/day) tight on {dt}",
                            "detail": f"Scheduled {len(trs)} trips on {dt} vs cap {W['max_trips_per_day']}.",
                            "mitigation": "Request district fuel ration waiver for relief convoy.",
                            "escalate_to_coordinator": True,
                        })

    trips_by_vehicle = {}
    for vt, v in fleet.items():
        v_trips = [t for t in dispatch_trips if t["vehicle"] == vt]
        trips_by_vehicle[vt] = {
            "fleet_count": v["count"],
            "capacity_kg": v["capacity_kg"],
            "cost_per_trip": v["cost_per_trip"],
            "attributes": v["attributes"],
            "trips_scheduled": len(v_trips),
            "total_load_kg": round(sum(t["load_kg"] for t in v_trips), 2),
            "total_cost": round(sum(t["cost"] for t in v_trips), 2),
        }

    total_trans_cost = round(sum(t["cost"] for t in dispatch_trips), 2)
    trans_pool = _find_pool_for_category(W["pools"], "transport")

    decisions.append({
        "decision": "Optimized feasible fleet dispatches respecting weight, closed-road, and cold-chain rules",
        "value": f"{len(dispatch_trips)} total trips = Rs {total_trans_cost:,.0f}; trucks needed = {trucks_needed}",
        "sources": sorted(set([v["msg_id"] for v in fleet.values()] + [r["msg_id"] for r in W["closed_roads"]] + [x["msg_id"] for x in W["camp_only_vehicles"].values()])),
        "rule": "R-TRANS-WEIGHT, R-TRANS-ACCESS, R-TRANS-COLD",
        "detail": trucks_formula,
    })

    return {
        "fleet": fleet,
        "closed_roads": W["closed_roads"],
        "camp_access_restrictions": W["camp_only_vehicles"],
        "truck_eligible_kg": round(truck_eligible_kg, 2),
        "truck_capacity_kg": truck_cap,
        "trucks_needed": trucks_needed,
        "trucks_needed_formula": trucks_formula,
        "trips_by_vehicle": trips_by_vehicle,
        "dispatch_schedule": dispatch_trips,
        "total_trips": len(dispatch_trips),
        "total_cost": total_trans_cost,
        "pool_name": trans_pool["name"] if trans_pool else "unassigned_transport_pool",
    }


def plan_shifts(W, shelter_out, decisions, open_issues):
    camps = shelter_out["camps"]
    op_dates = W["op_dates"]
    shifts_per_day = W["shifts_per_day"]
    hrs = W["hours_per_shift"]
    min_vol = W["min_vol_per_shift"]
    vols = W["volunteers"]
    hour_cap = W["hour_cap"]
    op_start = W["op_start_h"]

    max_shifts_per_vol_day = int(hour_cap // hrs) if hrs > 0 else 1
    daily_slots_needed = len(camps) * shifts_per_day * min_vol
    daily_vol_capacity = vols * max_shifts_per_vol_day

    shift_defs = []
    for s_idx in range(shifts_per_day):
        st_h = op_start + s_idx * hrs
        en_h = st_h + hrs
        shift_defs.append({
            "shift_num": s_idx + 1,
            "label": f"Shift {s_idx + 1} ({_fmt_h(st_h)}-{_fmt_h(en_h)})",
            "start_h": st_h,
            "end_h": en_h,
            "hours": hrs,
        })

    # Prioritize camps by occupancy & women/children count (Priority P5)
    prioritized_camps = sorted(camps, key=lambda c: (-c["women_children_section"], -c["people"], c["camp"]))

    # Schedule clinicians strictly inside availability window AND daily hour_cap, rotating weighted by camp occupancy
    clinician_schedule = []
    for cl in W["clinicians"]:
        av_s = max(op_start, cl["avail_start"])
        av_e = min(W["op_end_h"], cl["avail_end"])
        work_hrs = min(hour_cap, max(0.0, av_e - av_s))
        doc_end = av_s + work_hrs
        # Build weighted camp rotation list across days
        camp_names = [c["camp"] for c in prioritized_camps] or ["unassigned"]
        for d_idx, d_date in enumerate(op_dates):
            # Split daily clinical window across 2 camps/day (4h + 4h) weighted by occupancy so all camps receive rounds
            if len(camp_names) >= 2 and work_hrs >= 4.0:
                c1 = camp_names[d_idx % len(camp_names)]
                c2 = camp_names[(d_idx + 1) % len(camp_names)]
                mid_h = av_s + work_hrs / 2.0
                rounds = [
                    {"camp": c1, "window": f"{_fmt_h(av_s)}-{_fmt_h(mid_h)}", "hours": round(work_hrs / 2.0, 1)},
                    {"camp": c2, "window": f"{_fmt_h(mid_h)}-{_fmt_h(doc_end)}", "hours": round(work_hrs / 2.0, 1)},
                ]
            else:
                c1 = camp_names[d_idx % len(camp_names)]
                rounds = [{"camp": c1, "window": f"{_fmt_h(av_s)}-{_fmt_h(doc_end)}", "hours": round(work_hrs, 1)}]
            clinician_schedule.append({
                "date": d_date,
                "clinician": cl["name"],
                "role": cl["role"],
                "daily_window": f"{_fmt_h(av_s)}-{_fmt_h(doc_end)}",
                "total_hours": round(work_hrs, 1),
                "avail_limit": f"{_fmt_h(cl['avail_start'])}-{_fmt_h(cl['avail_end'])}",
                "within_availability": doc_end <= cl["avail_end"] + 1e-6 and av_s >= cl["avail_start"] - 1e-6,
                "within_hour_cap": work_hrs <= hour_cap + 1e-6,
                "camp_rounds": rounds,
            })

    # Assign volunteers deterministically & fairly across days x shifts x camps
    grid = []
    unfilled_total = 0
    for d_idx, d_date in enumerate(op_dates):
        rem_vol_shifts = daily_vol_capacity
        rot_offset = (d_idx * min_vol) % max(1, vols)
        vol_cursor = 0
        doc_day = [cs for cs in clinician_schedule if cs["date"] == d_date]

        for s_def in shift_defs:
            for c in prioritized_camps:
                assigned = min(min_vol, rem_vol_shifts)
                rem_vol_shifts -= assigned
                shortfall = min_vol - assigned
                unfilled_total += shortfall
                vol_ids = [f"V{((rot_offset + vol_cursor + k) % vols) + 1:02d}" for k in range(assigned)] if vols > 0 else []
                vol_cursor += assigned

                # Find overlapping doctor round for this camp & shift
                doc_notes = []
                for dd in doc_day:
                    for rd in dd["camp_rounds"]:
                        if rd["camp"] == c["camp"]:
                            r_s, r_e = [float(x.split(":")[0]) + float(x.split(":")[1]) / 60.0 for x in rd["window"].split("-")]
                            ov_s, ov_e = max(s_def["start_h"], r_s), min(s_def["end_h"], r_e)
                            if ov_e > ov_s:
                                doc_notes.append(f"{dd['clinician']} ({_fmt_h(ov_s)}-{_fmt_h(ov_e)})")

                grid.append({
                    "date": d_date,
                    "camp": c["camp"],
                    "shift": s_def["label"],
                    "shift_num": s_def["shift_num"],
                    "required_volunteers": min_vol,
                    "assigned_volunteers": assigned,
                    "shortfall": shortfall,
                    "volunteer_ids": vol_ids,
                    "doctor_hours": ", ".join(doc_notes) if doc_notes else "On-call / rotating",
                })

    if unfilled_total > 0:
        open_issues.append({
            "area": "shifts",
            "severity": "MEDIUM",
            "rule": "R-SHIFT-CAP, P5",
            "title": f"Volunteer staffing shortfall: {unfilled_total} unfilled shift-slot(s) across {len(op_dates)} days",
            "detail": f"{vols} volunteers x {max_shifts_per_vol_day} shift/day ({hour_cap:g}h cap / {hrs:g}h shift) = {daily_vol_capacity} slots/day vs {daily_slots_needed} needed. Prioritized highest-occupancy camps per P5.",
            "mitigation": "Recruit additional community volunteers; daily 8h cap strictly preserved.",
            "escalate_to_coordinator": True,
        })

    decisions.append({
        "decision": "Built 5-day volunteer shift roster & clinical doctor rotation",
        "value": f"{daily_vol_capacity}/{daily_slots_needed} daily slots filled ({max_shifts_per_vol_day} shift/vol/day <= {hour_cap:g}h cap)",
        "sources": sorted(set(W["staff_sources"] + W["shift_sources"] + [c["msg_id"] for c in W["clinicians"]])),
        "rule": "R-SHIFT-CAP, P5",
        "detail": "; ".join(f"{cs['clinician']}: {cs['daily_window']} daily (<= {cs['avail_limit']})" for cs in clinician_schedule[:1]),
    })

    return {
        "operating_hours": f"{_fmt_h(op_start)}-{_fmt_h(W['op_end_h'])}",
        "shifts_per_day": shifts_per_day,
        "hours_per_shift": hrs,
        "min_volunteers_per_camp_shift": min_vol,
        "volunteers_available": vols,
        "daily_hour_cap": hour_cap,
        "max_shifts_per_volunteer_day": max_shifts_per_vol_day,
        "daily_slots_needed": daily_slots_needed,
        "daily_volunteer_capacity": daily_vol_capacity,
        "unfilled_slots_total": unfilled_total,
        "clinician_schedule": clinician_schedule,
        "shift_grid": grid,
    }


def plan_budget(W, shelter_out, food_out, medical_out, transport_out, decisions, open_issues):
    pools_ledger = {}
    for pk, p in W["pools"].items():
        pools_ledger[pk] = {
            "name": pk,
            "total_committed": p["total"],
            "allowed_categories": p["allowed_categories"],
            "restricted": True,
            "tranches": p["tranches"],
            "expires_on": p["expires_on"],
            "spend_lines": [],
            "total_spent": 0.0,
            "remaining": p["total"],
            "balance_by_date": {},
            "sources": list(p["sources"]),
        }

    violations = []

    def charge(pool_name, date, category, item_label, amount, sources, rule):
        if amount <= 0 and not W["pools"]:
            return
        if pool_name not in pools_ledger:
            violations.append(f"No valid budget pool allows category '{category}' for '{item_label}' (Rs {amount:,.0f}).")
            return
        pl = pools_ledger[pool_name]
        if category not in pl["allowed_categories"]:
            violations.append(
                f"Restricted fund violation (R-POOL-RESTRICT): attempted to charge '{category}' item '{item_label}' "
                f"(Rs {amount:,.0f}) to pool '{pool_name}' (allowed: {pl['allowed_categories']})."
            )
        pl["spend_lines"].append({
            "date": date,
            "category": category,
            "item": item_label,
            "amount": round(amount, 2),
            "sources": sorted({x for x in sources if x}),
            "rule": rule,
        })

    op_start_date = W["op_dates"][0]

    # 1. Food batches
    for b in food_out["batches"]:
        charge(
            food_out["pool_name"],
            b["purchase_date"],
            "food",
            f"Rations Batch #{b['batch_id']} ({b['kg']:g} kg @ Rs {b['unit_price']:g}/kg, {b['covers_dates'][0]}..{b['covers_dates'][-1]})",
            b["cost"],
            b["sources"],
            "R-POOL-RESTRICT, R-POOL-TRANCHE",
        )

    # 2. Medical packs
    mp = medical_out["medicine_packs"]
    if mp["cost"] > 0:
        charge(
            medical_out["pool_name"],
            op_start_date,
            "medical",
            f"Medicine packs ({mp['qty']} people x Rs {mp['unit_price']:g})",
            mp["cost"],
            mp["sources"],
            "R-POOL-RESTRICT",
        )

    # 3. Shelter bedding kits & 4. Transport dispatches (apply Priority P4: transport > bedding kits within pool cap)
    sh_pool = _find_pool_for_category(W["pools"], "shelter")
    tr_pool_name = transport_out["pool_name"]
    sh_pool_name = sh_pool["name"] if sh_pool else "unassigned"

    # Charge transport first (higher priority in P4 than bedding kits)
    trips_by_date = {}
    for tr in transport_out["dispatch_schedule"]:
        trips_by_date.setdefault(tr["date"], []).append(tr)

    avail_tr = pools_ledger[tr_pool_name]["total_committed"] if tr_pool_name in pools_ledger else float("inf")
    tr_spent_running = 0.0
    for dt, trs in sorted(trips_by_date.items()):
        dt_cost = sum(t["cost"] for t in trs)
        if tr_spent_running + dt_cost > avail_tr + 1e-6:
            affordable_dt = max(0.0, avail_tr - tr_spent_running)
            open_issues.append({
                "area": "transport",
                "severity": "HIGH",
                "rule": "P4",
                "title": f"Transport pool cap reached on {dt}",
                "detail": f"Capped transport spend on {dt} to Rs {affordable_dt:,.0f} (vs Rs {dt_cost:,.0f} desired) to preserve restricted pool limit.",
                "mitigation": "Request supplemental transport grant; cross-pool transfer forbidden.",
                "escalate_to_coordinator": True,
            })
            dt_cost = affordable_dt
            transport_out["total_cost"] = round(tr_spent_running + dt_cost, 2)
        tr_spent_running += dt_cost
        v_summary = ", ".join(f"{t['vehicle']} ({t['load_kg']:g}kg)" for t in trs)
        if dt_cost > 0 or not W["pools"]:
            charge(
                tr_pool_name,
                dt,
                "transport",
                f"Fleet dispatch on {dt}: {len(trs)} trip(s) [{v_summary}]",
                dt_cost,
                [v["msg_id"] for v in transport_out["fleet"].values()],
                "R-POOL-RESTRICT, R-TRANS-WEIGHT",
            )

    bk = shelter_out["bedding_kits"]
    if bk["cost"] > 0:
        avail_for_bk = (
            max(0.0, pools_ledger[sh_pool_name]["total_committed"] - (tr_spent_running if sh_pool_name == tr_pool_name else 0.0))
            if sh_pool_name in pools_ledger else bk["cost"]
        )
        if bk["cost"] > avail_for_bk + 1e-6 and bk["unit_price"] > 0:
            funded_kits = int(avail_for_bk // bk["unit_price"])
            bk_cost_capped = round(funded_kits * bk["unit_price"], 2)
            open_issues.append({
                "area": "shelter",
                "severity": "MEDIUM",
                "rule": "P3, P4",
                "title": f"Bedding kits capped at {funded_kits} of {bk['qty']} families due to Shelter/Transport pool limit",
                "detail": f"Funded transport first per P4, then funded {funded_kits} bedding kits (Rs {bk_cost_capped:,.0f}) within remaining pool balance.",
                "mitigation": "Request supplemental shelter kit grant.",
                "escalate_to_coordinator": True,
            })
            bk["qty"] = funded_kits
            bk["cost"] = bk_cost_capped
        if bk["cost"] > 0:
            charge(
                sh_pool_name,
                op_start_date,
                "shelter",
                f"Bedding kits ({bk['qty']} families x Rs {bk['unit_price']:g})",
                bk["cost"],
                bk["sources"],
                "R-POOL-RESTRICT",
            )

    # 5. Check explicit cross-pool transfer attempts
    for pt in W.get("pool_transfers", []):
        violations.append(
            f"Cross-pool money transfer forbidden (R-POOL-RESTRICT, Msg #{pt['msg_id']}): "
            f"attempted to move Rs {pt.get('value') or 0:,.0f} ({pt['subject']}). Donor funds must never cross pools."
        )

    # Compute running balances by date & check tranche limits
    all_dates = sorted(set(W["op_dates"]) | {t["date"] for p in pools_ledger.values() for t in p["tranches"]})
    for pk, pl in pools_ledger.items():
        pl["total_spent"] = round(sum(l["amount"] for l in pl["spend_lines"]), 2)
        pl["remaining"] = round(pl["total_committed"] - pl["total_spent"], 2)
        for d in all_dates:
            released = sum(t["amount"] for t in pl["tranches"] if t["date"] <= d)
            if pl["expires_on"] and d > pl["expires_on"]:
                released = min(released, sum(l["amount"] for l in pl["spend_lines"] if l["date"] <= pl["expires_on"]))
            spent_to_d = sum(l["amount"] for l in pl["spend_lines"] if l["date"] <= d)
            bal = round(released - spent_to_d, 2)
            pl["balance_by_date"][d] = {"released": round(released, 2), "cumulative_spent": round(spent_to_d, 2), "available_balance": bal}
            if bal < -1e-6:
                violations.append(
                    f"Pool '{pk}' negative balance on {d} (R-POOL-TRANCHE): cumulative spend Rs {spent_to_d:,.0f} "
                    f"exceeds released tranches Rs {released:,.0f} by Rs {abs(bal):,.0f}."
                )
        if pl["remaining"] < -1e-6:
            violations.append(
                f"Pool '{pk}' exceeded total commitment (R-POOL-RESTRICT): spent Rs {pl['total_spent']:,.0f} vs Rs {pl['total_committed']:,.0f}."
            )

    total_committed_all = round(sum(p["total_committed"] for p in pools_ledger.values()), 2)
    total_spent_all = round(sum(p["total_spent"] for p in pools_ledger.values()), 2)
    total_rem_all = round(total_committed_all - total_spent_all, 2)

    decisions.append({
        "decision": "Verified restricted multi-pool budget ledger & tranche balances",
        "value": f"Total spent Rs {total_spent_all:,.0f} across {len(pools_ledger)} restricted pools (remaining restricted Rs {total_rem_all:,.0f})",
        "sources": sorted({s for p in pools_ledger.values() for s in p["sources"]}),
        "rule": "R-POOL-RESTRICT, R-POOL-TRANCHE",
        "detail": "; ".join(f"{pk}: spent Rs {p['total_spent']:,.0f} / Rs {p['total_committed']:,.0f} (rem Rs {p['remaining']:,.0f}, allowed={p['allowed_categories']})" for pk, p in pools_ledger.items()),
    })

    return {
        "pools": pools_ledger,
        "total_committed": total_committed_all,
        "total_spent": total_spent_all,
        "total_remaining_restricted": total_rem_all,
        "violations": violations,
    }


def build_plan(W, prev_plan=None, recompute_areas=None, decisions=None, open_issues=None, assumptions=None):
    """Build or partially recompute the 6-area relief plan following explicit dependencies."""
    decisions = decisions if decisions is not None else []
    open_issues = open_issues if open_issues is not None else []
    assumptions = assumptions if assumptions is not None else []

    if prev_plan is None or recompute_areas is None:
        areas = list(ALL_AREAS)
        p = {}
    else:
        areas = list(recompute_areas)
        p = dict(prev_plan)

    p["operation_dates"] = W["op_dates"]
    p["days"] = W["days"]
    p["conflict_policy"] = W["conflict_policy"]
    p["family_candidates"] = W["family_candidates"]

    if "shelter" in areas:
        p["shelter"] = plan_shelter(W, decisions, open_issues)
    if "food" in areas:
        old_batch_dates = [b["purchase_date"] for b in (prev_plan or {}).get("food", {}).get("batches", [])]
        p["food"] = plan_food(W, p["shelter"], decisions, open_issues)
        new_batch_dates = [b["purchase_date"] for b in p["food"]["batches"]]
        # If food price change caused a tranche split into more batches, automatically cascade to transport!
        if prev_plan is not None and old_batch_dates != new_batch_dates and "transport" not in areas:
            areas.insert(areas.index("food") + 1, "transport")
    if "medical" in areas:
        p["medical"] = plan_medical(W, p["shelter"], decisions, open_issues)
    if "transport" in areas:
        p["transport"] = plan_transport(W, p["shelter"], p["food"], p["medical"], decisions, open_issues, assumptions)
    if "shifts" in areas:
        p["shifts"] = plan_shifts(W, p["shelter"], decisions, open_issues)
    if "budget" in areas:
        p["budget"] = plan_budget(W, p["shelter"], p["food"], p["medical"], p["transport"], decisions, open_issues)

    p["recomputed_areas"] = [a for a in ALL_AREAS if a in areas]
    return p
