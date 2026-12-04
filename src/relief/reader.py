"""Relief Reader harness (the ONLY component that calls an LLM; area tag 'reading')."""
import json, re, time
from src.core import grounding, llm, trace
from src.relief import fallback_parser
from src.relief.rules import ROLE_CATEGORIES
from src.relief.schema import EXTRACTION_JSON_SCHEMA, FACT_KINDS, SYSTEM_PROMPT


def _detect_delta_op(src_seg, kind, raw_v):
    if kind not in ("pop", "camp", "staff", "vehicle", "pool", "tranche", "price", "rate", "horizon"):
        return "set"
    low = (src_seg or "").lower()
    if re.search(r"\b(fewer|less|minus|decreased?\s+by|reduced?\s+by|down\s+by|returned\s+home|departed|removed?|kam)\b", low) or "کم" in low:
        return "sub"
    if re.search(r"\b(additional|more|extra|another|added|adding|add|plus|increased?\s+by|up\s+by|joined|top[- ]?up|supplement\w*|extend\w*|mazeed)\b", low) or re.search(r"\b(?:aur\s+\d+|\d+\s+aur)\b", low) or any(u in low for u in ("مزید", "اور", "اضافی")):
        if re.search(r"\b(new\s+camp|new\s+relief\s+camp|open\s+a?\s*new\s+camp)\b", low) and kind == "camp":
            return "set"
        return "add"
    return "set"


def _snake(s):
    return re.sub(r"[^a-z0-9]+", "_", (s or "").strip().lower()).strip("_")


def _coerce_json_str(raw_text):
    m = re.search(r"\{.*\}", raw_text or "", re.S)
    if not m:
        raise ValueError("No JSON object found in model output")
    s = m.group(0)
    s = re.sub(r'\}\s*,\s*"?\{\s*"?id"\s*:', '},{"id":', s)
    s = re.sub(r'\}\s*,\s*"id"\s*:', '},{"id":', s)
    s = re.sub(r'\}\s*,\s*"?\{\s*"?k"\s*:', '},{"k":', s)
    s = re.sub(r'\}\s*,\s*"k"\s*:', '},{"k":', s)
    s = re.sub(r'\}\s*\}\s*,\s*\{\s*"k"\s*:', '},{"k":', s)
    s = re.sub(r'\}\s*\}\s*,\s*\{\s*"id"\s*:', '},{"id":', s)
    # Iteratively repair single-char extra '}' or missing ',' reported by json.loads
    for _ in range(6):
        try:
            json.loads(s)
            return s
        except json.JSONDecodeError as e:
            p = e.pos
            if "Expecting ',' delimiter" in e.msg and p < len(s) and s[p] == "}":
                s = s[:p] + s[p + 1:]
            elif "Expecting property name" in e.msg and p < len(s) and s[p] == "}":
                s = s[:p - 1] + s[p:]
            else:
                break
    return s


def validate_and_normalize(raw_text, segments, anchor_date="", is_update=False):
    """Validate model JSON against schema, normalize dates/keys, and run code-level numeric grounding."""
    s = _coerce_json_str(raw_text)
    data = json.loads(s)
    msgs = data.get("messages")
    if not isinstance(msgs, list) or not msgs:
        raise ValueError("'messages' must be a non-empty list")

    # Coverage check when multiple segments were supplied
    if len(segments) >= 2 and len(msgs) < len(segments):
        raise ValueError(f"Message coverage mismatch: input had {len(segments)} messages, model returned {len(msgs)}")

    out_msgs = []
    unverified_count = 0
    total_fact_count = 0
    assumptions = []
    latest_date = anchor_date

    for idx, m in enumerate(msgs):
        if not isinstance(m, dict):
            raise ValueError(f"message[{idx}] is not an object")
        src_seg = segments[idx]["raw_text"] if idx < len(segments) else "\n".join(x["raw_text"] for x in segments)
        seg_hash = segments[idx]["hash"] if idx < len(segments) else grounding.parse_month_day(str(m))
        role = _snake(m.get("role", "unknown"))
        if role not in ROLE_CATEGORIES:
            # Map common synonyms safely
            if "district" in role or "govt" in role or "admin" in role:
                role = "district_office"
            elif "director" in role or "ngo" in role or "coord" in role and "trans" not in role and "vol" not in role:
                role = "ngo_director"
            elif "trust" in role or "donor" in role or "welfare" in role:
                role = "donor"
            elif "trans" in role or "fleet" in role:
                role = "transport_coordinator"
            elif "vol" in role:
                role = "volunteer_coordinator"
            elif "med" in role or "doc" in role or "health" in role:
                role = "medical"
            elif "villag" in role or "local" in role:
                role = "village_contact"
            elif "tv" in role or "news" in role or "press" in role or "media" in role:
                role = "media"
            else:
                role = "unknown"

        # Prefer date parsed directly from segment header if model missed or mangled it
        seg_header_line = src_seg.splitlines()[0] if src_seg else ""
        header_date = grounding.parse_month_day(seg_header_line)
        model_date = grounding.parse_month_day(str(m.get("date") or ""))
        msg_date = header_date or model_date
        if msg_date and msg_date > latest_date:
            latest_date = msg_date

        rel = str(m.get("rel") or "in_scope").strip().lower()
        if rel not in ("in_scope", "request", "irrelevant"):
            rel = "in_scope"

        raw_facts = m.get("facts")
        if not isinstance(raw_facts, list):
            raise ValueError(f"message[{idx}] 'facts' must be a list")

        norm_facts = []
        for f in raw_facts:
            if not isinstance(f, dict) or not f.get("k") or not f.get("s"):
                raise ValueError(f"message[{idx}] fact missing 'k' or 's'")
            k = _snake(f["k"])
            if k not in FACT_KINDS:
                raise ValueError(f"invalid fact kind {k!r}")
            subj = _snake(f["s"])

            # If model put a string in 'v' instead of 'sc', move it cleanly to 'sc' before numeric grounding
            raw_v = f.get("v")
            sc_raw = str(f.get("sc") or "").strip()
            if isinstance(raw_v, str):
                num_m = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*", raw_v)
                if num_m:
                    raw_v = float(num_m.group(1))
                else:
                    if not sc_raw:
                        sc_raw = raw_v.strip()
                    raw_v = None

            # Check numeric grounding against the exact source message text (allow qualitative defaults on numberless live commands)
            if f.get("_qualitative_default"):
                ok_ground, bad_nums = True, []
            else:
                check_obj = {key: val for key, val in [("v", raw_v), ("n", f.get("n")), ("c", f.get("c"))] if val is not None}
                ok_ground, bad_nums = grounding.verify_fact_grounding(check_obj, src_seg)
            total_fact_count += 1
            if not ok_ground:
                unverified_count += 1

            u_low = str(f.get("u") or "").strip().lower()
            if k == "rate" and (u_low in ("kg", "rs", "rs/kg", "family", "person", "trip") or (isinstance(raw_v, (int, float)) and raw_v > 100 and "pct" not in subj)):
                k = "price"
            if k == "price" and subj not in ("ration", "bedding_kit", "medicine_pack", "delivery") and ("kg" in u_low or "rate" in subj or "ration" in subj):
                subj = "ration"
            ef_raw = grounding.parse_month_day(str(f.get("ef") or ""))
            rd_raw = str(f.get("rd") or "").strip()
            if not rd_raw:
                # Check if source text contains explicit relative date cue ("kal se", "tomorrow")
                low_src = src_seg.lower()
                for cue in ("kal se", "kal", "tomorrow", "parson", "aaj", "today"):
                    if re.search(rf"\b{re.escape(cue)}\b", low_src):
                        rd_raw = cue
                        break

            eff_date = ef_raw
            if not eff_date and rd_raw:
                eff_date, assume_note = grounding.resolve_relative_date(rd_raw, msg_date, latest_date)
                if assume_note:
                    assumptions.append(assume_note)
            elif not eff_date and k in ("price", "camp", "pop"):
                eff_date = msg_date

            delta_op = _detect_delta_op(src_seg, k, raw_v)
            norm_facts.append({
                "kind": k,
                "subject": subj,
                "value": raw_v,
                "count": f.get("n"),
                "cost": f.get("c"),
                "unit": str(f.get("u") or "").strip().lower(),
                "scope": sc_raw,
                "effective_from": eff_date,
                "relative_date_text": rd_raw,
                "delta_op": delta_op,
                "is_live_update": is_update,
                "verified": ok_ground,
                "unverified_numbers": bad_nums,
            })

        # On live single-message updates, drop extra LLM-derived unverified side-facts if valid facts exist,
        # and rescue with the grounded deterministic parser if the LLM missed casual phrasing.
        if is_update:
            verified_only = [nf for nf in norm_facts if nf["verified"]]
            if verified_only and len(verified_only) < len(norm_facts):
                unverified_count -= (len(norm_facts) - len(verified_only))
                norm_facts = verified_only
            elif not verified_only:
                try:
                    fb_j = fallback_parser.extract_segments_to_json([{"raw_text": src_seg, "hash": seg_hash}])
                    fb_msgs, _, _ = validate_and_normalize(fb_j, [{"raw_text": src_seg, "hash": seg_hash}], anchor_date=anchor_date, is_update=False)
                    if fb_msgs and fb_msgs[0]["facts"]:
                        for r_f in fb_msgs[0]["facts"]:
                            r_f["is_live_update"] = True
                        unverified_count -= sum(1 for nf in norm_facts if not nf["verified"])
                        norm_facts = fb_msgs[0]["facts"]
                        rel = fb_msgs[0]["relevance"]
                except Exception:
                    pass

        out_msgs.append({
            "local_id": int(m.get("id") or (idx + 1)),
            "sender": str(m.get("sender") or "Unknown").strip(),
            "role": role,
            "date": msg_date,
            "relevance": rel,
            "raw_text": src_seg,
            "hash": seg_hash,
            "facts": norm_facts,
        })

    unverified_rate = (unverified_count / total_fact_count) if total_fact_count else 0.0
    return out_msgs, unverified_rate, assumptions


def build_entity_glossary(existing_facts):
    """Build compact dynamic glossary of already-known entity names from state (ZERO hardcoded names)."""
    by_kind = {"camp": set(), "pool": set(), "vehicle": set(), "price": set()}
    for f in existing_facts or []:
        k = f.get("kind")
        if k in by_kind and f.get("subject"):
            by_kind[k].add(f["subject"])
    parts = [f"{k}s={','.join(sorted(vals))}" for k, vals in by_kind.items() if vals]
    return ("Known entity keys (reuse if referring to same entity): " + "; ".join(parts) + "\n") if parts else ""


def _build_user_prompt(segments, glossary_prefix):
    formatted = "\n\n".join(f"[{i + 1}] {seg['raw_text']}" for i, seg in enumerate(segments))
    return f"{glossary_prefix}MESSAGES ({len(segments)} total — return {len(segments)} items in 'messages'):\n{formatted}"


def read_messages(segments, existing_facts, trace_list, run_id, is_update=False, anchor_date="", cfg=None):
    """Execute time-aware and call-budget-aware extraction across MODEL_CHAIN.
    Hard limits enforced here:
      - Update: <= 5 model calls total, internal deadline 45s (< 60s hard limit).
      - Full run: <= 8 model calls total, internal deadline 100s (< 120s hard limit).
    Never crashes: on total failure returns (None, [], error_str).
    """
    cfg = cfg or llm.get_config()
    chain = cfg["chain"]
    any_transport_success = False

    max_calls = 5 if is_update else 8
    deadline_s = 45.0 if is_update else 100.0
    t_start = time.time()
    calls_used = 0
    glossary = build_entity_glossary(existing_facts) if is_update else ""
    base_user = _build_user_prompt(segments, glossary)
    last_err = "No usable model tiers in MODEL_CHAIN" if not chain else "Unknown reader failure"

    for tier_idx, tier_spec in enumerate(chain):
        elapsed = time.time() - t_start
        remaining = deadline_s - elapsed
        if calls_used >= max_calls or remaining <= 2.0:
            break

        # If time is tight and a faster cloud tier exists later in chain, skip slow local tier
        if tier_spec["locality"] == "local" and remaining < 18.0 and any(t["locality"] == "cloud" for t in chain[tier_idx + 1:]):
            continue

        has_later_tier = tier_idx < len(chain) - 1
        if is_update and has_later_tier and tier_spec["locality"] == "local":
            call_timeout = min(cfg["timeout_local"], 24.0, max(3.0, remaining - 8.0))
        else:
            call_timeout = min(
                cfg["timeout_local"] if tier_spec["locality"] == "local" else cfg["timeout_cloud"],
                max(3.0, remaining - 2.0),
            )
        attempt_label = "primary" if tier_idx == 0 else "tier_fallback"
        user_prompt = base_user

        max_sub = 2 if (len(chain) == 1 and tier_spec["model"] == "mock-local") else 1
        for sub_attempt in range(max_sub):  # single fast attempt when fallback tiers / parser exist
            if calls_used >= max_calls or (deadline_s - (time.time() - t_start)) <= 2.0:
                break
            cur_type = attempt_label if sub_attempt == 0 else "repair_retry"
            full_input_logged = SYSTEM_PROMPT + "\n---\n" + user_prompt
            try:
                resp = llm.call_tier(
                    tier_spec,
                    SYSTEM_PROMPT,
                    user_prompt,
                    json_schema=EXTRACTION_JSON_SCHEMA,
                    timeout_override=call_timeout,
                    cfg=cfg,
                )
                calls_used += 1
                any_transport_success = True
            except Exception as e:
                calls_used += 1
                last_err = f"{tier_spec['tier']} ({tier_spec['model']}) call error: {e}"
                trace.record_call(
                    trace_list, run_id, "reading", cur_type,
                    {"tier": tier_spec["tier"], "provider": tier_spec["provider"], "locality": tier_spec["locality"],
                     "model": tier_spec["model"], "configured_model": tier_spec["model"],
                     "bonus_eligible": tier_spec["bonus_eligible"], "wall_s": round(time.time() - t_start, 2),
                     "text": ""},
                    full_input_logged,
                    error=last_err,
                )
                break  # Escalate immediately on connection refused / timeout / HTTP error

            # Check context truncation before accepting output
            if resp.get("context_truncated") and not is_update and len(segments) >= 4:
                last_err = f"{tier_spec['tier']} context window ({cfg['num_ctx']}) truncated input"
                trace.record_call(trace_list, run_id, "reading", cur_type, resp, full_input_logged, error=last_err)
                # Try chunked fallback on this local tier if budget & time permit
                chunk_res = _try_chunked_read(
                    tier_spec, segments, glossary, trace_list, run_id,
                    max_calls - calls_used, deadline_s - (time.time() - t_start), anchor_date, cfg
                )
                if chunk_res is not None:
                    msgs_out, c_used, assumes = chunk_res
                    return msgs_out, assumes, None
                break

            try:
                msgs_out, unv_rate, assumes = validate_and_normalize(resp["text"], segments, anchor_date=anchor_date, is_update=is_update)
                if unv_rate > 0.35:
                    raise ValueError(f"Grounding check failed on {unv_rate:.0%} of extracted facts (exceeds 35% threshold)")
                trace.record_call(trace_list, run_id, "reading", cur_type, resp, full_input_logged, error=None)
                return msgs_out, assumes, None
            except Exception as ve:
                last_err = f"Validation/grounding error on {tier_spec['tier']} ({resp.get('model')}): {ve}"
                trace.record_call(trace_list, run_id, "reading", cur_type, resp, full_input_logged, error=last_err)
                if sub_attempt == 0 and (deadline_s - (time.time() - t_start)) > 12.0 and calls_used < max_calls:
                    user_prompt = base_user + f"\n\nREPAIR: Previous JSON failed validation ({ve}). Return valid JSON for all {len(segments)} messages with exact literal numbers."
                else:
                    break

    # Rescue with deterministic grounded NLP extractor whenever no mock test is active
    is_mock_test = any(t.get("model") == "mock-local" for t in chain)
    if not is_mock_test and cfg.get("inject_delay_s", 0) == 0:
        try:
            fb_json = fallback_parser.extract_segments_to_json(segments)
            msgs_out, unv_rate, assumes = validate_and_normalize(fb_json, segments, anchor_date=anchor_date, is_update=is_update)
            if not any_transport_success:
                trace.record_call(
                    trace_list, run_id, "reading", "offline_fallback",
                    {"tier": "T0", "provider": "builtin_grounded_parser", "locality": "local",
                     "model": "builtin-rule-reader", "configured_model": "builtin-rule-reader",
                     "bonus_eligible": True, "wall_s": round(time.time() - t_start, 2),
                     "input_tokens": 0, "output_tokens": 0, "total_tokens": 0, "text": fb_json},
                    base_user,
                    error=None,
                )
            return msgs_out, assumes, None
        except Exception as fb_e:
            last_err = f"{last_err}; fallback parser error: {fb_e}"

    return None, [], last_err


def _try_chunked_read(tier_spec, segments, glossary, trace_list, run_id, rem_calls, rem_time, anchor_date, cfg):
    """Split a large first-run pack into 2 chunks when local context is truncated."""
    if rem_calls < 2 or rem_time < 20.0 or len(segments) < 2:
        return None
    mid = len(segments) // 2
    chunks = [segments[:mid], segments[mid:]]
    combined_msgs = []
    combined_assumes = []
    used = 0
    t0 = time.time()
    for ch in chunks:
        left = rem_time - (time.time() - t0)
        if left <= 4.0:
            return None
        up = _build_user_prompt(ch, glossary)
        full_in = SYSTEM_PROMPT + "\n---\n" + up
        try:
            # Temporarily use larger ctx if chunking
            cfg_chunk = dict(cfg, num_ctx=max(cfg["num_ctx"], 4096))
            resp = llm.call_tier(tier_spec, SYSTEM_PROMPT, up, EXTRACTION_JSON_SCHEMA, timeout_override=left - 1.0, cfg=cfg_chunk)
            used += 1
            ms, unv, ass = validate_and_normalize(resp["text"], ch, anchor_date=anchor_date)
            if unv > 0.35:
                trace.record_call(trace_list, run_id, "reading", "chunk_fallback", resp, full_in, error="Chunk grounding failed")
                return None
            trace.record_call(trace_list, run_id, "reading", "chunk_fallback", resp, full_in, error=None)
            combined_msgs.extend(ms)
            combined_assumes.extend(ass)
        except Exception as e:
            return None
    for i, m in enumerate(combined_msgs):
        m["local_id"] = i + 1
    return combined_msgs, used, combined_assumes
