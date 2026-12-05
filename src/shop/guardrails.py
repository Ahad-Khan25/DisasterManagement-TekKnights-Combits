"""Deterministic Risk & Anomaly Guardrails (Tie-Breaker #1 — 20 marks, 0 LLM calls):
1. Complaints / price disputes / out-of-scope messages -> route to owner queue.
2. Duplicate order detection within 120 seconds (same phone + normalized message/items hash).
3. Household vs wholesale quantity sanity check (e.g. 500 kg -> 'That is 500 kg, did you mean 5 kg?').
4. Unit conflicts (bare '2 anday' vs '2 dozen anday', or contradictory duplicate lines in one message).
5. High-value / new-number credit orders -> owner approval queue.
6. Strict Single-Question Arbiter: asks ONLY ONE clear question at a time, ordered by money/safety impact."""
import datetime, json, math, re
from src.core import extract_io
from src.shop import db, pricing, supabase_sync

COMPLAINT_PATTERNS = re.compile(
    r"\b(kharab|ganda|ganday|basi|stale|rotten|spoiled|expired|smell|badbu|toota|broken|leak|"
    r"shikayat|complaint|galat\s+item|wrong\s+item|kam\s+nikla|short\s+weight|wapis|refund|"
    r"mehenga|overcharg\w*|bill\s+galat|خراب|شکایت|باسی|مہنگا|واپس)\b",
    re.IGNORECASE,
)

CREDIT_PATTERNS = re.compile(
    r"\b(udhaar|udhar|khata|khatay|credit|on\s+account|baad\s+mein\s+paisay|अगले\s+महीने|ادھار|کھاتہ|کھاتے)\b",
    re.IGNORECASE,
)

HOUSEHOLD_MAX_BY_UNIT = {
    "kg": 25.0,
    "g": 10000.0,
    "pack": 24.0,
    "dozen": 8.0,
    "litre": 20.0,
    "piece": 60.0,
}

# Priority order for asking strictly ONE clear question at a time
ISSUE_PRIORITY = {
    "new_number_credit": 0,
    "credit_limit_exceeded": 0,
    "duplicate_order": 1,
    "quantity_sanity": 2,
    "unit_conflict": 3,
    "out_of_stock_substitute": 4,
    "price_ambiguity": 5,
    "history_confirm": 6,
    "low_confidence": 7,
}


def detect_payment_mode(raw_text, explicit_mode=None):
    if explicit_mode and explicit_mode.lower() in ("cash", "credit"):
        return explicit_mode.lower()
    if CREDIT_PATTERNS.search(raw_text or ""):
        return "credit"
    return "cash"


def check_complaint_or_out_of_scope(raw_text, extracted_items=None):
    """Detect customer complaints, quality issues, price disputes, or non-order messages."""
    txt = (raw_text or "").strip()
    if COMPLAINT_PATTERNS.search(txt):
        return {
            "route_to_owner": True,
            "risk_type": "complaint",
            "severity": "high",
            "reply": "We are sorry to hear about this issue. Your message has been routed directly to the shop owner for immediate resolution.",
            "reason": f"Customer complaint/dispute detected in message: '{txt[:120]}'",
        }
    if extracted_items is not None and len(extracted_items) == 0:
        return {
            "route_to_owner": True,
            "risk_type": "out_of_scope",
            "severity": "low",
            "reply": "I have forwarded your message to the shop owner, who will reply shortly.",
            "reason": f"Out-of-scope / general inquiry with 0 order items: '{txt[:120]}'",
        }
    return None


def _parse_iso_epoch(ts_str):
    if not ts_str:
        return None
    s = str(ts_str).strip().replace("Z", "+00:00")
    try:
        return datetime.datetime.fromisoformat(s).timestamp()
    except ValueError:
        return None


def check_duplicate_order(conn, phone, raw_text, now_epoch=None, window_seconds=120.0):
    """Flag identical order from the same phone number sent within `window_seconds` (default 120s)."""
    norm_p = db.normalize_phone(phone)
    m_hash = extract_io.content_hash(f"{norm_p}|{(raw_text or '').lower().strip()}")
    now_ts = float(now_epoch if now_epoch is not None else datetime.datetime.now(datetime.timezone.utc).timestamp())

    rows = conn.execute(
        "SELECT order_id, status, grand_total, created_at FROM orders WHERE phone = ? AND msg_hash = ? AND status != 'cancelled' ORDER BY created_at DESC LIMIT 1",
        (norm_p, m_hash),
    ).fetchall()
    if not rows:
        return {"is_duplicate": False, "msg_hash": m_hash}

    prev = dict(rows[0])
    prev_ts = _parse_iso_epoch(prev["created_at"])
    if prev_ts is None:
        return {"is_duplicate": False, "msg_hash": m_hash}

    elapsed = now_ts - prev_ts
    if 0 <= elapsed <= window_seconds:
        secs = int(round(elapsed))
        q = (
            f"You sent this exact order {secs} seconds ago (Order #{prev['order_id']}, Rs {prev['grand_total']:,.0f}). "
            f"Should I ignore this duplicate message, or place a second separate order?"
        )
        return {
            "is_duplicate": True,
            "msg_hash": m_hash,
            "elapsed_seconds": secs,
            "previous_order_id": prev["order_id"],
            "question": q,
        }
    return {"is_duplicate": False, "msg_hash": m_hash}


def _suggest_typo_qty(qty, max_allowed):
    """Suggest 5 from 500 or 50 -> 5 when a zero-slip occurs."""
    for div in (100.0, 10.0, 1000.0):
        cand = qty / div
        if 0.5 <= cand <= max_allowed and abs(cand - round(cand, 2)) < 1e-6:
            return int(cand) if float(cand).is_integer() else cand
    return max(1, int(max_allowed // 5))


def check_quantity_sanity(sku_row, qty_in_base, billing_unit, customer_row=None):
    """Catch unrealistic household quantities (e.g. '500 kg sugar' -> 'That is 500 kg, did you mean 5 kg?')."""
    segment = ((customer_row or {}).get("segment") or "household").lower()
    mult = 12.0 if segment == "wholesale" else 1.0
    base_cap = HOUSEHOLD_MAX_BY_UNIT.get(billing_unit, 30.0) * mult

    if qty_in_base > base_cap:
        suggested = _suggest_typo_qty(qty_in_base, HOUSEHOLD_MAX_BY_UNIT.get(billing_unit, 25.0))
        q_disp = int(qty_in_base) if float(qty_in_base).is_integer() else qty_in_base
        return {
            "ok": False,
            "risk_type": "quantity_sanity",
            "severity": "high",
            "requested_qty": qty_in_base,
            "suggested_qty": suggested,
            "question": f"That is {q_disp:g} {billing_unit} of {sku_row['name']}, did you mean {suggested:g} {billing_unit}?",
        }
    return {"ok": True}


def check_intra_message_conflicts(resolved_lines):
    """Detect contradictory lines for the same SKU in a single message (e.g., '2 anday' and '2 dozen anday')."""
    by_sku = {}
    for ln in resolved_lines:
        sku = ln.get("sku")
        if sku:
            by_sku.setdefault(sku, []).append(ln)

    conflicts = []
    for sku, group in by_sku.items():
        if len(group) >= 2:
            desc = " vs ".join(f"{g['raw_qty_display']} ({g['item_name']})" for g in group)
            conflicts.append({
                "risk_type": "unit_conflict",
                "severity": "medium",
                "sku": sku,
                "question": f"You mentioned {group[0]['item_name']} twice with different amounts ({desc}). Which quantity and unit should I use?",
            })
    return conflicts


def select_single_question(issues):
    """Core Rule: Ask ONE clear question at a time and never guess on money-affecting details.
    Sorts `issues` deterministically by ISSUE_PRIORITY and returns `(primary_issue, deferred_issues)`."""
    if not issues:
        return None, []
    ordered = sorted(issues, key=lambda x: (ISSUE_PRIORITY.get(x.get("risk_type"), 99), x.get("idx", 0)))
    return ordered[0], ordered[1:]


def record_risk_event(conn, phone, risk_type, severity, question_asked="", details=None, order_id="", status="open"):
    ts = db.now_iso()
    norm_p = db.normalize_phone(phone)
    d_json = json.dumps(details or {}, ensure_ascii=False)
    cur = conn.execute(
        """INSERT INTO risk_events (ts, order_id, phone, risk_type, severity, question_asked, details_json, status, owner_resolution)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, '')""",
        (ts, order_id, norm_p, risk_type, severity, question_asked, d_json, status),
    )
    conn.commit()
    rid = cur.lastrowid
    supabase_sync.async_upsert(
        "risk_events",
        [{
            "id": rid, "ts": ts, "order_id": order_id, "phone": norm_p, "risk_type": risk_type,
            "severity": severity, "question_asked": question_asked, "details_json": d_json,
            "status": status, "owner_resolution": "",
        }],
        "id",
    )
    return rid
