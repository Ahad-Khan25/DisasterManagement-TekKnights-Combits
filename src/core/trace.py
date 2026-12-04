"""Trace ledger and honest token + bonus-eligibility accounting."""


def record_call(trace_list, run_id, area, attempt_type, resp, input_text, error=None):
    call_num = len(trace_list) + 1
    entry = {
        "call_num": call_num,
        "run_id": run_id,
        "area": area,
        "attempt_type": attempt_type,  # primary | repair_retry | chunk_fallback | tier_fallback
        "tier": resp.get("tier", "T1"),
        "provider": resp.get("provider", "unknown"),
        "locality": resp.get("locality", "local"),
        "model": resp.get("model", "unknown"),
        "configured_model": resp.get("configured_model", resp.get("model", "unknown")),
        "bonus_eligible": bool(resp.get("bonus_eligible", False)),
        "wall_s": resp.get("wall_s", 0.0),
        "input_tokens": resp.get("input_tokens"),
        "output_tokens": resp.get("output_tokens"),
        "total_tokens": resp.get("total_tokens"),
        "cached_tokens": resp.get("cached_tokens"),
        "input": input_text,
        "output": resp.get("text", ""),
        "error": error,
    }
    trace_list.append(entry)
    return entry


def fmt_tok(v):
    return str(v) if isinstance(v, int) else "not reported"


def summarize_calls(calls):
    in_sum = 0
    out_sum = 0
    tot_sum = 0
    omitted = []
    for c in calls:
        it, ot, tt = c.get("input_tokens"), c.get("output_tokens"), c.get("total_tokens")
        if isinstance(it, int) and isinstance(ot, int) and isinstance(tt, int):
            in_sum += it
            out_sum += ot
            tot_sum += tt
        else:
            omitted.append(c["call_num"])
    first_bad = next((c for c in calls if not c.get("bonus_eligible")), None)
    if first_bad is None:
        bonus_status = "ELIGIBLE"
        bonus_detail = "every model call used a local or approved small-list model" if calls else "0 model calls made"
    else:
        bonus_status = "FORFEITED"
        bonus_detail = f"call #{first_bad['call_num']} used non-listed model '{first_bad['model']}' ({first_bad['locality']})"
    used_fallback = any(c.get("attempt_type") in ("tier_fallback", "chunk_fallback", "repair_retry") or c.get("tier") != "T1" for c in calls)
    return {
        "call_count": len(calls),
        "input_tokens": in_sum,
        "output_tokens": out_sum,
        "total_tokens": tot_sum,
        "unreported_calls": omitted,
        "bonus_status": bonus_status,
        "bonus_detail": bonus_detail,
        "used_fallback": used_fallback,
    }
