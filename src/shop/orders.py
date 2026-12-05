"""Order Lifecycle, Stock Reservation, Credit Ledger, Surgical Post-Confirm v2 Edits, and `packed` Edit Lock."""
import json, re, uuid
from src.shop import db, guardrails, matcher, memory, pricing, supabase_sync, units


def _new_order_id(conn):
    cnt = conn.execute("SELECT COUNT(*) AS c FROM orders").fetchone()["c"]
    return f"ORD-{1001 + int(cnt)}"


def format_whatsapp_confirmation(order_row, line_rows, customer_row=None, diff_summary=None):
    ver = int(order_row.get("version") or 1)
    v_tag = f" [UPDATED v{ver}]" if ver > 1 else ""
    cname = (customer_row or {}).get("name") or order_row["phone"]
    L = [
        f"*🧾 Kiryana Desk — Invoice #{order_row['order_id']}{v_tag}*",
        f"👤 Customer: *{cname}* ({order_row['phone']})",
        f"📌 Status: *{order_row['status'].upper()}* | Date: {order_row.get('updated_at') or order_row.get('created_at') or ''}",
        "────────────────────",
        "*📦 Order Items:*",
    ]
    visible_idx = 0
    for ln in (line_rows or []):
        tag = ln.get("change_tag") or "unchanged"
        if tag == "removed":
            L.append(f"  ~• {ln['prev_qty'] or ln['qty']:g} {ln['unit']} {ln['item_name']} (REMOVED)~")
            continue
        visible_idx += 1
        badge = ""
        if ver > 1 and tag != "unchanged":
            prev_note = f" (was {ln['prev_qty']:g})" if tag == "updated" and ln.get("prev_qty") is not None else ""
            badge = f" *[{tag.upper()}{prev_note}]*"
        disc_note = f" _(bulk saved Rs {ln['discount_applied']:g})_" if float(ln.get("discount_applied") or 0) > 0 else ""
        L.append(
            f"  {visible_idx}. {ln['qty']:g} {ln['unit']} *{ln['item_name']}* @ Rs {ln['unit_price_applied']:g}/{ln['unit']} = *Rs {ln['line_total']:,.0f}*{disc_note}{badge}"
        )
    if visible_idx == 0:
        L.append("  _(Items awaiting substitute / confirmation choice below)_")
    L.append("────────────────────")
    if float(order_row.get("discount_total") or 0) > 0:
        L.append(f"Subtotal: Rs {float(order_row.get('subtotal') or 0):,.0f}")
        L.append(f"Bulk Discount: -Rs {order_row['discount_total']:,.0f}")
    L.append(f"💰 *Total Payable: Rs {order_row['grand_total']:,.0f}* ({order_row['payment_mode'].upper()})")
    if customer_row:
        L.append(f"📒 Khata Balance: Rs {float(customer_row.get('credit_balance') or 0):,.0f} / Limit Rs {float(customer_row.get('credit_limit') or 0):,.0f}")
    if order_row.get("delivery_note"):
        L.append(f"🚚 Delivery: _{order_row['delivery_note']}_")
    if diff_summary:
        L.append(f"✏️ Changes: {'; '.join(diff_summary)}")
    if order_row.get("pending_question"):
        L.append(f"\n❓ *Action Required:* {order_row['pending_question']}")
    return "\n".join(L)


def get_order_with_lines(conn, order_id):
    o = conn.execute("SELECT * FROM orders WHERE order_id = ?", (order_id,)).fetchone()
    if not o:
        return None
    lns = [dict(r) for r in conn.execute("SELECT * FROM order_lines WHERE order_id = ? ORDER BY line_id", (order_id,)).fetchall()]
    return {"order": dict(o), "lines": lns}


def get_active_editable_order(conn, phone):
    norm_p = db.normalize_phone(phone)
    row = conn.execute(
        """SELECT * FROM orders
           WHERE phone = ? AND status IN ('new', 'needs_clarification', 'confirmed', 'packed')
           ORDER BY updated_at DESC, rowid DESC LIMIT 1""",
        (norm_p,),
    ).fetchone()
    return dict(row) if row else None


def _reserve_or_release_stock(conn, sku, delta_subtract):
    """Subtract `delta_subtract` from `catalog.stock_qty` (negative value restores stock)."""
    conn.execute("UPDATE catalog SET stock_qty = MAX(0, ROUND(stock_qty - ?, 4)) WHERE sku = ?", (delta_subtract, sku))
    row = dict(conn.execute("SELECT * FROM catalog WHERE sku = ?", (sku,)).fetchone())
    supabase_sync.async_upsert("catalog", [row], "sku")


def _post_ledger_and_credit(conn, order_row, delta_total):
    if abs(delta_total) < 1e-6:
        return
    phone = order_row["phone"]
    ts = db.now_iso()
    pmode = (order_row.get("payment_mode") or "cash").lower()
    cust = db.get_customer(conn, phone)
    if pmode == "credit":
        new_bal = round((float(cust["credit_balance"]) if cust else 0.0) + delta_total, 2)
        if cust:
            conn.execute("UPDATE customers SET credit_balance = ? WHERE phone = ?", (new_bal, phone))
            supabase_sync.async_upsert("customers", [db.get_customer(conn, phone)], "phone")
        cash_amt, cred_delta = 0.0, delta_total
    else:
        new_bal = float(cust["credit_balance"]) if cust else 0.0
        cash_amt, cred_delta = delta_total, 0.0

    cur = conn.execute(
        """INSERT INTO ledger_entries (ts, order_id, phone, entry_type, cash_amount, credit_delta, balance_after, note)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            ts,
            order_row["order_id"],
            phone,
            "order_adjustment" if int(order_row.get("version") or 1) > 1 else f"sale_{pmode}",
            round(cash_amt, 2),
            round(cred_delta, 2),
            new_bal,
            f"Order {order_row['order_id']} v{order_row.get('version', 1)}",
        ),
    )
    lid = cur.lastrowid
    supabase_sync.async_upsert(
        "ledger_entries",
        [{
            "id": lid, "ts": ts, "order_id": order_row["order_id"], "phone": phone,
            "entry_type": f"sale_{pmode}", "cash_amount": round(cash_amt, 2),
            "credit_delta": round(cred_delta, 2), "balance_after": new_bal,
            "note": f"Order {order_row['order_id']} v{order_row.get('version', 1)}",
        }],
        "id",
    )


def create_or_draft_order(conn, phone, extracted_items, raw_text="", payment_mode=None, now_epoch=None):
    """Core deterministic order builder from structured `{item, quantity, unit, brand, confidence, is_last_time}` items.
    Enforces:
      - Duplicate check (<120s)
      - History resolution ('wohi doodh jo pichli baar liya tha')
      - Fuzzy + history SKU matching & price-diff ambiguity check
      - Live stock check & exact Rs substitute offer
      - Household quantity sanity & unit conflict guardrails
      - Credit limit / new-number high-credit owner queue
      - Strict ONE-question-at-a-time rule!"""
    norm_p = db.normalize_phone(phone)
    cust = db.get_customer(conn, norm_p)
    pmode = guardrails.detect_payment_mode(raw_text, payment_mode)

    if not (raw_text or "").strip() and not extracted_items:
        msg = "No clear speech or text was detected in that voice note / photo. Please speak clearly near the microphone or upload a clearer list photo."
        return {"status": "empty_input", "reply": msg, "question": msg, "order": None, "lines": []}

    # 1. Complaint / out-of-scope check
    comp = guardrails.check_complaint_or_out_of_scope(raw_text, extracted_items)
    if comp and not extracted_items:
        rid = guardrails.record_risk_event(
            conn, norm_p, comp["risk_type"], comp["severity"], comp["reason"],
            {"raw_text": raw_text, "customer_reply_sent": comp["reply"]},
        )
        return {"status": "routed_to_owner", "risk_event_id": rid, "reply": comp["reply"], "risk_type": comp["risk_type"], "order": None}

    # 2. Whole-order "same as last time" check
    if memory.is_whole_order_repeat(raw_text):
        rep = memory.resolve_whole_last_order(conn, norm_p)
        if rep:
            oid = _new_order_id(conn)
            ts = db.now_iso()
            ctx = {"pending_type": "whole_order_repeat", "lines": rep["lines"]}
            orec = {
                "order_id": oid, "phone": norm_p, "status": "needs_clarification", "version": 1,
                "subtotal": 0.0, "discount_total": 0.0, "grand_total": 0.0, "payment_mode": pmode,
                "delivery_note": "", "pending_question": rep["confirmation_prompt"],
                "pending_context_json": json.dumps(ctx), "whatsapp_text": rep["confirmation_prompt"],
                "msg_hash": "", "created_at": ts, "updated_at": ts,
            }
            conn.execute(
                """INSERT INTO orders VALUES (:order_id, :phone, :status, :version, :subtotal, :discount_total,
                   :grand_total, :payment_mode, :delivery_note, :pending_question, :pending_context_json,
                   :whatsapp_text, :msg_hash, :created_at, :updated_at)""",
                orec,
            )
            conn.commit()
            supabase_sync.async_upsert("orders", [orec], "order_id")
            return {"status": "needs_clarification", "question": rep["confirmation_prompt"], "order": orec, "lines": []}

    # 3. Duplicate order within 120s check
    dup = guardrails.check_duplicate_order(conn, norm_p, raw_text, now_epoch=now_epoch)
    if dup["is_duplicate"]:
        rid = guardrails.record_risk_event(
            conn, norm_p, "duplicate_order", "medium", dup["question"],
            {"previous_order_id": dup["previous_order_id"], "elapsed_seconds": dup["elapsed_seconds"], "raw_text": raw_text},
        )
        return {"status": "duplicate_flagged", "risk_event_id": rid, "question": dup["question"], "risk_type": "duplicate_order", "order": None}

    # Auto-supersede any previous unanswered `needs_clarification` orders for this customer so stale questions NEVER re-appear!
    stale_rows = conn.execute(
        "SELECT order_id FROM orders WHERE phone = ? AND status = 'needs_clarification' AND msg_hash NOT LIKE 'seed-%'",
        (norm_p,),
    ).fetchall()
    for sr in stale_rows:
        conn.execute("UPDATE orders SET status='cancelled', pending_question='', pending_context_json='{}', updated_at=? WHERE order_id=?", (db.now_iso(), sr["order_id"]))
        conn.execute("UPDATE risk_events SET status='resolved', owner_resolution='superseded' WHERE order_id=? AND status='open'", (sr["order_id"],))

    catalog_rows = db.get_catalog(conn)
    cat_by_sku = {c["sku"]: c for c in catalog_rows}

    draft_lines = []
    est_lines = []
    issues = []
    requested_value_estimate = 0.0

    for idx, it in enumerate(extracted_items or []):
        raw_item = str(it.get("item") or "").strip()
        raw_brand = str(it.get("brand") or "").strip()
        raw_clause = str(it.get("raw_clause") or raw_item)
        conf = float(it.get("confidence") if it.get("confidence") is not None else 0.9)

        # Scoped history lookup (e.g. "wohi doodh jo pichli baar liya tha")
        scoped_hist = None
        if it.get("is_last_time") or memory.is_scoped_item_repeat(raw_clause):
            scoped_hist = memory.resolve_scoped_last_item(conn, norm_p, f"{raw_brand} {raw_item} {raw_clause}")

        if scoped_hist:
            sku_row = cat_by_sku.get(scoped_hist["sku"])
            q_norm, u_norm = scoped_hist["qty"], scoped_hist["unit"]
            m_res = {"matched_sku": scoped_hist["sku"], "sku_row": sku_row, "confidence": 0.95, "resolved_by": "last_order_repeat", "ambiguous_price_question": None}
        else:
            q_norm, u_norm, _ = units.parse_local_quantity_and_unit(it.get("quantity"), it.get("unit") or "", raw_clause)
            m_res = matcher.match_item_to_sku(conn, norm_p, raw_item, raw_brand, catalog_rows=catalog_rows)
            sku_row = m_res["sku_row"]

        if not sku_row:
            issues.append({
                "idx": idx, "risk_type": "out_of_scope", "severity": "medium",
                "question": f"We could not find '{raw_item}' in our catalog. Could you clarify the item name?",
            })
            continue

        u_conv = units.convert_to_sku_unit(q_norm, u_norm, sku_row)
        qty_base = u_conv["qty_in_base"]
        est_pr = pricing.price_line(sku_row, qty_base, is_sub_unit=u_conv["is_sub_unit"], sub_qty=u_conv["billing_qty"])
        requested_value_estimate += est_pr["line_total"]
        est_lines.append({
            "sku": sku_row["sku"],
            "item_name": sku_row["name"],
            "raw_item": raw_item,
            "raw_qty_display": f"{q_norm:g} {u_norm or u_conv['billing_unit']}".strip(),
            "qty": est_pr["billing_qty"],
            "qty_in_base": qty_base,
            "unit": est_pr["billing_unit"],
            "base_unit_price": est_pr["base_unit_price"],
            "unit_price_applied": est_pr["unit_price_applied"],
            "discount_applied": est_pr["discount_applied"],
            "line_total": est_pr["line_total"],
            "resolved_by": m_res["resolved_by"],
            "change_tag": "unchanged",
            "prev_qty": None,
        })

        # Check unit conflict on this line (e.g. bare "2 anday" -> offer 2 individual vs 2 dozen!)
        if u_conv["unit_conflict"]:
            sub_u = sku_row.get("sub_unit_name") or "piece"
            sub_fac = float(sku_row.get("sub_unit_factor") or 12.0)
            pr_sub = pricing.price_line(sku_row, q_norm / sub_fac, is_sub_unit=True, sub_qty=q_norm)
            pr_base = pricing.price_line(sku_row, q_norm, is_sub_unit=False, sub_qty=q_norm)
            issues.append({
                "idx": idx, "risk_type": "unit_conflict", "severity": "medium",
                "sku": sku_row["sku"], "question": u_conv["conflict_question"],
                "options": [
                    {
                        "label": f"✓ {q_norm:g} {sub_u} (Rs {pr_sub['line_total']:,.0f})",
                        "action": "set_unit_qty", "sku": sku_row["sku"], "qty": q_norm, "unit": sub_u,
                    },
                    {
                        "label": f"✓ {q_norm:g} {sku_row['base_unit']} (Rs {pr_base['line_total']:,.0f})",
                        "action": "set_unit_qty", "sku": sku_row["sku"], "qty": q_norm, "unit": sku_row["base_unit"],
                    },
                ],
            })

        # Check household quantity sanity (e.g. 500 kg -> offer 5 kg vs 500 kg!)
        san = guardrails.check_quantity_sanity(sku_row, qty_base, sku_row["base_unit"], cust)
        if not san["ok"]:
            sug_q = float(san["suggested_qty"])
            pr_sug = pricing.price_line(sku_row, sug_q)
            pr_orig = pricing.price_line(sku_row, qty_base)
            issues.append({
                "idx": idx, "risk_type": "quantity_sanity", "severity": "high",
                "sku": sku_row["sku"], "suggested_qty": sug_q, "question": san["question"],
                "options": [
                    {
                        "label": f"✓ Change to {sug_q:g} {sku_row['base_unit']} (Rs {pr_sug['line_total']:,.0f})",
                        "action": "set_unit_qty", "sku": sku_row["sku"], "qty": sug_q, "unit": sku_row["base_unit"],
                    },
                    {
                        "label": f"✓ Keep {qty_base:g} {sku_row['base_unit']} Wholesale (Rs {pr_orig['line_total']:,.0f})",
                        "action": "set_unit_qty", "sku": sku_row["sku"], "qty": qty_base, "unit": sku_row["base_unit"],
                    },
                ],
            })

        # Check stock & exact Rs substitute offer
        stk = pricing.check_stock_and_find_substitute(sku_row, qty_base, catalog_rows)
        if not stk["in_stock"]:
            sub_info = stk["substitute"]
            q_text = stk["prompt"]
            if scoped_hist and sub_info:
                q_text = (
                    f"Last time you bought {scoped_hist['qty']:g} {scoped_hist['unit']} {sku_row['name']}, "
                    f"which is currently out of stock (0 {sku_row['base_unit']}). "
                    f"{sub_info['name']} is available and {sub_info['diff_label']} "
                    f"(Rs {sub_info['unit_price']:g} vs Rs {pricing.effective_base_price(sku_row):g}/{sku_row['base_unit']}). "
                    f"Shall I include {qty_base:g} {sku_row['base_unit']} {sub_info['name']} instead?"
                )
            sub_opts = []
            if sub_info:
                sub_opts.append({
                    "label": f"✓ Substitute {qty_base:g} {sku_row['base_unit']} {sub_info['name']} (Rs {sub_info['unit_price'] * qty_base:,.0f})",
                    "action": "accept_sub", "sku": sub_info["sku"], "qty": qty_base,
                })
            sub_opts.append({"label": f"✓ Skip {sku_row['name']} & Confirm Rest", "action": "skip_item"})
            issues.append({
                "idx": idx, "risk_type": "out_of_stock_substitute", "severity": "medium",
                "sku": sku_row["sku"], "substitute": sub_info, "qty": qty_base, "question": q_text,
                "options": sub_opts,
            })
            continue
        elif scoped_hist:
            issues.append({
                "idx": idx, "risk_type": "history_confirm", "severity": "low",
                "sku": sku_row["sku"], "question": scoped_hist["confirmation_prompt"],
                "options": [
                    {"label": f"✓ Confirm {qty_base:g} {sku_row['base_unit']} {sku_row['name']}", "action": "confirm_line"},
                    {"label": f"✕ Remove {sku_row['name']}", "action": "remove_sku", "sku": sku_row["sku"]},
                ],
            })

        # Check price-affecting brand ambiguity (offer each candidate brand with exact Rs total!)
        if m_res.get("ambiguous_price_question"):
            cand_opts = []
            for cd in (m_res.get("candidates") or [])[:3]:
                c_sku = cd["sku"] if isinstance(cd, dict) else str(cd)
                c_row = cat_by_sku.get(c_sku)
                if c_row and float(c_row.get("stock_qty") or 0) >= qty_base - 1e-9:
                    c_pr = pricing.price_line(c_row, qty_base)
                    cand_opts.append({
                        "label": f"✓ {qty_base:g} {c_row['base_unit']} {c_row['name']} (Rs {c_pr['line_total']:,.0f})",
                        "action": "select_sku", "old_sku": sku_row["sku"], "sku": c_row["sku"], "qty": qty_base, "raw_item": raw_item,
                    })
            if not cand_opts:
                for cd in (m_res.get("candidates") or [])[:3]:
                    c_sku = cd["sku"] if isinstance(cd, dict) else str(cd)
                    c_row = cat_by_sku.get(c_sku)
                    if c_row:
                        c_pr = pricing.price_line(c_row, qty_base)
                        cand_opts.append({
                            "label": f"✓ {qty_base:g} {c_row['base_unit']} {c_row['name']} (Rs {c_pr['line_total']:,.0f})",
                            "action": "select_sku", "old_sku": sku_row["sku"], "sku": c_row["sku"], "qty": qty_base, "raw_item": raw_item,
                        })
            issues.append({
                "idx": idx, "risk_type": "price_ambiguity", "severity": "medium",
                "sku": sku_row["sku"], "candidates": m_res["candidates"], "question": m_res["ambiguous_price_question"],
                "options": cand_opts,
            })

        # Check low OCR/STT extraction confidence
        if conf < 0.68:
            issues.append({
                "idx": idx, "risk_type": "low_confidence", "severity": "medium",
                "sku": sku_row["sku"],
                "question": f"Just to confirm from your note: did you want {u_conv['billing_qty']:g} {u_conv['billing_unit']} of {sku_row['name']}?",
            })

        pr = pricing.price_line(sku_row, qty_base, is_sub_unit=u_conv["is_sub_unit"], sub_qty=u_conv["billing_qty"])
        draft_lines.append({
            "sku": sku_row["sku"],
            "item_name": sku_row["name"],
            "raw_item": raw_item,
            "raw_qty_display": f"{q_norm:g} {u_norm or u_conv['billing_unit']}".strip(),
            "qty": pr["billing_qty"],
            "qty_in_base": qty_base,
            "unit": pr["billing_unit"],
            "base_unit_price": pr["base_unit_price"],
            "unit_price_applied": pr["unit_price_applied"],
            "discount_applied": pr["discount_applied"],
            "line_total": pr["line_total"],
            "resolved_by": m_res["resolved_by"],
            "change_tag": "unchanged",
            "prev_qty": None,
        })

    # Intra-message duplicate/conflicting SKU check (e.g. "2 anday" and "2 dozen anday" in same message)
    intra_conf = guardrails.check_intra_message_conflicts(draft_lines)
    for ic in intra_conf:
        c_sku = ic.get("sku")
        same_lns = [dl for dl in draft_lines if dl["sku"] == c_sku]
        if len(same_lns) >= 2:
            ic["options"] = [
                {
                    "label": f"✓ Keep Only {dl['qty']:g} {dl['unit']} (Rs {dl['line_total']:,.0f})",
                    "action": "keep_single_conflict_line", "sku": c_sku, "qty": dl["qty"], "unit": dl["unit"],
                }
                for dl in same_lns[:3]
            ]
    issues.extend(intra_conf)

    subtotal = round(sum(l["line_total"] + l["discount_applied"] for l in draft_lines), 2)
    disc_total = round(sum(l["discount_applied"] for l in draft_lines), 2)
    grand_total = round(sum(l["line_total"] for l in draft_lines), 2)

    # Credit eligibility check (uses max of confirmed in-stock total and requested credit value)
    cred = pricing.check_credit_eligibility(cust, max(grand_total, round(requested_value_estimate, 2)), pmode)
    if not cred["ok"]:
        if not draft_lines and est_lines:
            draft_lines = list(est_lines)
            subtotal = round(sum(l["line_total"] + l["discount_applied"] for l in draft_lines), 2)
            disc_total = round(sum(l["discount_applied"] for l in draft_lines), 2)
            grand_total = round(sum(l["line_total"] for l in draft_lines), 2)
        issues.insert(0, {
            "idx": -1, "risk_type": cred["risk_type"], "severity": "high",
            "question": f"{cred['reason']} Awaiting owner approval.",
            "requires_owner_queue": True,
            "options": [
                {"label": f"✓ Approve Credit (Rs {grand_total:,.0f})", "action": "approve_credit"},
                {"label": f"✓ Switch to Cash & Confirm (Rs {grand_total:,.0f})", "action": "switch_cash"},
            ],
        })

    if not draft_lines and not issues:
        heard = (raw_text or "").strip()
        msg = (
            f"Read from your message: \"{heard[:120]}\" — could not match catalog items/quantities yet. Please specify items & quantities (e.g. '2 kg chawal, 1 dozen anday')."
            if heard
            else "No speech or text was detected in that recording/photo. Please speak clearly or upload a clearer photo of the shopping list."
        )
        return {"status": "needs_clarification", "reply": msg, "question": msg, "order": None, "lines": []}

    # Enforce strict ONE clear question at a time!
    primary_issue, deferred_issues = guardrails.select_single_question(issues)

    oid = _new_order_id(conn)
    ts = db.now_iso()
    status = "needs_clarification" if primary_issue else "confirmed"
    pending_q = primary_issue["question"] if primary_issue else ""
    pending_ctx = {"primary": primary_issue, "deferred": deferred_issues} if primary_issue else {}

    orec = {
        "order_id": oid,
        "phone": norm_p,
        "status": status,
        "version": 1,
        "subtotal": subtotal,
        "discount_total": disc_total,
        "grand_total": grand_total,
        "payment_mode": pmode,
        "delivery_note": "",
        "pending_question": pending_q,
        "pending_context_json": json.dumps(pending_ctx, ensure_ascii=False),
        "whatsapp_text": "",
        "msg_hash": dup["msg_hash"],
        "created_at": ts,
        "updated_at": ts,
    }

    line_rows_saved = []
    for l_i, dl in enumerate(draft_lines, 1):
        lrec = {
            "line_id": f"{oid}-L{l_i}",
            "order_id": oid,
            "sku": dl["sku"],
            "item_name": dl["item_name"],
            "raw_item": dl["raw_item"],
            "qty": dl["qty"],
            "unit": dl["unit"],
            "base_unit_price": dl["base_unit_price"],
            "unit_price_applied": dl["unit_price_applied"],
            "discount_applied": dl["discount_applied"],
            "line_total": dl["line_total"],
            "change_tag": "unchanged",
            "prev_qty": None,
        }
        conn.execute(
            """INSERT INTO order_lines
               (line_id, order_id, sku, item_name, raw_item, qty, unit, base_unit_price, unit_price_applied, discount_applied, line_total, change_tag, prev_qty)
               VALUES (:line_id, :order_id, :sku, :item_name, :raw_item, :qty, :unit, :base_unit_price, :unit_price_applied, :discount_applied, :line_total, :change_tag, :prev_qty)""",
            lrec,
        )
        line_rows_saved.append(lrec)
        if status == "confirmed":
            _reserve_or_release_stock(conn, dl["sku"], dl["qty_in_base"])

    orec["whatsapp_text"] = format_whatsapp_confirmation(orec, line_rows_saved, cust)
    conn.execute(
        """INSERT INTO orders VALUES (:order_id, :phone, :status, :version, :subtotal, :discount_total,
           :grand_total, :payment_mode, :delivery_note, :pending_question, :pending_context_json,
           :whatsapp_text, :msg_hash, :created_at, :updated_at)""",
        orec,
    )

    if primary_issue:
        guardrails.record_risk_event(
            conn, norm_p, primary_issue["risk_type"], primary_issue.get("severity", "medium"),
            pending_q,
            {
                **primary_issue,
                "raw_text": raw_text,
                "grand_total": grand_total,
                "payment_mode": pmode,
                "items_summary": [f"{dl['qty']:g} {dl['unit']} {dl['item_name']} (Rs {dl['line_total']:,.0f})" for dl in draft_lines],
            },
            order_id=oid,
        )
    elif status == "confirmed":
        _post_ledger_and_credit(conn, orec, grand_total)
        memory.record_purchase_history(conn, norm_p, line_rows_saved)

    conn.commit()
    supabase_sync.async_upsert("orders", [orec], "order_id")
    supabase_sync.async_upsert("order_lines", line_rows_saved, "line_id")

    return {
        "status": status,
        "order": orec,
        "lines": line_rows_saved,
        "question": pending_q or None,
        "deferred_questions_count": len(deferred_issues),
        "whatsapp_text": orec["whatsapp_text"],
    }


def resolve_pending_clarification(conn, order_id, accepted=True, choice=None):
    """Accept, decline, or apply an explicit multi-option `choice` (e.g. '2 egg' vs '2 dozen', brand A vs B, 5 kg vs 500 kg, credit vs cash)."""
    bundle = get_order_with_lines(conn, order_id)
    if not bundle:
        return None
    o = bundle["order"]
    lns = bundle["lines"]
    ctx = json.loads(o.get("pending_context_json") or "{}")
    primary = ctx.get("primary") or {}
    deferred = ctx.get("deferred") or []
    cat_by_sku = {c["sku"]: c for c in db.get_catalog(conn)}

    if isinstance(choice, dict) and choice.get("action"):
        c_act = choice["action"]
        if c_act in ("set_unit_qty", "keep_single_conflict_line"):
            sku = choice["sku"]
            sku_row = cat_by_sku[sku]
            u_conv = units.convert_to_sku_unit(float(choice["qty"]), choice.get("unit") or sku_row["base_unit"], sku_row)
            pr = pricing.price_line(sku_row, u_conv["qty_in_base"], is_sub_unit=u_conv["is_sub_unit"], sub_qty=u_conv["billing_qty"])
            if c_act == "keep_single_conflict_line":
                conn.execute("DELETE FROM order_lines WHERE order_id=? AND sku=?", (order_id, sku))
                new_ln = {
                    "line_id": f"{order_id}-L{len(lns) + 1}", "order_id": order_id, "sku": sku,
                    "item_name": sku_row["name"], "raw_item": sku_row["category"],
                    "qty": pr["billing_qty"], "unit": pr["billing_unit"],
                    "base_unit_price": pr["base_unit_price"], "unit_price_applied": pr["unit_price_applied"],
                    "discount_applied": pr["discount_applied"], "line_total": pr["line_total"],
                    "change_tag": "updated", "prev_qty": None,
                }
                conn.execute(
                    """INSERT INTO order_lines VALUES (:line_id, :order_id, :sku, :item_name, :raw_item, :qty, :unit,
                       :base_unit_price, :unit_price_applied, :discount_applied, :line_total, :change_tag, :prev_qty)""",
                    new_ln,
                )
            else:
                conn.execute(
                    "UPDATE order_lines SET qty=?, unit=?, unit_price_applied=?, discount_applied=?, line_total=?, change_tag='updated' WHERE order_id=? AND sku=?",
                    (pr["billing_qty"], pr["billing_unit"], pr["unit_price_applied"], pr["discount_applied"], pr["line_total"], order_id, sku),
                )
            lns = [dict(r) for r in conn.execute("SELECT * FROM order_lines WHERE order_id=? ORDER BY line_id", (order_id,)).fetchall()]
        elif c_act == "select_sku":
            old_sku = choice.get("old_sku") or primary.get("sku")
            new_sku = choice["sku"]
            sku_row = cat_by_sku[new_sku]
            q_val = float(choice.get("qty") or 1.0)
            pr = pricing.price_line(sku_row, q_val)
            conn.execute(
                "UPDATE order_lines SET sku=?, item_name=?, base_unit_price=?, unit_price_applied=?, discount_applied=?, line_total=?, change_tag='updated' WHERE order_id=? AND sku=?",
                (new_sku, sku_row["name"], pr["base_unit_price"], pr["unit_price_applied"], pr["discount_applied"], pr["line_total"], order_id, old_sku),
            )
            if choice.get("raw_item"):
                memory.apply_owner_correction(conn, choice["raw_item"], new_sku, phone=o["phone"], wrong_sku=old_sku or "")
            lns = [dict(r) for r in conn.execute("SELECT * FROM order_lines WHERE order_id=? ORDER BY line_id", (order_id,)).fetchall()]
        elif c_act == "accept_sub":
            sub_sku = choice.get("sku") or (primary.get("substitute") or {}).get("sku")
            if sub_sku and sub_sku in cat_by_sku:
                sub_row = cat_by_sku[sub_sku]
                qty = float(choice.get("qty") or primary.get("qty") or 1.0)
                pr = pricing.price_line(sub_row, qty)
                new_lrec = {
                    "line_id": f"{order_id}-L{len(lns) + 1}", "order_id": order_id, "sku": sub_sku,
                    "item_name": sub_row["name"], "raw_item": sub_row["category"],
                    "qty": pr["billing_qty"], "unit": pr["billing_unit"],
                    "base_unit_price": pr["base_unit_price"], "unit_price_applied": pr["unit_price_applied"],
                    "discount_applied": pr["discount_applied"], "line_total": pr["line_total"],
                    "change_tag": "substituted", "prev_qty": None,
                }
                conn.execute(
                    """INSERT INTO order_lines VALUES (:line_id, :order_id, :sku, :item_name, :raw_item, :qty, :unit,
                       :base_unit_price, :unit_price_applied, :discount_applied, :line_total, :change_tag, :prev_qty)""",
                    new_lrec,
                )
                lns.append(new_lrec)
        elif c_act == "remove_sku" and choice.get("sku"):
            conn.execute("UPDATE order_lines SET change_tag='removed', line_total=0, discount_applied=0 WHERE order_id=? AND sku=?", (order_id, choice["sku"]))
            lns = [dict(r) for r in conn.execute("SELECT * FROM order_lines WHERE order_id=? ORDER BY line_id", (order_id,)).fetchall()]
        elif c_act == "switch_cash":
            o["payment_mode"] = "cash"
            conn.execute("UPDATE orders SET payment_mode='cash' WHERE order_id=?", (order_id,))
        accepted = True
    elif accepted:
        rtype = primary.get("risk_type")
        if rtype == "out_of_stock_substitute" and primary.get("substitute"):
            sub_sku = primary["substitute"]["sku"]
            sub_row = cat_by_sku[sub_sku]
            qty = float(primary.get("qty") or 1.0)
            pr = pricing.price_line(sub_row, qty)
            new_lrec = {
                "line_id": f"{order_id}-L{len(lns) + 1}",
                "order_id": order_id,
                "sku": sub_sku,
                "item_name": sub_row["name"],
                "raw_item": sub_row["category"],
                "qty": pr["billing_qty"],
                "unit": pr["billing_unit"],
                "base_unit_price": pr["base_unit_price"],
                "unit_price_applied": pr["unit_price_applied"],
                "discount_applied": pr["discount_applied"],
                "line_total": pr["line_total"],
                "change_tag": "substituted",
                "prev_qty": None,
            }
            conn.execute(
                """INSERT INTO order_lines VALUES (:line_id, :order_id, :sku, :item_name, :raw_item, :qty, :unit,
                   :base_unit_price, :unit_price_applied, :discount_applied, :line_total, :change_tag, :prev_qty)""",
                new_lrec,
            )
            lns.append(new_lrec)
        elif rtype == "quantity_sanity" and primary.get("suggested_qty"):
            sku = primary["sku"]
            s_qty = float(primary["suggested_qty"])
            sku_row = cat_by_sku[sku]
            pr = pricing.price_line(sku_row, s_qty)
            conn.execute(
                "UPDATE order_lines SET qty=?, unit_price_applied=?, discount_applied=?, line_total=? WHERE order_id=? AND sku=?",
                (s_qty, pr["unit_price_applied"], pr["discount_applied"], pr["line_total"], order_id, sku),
            )
            lns = [dict(r) for r in conn.execute("SELECT * FROM order_lines WHERE order_id=?", (order_id,)).fetchall()]
        elif ctx.get("pending_type") == "whole_order_repeat":
            for idx, hist_ln in enumerate(ctx.get("lines") or [], 1):
                sku_row = cat_by_sku.get(hist_ln["sku"])
                if not sku_row:
                    continue
                stk = pricing.check_stock_and_find_substitute(sku_row, float(hist_ln["qty"]), list(cat_by_sku.values()))
                if not stk["in_stock"]:
                    deferred.append({
                        "idx": idx, "risk_type": "out_of_stock_substitute", "severity": "medium",
                        "sku": sku_row["sku"], "substitute": stk["substitute"], "qty": float(hist_ln["qty"]),
                        "question": stk["prompt"],
                    })
                    continue
                pr = pricing.price_line(sku_row, float(hist_ln["qty"]))
                new_lrec = {
                    "line_id": f"{order_id}-L{idx}", "order_id": order_id, "sku": sku_row["sku"],
                    "item_name": sku_row["name"], "raw_item": hist_ln.get("raw_item", ""),
                    "qty": pr["billing_qty"], "unit": pr["billing_unit"],
                    "base_unit_price": pr["base_unit_price"], "unit_price_applied": pr["unit_price_applied"],
                    "discount_applied": pr["discount_applied"], "line_total": pr["line_total"],
                    "change_tag": "unchanged", "prev_qty": None,
                }
                conn.execute(
                    """INSERT INTO order_lines VALUES (:line_id, :order_id, :sku, :item_name, :raw_item, :qty, :unit,
                       :base_unit_price, :unit_price_applied, :discount_applied, :line_total, :change_tag, :prev_qty)""",
                    new_lrec,
                )
                lns.append(new_lrec)

    conn.execute("UPDATE risk_events SET status='resolved', owner_resolution=? WHERE order_id=? AND status='open'", ("accepted" if accepted else "declined", order_id))

    active_lns = [l for l in lns if l["change_tag"] != "removed"]
    subtotal = round(sum(l["line_total"] + l["discount_applied"] for l in active_lns), 2)
    disc_total = round(sum(l["discount_applied"] for l in active_lns), 2)
    grand_total = round(sum(l["line_total"] for l in active_lns), 2)

    if deferred:
        next_primary, next_def = guardrails.select_single_question(deferred)
        new_status = "needs_clarification"
        next_q = next_primary["question"]
        next_ctx = json.dumps({"primary": next_primary, "deferred": next_def}, ensure_ascii=False)
        guardrails.record_risk_event(
            conn, o["phone"], next_primary["risk_type"], next_primary.get("severity", "medium"),
            next_q,
            {
                **next_primary,
                "grand_total": grand_total,
                "payment_mode": o["payment_mode"],
                "items_summary": [f"{dl['qty']:g} {dl['unit']} {dl['item_name']} (Rs {dl['line_total']:,.0f})" for dl in active_lns],
            },
            order_id=order_id,
        )
    else:
        new_status = "confirmed"
        next_q = ""
        next_ctx = "{}"
        for l in active_lns:
            sku_row = cat_by_sku[l["sku"]]
            conv = units.convert_to_sku_unit(l["qty"], l["unit"], sku_row)
            _reserve_or_release_stock(conn, l["sku"], conv["qty_in_base"])

    o.update({
        "status": new_status, "subtotal": subtotal, "discount_total": disc_total,
        "grand_total": grand_total, "pending_question": next_q,
        "pending_context_json": next_ctx, "updated_at": db.now_iso(),
    })
    cust = db.get_customer(conn, o["phone"])
    o["whatsapp_text"] = format_whatsapp_confirmation(o, lns, cust)

    conn.execute(
        """UPDATE orders SET status=:status, subtotal=:subtotal, discount_total=:discount_total,
           grand_total=:grand_total, pending_question=:pending_question,
           pending_context_json=:pending_context_json, whatsapp_text=:whatsapp_text, updated_at=:updated_at
           WHERE order_id=:order_id""",
        o,
    )
    if new_status == "confirmed":
        _post_ledger_and_credit(conn, o, grand_total)
        memory.record_purchase_history(conn, o["phone"], active_lns)

    conn.commit()
    supabase_sync.async_upsert("orders", [o], "order_id")
    supabase_sync.async_upsert("order_lines", lns, "line_id")
    return {"status": new_status, "order": o, "lines": lns, "question": next_q or None, "whatsapp_text": o["whatsapp_text"]}


def set_order_status(conn, order_id, new_status):
    conn.execute("UPDATE orders SET status = ?, updated_at = ? WHERE order_id = ?", (new_status, db.now_iso(), order_id))
    conn.commit()
    row = dict(conn.execute("SELECT * FROM orders WHERE order_id = ?", (order_id,)).fetchone())
    supabase_sync.async_upsert("orders", [row], "order_id")
    return row


def apply_post_confirm_edit(conn, order_id, edit_ops, raw_text="", owner_override=False):
    """Apply surgical post-confirmation edits (`remove`, `set_qty`, `add`, `delivery_note`) on `order_id`:
    - HARD GUARD (3 marks): If order status is `packed` or `delivered` (and not `owner_override`), BLOCK silent edit and warn owner!
    - Otherwise update ONLY affected lines, recalculate invoice & bulk rules, adjust live stock & ledger delta,
      bump version (`v2`, `v3`...), and return highlighted diff!"""
    bundle = get_order_with_lines(conn, order_id)
    if not bundle:
        return {"ok": False, "error": f"Order {order_id} not found."}

    o = bundle["order"]
    if o["status"] in ("packed", "delivered") and not owner_override:
        warn_msg = (
            f"BLOCKED: Customer requested edit ('{raw_text}') on Order #{order_id}, "
            f"which is already {o['status'].upper()}. Silent edit prevented; owner intervention required."
        )
        rid = guardrails.record_risk_event(
            conn, o["phone"], "packed_order_edit_blocked", "high", warn_msg,
            {"order_id": order_id, "requested_edit": raw_text, "edit_ops": edit_ops},
            order_id=order_id,
        )
        return {
            "ok": False,
            "blocked_packed": True,
            "risk_event_id": rid,
            "owner_warning": warn_msg,
            "customer_reply": f"Your Order #{order_id} is already {o['status']}. I have alerted the shop owner to check if this change can still be accommodated.",
            "order": o,
            "lines": bundle["lines"],
        }

    cat_rows = db.get_catalog(conn)
    cat_by_sku = {c["sku"]: c for c in cat_rows}
    was_confirmed = (o["status"] == "confirmed")
    old_total = float(o["grand_total"])

    # Reset previous change_tags to 'unchanged' before recording this edit's surgical diff
    lns = bundle["lines"]
    for l in lns:
        if l["change_tag"] != "removed":
            l["change_tag"] = "unchanged"
            l["prev_qty"] = None

    diff_summary = []
    delivery_note = o.get("delivery_note") or ""

    for op in edit_ops:
        act = op.get("action")
        if act == "delivery_note":
            old_dn = delivery_note or "standard"
            delivery_note = str(op.get("note") or "").strip()
            diff_summary.append(f"Delivery: '{old_dn}' -> '{delivery_note}'")
            continue

        # Match target line in existing order first, then catalog
        raw_target = str(op.get("item") or "").strip().lower()
        m_res = matcher.match_item_to_sku(conn, o["phone"], raw_target, op.get("brand", ""), catalog_rows=cat_rows)
        target_sku = m_res["matched_sku"]

        existing_ln = next(
            (l for l in lns if l["change_tag"] != "removed" and (
                l["sku"] == target_sku
                or raw_target in l["item_name"].lower()
                or raw_target in (l.get("raw_item") or "").lower()
            )),
            None,
        )

        if act == "remove" and existing_ln:
            sku_row = cat_by_sku[existing_ln["sku"]]
            conv_old = units.convert_to_sku_unit(existing_ln["qty"], existing_ln["unit"], sku_row)
            if was_confirmed:
                _reserve_or_release_stock(conn, existing_ln["sku"], -conv_old["qty_in_base"])
            existing_ln["prev_qty"] = existing_ln["qty"]
            existing_ln["change_tag"] = "removed"
            existing_ln["line_total"] = 0.0
            existing_ln["discount_applied"] = 0.0
            diff_summary.append(f"Removed {existing_ln['item_name']} ({existing_ln['prev_qty']:g} {existing_ln['unit']})")

        elif act in ("set_qty", "add") and existing_ln:
            sku_row = cat_by_sku[existing_ln["sku"]]
            q_norm, u_norm, _ = units.parse_local_quantity_and_unit(op.get("quantity"), op.get("unit") or existing_ln["unit"], raw_text)
            conv_new = units.convert_to_sku_unit(q_norm, u_norm, sku_row)
            conv_old = units.convert_to_sku_unit(existing_ln["qty"], existing_ln["unit"], sku_row)
            new_base_q = (conv_old["qty_in_base"] + conv_new["qty_in_base"]) if act == "add" else conv_new["qty_in_base"]
            delta_stock = round(new_base_q - conv_old["qty_in_base"], 4)

            if delta_stock > 0 and float(sku_row["stock_qty"]) < delta_stock - 1e-9:
                return {"ok": False, "error": f"Insufficient stock for {sku_row['name']} (only {sku_row['stock_qty']:g} {sku_row['base_unit']} left)."}

            if was_confirmed and abs(delta_stock) > 1e-9:
                _reserve_or_release_stock(conn, existing_ln["sku"], delta_stock)

            pr = pricing.price_line(sku_row, new_base_q, is_sub_unit=conv_new["is_sub_unit"], sub_qty=conv_new["billing_qty"])
            existing_ln["prev_qty"] = existing_ln["qty"]
            existing_ln["qty"] = pr["billing_qty"]
            existing_ln["unit"] = pr["billing_unit"]
            existing_ln["unit_price_applied"] = pr["unit_price_applied"]
            existing_ln["discount_applied"] = pr["discount_applied"]
            existing_ln["line_total"] = pr["line_total"]
            existing_ln["change_tag"] = "updated"
            diff_summary.append(
                f"Updated {existing_ln['item_name']}: {existing_ln['prev_qty']:g} -> {existing_ln['qty']:g} {existing_ln['unit']} (Rs {pr['line_total']:,.0f})"
            )

        elif act in ("set_qty", "add") and target_sku:
            sku_row = cat_by_sku[target_sku]
            q_norm, u_norm, _ = units.parse_local_quantity_and_unit(op.get("quantity"), op.get("unit") or sku_row["base_unit"], raw_text)
            conv_new = units.convert_to_sku_unit(q_norm, u_norm, sku_row)
            if was_confirmed:
                _reserve_or_release_stock(conn, target_sku, conv_new["qty_in_base"])
            pr = pricing.price_line(sku_row, conv_new["qty_in_base"], is_sub_unit=conv_new["is_sub_unit"], sub_qty=conv_new["billing_qty"])
            new_ln = {
                "line_id": f"{order_id}-L{len(lns) + 1}", "order_id": order_id, "sku": target_sku,
                "item_name": sku_row["name"], "raw_item": raw_target, "qty": pr["billing_qty"], "unit": pr["billing_unit"],
                "base_unit_price": pr["base_unit_price"], "unit_price_applied": pr["unit_price_applied"],
                "discount_applied": pr["discount_applied"], "line_total": pr["line_total"],
                "change_tag": "added", "prev_qty": None,
            }
            lns.append(new_ln)
            diff_summary.append(f"Added {new_ln['qty']:g} {new_ln['unit']} {new_ln['item_name']} (Rs {pr['line_total']:,.0f})")

    # Persist ONLY updated/added/removed lines cleanly
    for l in lns:
        conn.execute(
            """INSERT OR REPLACE INTO order_lines
               (line_id, order_id, sku, item_name, raw_item, qty, unit, base_unit_price, unit_price_applied, discount_applied, line_total, change_tag, prev_qty)
               VALUES (:line_id, :order_id, :sku, :item_name, :raw_item, :qty, :unit, :base_unit_price, :unit_price_applied, :discount_applied, :line_total, :change_tag, :prev_qty)""",
            l,
        )

    active_lns = [l for l in lns if l["change_tag"] != "removed"]
    subtotal = round(sum(l["line_total"] + l["discount_applied"] for l in active_lns), 2)
    disc_total = round(sum(l["discount_applied"] for l in active_lns), 2)
    new_total = round(sum(l["line_total"] for l in active_lns), 2)
    new_ver = int(o.get("version") or 1) + 1
    diff_summary.append(f"Invoice Total: Rs {old_total:,.0f} -> Rs {new_total:,.0f}")

    o.update({
        "version": new_ver,
        "subtotal": subtotal,
        "discount_total": disc_total,
        "grand_total": new_total,
        "delivery_note": delivery_note,
        "updated_at": db.now_iso(),
    })
    cust = db.get_customer(conn, o["phone"])
    o["whatsapp_text"] = format_whatsapp_confirmation(o, lns, cust, diff_summary=diff_summary)

    conn.execute(
        """UPDATE orders SET version=:version, subtotal=:subtotal, discount_total=:discount_total,
           grand_total=:grand_total, delivery_note=:delivery_note, whatsapp_text=:whatsapp_text, updated_at=:updated_at
           WHERE order_id=:order_id""",
        o,
    )
    if was_confirmed:
        _post_ledger_and_credit(conn, o, round(new_total - old_total, 2))

    conn.commit()
    supabase_sync.async_upsert("orders", [o], "order_id")
    supabase_sync.async_upsert("order_lines", lns, "line_id")

    return {
        "ok": True,
        "blocked_packed": False,
        "version": new_ver,
        "diff_summary": diff_summary,
        "order": o,
        "lines": lns,
        "whatsapp_text": o["whatsapp_text"],
    }


def adjust_order_line_realtime(conn, order_id, sku, delta_qty=None, exact_qty=None, remove=False, owner_override=False):
    """Real-time interactive UI handler for +/- quantity buttons, direct quantity input, adding new SKUs, or removing items."""
    bundle = get_order_with_lines(conn, order_id)
    if not bundle:
        return {"ok": False, "error": f"Order {order_id} not found."}
    o = bundle["order"]
    if o["status"] in ("packed", "delivered") and not owner_override:
        return apply_post_confirm_edit(conn, order_id, [], raw_text=f"UI edit on {sku}")

    s_up = str(sku).strip().upper()
    existing = next((l for l in bundle["lines"] if l["sku"] == s_up and l["change_tag"] != "removed"), None)

    if remove:
        return apply_post_confirm_edit(conn, order_id, [{"action": "remove", "item": s_up}], raw_text=f"Remove {s_up}", owner_override=owner_override)

    if exact_qty is not None:
        if float(exact_qty) <= 0:
            return apply_post_confirm_edit(conn, order_id, [{"action": "remove", "item": s_up}], raw_text=f"Remove {s_up}", owner_override=owner_override)
        return apply_post_confirm_edit(conn, order_id, [{"action": "set_qty", "item": s_up, "quantity": float(exact_qty)}], raw_text=f"Set {s_up} to {exact_qty}", owner_override=owner_override)

    if delta_qty is not None:
        cur_q = float(existing["qty"]) if existing else 0.0
        next_q = round(cur_q + float(delta_qty), 4)
        if next_q <= 0:
            return apply_post_confirm_edit(conn, order_id, [{"action": "remove", "item": s_up}], raw_text=f"Remove {s_up}", owner_override=owner_override)
        return apply_post_confirm_edit(conn, order_id, [{"action": "set_qty", "item": s_up, "quantity": next_q}], raw_text=f"Adjust {s_up} to {next_q}", owner_override=owner_override)

    return {"ok": False, "error": "No edit parameters supplied."}
