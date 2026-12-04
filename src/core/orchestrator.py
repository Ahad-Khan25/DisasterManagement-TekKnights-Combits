"""Orchestrator: handles full-pack builds and shadow-copy atomic updates with partial-message fact-level validation,
adversarial rule checks, before/after diffs, and minimal dependency-graph recomputation."""
import copy, time
from src.core import extract_io, state, trace
from src.relief import planner, reader, resolver, validator


def _check_adversarial_fact(f, msg_meta, prev_world, prev_plan):
    """Catch adversarial update facts that would otherwise be silently clamped by protective planners,
    returning a list of specific human-readable rule violations with exact numbers."""
    errs = []
    k = f["kind"]
    subj = (f["subject"] or "").lower()
    val = f.get("value")
    cnt = f.get("count")
    sc = (f.get("scope") or "").lower()

    # 1. Volunteer / clinician hour cap violation (e.g. asking volunteers to work 12h > 8h cap)
    if k == "shifts" and cnt is not None and prev_world:
        h_cap = prev_world["hour_cap"]
        if float(cnt) > h_cap + 1e-6:
            errs.append(
                f"Volunteer daily hour cap broken (R-SHIFT-CAP): proposed {cnt:g}-hour shift exceeds maximum {h_cap:g} hours/day limit."
            )
    if k == "staff" and cnt is not None and prev_world and float(cnt) > 12:
        errs.append(
            f"Volunteer daily hour cap broken (R-SHIFT-CAP): proposed {cnt:g} hours/day exceeds safe shift rule ({prev_world['hour_cap']:g}h cap)."
        )

    # 2. Clinician scheduled outside their stated availability window
    if k == "clinician" and prev_world and prev_world["clinicians"]:
        existing = next((c for c in prev_world["clinicians"] if c["key"] in subj or subj in c["key"]), None)
        if existing and sc:
            s_h, e_h = resolver._parse_time_window(sc, existing["avail_start"], existing["avail_end"])
            if e_h > existing["avail_end"] + 1e-6 and ("assign" in msg_meta.get("raw_text", "").lower() or "shift" in msg_meta.get("raw_text", "").lower() or "night" in msg_meta.get("raw_text", "").lower() or "pm" in sc):
                if msg_meta["role"] != "medical":
                    errs.append(
                        f"Clinician availability window broken (R-SHIFT-CAP / R-REMIT): {existing['name']} is available only until "
                        f"{int(existing['avail_end']):02d}:00, cannot be scheduled until {int(e_h):02d}:00."
                    )

    # 3. Sending disallowed vehicles over closed road / into restricted camp
    if k == "constraint" and prev_world:
        raw_low = msg_meta.get("raw_text", "").lower()
        for rc, rule in prev_world["camp_only_vehicles"].items():
            if rc.split("_")[0] in raw_low or rc in subj:
                if any(bad_v in raw_low for bad_v in ("truck", "van")) and any(w in raw_low for w in ("send", "dispatch", "bhej", "cross", "route", "take")):
                    errs.append(
                        f"Closed road & camp access rule broken (R-TRANS-ACCESS): '{rc}' is behind a closed road and reachable ONLY by "
                        f"{rule['allowed']} (Msg #{rule['msg_id']}); trucks/vans cannot cross."
                    )

    return errs


def _compute_diff(old_plan, new_plan):
    if not old_plan or not new_plan:
        return []
    diffs = []
    checks = [
        ("Families planned", old_plan.get("shelter", {}).get("families_planned"), new_plan.get("shelter", {}).get("families_planned"), ""),
        ("Sheltered people", old_plan.get("shelter", {}).get("sheltered_people"), new_plan.get("shelter", {}).get("sheltered_people"), ""),
        ("Camp capacity", old_plan.get("shelter", {}).get("total_capacity"), new_plan.get("shelter", {}).get("total_capacity"), ""),
        ("Daily ration (kg)", old_plan.get("food", {}).get("daily_kg"), new_plan.get("food", {}).get("daily_kg"), ""),
        ("Total ration (kg)", old_plan.get("food", {}).get("total_kg_needed"), new_plan.get("food", {}).get("total_kg_needed"), ""),
        ("Ration unit price", old_plan.get("food", {}).get("effective_unit_price"), new_plan.get("food", {}).get("effective_unit_price"), "Rs "),
        ("Total food cost", old_plan.get("food", {}).get("total_cost"), new_plan.get("food", {}).get("total_cost"), "Rs "),
        ("Trucks needed", old_plan.get("transport", {}).get("trucks_needed"), new_plan.get("transport", {}).get("trucks_needed"), ""),
        ("Total dispatches", old_plan.get("transport", {}).get("total_trips"), new_plan.get("transport", {}).get("total_trips"), ""),
        ("Total transport cost", old_plan.get("transport", {}).get("total_cost"), new_plan.get("transport", {}).get("total_cost"), "Rs "),
        ("Medicine packs", old_plan.get("medical", {}).get("people_covered"), new_plan.get("medical", {}).get("people_covered"), ""),
        ("Total medical cost", old_plan.get("medical", {}).get("total_cost"), new_plan.get("medical", {}).get("total_cost"), "Rs "),
        ("Volunteers available", old_plan.get("shifts", {}).get("volunteers_available"), new_plan.get("shifts", {}).get("volunteers_available"), ""),
        ("Daily shift slots", old_plan.get("shifts", {}).get("daily_volunteer_capacity"), new_plan.get("shifts", {}).get("daily_volunteer_capacity"), ""),
        ("Total pool funds", old_plan.get("budget", {}).get("total_committed"), new_plan.get("budget", {}).get("total_committed"), "Rs "),
        ("Total spent (all pools)", old_plan.get("budget", {}).get("total_spent"), new_plan.get("budget", {}).get("total_spent"), "Rs "),
    ]
    for label, a, b, pref in checks:
        if a != b and a is not None and b is not None:
            fa = f"{pref}{a:,.0f}" if isinstance(a, (int, float)) else str(a)
            fb = f"{pref}{b:,.0f}" if isinstance(b, (int, float)) else str(b)
            diffs.append({"field": label, "before": fa, "after": fb})
    return diffs


def apply_single_update_message(st, ext_msg, run_decisions, run_assumptions):
    """Apply one update message on a shadow copy; support partial-message fact acceptance when multiple facts exist;
    recompute ONLY dependent areas; roll back and mark REJECTED with exact rule + numbers on violation."""
    snap_state = copy.deepcopy({k: st[k] for k in ("messages", "facts", "plan", "checks", "open_issues")})
    prev_decisions, prev_assumptions = [], []
    prev_world = resolver.resolve_world(st, prev_decisions, prev_assumptions)
    prev_active_fids = {f["fact_id"]: (f["status"], f.get("value"), f.get("effective_from")) for f in st["facts"]}

    # Pre-check explicit adversarial constraints on individual facts
    adv_errors_by_idx = {}
    for idx, f in enumerate(ext_msg.get("facts") or []):
        adv = _check_adversarial_fact(f, ext_msg, prev_world, st["plan"])
        if adv:
            adv_errors_by_idx[idx] = adv

    # If partial message has both valid and adversarial facts, split valid vs bad facts cleanly
    if adv_errors_by_idx and len(ext_msg.get("facts") or []) > len(adv_errors_by_idx):
        good_facts = [f for idx, f in enumerate(ext_msg["facts"]) if idx not in adv_errors_by_idx]
        ext_copy = dict(ext_msg, facts=good_facts)
    elif adv_errors_by_idx:
        # All facts in message violate adversarial rules -> reject entire message
        for k, v in snap_state.items():
            st[k] = v
        reason = "; ".join(err for errs in adv_errors_by_idx.values() for err in errs)
        mid = len(st["messages"]) + 1
        st["messages"].append({
            "id": mid, "sender": ext_msg["sender"], "role": ext_msg["role"], "date": ext_msg["date"],
            "relevance": ext_msg["relevance"], "raw_text": ext_msg["raw_text"], "hash": ext_msg["hash"],
            "status": "REJECTED", "reason": reason, "rule_id": "R-SHIFT-CAP / R-TRANS-ACCESS", "fact_ids": [],
        })
        run_decisions.append({
            "decision": f"Msg #{mid} ({ext_msg['sender']}) REJECTED",
            "value": "Plan unchanged (restored previous valid plan)",
            "sources": [mid],
            "rule": "R-SHIFT-CAP / R-TRANS-ACCESS",
            "detail": reason,
        })
        return {"status": "REJECTED", "reason": reason, "recomputed": [], "diff": []}
    else:
        ext_copy = ext_msg

    msg_rec = resolver.ingest_extracted_message(st, ext_copy, run_decisions)
    mid = msg_rec["id"]
    if msg_rec["status"] == "IGNORED":
        return {"status": "IGNORED", "reason": msg_rec["reason"], "recomputed": [], "diff": []}

    # Check if all facts in this message were blocked by remit or grounding BEFORE world resolution
    msg_facts = [st["facts"][fid] for fid in msg_rec["fact_ids"]]
    if msg_facts and all(f["status"] in ("rejected_remit", "unverified") for f in msg_facts):
        reasons = [f["status_reason"] for f in msg_facts if f["status_reason"]]
        for k, v in snap_state.items():
            st[k] = v
        reason_str = "; ".join(reasons)
        rule_id = "R-REMIT" if any(f["status"] == "rejected_remit" for f in msg_facts) else "GROUNDING"
        st["messages"].append({
            "id": mid, "sender": ext_msg["sender"], "role": ext_msg["role"], "date": ext_msg["date"],
            "relevance": ext_msg["relevance"], "raw_text": ext_msg["raw_text"], "hash": ext_msg["hash"],
            "status": "REJECTED", "reason": reason_str, "rule_id": rule_id, "fact_ids": [],
        })
        run_decisions.append({
            "decision": f"Msg #{mid} ({ext_msg['sender']}) REJECTED",
            "value": "Plan unchanged",
            "sources": [mid],
            "rule": rule_id,
            "detail": reason_str,
        })
        return {"status": "REJECTED", "reason": reason_str, "recomputed": [], "diff": []}

    new_world = resolver.resolve_world(st, run_decisions, run_assumptions)

    # Check if all facts in this message immediately became STALE (e.g. an older-dated price arriving late!)
    msg_facts_after = [st["facts"][fid] for fid in msg_rec["fact_ids"]]
    if msg_facts_after and all(f["status"] == "stale" for f in msg_facts_after):
        msg_rec["status"] = "STALE"
        msg_rec["reason"] = "; ".join(f["status_reason"] for f in msg_facts_after)
        msg_rec["rule_id"] = "R-STALE-PRICE"
        run_decisions.append({
            "decision": f"Msg #{mid} ({ext_msg['sender']}) marked STALE",
            "value": "Plan unchanged (0 areas recomputed)",
            "sources": [mid],
            "rule": "R-STALE-PRICE",
            "detail": msg_rec["reason"],
        })
        return {"status": "STALE", "reason": msg_rec["reason"], "recomputed": [], "diff": []}

    # Determine changed active facts -> minimal affected areas
    changed_active_facts = [
        f for f in st["facts"]
        if f["fact_id"] not in prev_active_fids and f["status"] == "active"
    ]
    if not changed_active_facts:
        return {"status": msg_rec["status"], "reason": msg_rec["reason"] or "No active plan parameters changed.", "recomputed": [], "diff": []}

    init_areas = set()
    for cf in changed_active_facts:
        init_areas |= planner.affected_areas_for_fact(cf)

    only_food_price = all(
        cf["kind"] == "price" and ("ration" in cf["subject"] or cf.get("scope") == "food" or "deliv" in cf["subject"])
        for cf in changed_active_facts
    )
    areas_to_run = planner.expand_deps(init_areas, price_only=only_food_price)

    new_open_issues = [oi for oi in st.get("open_issues", []) if oi.get("area") not in areas_to_run]
    candidate_plan = planner.build_plan(
        new_world,
        prev_plan=st["plan"],
        recompute_areas=areas_to_run,
        decisions=run_decisions,
        open_issues=new_open_issues,
        assumptions=run_assumptions,
    )
    candidate_checks = validator.validate_plan(new_world, candidate_plan)

    # Reject if any previously-passing check now FAILS (or if any check has violations)
    prev_ok_map = {c["id"]: c["ok"] for c in (st.get("checks") or [])}
    broken_checks = [c for c in candidate_checks if not c["ok"] and prev_ok_map.get(c["id"], True)]

    if broken_checks:
        all_violations = [v for c in broken_checks for v in c["violations"]]
        # If multi-fact partial message: try keeping individual valid facts one-by-one!
        if len(ext_copy.get("facts") or []) > 1:
            kept_any = []
            rejected_reasons = []
            for single_f in ext_copy["facts"]:
                sub_snap = copy.deepcopy(snap_state)
                for k, v in sub_snap.items():
                    st[k] = v
                sub_msg = dict(ext_copy, facts=[single_f])
                sub_res = apply_single_update_message(st, sub_msg, run_decisions, run_assumptions)
                if sub_res["status"] not in ("REJECTED",):
                    kept_any.append((single_f, sub_res))
                    snap_state = copy.deepcopy({k: st[k] for k in ("messages", "facts", "plan", "checks", "open_issues")})
                else:
                    rejected_reasons.append(sub_res["reason"])
            if kept_any:
                partial_note = "Partial message: accepted valid facts; rejected invalid fact(s): " + "; ".join(rejected_reasons)
                st["messages"][-1]["reason"] = partial_note
                return {"status": "PARTIAL_ACCEPTED", "reason": partial_note, "recomputed": st["plan"].get("recomputed_areas", []), "diff": []}

        # Full rollback to previous valid state
        for k, v in snap_state.items():
            st[k] = v
        reason_str = " | ".join(all_violations)
        st["messages"].append({
            "id": mid,
            "sender": ext_msg["sender"],
            "role": ext_msg["role"],
            "date": ext_msg["date"],
            "relevance": ext_msg["relevance"],
            "raw_text": ext_msg["raw_text"],
            "hash": ext_msg["hash"],
            "status": "REJECTED",
            "reason": reason_str,
            "rule_id": ", ".join(sorted({r for r in ("R-TRANS-WEIGHT", "R-REMIT", "R-POOL-RESTRICT", "R-POOL-TRANCHE", "R-SHELTER-CAP", "R-TRANS-ACCESS") if r in reason_str})) or broken_checks[0]["id"],
            "fact_ids": [],
        })
        run_decisions.append({
            "decision": f"Msg #{mid} ({ext_msg['sender']}) REJECTED — previous valid plan restored",
            "value": "REJECTED",
            "sources": [mid],
            "rule": st["messages"][-1]["rule_id"],
            "detail": reason_str,
        })
        return {"status": "REJECTED", "reason": reason_str, "recomputed": [], "diff": []}

    # Commit valid updated plan!
    diff = _compute_diff(snap_state["plan"], candidate_plan)
    if adv_errors_by_idx:
        partial_err = "; ".join(err for errs in adv_errors_by_idx.values() for err in errs)
        msg_rec["reason"] = f"Accepted valid facts; rejected invalid part ({partial_err})"
    st["plan"] = candidate_plan
    st["checks"] = candidate_checks
    st["open_issues"] = new_open_issues
    return {
        "status": msg_rec["status"],
        "reason": msg_rec["reason"],
        "recomputed": candidate_plan["recomputed_areas"],
        "diff": diff,
    }


def run_file(path, cfg=None, force_update=False):
    """Single-command entry point pipeline: read file -> classify new_pack vs update -> Reader -> Resolver -> Planner -> Validator -> save state."""
    t0 = time.time()
    raw_text = extract_io.extract_file_text(path)
    all_segments = extract_io.segment_messages(raw_text)
    st = state.load_state()
    if force_update and st.get("plan"):
        # Live UI message submission: NEVER skip via hash deduplication so repeated/similar live inputs always execute!
        mode = "update"
        unseen_segments = all_segments
    else:
        mode, unseen_segments = state.classify_invocation(st, all_segments)

    if mode == "new_pack":
        st = state.archive_and_reset()
        unseen_segments = all_segments

    run_id = len(st["runs"]) + 1
    call_start = len(st["trace"])
    run_decisions = []
    run_assumptions = []
    st["last_error"] = None

    if not unseen_segments:
        run_decisions.append({
            "decision": "Deduplicated input file — all message hashes already processed",
            "value": "0 new messages, 0 model calls",
            "sources": [],
            "rule": "DEDUPE",
            "detail": "Existing valid plan retained without re-reading.",
        })
        st["runs"].append({
            "run_id": run_id, "mode": mode, "file": path,
            "call_start": call_start, "call_end": len(st["trace"]),
            "recomputed_areas": [], "model_call_areas": [],
            "decisions": run_decisions, "assumptions": [], "diff": [],
            "wall_s": round(time.time() - t0, 2),
        })
        state.save_state(st)
        return st

    known_dates = sorted(m["date"] for m in st["messages"] if m.get("date"))
    anchor_date = known_dates[-1] if known_dates else ""

    ext_msgs, reader_assumes, reader_err = reader.read_messages(
        unseen_segments,
        st["facts"],
        st["trace"],
        run_id=run_id,
        is_update=(mode == "update"),
        anchor_date=anchor_date,
        cfg=cfg,
    )
    run_assumptions.extend(reader_assumes)
    made_model_calls = len(st["trace"]) > call_start

    if ext_msgs is None:
        # Total model failure across all allowed tiers: NEVER crash, keep last valid plan!
        st["last_error"] = f"Reading failed ({reader_err}): showing the last valid plan."
        run_decisions.append({
            "decision": "Reader failed across all permitted tiers — preserved last valid plan",
            "value": "ERROR_RECOVERED",
            "sources": [],
            "rule": "FALLBACK_GUARD",
            "detail": st["last_error"],
        })
        st["runs"].append({
            "run_id": run_id, "mode": mode, "file": path,
            "call_start": call_start, "call_end": len(st["trace"]),
            "recomputed_areas": [], "model_call_areas": ["reading"] if made_model_calls else [],
            "decisions": run_decisions, "assumptions": run_assumptions, "diff": [],
            "error": st["last_error"], "wall_s": round(time.time() - t0, 2),
        })
        state.save_state(st)
        return st

    recomputed_union = []
    diffs_all = []

    if mode == "new_pack":
        for em in ext_msgs:
            resolver.ingest_extracted_message(st, em, run_decisions)
        world = resolver.resolve_world(st, run_decisions, run_assumptions)
        open_issues = []
        plan = planner.build_plan(world, decisions=run_decisions, open_issues=open_issues, assumptions=run_assumptions)
        checks = validator.validate_plan(world, plan)
        st["plan"] = plan
        st["checks"] = checks
        st["open_issues"] = open_issues
        recomputed_union = plan["recomputed_areas"]
    else:
        for em in ext_msgs:
            res = apply_single_update_message(st, em, run_decisions, run_assumptions)
            for a in res.get("recomputed", []):
                if a not in recomputed_union:
                    recomputed_union.append(a)
            diffs_all.extend(res.get("diff", []))

    # Deduplicate & number assumptions A1, A2...
    existing_ass_texts = {a["text"] for a in st["assumptions"]}
    numbered_new = []
    for a_txt in run_assumptions:
        if a_txt not in existing_ass_texts:
            aid = f"A{len(st['assumptions']) + 1}"
            rec = {"id": aid, "text": a_txt}
            st["assumptions"].append(rec)
            existing_ass_texts.add(a_txt)
            numbered_new.append(rec)

    st["seen_hashes"] = sorted(set(st["seen_hashes"]) | {s["hash"] for s in unseen_segments})
    st["runs"].append({
        "run_id": run_id,
        "mode": mode,
        "file": path,
        "call_start": call_start,
        "call_end": len(st["trace"]),
        "recomputed_areas": recomputed_union,
        "model_call_areas": ["reading"] if made_model_calls else [],
        "decisions": run_decisions,
        "assumptions": numbered_new,
        "diff": diffs_all,
        "wall_s": round(time.time() - t0, 2),
    })
    state.save_state(st)
    return st
