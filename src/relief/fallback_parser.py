"""Generic English + Roman Urdu rule-based extractor used ONLY when no LLM endpoint is reachable
(e.g. cloud container without local Ollama or API keys). Zero pack-specific constants."""
import json, re
from src.core import grounding

WORD_NUMS = {
    "zero": 0, "one": 1, "ek": 1, "two": 2, "do": 2, "three": 3, "teen": 3,
    "four": 4, "char": 4, "five": 5, "panch": 5, "six": 6, "che": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twelve": 12,
}


def _to_num(tok):
    if tok is None:
        return None
    t = str(tok).strip().lower().replace(",", "")
    if t in WORD_NUMS:
        return WORD_NUMS[t]
    try:
        v = float(t)
        return int(v) if v.is_integer() else v
    except ValueError:
        return None


def _snake(s):
    return re.sub(r"[^a-z0-9]+", "_", (s or "").strip().lower()).strip("_")


def _infer_sender_and_role(header_or_first, body_low):
    h = header_or_first.lower()
    sender = "Live Field Update"
    m = re.match(r"^\s*(?:\d+\s*\|\s*)?([^|\n:\"]{2,40}?)(?:\s*[,|(]|\s*:)", header_or_first)
    if m and not re.search(r"\b(there|we|all|three|two|the|each|camp|ration|add|additional|increase|move|send)\b", m.group(1).lower()):
        sender = m.group(1).strip()

    s_low = sender.lower() + " " + (h if "|" in header_or_first else "")
    if any(w in s_low for w in ("tv", "news", "media", "press", "journalist", "channel", "camera")):
        role = "media"
    elif "district" in s_low or "relief office" in s_low:
        role = "district_office"
    elif "director" in s_low or "ngo" in s_low:
        role = "ngo_director"
    elif any(w in s_low for w in ("donor", "welfare", "trust", "foundation")):
        role = "donor"
    elif "finance" in s_low or "accounts" in s_low or "treasurer" in s_low:
        role = "finance"
    elif "supplier" in s_low or "vendor" in s_low or "wholesaler" in s_low:
        role = "supplier"
    elif "transport" in s_low or "fleet" in s_low or "logistics" in s_low:
        role = "transport_coordinator"
    elif "driver" in s_low:
        role = "driver"
    elif "volunteer coord" in s_low or ("volunteer" in s_low and "med" not in s_low):
        role = "volunteer_coordinator"
    elif any(w in s_low for w in ("medical", "doctor", "health", "clinic", "nurse")):
        role = "medical"
    elif "village" in s_low or "sarpanch" in s_low or "local contact" in s_low:
        role = "village_contact"
    else:
        role = "unknown"
    return sender, role


def extract_segments_to_json(segments):
    """Return schema-compliant JSON string for `segments` using generic linguistic patterns."""
    messages_out = []
    for idx, seg in enumerate(segments):
        raw = seg["raw_text"].strip()
        lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
        first_line = lines[0] if lines else raw
        body = "\n".join(lines[1:]) if len(lines) > 1 and "|" in first_line else raw
        body_clean = body.strip().strip('"').strip("“”")
        low = body_clean.lower()

        sender, role = _infer_sender_and_role(first_line, low)
        msg_date = grounding.parse_month_day(first_line) or ""

        if role == "media" or ("?" in body_clean and any(w in low for w in ("can we", "film", "visit", "interview", "story", "photo"))):
            messages_out.append({"id": idx + 1, "sender": sender, "role": role, "date": msg_date, "rel": "request", "facts": []})
            continue

        facts = []

        # 1. Adversarial cross-pool transfer
        if re.search(r"\b(move|transfer|shift|borrow|use)\b", low) and re.search(r"\b(pool|fund)\b", low) and re.search(r"\b(from|into|to)\b", low):
            amt_m = re.search(r"rs\.?\s*([\d,]+)", low)
            facts.append({"k": "pool_transfer", "s": "cross_pool_transfer", "v": _to_num(amt_m.group(1)) if amt_m else 1, "u": "rs", "sc": "cross_pool"})

        # 2. Adversarial / bulk single-truck dispatch order
        if re.search(r"\b(whole\s+month|month'?s?\s+worth|all\s+rations?|entire\s+month|30\s*days?)\b", low) and "truck" in low:
            d_val = 30 if ("month" in low or "30" in low) else 5
            facts.append({"k": "dispatch_order", "s": "bulk_ration_single_truck", "v": d_val, "u": "days", "sc": "single_truck"})

        # 3. Horizon (e.g. "runs 5 days, 20 to 24 Nov" or "extend operation by 2 days")
        hm = re.search(r"(?:runs?|for|horizon|operation(?:\s+is)?)\s+(\d+|one|two|three|four|five|six|seven|ten)\s+days?(?:[^.\n]*?(\d{1,2})\s*(?:to|-)\s*(\d{1,2})\s*([a-z]{3,9}))?", low)
        if hm and "month" not in low:
            d_cnt = _to_num(hm.group(1))
            ef_d, sc_d = "", ""
            if hm.group(2) and hm.group(4):
                ef_d = grounding.parse_month_day(f"{hm.group(2)} {hm.group(4)}")
                sc_d = grounding.parse_month_day(f"{hm.group(3)} {hm.group(4)}")
            facts.append({"k": "horizon", "s": "operation_days", "v": d_cnt, "u": "days", "ef": ef_d, "sc": sc_d})
        else:
            ext_m = re.search(r"(?:extend|add|additional|extra)\s+(?:operation\s+(?:by\s+)?)?(\d+|one|two|three)\s+(?:more\s+)?days?", low)
            if ext_m:
                facts.append({"k": "horizon", "s": "operation_days", "v": _to_num(ext_m.group(1)), "u": "days"})

        # 4. Policies
        if re.search(r"disagree|conflict|two\s+family\s+counts", low):
            pol = "lower" if "lower" in low else ("official" if "official" in low and "higher" not in low else "higher")
            facts.append({"k": "policy", "s": "count_conflict_policy", "sc": pol})
        if re.search(r"not\s+move\s+between\s+donor|never\s+cross|restricted\s+pool", low):
            facts.append({"k": "policy", "s": "no_cross_pool", "sc": "forbid"})
        if re.search(r"separate\s+(?:section|area|zone)\s+for\s+women", low):
            facts.append({"k": "policy", "s": "separate_women_children", "sc": "required"})

        # 5. Camps (capacity statements and capacity deltas)
        for cm in re.finditer(r"([A-Za-z][A-Za-z0-9 &'-]{2,32}?)\s+(?:holds?|capacity(?:\s+is|\s+of|\s+updated\s+to)?|accommodates?)\s+(\d[\d,]*)\b", body_clean):
            cname = re.sub(r"^(?:the|and\s+the|and|open\s+a\s+new\s+camp|new\s+camp|new\s+relief\s+camp|at|in)\s+", "", cm.group(1).strip(), flags=re.I)
            if not re.search(r"\b(truck|pickup|van|vehicle)\b", cname, re.I):
                facts.append({"k": "camp", "s": _snake(cname), "v": _to_num(cm.group(2)), "u": "people"})
        for cm2 in re.finditer(r"(?:increase|add|additional|reduce|decrease)\s+([A-Za-z][A-Za-z0-9 &'-]{2,28}?)\s+capacity\s+(?:by\s+)?(\d[\d,]*)", body_clean, re.I):
            facts.append({"k": "camp", "s": _snake(cm2.group(1)), "v": _to_num(cm2.group(2)), "u": "people"})

        # 6. Rates (women & children %, persons per family, ration kg/family/day)
        wcm = re.search(r"(\d+(?:\.\d+)?)\s*%\s*(?:of\s+those\s+displaced|women|are\s+women)", low) or re.search(r"women\s+and\s+children[^.\n]{0,35}?(\d+(?:\.\d+)?)\s*%", low)
        if wcm:
            facts.append({"k": "rate", "s": "women_children_pct", "v": _to_num(wcm.group(1)), "u": "pct"})
        ppfm = re.search(r"(\d+(?:\.\d+)?)\s*(?:people|persons|members)\s*(?:per|/)\s*family", low)
        if ppfm:
            facts.append({"k": "rate", "s": "persons_per_family", "v": _to_num(ppfm.group(1)), "u": "people"})
        rkgm = re.search(r"(?:ration(?:\s+is|\s+rate)?(?:\s+of)?|daily\s+ration(?:\s+to)?)\s*(\d+(?:\.\d+)?)\s*kg\s*(?:per\s+(?:family\s+)?(?:per\s+)?day|/family|/day)", low) or re.search(r"(\d+(?:\.\d+)?)\s*kg\s*(?:ration\s*)?(?:per|/)\s*(?:family|day)", low)
        if rkgm and "rs" not in low[max(0, rkgm.start() - 8):rkgm.end() + 5]:
            facts.append({"k": "rate", "s": "ration_kg_per_family_day", "v": _to_num(rkgm.group(1)), "u": "kg"})

        # 7. Population (families and/or people)
        fam_matches = list(re.finditer(r"(\d[\d,]*|one|two|three|four|five|six|seven|eight|nine|ten)\s+(?:more\s+|additional\s+|extra\s+|new\s+|displaced\s+)?(?:families|khandaan|households)", low))
        if not fam_matches:
            fam_matches = list(re.finditer(r"(?:additional|extra|another|add|added|fewer|less|minus)\s+(\d[\d,]*)\s+(?:displaced\s+)?(?:families|khandaan|households)", low))
        chosen_fam_vals = []
        for fm in fam_matches:
            # Skip secondary reference clauses like "sarkari list mein X"
            ctx_before = low[max(0, fm.start() - 25):fm.start()]
            if "list mein" in ctx_before:
                continue
            val = _to_num(fm.group(1))
            if val is not None and val not in chosen_fam_vals:
                chosen_fam_vals.append(val)
                facts.append({"k": "pop", "s": "displaced_families", "v": val, "u": "families"})

        # Check standalone displaced people updates (when families not mentioned, or alongside)
        if not chosen_fam_vals:
            pm = (
                re.search(r"(?:additional|extra|more|another|add|added|displaced|fewer|less|now|total(?:\s+of)?)\s+(\d[\d,]*)\s+(?:displaced\s+|more\s+)?(?:people|persons|individuals|log)\b", low)
                or re.search(r"(\d[\d,]*)\s+(?:more|additional|extra|new|displaced)\s+(?:displaced\s+)?(?:people|persons|individuals|log)\b", low)
                or re.search(r"\b(\d[\d,]*)\s+(?:people|persons)\s+(?:in\s+total|now|displaced|need\s+shelter|arrived)\b", low)
            )
            if pm:
                facts.append({"k": "pop", "s": "displaced_people", "v": _to_num(pm.group(1)), "u": "people"})

        # 8. Budget Pools & Tranches (supports with or without 'Rs')
        for sent in re.split(r"(?<=[.!?;])\s+|\n+", body_clean):
            sl = sent.lower()
            if ("commit" in sl or "fund" in sl or "pool" in sl or "budget" in sl) and not re.search(r"\b(move|transfer|borrow)\b", sl):
                is_topup = bool(re.search(r"\b(add|added|additional|extra|top[- ]?up|supplement|more|increase)\b", sl))
                for pm in re.finditer(r"([a-z &/]{3,30}?)?\s*(?:fund|pool|budget|commit)\s*(?:of\s*|is\s*|to\s*|by\s*|\+\s*)?(?:rs\.?\s*)?([\d,]{4,})(?:\s*(?:for\s+)?([a-z ,&]+?)(?:\s+only|\s+use|\.|,|$))?", sl):
                    amt = _to_num(pm.group(2))
                    hint = (pm.group(1) or "") + " " + (pm.group(3) or "") + " " + sl
                    cats = [c for c in ("food", "medical", "shelter", "transport") if c in hint]
                    if cats and amt:
                        pname = "_and_".join(cats) + "_fund"
                        if is_topup:
                            facts.append({"k": "tranche", "s": pname, "v": amt, "u": "rs"})
                        else:
                            facts.append({"k": "pool", "s": pname, "v": amt, "u": "rs", "sc": ",".join(cats)})
                for tm in re.finditer(r"(?:rs\.?\s*)?([\d,]{4,})\s*(?:to|for|into|in)\s*(?:the\s+)?(food|medical|shelter|transport)(?:\s+and\s+(transport|shelter))?\s*(?:pool|fund|budget)?", sl):
                    amt = _to_num(tm.group(1))
                    cats = [c for c in (tm.group(2), tm.group(3)) if c]
                    pname = "_and_".join(cats) + "_fund"
                    if is_topup and amt and not any(f["k"] in ("pool", "tranche") and f["v"] == amt for f in facts):
                        facts.append({"k": "tranche", "s": pname, "v": amt, "u": "rs"})

            # Explicit dated releases ("Rs 500,000 will be released on 20 Nov and Rs 400,000 on 24 Nov")
            if "releas" in sl:
                pool_ref = "food_fund" if "food" in low else ("medical_fund" if "medical" in low else "pool")
                for rm in re.finditer(r"rs\.?\s*([\d,]+)\s*(?:will\s+be\s+released\s+)?on\s+(\d{1,2}\s*[a-z]{3,9})", sl):
                    facts.append({
                        "k": "tranche",
                        "s": pool_ref,
                        "v": _to_num(rm.group(1)),
                        "u": "rs",
                        "ef": grounding.parse_month_day(rm.group(2)),
                    })

        # 9. Prices (ration, bedding kit, medicine pack, delivery — supports with or without 'Rs')
        if re.search(r"delivery\s+(?:is\s+)?free|delivery\s+free", low):
            facts.append({"k": "price", "s": "delivery", "v": 0, "u": "rs"})
        for item_re, subj_key, unit_lbl in [
            (r"bedding\s*kits?(?:\s+price|\s+rate|\s+cost|\s+is)?[^.\n\d]{0,20}?(?:rs\.?\s*)?([\d,]{2,})", "bedding_kit", "family"),
            (r"medicine\s*packs?(?:\s+price|\s+rate|\s+cost|\s+is)?[^.\n\d]{0,20}?(?:rs\.?\s*)?([\d,]{2,})", "medicine_pack", "person"),
            (r"(?:ration(?:\s+pack)?(?:\s+rate|\s+price|\s+cost)?|food\s+rate|food\s+price)[^.\n\d]{0,25}?(?:rs\.?\s*)?([\d,]{2,})(?:\s*(?:per\s*kg|/kg))?", "ration", "kg"),
            (r"rs\.?\s*([\d,]+)\s*(?:per\s*kg|/kg)", "ration", "kg"),
        ]:
            for pm in re.finditer(item_re, low):
                val = _to_num(pm.group(1))
                if val is not None and not any(f["k"] == "price" and f["s"] == subj_key and f["v"] == val for f in facts):
                    facts.append({"k": "price", "s": subj_key, "v": val, "u": unit_lbl})

        # 10. Fleet / Vehicles
        for clause in re.split(r"[;.\n]+", body_clean):
            cl = clause.lower()
            if any(v in cl for v in ("truck", "pickup", "4x4", "van")) and ("kg" in cl or "trip" in cl or re.search(r"\b(more|additional|extra|add)\b", cl)):
                if "month" in cl or "sarak" in cl or "bridge" in cl or "only pickup" in cl or "sirf pickup" in cl:
                    continue
                vtype = "pickup" if ("pickup" in cl or "4x4" in cl) else ("van" if "van" in cl else "truck")
                cnt_m = re.search(r"\b(\d+|one|two|three|four|five)\s+(?:more\s+|additional\s+|extra\s+)?(?:4x4\s+)?(?:trucks?|pickups?|vans?)", cl)
                cap_m = re.search(r"(\d[\d,]*)\s*kg", cl)
                cost_m = re.search(r"rs\.?\s*([\d,]+)\s*(?:per\s*trip|/trip)?", cl)
                attrs = []
                if "generator" in cl:
                    attrs.append("generator")
                if "cold box" in cl or "cold_box" in cl or "refrigerat" in cl:
                    attrs.append("cold_box")
                if "4x4" in cl:
                    attrs.append("4x4")
                cnt_val = _to_num(cnt_m.group(1)) if cnt_m else 1
                cap_val = _to_num(cap_m.group(1)) if cap_m else None
                cost_val = _to_num(cost_m.group(1)) if cost_m else None
                if cap_val is not None or cnt_m or cost_val is not None:
                    facts.append({
                        "k": "vehicle",
                        "s": vtype,
                        "v": cap_val if cap_val is not None else cnt_val,
                        "n": cnt_val,
                        "c": cost_val,
                        "u": "kg" if cap_val is not None else "units",
                        "sc": ",".join(attrs),
                    })

        # 11. Road closures / reopenings & cold-chain constraints
        if re.search(r"\b(sarak\s+band|road\s+(?:is\s+)?closed|bridge[^.\n]{0,25}closed|blocked)\b", low):
            facts.append({"k": "constraint", "s": "road_status", "u": "road_status", "sc": "closed"})
        if re.search(r"\b(road\s+(?:is\s+)?(?:now\s+)?open|reopened|bridge\s+(?:is\s+)?(?:now\s+)?open|sarak\s+khul)\b", low):
            facts.append({"k": "constraint", "s": "road_status", "u": "road_status", "sc": "open"})
        only_m = re.search(r"([a-z0-9 _]{2,25}?)\s+(?:sirf|only)\s+(pickup|4x4|van|truck)", low) or re.search(r"only\s+(pickup|4x4)\s+can\s+reach\s+([a-z0-9 _]{2,25})", low)
        if only_m:
            if only_m.re.pattern.startswith("only"):
                veh, camp_h = only_m.group(1), only_m.group(2)
            else:
                camp_h, veh = only_m.group(1), only_m.group(2)
            facts.append({"k": "constraint", "s": _snake(camp_h), "u": "only_vehicle", "sc": "pickup" if veh in ("pickup", "4x4") else veh})
        if re.search(r"cold\s*box|cold[- ]chain|vaccines?\s+and\s+insulin", low) and re.search(r"power|generator|cold", low):
            sc_attrs = "cold_box,generator" if ("power" in low or "generator" in low) else "cold_box"
            facts.append({"k": "constraint", "s": "vaccines_and_insulin", "u": "require_attr", "sc": sc_attrs})

        # 12. Staff, Shifts, Clinicians
        vm = re.search(r"(\d+|one|two|three|four|five|six|eight|ten)\s+(?:more\s+|additional\s+|extra\s+|new\s+)?volunteers?(?:\s+confirmed|\s+available|\s+joined|\s+added)?", low) or re.search(r"(?:add|added|additional|extra|fewer|less)\s+(\d+)\s+volunteers?", low)
        if vm and "per shift" not in low[vm.start():vm.end() + 15] and "each camp" not in low[max(0, vm.start() - 20):vm.start()]:
            hcap_m = re.search(r"(?:more\s+than|max(?:imum)?|cap(?:\s+of)?)\s+(\d+)\s*hours?\s*(?:a\s+day|per\s+day|/day)", low)
            facts.append({"k": "staff", "s": "volunteers", "v": _to_num(vm.group(1)), "n": _to_num(hcap_m.group(1)) if hcap_m else None, "u": "people"})

        shm = re.search(r"(\d+|two|three)\s+(\d+)[-\s]*hour\s+shifts?", low)
        if shm:
            min_v = re.search(r"at\s+least\s+(\d+)\s+volunteers?\s+per\s+shift", low)
            win_m = re.search(r"(\d{1,2}\s*(?:am|pm)?\s*to\s*\d{1,2}\s*(?:am|pm)?)", low)
            facts.append({
                "k": "shifts",
                "s": "camp_shifts",
                "v": _to_num(shm.group(1)),
                "n": _to_num(shm.group(2)),
                "c": _to_num(min_v.group(1)) if min_v else None,
                "sc": win_m.group(1) if win_m else "",
            })
        else:
            bad_sh = re.search(r"(\d+)[-\s]*hour\s+shifts?", low)
            if bad_sh:
                facts.append({"k": "shifts", "s": "camp_shifts", "v": 2, "n": _to_num(bad_sh.group(1))})

        doc_m = re.search(r"(dr\.?\s+[a-z]+|doctor)\b[^.\n]{0,45}?((?:until|till|from)?\s*\d{1,2}(?::\d{2})?\s*(?:am|pm)?(?:\s*(?:to|-)\s*\d{1,2}(?::\d{2})?\s*(?:am|pm)?)?)", low)
        if doc_m:
            facts.append({"k": "clinician", "s": _snake(doc_m.group(1)), "u": "doctor", "sc": doc_m.group(2).strip()})

        # 13. Universal flexible catch-all for casual live messages (e.g. "50 people", "families 130", "ration 290", "camp 320", "volunteers 32", "budget 80000")
        if not facts:
            nums = [_to_num(x) for x in re.findall(r"\b\d[\d,]*(?:\.\d+)?\b", low)]
            nums = [n for n in nums if n is not None]
            if nums:
                n0 = nums[0]
                if any(w in low for w in ("family", "families", "khandaan", "household", "خاندان")):
                    facts.append({"k": "pop", "s": "displaced_families", "v": n0, "u": "families"})
                elif any(w in low for w in ("people", "person", "displaced", "refugee", "victim", "log", "individual", "افراد", "لوگ")):
                    facts.append({"k": "pop", "s": "displaced_people", "v": n0, "u": "people"})
                elif any(w in low for w in ("camp", "shelter", "hall", "school", "tent", "capacity", "کیمپ", "پناہ")):
                    facts.append({"k": "camp", "s": "relief_camp", "v": n0, "u": "people"})
                elif any(w in low for w in ("volunteer", "staff", "worker", "helper", "رضاکار")):
                    facts.append({"k": "staff", "s": "volunteers", "v": n0, "u": "people"})
                elif any(w in low for w in ("medicine", "medical", "ادویات", "دوا")) and n0 < 5000:
                    facts.append({"k": "price", "s": "medicine_pack", "v": n0, "u": "person"})
                elif ("bedding" in low or "بستر" in low) and n0 < 20000:
                    facts.append({"k": "price", "s": "bedding_kit", "v": n0, "u": "family"})
                elif any(w in low for w in ("ration", "food", "grain", "flour", "atta", "rice", "راشن", "خوراک")) and n0 >= 20 and n0 < 5000:
                    facts.append({"k": "price", "s": "ration", "v": n0, "u": "kg"})
                elif any(w in low for w in ("ration", "kg")) and n0 < 20:
                    facts.append({"k": "rate", "s": "ration_kg_per_family_day", "v": n0, "u": "kg"})
                elif any(w in low for w in ("pool", "fund", "budget", "grant", "donat", "money")) and n0 >= 1000:
                    p_target = "medical_fund" if "med" in low else ("shelter_and_transport_fund" if ("trans" in low or "shelter" in low) else "food_fund")
                    facts.append({"k": "tranche", "s": p_target, "v": n0, "u": "rs"})
                elif any(w in low for w in ("truck", "pickup", "van", "vehicle")):
                    vt = "pickup" if ("pickup" in low or "4x4" in low) else ("van" if "van" in low else "truck")
                    facts.append({"k": "vehicle", "s": vt, "v": n0, "n": n0 if n0 < 50 else 1, "u": "units" if n0 < 50 else "kg"})
                elif "day" in low and n0 <= 25:
                    facts.append({"k": "horizon", "s": "operation_days", "v": n0, "u": "days"})
                else:
                    # Bare number with no specific noun -> treat as displaced people if >= 25 else displaced families
                    if n0 >= 25:
                        facts.append({"k": "pop", "s": "displaced_people", "v": n0, "u": "people"})
                    else:
                        facts.append({"k": "pop", "s": "displaced_families", "v": n0, "u": "families"})
            else:
                # Numberless qualitative live action commands (e.g. "more families arrived", "add volunteers", "open new camp", "add a truck")
                if any(w in low for w in ("family", "families", "people", "displaced", "refugee", "surge", "crowd", "khandaan")):
                    facts.append({"k": "pop", "s": "displaced_families", "v": 10, "u": "families", "_qualitative_default": True})
                elif any(w in low for w in ("volunteer", "staff", "helper", "worker")):
                    facts.append({"k": "staff", "s": "volunteers", "v": 4, "u": "people", "_qualitative_default": True})
                elif any(w in low for w in ("camp", "shelter", "tent", "hall")):
                    facts.append({"k": "camp", "s": "overflow_camp", "v": 120, "u": "people", "_qualitative_default": True})
                elif any(w in low for w in ("truck", "pickup", "van", "vehicle")):
                    vt = "pickup" if ("pickup" in low or "4x4" in low) else ("van" if "van" in low else "truck")
                    facts.append({"k": "vehicle", "s": vt, "v": 1, "n": 1, "u": "units", "_qualitative_default": True})
                elif any(w in low for w in ("ration", "food", "price", "rate")):
                    facts.append({"k": "price", "s": "ration", "v": 20, "u": "kg", "_qualitative_default": True})

        messages_out.append({
            "id": idx + 1,
            "sender": sender,
            "role": role,
            "date": msg_date,
            "rel": "in_scope" if facts else "irrelevant",
            "facts": facts,
        })

    return json.dumps({"messages": messages_out})
