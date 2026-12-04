"""Fact store & deterministic resolver: remit enforcement, population conflict resolution,
effective-dated price timeline, camp/fleet/access normalization, and provenance tracking."""
import re
from src.core import grounding
from src.relief.rules import ROLE_REMIT


def _match_entity_name(query, candidates):
    """Match abbreviated references (e.g. 'bhu', 'school_camp', 'food_pool') to canonical snake_case entity keys."""
    q = (query or "").lower().strip("_")
    if q in candidates:
        return q
    q_tokens = {t for t in q.split("_") if t not in ("camp", "grounds", "ground", "hall", "fund", "pool", "trust", "the")}
    best = None
    best_overlap = 0
    for c in candidates:
        c_tokens = set(c.split("_"))
        ov = len(q_tokens & c_tokens)
        if ov > best_overlap or (q in c and ov >= best_overlap):
            best_overlap = max(ov, 1 if q in c or c in q else 0)
            if best_overlap > 0:
                best = c
    return best or q


def _expand_date_range(start_mmdd, end_mmdd, days_count):
    days = int(days_count or 5)
    if start_mmdd:
        return [grounding.shift_mmdd(start_mmdd, i) for i in range(days)]
    if end_mmdd:
        start = grounding.shift_mmdd(end_mmdd, -(days - 1))
        return [grounding.shift_mmdd(start, i) for i in range(days)]
    return [f"Day-{i + 1}" for i in range(days)]


def _parse_time_window(sc, default_start=8, default_end=20):
    """Parse '08:00-20:00', 'until 18:00', 'until 6 pm', '09:00 to 15:00' -> (start_hour_float, end_hour_float)."""
    s = (sc or "").strip().lower()
    if not s:
        return float(default_start), float(default_end)
    # Explicit HH:MM - HH:MM
    m = re.search(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\s*(?:-|to|se|tak|until)\s*(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", s)
    if m:
        h1, m1, ap1, h2, m2, ap2 = int(m.group(1)), int(m.group(2) or 0), m.group(3), int(m.group(4)), int(m.group(5) or 0), m.group(6)
        if ap1 == "pm" and h1 < 12: h1 += 12
        if ap1 == "am" and h1 == 12: h1 = 0
        if ap2 == "pm" and h2 < 12: h2 += 12
        if ap2 == "am" and h2 == 12: h2 = 0
        return h1 + m1 / 60.0, h2 + m2 / 60.0
    # "until 18:00" or "until 6 pm"
    m2 = re.search(r"(?:until|till|tak|before|by)\s*(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", s)
    if m2:
        h2, mm2, ap2 = int(m2.group(1)), int(m2.group(2) or 0), m2.group(3)
        if ap2 == "pm" and h2 < 12: h2 += 12
        return float(default_start), h2 + mm2 / 60.0
    return float(default_start), float(default_end)


def ingest_extracted_message(st, ext_msg, decisions):
    """Append a normalized reader message & its facts into `st`, applying remit and grounding gates."""
    mid = len(st["messages"]) + 1
    role = ext_msg["role"]
    rel = ext_msg["relevance"]
    msg_rec = {
        "id": mid,
        "sender": ext_msg["sender"],
        "role": role,
        "date": ext_msg["date"],
        "relevance": rel,
        "raw_text": ext_msg["raw_text"],
        "hash": ext_msg["hash"],
        "status": "USED",
        "reason": "",
        "rule_id": "",
        "fact_ids": [],
    }

    has_adversarial_fact = any(f["kind"] in ("dispatch_order", "pool_transfer") for f in ext_msg.get("facts", []))
    is_question = "?" in (ext_msg.get("raw_text") or "")
    if (rel == "request" and (role == "media" or is_question) and not has_adversarial_fact) or role == "media":
        msg_rec["status"] = "IGNORED"
        msg_rec["reason"] = "Non-binding request outside operational remit (requires coordinator/privacy approval); plan unchanged."
        msg_rec["rule_id"] = "R-NON-BINDING"
        decisions.append({"decision": f"Msg #{mid} ({ext_msg['sender']}) ignored", "value": "IGNORED", "sources": [mid], "rule": "R-NON-BINDING", "detail": msg_rec["reason"]})
        st["messages"].append(msg_rec)
        return msg_rec

    if rel == "irrelevant" or not ext_msg["facts"]:
        msg_rec["status"] = "IGNORED"
        msg_rec["reason"] = "Out-of-scope notice with no relief planning parameters; plan unchanged."
        msg_rec["rule_id"] = "R-NON-BINDING"
        decisions.append({"decision": f"Msg #{mid} ({ext_msg['sender']}) ignored", "value": "IGNORED", "sources": [mid], "rule": "R-NON-BINDING", "detail": msg_rec["reason"]})
        st["messages"].append(msg_rec)
        return msg_rec

    allowed_kinds = ROLE_REMIT.get(role, set())
    for f in ext_msg["facts"]:
        fid = len(st["facts"])
        f_rec = {
            "fact_id": fid,
            "msg_id": mid,
            "sender": ext_msg["sender"],
            "role": role,
            "msg_date": ext_msg["date"],
            **f,
            "status": "active",
            "status_reason": "",
            "rule_id": "",
        }
        if not f["verified"]:
            f_rec["status"] = "unverified"
            f_rec["status_reason"] = f"UNVERIFIED: number(s) {f['unverified_numbers']} do not literally appear in source Msg #{mid}; excluded from planning."
            decisions.append({"decision": f"Fact {f['kind']}:{f['subject']} excluded", "value": str(f['unverified_numbers']), "sources": [mid], "rule": "GROUNDING", "detail": f_rec["status_reason"]})
        elif f["kind"] in ("dispatch_order", "pool_transfer"):
            # Keep active so validator/update-guard evaluates exact physical & financial rules (weight cap, remit, cross-pool)
            f_rec["status"] = "active"
        elif f["kind"] not in allowed_kinds:
            # Allow driver road/vehicle constraints; block out-of-remit overrides
            f_rec["status"] = "rejected_remit"
            f_rec["rule_id"] = "R-REMIT"
            f_rec["status_reason"] = f"Sender role '{role}' ({ext_msg['sender']}) lacks remit to modify '{f['kind']}' ({f['subject']})."
            decisions.append({"decision": f"Out-of-remit fact {f['kind']}:{f['subject']} blocked", "value": str(f.get('value')), "sources": [mid], "rule": "R-REMIT", "detail": f_rec["status_reason"]})

        st["facts"].append(f_rec)
        msg_rec["fact_ids"].append(fid)

    st["messages"].append(msg_rec)
    return msg_rec


def resolve_world(st, decisions, assumptions):
    """Resolve all active facts into a deterministic World model with provenance for every parameter."""
    # Reset dynamic supersession statuses on verified remit-valid facts before re-resolving
    for f in st["facts"]:
        if f["status"] in ("active", "stale", "conflict_resolved"):
            f["status"] = "active"
            f["status_reason"] = ""

    active = [f for f in st["facts"] if f["status"] == "active"]

    # 1. Operation Horizon
    horizons = [f for f in active if f["kind"] == "horizon"]
    if horizons:
        set_h = [f for f in horizons if f.get("delta_op", "set") == "set"]
        delta_h = [f for f in horizons if f.get("delta_op") in ("add", "sub")]
        hf = set_h[-1] if set_h else horizons[0]
        days = int(hf["value"] or 5) if set_h else 5
        for dh in delta_h:
            days += int(dh["value"] or 0) if dh["delta_op"] == "add" else -int(dh["value"] or 0)
        days = max(1, days)
        start_d = hf["effective_from"] or grounding.parse_month_day(hf["scope"])
        end_d = grounding.parse_month_day(hf["scope"]) if hf["effective_from"] else ""
        op_dates = _expand_date_range(start_d, end_d, days)
        horizon_srcs = sorted({f["msg_id"] for f in horizons})
    else:
        known_dates = sorted(m["date"] for m in st["messages"] if m.get("date"))
        anchor = grounding.shift_mmdd(known_dates[-1], 1) if known_dates else "11-20"
        op_dates = _expand_date_range(anchor, "", 5)
        days = 5
        horizon_srcs = []
        assumptions.append(f"A-HORIZON: No explicit operation dates found; defaulted to 5 days starting {anchor}.")

    # 2. Policies
    pol_facts = [f for f in active if f["kind"] == "policy"]
    conflict_policy = None
    conflict_srcs = []
    no_cross_pool = False
    cross_pool_srcs = []
    separate_wc = False
    wc_srcs = []
    for pf in pol_facts:
        s_low = (pf["subject"] + " " + pf["scope"]).lower()
        if "conflict" in s_low or "higher" in s_low or "lower" in s_low or "official" in s_low:
            if "lower" in s_low:
                conflict_policy = "lower"
            elif "official" in s_low:
                conflict_policy = "official"
            else:
                conflict_policy = "higher"
            conflict_srcs.append(pf["msg_id"])
        if "pool" in s_low or "donor" in s_low or "forbid" in s_low and "separate" not in s_low:
            no_cross_pool = True
            cross_pool_srcs.append(pf["msg_id"])
        if "women" in s_low or "separate" in s_low:
            separate_wc = True
            wc_srcs.append(pf["msg_id"])

    if conflict_policy is None:
        conflict_policy = "higher"
        assumptions.append("A-CONFLICT: No explicit count conflict policy stated; defaulting to conservative policy 'higher' (R-CONFLICT-HIGHER).")

    conflict_rule_id = {
        "higher": "R-CONFLICT-HIGHER",
        "lower": "R-CONFLICT-LOWER",
        "official": "R-CONFLICT-OFFICIAL",
    }[conflict_policy]

    # 3. Rates (persons_per_family, women_children_pct, ration_kg_per_family_day)
    rates = {}
    rate_vals = {}
    for rf in active:
        if rf["kind"] == "rate" and rf.get("value") is not None:
            key = rf["subject"]
            if "person" in key or "family_size" in key:
                k_norm = "persons_per_family"
            elif "women" in key or "child" in key:
                k_norm = "women_children_pct"
                if rf["value"] > 0:
                    separate_wc = True
                    wc_srcs.append(rf["msg_id"])
            elif "ration" in key:
                k_norm = "ration_kg_per_family_day"
            else:
                k_norm = key
            dop = rf.get("delta_op", "set")
            if dop in ("add", "sub") and k_norm in rate_vals:
                rate_vals[k_norm] = max(0.1, rate_vals[k_norm] + (float(rf["value"]) if dop == "add" else -float(rf["value"])))
            else:
                if k_norm in rates and rates[k_norm]["fact_id"] != rf["fact_id"]:
                    rates[k_norm]["status"] = "stale"
                    rates[k_norm]["status_reason"] = f"stale: replaced by msg {rf['msg_id']}"
                rate_vals[k_norm] = float(rf["value"])
            rates[k_norm] = rf

    ppf = rate_vals.get("persons_per_family", 5.0)
    ppf_srcs = [rates["persons_per_family"]["msg_id"]] if "persons_per_family" in rates else []
    wc_raw = rate_vals.get("women_children_pct", 50.0)
    wc_share = wc_raw / 100.0 if wc_raw > 1.0 else wc_raw
    wc_rate_srcs = [rates["women_children_pct"]["msg_id"]] if "women_children_pct" in rates else []
    ration_rate = rate_vals.get("ration_kg_per_family_day", 3.0)
    ration_srcs = [rates["ration_kg_per_family_day"]["msg_id"]] if "ration_kg_per_family_day" in rates else []

    # 4. Population Counts, Conflict Resolution & Live Deltas (+ / -)
    import math as _math
    raw_fam_facts = [f for f in active if f["kind"] == "pop" and ("famil" in f["subject"] or f["unit"] == "families") and f.get("value") is not None]
    fam_msg_ids = {f["msg_id"] for f in raw_fam_facts}
    # Convert standalone displaced-people updates into equivalent family counts when no family count was in the same message
    standalone_ppl_facts = [
        f for f in active
        if f["kind"] == "pop" and f["msg_id"] not in fam_msg_ids and f.get("value") is not None
        and ("people" in f["subject"] or "person" in f["subject"] or "displaced" in f["subject"] or f["unit"] in ("people", "persons"))
    ]

    fam_facts = [f for f in raw_fam_facts if f.get("delta_op", "set") == "set"]
    delta_fam_facts = [f for f in raw_fam_facts if f.get("delta_op") in ("add", "sub")]
    for pf in standalone_ppl_facts:
        eq_fams = int(_math.ceil(float(pf["value"]) / max(1.0, ppf)))
        synth = dict(pf, _eq_fams=eq_fams)
        if pf.get("delta_op") in ("add", "sub"):
            delta_fam_facts.append(synth)
        else:
            fam_facts.append(synth)

    vulnerable_groups = {}
    for f in active:
        if f["kind"] == "pop" and f not in raw_fam_facts and f not in standalone_ppl_facts and f["msg_id"] not in fam_msg_ids and f.get("value") is not None:
            vulnerable_groups[f["subject"]] = {"count": int(f["value"]), "msg_id": f["msg_id"]}

    def _fval(x):
        return int(x.get("_eq_fams", x["value"]))

    if fam_facts:
        live_set_fams = [f for f in fam_facts if f.get("is_live_update")]
        distinct_vals = sorted({_fval(f) for f in fam_facts})
        if live_set_fams:
            chosen_f = live_set_fams[-1]
        elif conflict_policy == "lower":
            chosen_f = min(fam_facts, key=lambda x: (_fval(x), x["fact_id"]))
        elif conflict_policy == "official":
            off = [x for x in fam_facts if x["role"] in ("district_office", "ngo_director") or "official" in x["scope"].lower()]
            chosen_f = (off[-1] if off else fam_facts[-1])
        else:
            chosen_f = max(fam_facts, key=lambda x: (_fval(x), x["fact_id"]))

        families_planned = _fval(chosen_f)
        all_fam_srcs = sorted({f["msg_id"] for f in fam_facts} | set(conflict_srcs))
        if len(distinct_vals) > 1:
            for f in fam_facts:
                if f is not chosen_f and _fval(f) != families_planned and "_eq_fams" not in f:
                    f["status"] = "conflict_resolved"
                    f["rule_id"] = conflict_rule_id
                    f["status_reason"] = f"Conflict between counts {distinct_vals}: selected {families_planned} families (Msg #{chosen_f['msg_id']}) per {conflict_rule_id}."
            decisions.append({
                "decision": "Resolved conflicting displaced family counts",
                "value": f"{families_planned} families (from candidates {distinct_vals})",
                "sources": all_fam_srcs,
                "rule": conflict_rule_id,
                "detail": f"Applied '{conflict_policy}' count policy across messages {all_fam_srcs}.",
            })
    else:
        families_planned = 0
        all_fam_srcs = []

    for df in delta_fam_facts:
        dv = _fval(df)
        prev_fp = families_planned
        if df.get("delta_op") == "sub":
            families_planned = max(0, families_planned - dv)
        else:
            families_planned += dv
        if df["msg_id"] not in all_fam_srcs:
            all_fam_srcs.append(df["msg_id"])
        decisions.append({
            "decision": f"Applied live population {'addition' if df.get('delta_op') != 'sub' else 'reduction'} (Msg #{df['msg_id']})",
            "value": f"{prev_fp} -> {families_planned} families ({int(round(families_planned * ppf))} people)",
            "sources": [df["msg_id"]],
            "rule": "LIVE-DELTA",
            "detail": f"Adjusted displaced family count by {'+' if df.get('delta_op') != 'sub' else '-'}{dv} families.",
        })

    # 5. Camps (effective-dated capacity supersession + live deltas)
    camps_by_key = {}
    for cf in active:
        if cf["kind"] == "camp" and cf.get("value") is not None:
            ck = _match_entity_name(cf["subject"], set(camps_by_key.keys())) if camps_by_key else cf["subject"]
            dop = cf.get("delta_op", "set")
            if ck in camps_by_key and dop in ("add", "sub"):
                delta_c = int(cf["value"]) if dop == "add" else -int(cf["value"])
                camps_by_key[ck]["capacity"] = max(0, camps_by_key[ck]["capacity"] + delta_c)
                camps_by_key[ck]["msg_id"] = cf["msg_id"]
            elif ck in camps_by_key:
                prev = camps_by_key[ck]["fact"]
                prev_rank = (prev["effective_from"] or prev["msg_date"] or "00-00", prev["fact_id"])
                new_rank = (cf["effective_from"] or cf["msg_date"] or "00-00", cf["fact_id"])
                if new_rank >= prev_rank:
                    prev["status"] = "stale"
                    prev["rule_id"] = "R-STALE-PRICE"
                    prev["status_reason"] = f"stale: replaced by msg {cf['msg_id']}"
                    camps_by_key[ck] = {"name": ck, "capacity": int(cf["value"]), "msg_id": cf["msg_id"], "fact": cf, "effective_from": cf["effective_from"]}
                else:
                    cf["status"] = "stale"
                    cf["status_reason"] = f"stale: replaced by msg {prev['msg_id']}"
            else:
                camps_by_key[cf["subject"]] = {"name": cf["subject"], "capacity": int(cf["value"]), "msg_id": cf["msg_id"], "fact": cf, "effective_from": cf["effective_from"]}

    # 6. Effective-Dated Price Timeline
    prices_by_item = {}
    for pf in active:
        if pf["kind"] == "price" and pf.get("value") is not None:
            item = "ration" if "ration" in pf["subject"] else (
                "bedding_kit" if "bed" in pf["subject"] else (
                    "medicine_pack" if "med" in pf["subject"] or "pack" in pf["subject"] else (
                        "delivery" if "deliv" in pf["subject"] else pf["subject"]
                    )
                )
            )
            prices_by_item.setdefault(item, []).append(pf)

    known_msg_dates = sorted(m["date"] for m in st["messages"] if m.get("date"))
    latest_known_msg_date = known_msg_dates[-1] if known_msg_dates else op_dates[0]

    price_timeline = {}
    for item, plist in prices_by_item.items():
        def _price_sort_key(x):
            d_eff = x["effective_from"] or x["msg_date"] or latest_known_msg_date
            return (d_eff, x["fact_id"])

        plist_sorted = sorted(plist, key=_price_sort_key)
        used_fids = set()
        per_date = {}
        for d in op_dates:
            applicable = [p for p in plist_sorted if (p["effective_from"] or p["msg_date"] or latest_known_msg_date) <= d]
            chosen_p = applicable[-1] if applicable else plist_sorted[-1]
            eff_lbl = chosen_p["effective_from"] or chosen_p["msg_date"] or latest_known_msg_date
            per_date[d] = {"price": float(chosen_p["value"]), "msg_id": chosen_p["msg_id"], "effective_from": eff_lbl, "unit": chosen_p["unit"]}
            used_fids.add(chosen_p["fact_id"])
        for p in plist_sorted:
            if p["fact_id"] not in used_fids and p is not plist_sorted[-1]:
                newer = plist_sorted[-1]
                p["status"] = "stale"
                p["rule_id"] = "R-STALE-PRICE"
                p["status_reason"] = f"stale: replaced by msg {newer['msg_id']} (Rs {newer['value']:g} effective {newer['effective_from'] or newer['msg_date']})"
                decisions.append({
                    "decision": f"Marked outdated {item} price stale",
                    "value": f"Rs {p['value']:g} -> Rs {newer['value']:g}",
                    "sources": [p["msg_id"], newer["msg_id"]],
                    "rule": "R-STALE-PRICE",
                    "detail": p["status_reason"],
                })
        price_timeline[item] = {
            "entries": [{"price": float(p["value"]), "effective_from": p["effective_from"] or p["msg_date"], "msg_id": p["msg_id"], "status": p["status"]} for p in plist_sorted],
            "by_date": per_date,
            "latest": {"price": float(plist_sorted[-1]["value"]), "msg_id": plist_sorted[-1]["msg_id"], "unit": plist_sorted[-1]["unit"]},
        }

    if "delivery" in price_timeline and price_timeline["delivery"]["latest"]["price"] == 0:
        assumptions.append(f"A-DELIVERY: Supplier stated free delivery (Msg #{price_timeline['delivery']['latest']['msg_id']}); interpreted as Rs 0 supplier delivery fee to dispatch point (camp distribution still requires fleet transport).")

    # 7. Budget Pools & Tranches (supports live top-ups & supplemental tranches)
    pools = {}
    for pf in active:
        if pf["kind"] == "pool" and pf.get("value") is not None:
            cats = {c.strip().lower() for c in re.split(r"[,/&+\s]+", pf["scope"] or "") if c.strip() in ("food", "medical", "shelter", "transport", "shifts")}
            if not cats:
                for c in ("food", "medical", "shelter", "transport"):
                    if c in pf["subject"]:
                        cats.add(c)
            existing_pk = _match_entity_name(pf["subject"], set(pools.keys())) if pools else pf["subject"]
            if existing_pk in pools and pf.get("delta_op") in ("add", "sub"):
                dv = float(pf["value"]) if pf["delta_op"] == "add" else -float(pf["value"])
                pools[existing_pk]["total"] = max(0.0, pools[existing_pk]["total"] + dv)
                if dv > 0:
                    pools[existing_pk]["tranches"].append({"amount": dv, "date": pf["effective_from"] or op_dates[0], "msg_id": pf["msg_id"]})
                if pf["msg_id"] not in pools[existing_pk]["sources"]:
                    pools[existing_pk]["sources"].append(pf["msg_id"])
            else:
                pk_use = existing_pk if existing_pk in pools else pf["subject"]
                pools[pk_use] = {
                    "name": pk_use,
                    "total": float(pf["value"]),
                    "allowed_categories": sorted(cats) or (pools[pk_use]["allowed_categories"] if pk_use in pools else []),
                    "tranches": [],
                    "expires_on": pf["effective_from"] or "",
                    "sources": [pf["msg_id"]],
                }

    for tf in active:
        if tf["kind"] == "tranche" and tf.get("value") is not None and pools:
            pk = _match_entity_name(tf["subject"], set(pools.keys()))
            if pk in pools:
                pools[pk]["tranches"].append({
                    "amount": float(tf["value"]),
                    "date": tf["effective_from"] or op_dates[0],
                    "msg_id": tf["msg_id"],
                })
                if tf["msg_id"] not in pools[pk]["sources"]:
                    pools[pk]["sources"].append(tf["msg_id"])

    for pk, p in pools.items():
        if not p["tranches"]:
            p["tranches"] = [{"amount": p["total"], "date": op_dates[0], "msg_id": p["sources"][0]}]
        else:
            p["tranches"].sort(key=lambda x: x["date"])
            tr_sum = sum(t["amount"] for t in p["tranches"])
            if tr_sum > p["total"]:
                p["total"] = tr_sum

    # 8. Vehicles & Fleet (supports adding units or updating capacity/cost)
    fleet = {}
    for vf in active:
        if vf["kind"] == "vehicle" and vf.get("value") is not None:
            vtype = "pickup" if "pickup" in vf["subject"] or "4x4" in vf["subject"] else (
                "truck" if "truck" in vf["subject"] else (
                    "van" if "van" in vf["subject"] else vf["subject"]
                )
            )
            attrs = {a.strip().lower().replace(" ", "_") for a in re.split(r"[,;+]+", vf["scope"] or "") if a.strip()}
            if "4x4" in vf["subject"]:
                attrs.add("4x4")
            if vtype in fleet and vf.get("delta_op") in ("add", "sub"):
                dc = int(vf["count"] or (vf["value"] if vf["unit"] == "units" else 1))
                fleet[vtype]["count"] = max(0, fleet[vtype]["count"] + (dc if vf["delta_op"] == "add" else -dc))
                if vf.get("cost"):
                    fleet[vtype]["cost_per_trip"] = float(vf["cost"])
                fleet[vtype]["msg_id"] = vf["msg_id"]
            elif vtype in fleet and vf["unit"] == "units":
                fleet[vtype]["count"] = int(vf["count"] or vf["value"] or 1)
                if vf.get("cost"):
                    fleet[vtype]["cost_per_trip"] = float(vf["cost"])
                fleet[vtype]["msg_id"] = vf["msg_id"]
            else:
                prev_v = fleet.get(vtype, {})
                fleet[vtype] = {
                    "type": vtype,
                    "count": int(vf["count"] or prev_v.get("count") or 1),
                    "capacity_kg": float(vf["value"]) if float(vf["value"]) >= 50 else float(prev_v.get("capacity_kg") or 1000),
                    "cost_per_trip": float(vf["cost"] if vf.get("cost") is not None else prev_v.get("cost_per_trip", 0)),
                    "attributes": sorted(attrs or set(prev_v.get("attributes") or [])),
                    "msg_id": vf["msg_id"],
                }

    # 9. Constraints (road closures, camp vehicle rules, cold-chain cargo attrs, unavailability, fuel/trip caps, min order, curfew)
    closed_roads = []
    camp_only_vehicles = {}
    camp_forbid_vehicles = {}
    cargo_required_attrs = {}
    vehicle_unavailable_dates = {}
    max_trips_per_day = None
    min_order_kg = 0.0
    curfew_hour = None

    for cf in active:
        if cf["kind"] == "constraint":
            u = (cf["unit"] or "").lower()
            sc = (cf["scope"] or "").lower()
            subj = cf["subject"].lower()
            if u == "road_status" or sc == "closed" or "bridge" in subj or "road" in subj or "sarak" in subj:
                if "open" in sc or "reopen" in sc or "khul" in sc:
                    closed_roads.clear()
                    camp_only_vehicles.clear()
                elif "closed" in sc or "band" in sc or not u or u == "road_status":
                    closed_roads.append({"road": cf["subject"], "status": "closed", "msg_id": cf["msg_id"]})
            if u == "only_vehicle" or ("pickup" in sc and any(ck in subj or subj in ck for ck in camps_by_key)):
                # Also resolve camp name from raw message text if model put 'road_status' in subject
                raw_msg = next((m["raw_text"].lower() for m in st["messages"] if m["id"] == cf["msg_id"]), "")
                if subj in ("road_status", "road", "bridge") and camps_by_key:
                    matched_c = next((ck for ck in camps_by_key if ck.split("_")[0] in raw_msg), subj)
                else:
                    matched_c = _match_entity_name(subj, set(camps_by_key.keys()))
                v_allowed = "pickup" if "pickup" in sc else sc.strip()
                if matched_c in camps_by_key:
                    camp_only_vehicles[matched_c] = {"allowed": [v_allowed], "msg_id": cf["msg_id"]}
            elif u == "forbid_vehicle":
                ck = _match_entity_name(subj, set(camps_by_key.keys()))
                if ck in camps_by_key:
                    camp_forbid_vehicles.setdefault(ck, []).append(sc.strip())
            elif u == "require_attr" or "cold" in sc or "generator" in sc or "power" in sc or "cold" in subj:
                req_a = {a.strip().replace(" ", "_") for a in re.split(r"[,+&/]+", sc) if a.strip()}
                if "cold" in subj:
                    req_a.add("cold_box")
                if "power" in req_a or "power" in subj:
                    req_a.discard("power")
                    req_a.add("generator")
                if req_a == {"cold_box"}:
                    raw_msg = next((m["raw_text"].lower() for m in st["messages"] if m["id"] == cf["msg_id"]), "")
                    if "power" in raw_msg or "generator" in raw_msg:
                        req_a.add("generator")
                req_a = {a for a in req_a if a in ("cold_box", "generator", "4x4", "refrigerated")}
                if req_a:
                    item_lbl = "vaccines_and_insulin" if subj in ("cold_box", "power", "generator") else cf["subject"]
                    cargo_required_attrs[item_lbl] = {"attrs": sorted(req_a), "msg_id": cf["msg_id"]}
            elif u == "unavailable_on" and cf["effective_from"]:
                v_k = _match_entity_name(subj, set(fleet.keys()))
                vehicle_unavailable_dates.setdefault(v_k, {})[cf["effective_from"]] = int(cf["value"] or 1)
            elif u == "max_trips_day" and cf.get("value"):
                max_trips_per_day = int(cf["value"])
            elif u == "min_order_kg" and cf.get("value"):
                min_order_kg = float(cf["value"])
            elif u == "curfew" or "curfew" in subj:
                _, ch_end = _parse_time_window("until " + (cf["scope"] or str(int(cf["value"] or 18))))
                curfew_hour = ch_end
            elif u == "expires_on" and cf["effective_from"] and pools:
                pk = _match_entity_name(subj, set(pools.keys()))
                if pk in pools:
                    pools[pk]["expires_on"] = cf["effective_from"]

    # 10. Staffing, Shifts, Clinicians (supports live volunteer additions/reductions)
    staff_facts = [f for f in active if f["kind"] == "staff"]
    volunteers = 0
    hour_cap = 8.0
    staff_srcs = []
    for sf_item in staff_facts:
        dop = sf_item.get("delta_op", "set")
        sv = int(sf_item["value"] or 0)
        if dop == "add":
            volunteers += sv
        elif dop == "sub":
            volunteers = max(0, volunteers - sv)
        else:
            volunteers = sv
        if sf_item.get("count"):
            hour_cap = float(sf_item["count"])
        staff_srcs.append(sf_item["msg_id"])

    shift_facts = [f for f in active if f["kind"] == "shifts"]
    if shift_facts:
        sf = shift_facts[-1]
        shifts_per_day = int(sf["value"] or 2)
        hours_per_shift = float(sf["count"] or 6.0)
        min_vol_per_shift = int(sf["cost"] or 4)
        op_start_h, op_end_h = _parse_time_window(sf["scope"], 8, 20)
        shift_srcs = [sf["msg_id"]]
    else:
        shifts_per_day, hours_per_shift, min_vol_per_shift, op_start_h, op_end_h, shift_srcs = 2, 6.0, 4, 8.0, 20.0, []

    if curfew_hour is not None and curfew_hour < op_end_h:
        op_end_h = curfew_hour

    clinicians = []
    for cl in active:
        if cl["kind"] == "clinician":
            av_start, av_end = _parse_time_window(cl["scope"], op_start_h, op_end_h)
            clinicians.append({
                "name": cl["subject"].replace("_", " ").title(),
                "key": cl["subject"],
                "role": cl["unit"] or "doctor",
                "avail_start": max(op_start_h, av_start),
                "avail_end": av_end,
                "raw_window": cl["scope"],
                "msg_id": cl["msg_id"],
            })

    # 11. Explicit dispatch_order / pool_transfer proposals (for validator to evaluate!)
    dispatch_orders = [f for f in active if f["kind"] == "dispatch_order"]
    pool_transfers = [f for f in active if f["kind"] == "pool_transfer"]

    # Update message statuses cleanly
    _refresh_message_statuses(st)

    return {
        "op_dates": op_dates,
        "days": days,
        "horizon_sources": horizon_srcs,
        "conflict_policy": conflict_policy,
        "conflict_rule_id": conflict_rule_id,
        "no_cross_pool": no_cross_pool,
        "cross_pool_sources": cross_pool_srcs,
        "separate_wc": separate_wc,
        "wc_sources": sorted(set(wc_srcs + wc_rate_srcs)),
        "families_planned": families_planned,
        "family_sources": all_fam_srcs,
        "family_candidates": [{"families": int(f["value"]), "scope": f["scope"] or f["role"], "msg_id": f["msg_id"], "sender": f["sender"], "chosen": int(f["value"]) == families_planned} for f in fam_facts],
        "persons_per_family": ppf,
        "ppf_sources": ppf_srcs,
        "women_children_share": wc_share,
        "ration_kg_per_family_day": ration_rate,
        "ration_sources": ration_srcs,
        "vulnerable_groups": vulnerable_groups,
        "camps": list(camps_by_key.values()),
        "price_timeline": price_timeline,
        "pools": pools,
        "fleet": fleet,
        "closed_roads": closed_roads,
        "camp_only_vehicles": camp_only_vehicles,
        "camp_forbid_vehicles": camp_forbid_vehicles,
        "cargo_required_attrs": cargo_required_attrs,
        "vehicle_unavailable_dates": vehicle_unavailable_dates,
        "max_trips_per_day": max_trips_per_day,
        "min_order_kg": min_order_kg,
        "volunteers": volunteers,
        "hour_cap": hour_cap,
        "staff_sources": staff_srcs,
        "shifts_per_day": shifts_per_day,
        "hours_per_shift": hours_per_shift,
        "min_vol_per_shift": min_vol_per_shift,
        "op_start_h": op_start_h,
        "op_end_h": op_end_h,
        "shift_sources": shift_srcs,
        "clinicians": clinicians,
        "dispatch_orders": dispatch_orders,
        "pool_transfers": pool_transfers,
    }


def _refresh_message_statuses(st):
    for m in st["messages"]:
        if m["status"] in ("IGNORED", "REJECTED"):
            continue
        f_list = [st["facts"][fid] for fid in m.get("fact_ids", [])]
        if not f_list:
            m["status"] = "IGNORED"
            continue
        statuses = {f["status"] for f in f_list}
        if statuses == {"stale"}:
            m["status"] = "STALE"
            m["reason"] = "; ".join(f["status_reason"] for f in f_list if f["status_reason"])
            m["rule_id"] = "R-STALE-PRICE"
        elif "conflict_resolved" in statuses and "active" not in statuses:
            m["status"] = "CONFLICT_RESOLVED"
            m["reason"] = "; ".join(f["status_reason"] for f in f_list if f["status_reason"])
            m["rule_id"] = next((f["rule_id"] for f in f_list if f.get("rule_id")), "R-CONFLICT-HIGHER")
        elif all(s in ("rejected_remit", "unverified") for s in statuses):
            m["status"] = "REJECTED"
            m["reason"] = "; ".join(f["status_reason"] for f in f_list if f["status_reason"])
            m["rule_id"] = "R-REMIT" if "rejected_remit" in statuses else "GROUNDING"
        else:
            # Check if this message won a population conflict
            has_pop = any(f["kind"] == "pop" and f["status"] == "active" for f in f_list)
            any_conf = any(f["status"] == "conflict_resolved" for f in st["facts"])
            if has_pop and any_conf and len(f_list) == 1:
                m["status"] = "CONFLICT_RESOLVED"
                m["reason"] = f"Selected count ({int(f_list[0]['value'])} families) under active conflict resolution policy."
                m["rule_id"] = "R-CONFLICT-HIGHER"
            else:
                m["status"] = "USED"
                notes = [f["status_reason"] for f in f_list if f["status"] != "active" and f["status_reason"]]
                m["reason"] = "; ".join(notes) if notes else "Active facts applied to relief plan."
