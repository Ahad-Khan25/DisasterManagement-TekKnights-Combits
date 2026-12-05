"""Four Required Round 2 Exports + Full Owner Dashboard State Serializer:
1. Downloadable Bilingual (English + Urdu) PDF Invoice (with highlighted v2 diffs & bulk discounts).
2. WhatsApp Confirmation Text.
3. Live Updated Stock Sheet (CSV & JSON).
4. Daily Sales & Credit Ledger Export (CSV & JSON)."""
import csv, io, json
from PIL import Image, ImageDraw, ImageFont
from src.core import pdf_export
from src.shop import db, orders, pricing, supabase_sync, whatsapp_dispatch


def _load_font(size, bold=False):
    candidates = (
        [
            "segoeuib.ttf", "arialbd.ttf", "tahomabd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
        ]
        if bold
        else [
            "segoeui.ttf", "arial.ttf", "tahoma.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
        ]
    )
    for fn in candidates:
        try:
            return ImageFont.truetype(fn, size)
        except Exception:
            continue
    try:
        return ImageFont.load_default(size=size)
    except Exception:
        return ImageFont.load_default()


def generate_invoice_pdf_bytes(conn, order_id, lang="bilingual"):
    """Generate an executive-grade commercial %PDF-1.4 invoice supporting English ('en'), Urdu ('ur'), or Bilingual ('bilingual')
    with full store header, 2-column Bill-To & Khata summary, 7-column itemized table, highlighted v2 diffs, bulk savings, and audit footer."""
    bundle = orders.get_order_with_lines(conn, order_id)
    if not bundle:
        return pdf_export.build_plan_pdf_bytes(f"Order {order_id} not found.", title="Invoice Not Found")

    o = bundle["order"]
    lns = bundle["lines"]
    cat_by_sku = {c["sku"]: c for c in db.get_catalog(conn)}
    cust = db.get_customer(conn, o["phone"]) or {
        "name": o["phone"], "segment": "walk-in / mobile", "credit_balance": 0.0, "credit_limit": 0.0,
    }
    ver = int(o.get("version") or 1)
    is_bi = (lang != "en")

    width = 1360
    height = max(1850, 980 + max(1, len(lns)) * 66)
    img = Image.new("RGB", (width, height), (244, 247, 250))
    draw = ImageDraw.Draw(img)

    f_brand = _load_font(36, bold=True)
    f_inv_no = _load_font(28, bold=True)
    f_sub = _load_font(19, bold=False)
    f_sec = _load_font(18, bold=True)
    f_h = _load_font(21, bold=True)
    f_b = _load_font(19, bold=False)
    f_sm = _load_font(16, bold=False)
    f_tot = _load_font(25, bold=True)

    # Outer crisp white invoice sheet
    draw.rectangle([28, 28, width - 28, height - 28], fill=(255, 255, 255), outline=(210, 222, 218), width=2)

    # 1. Deep Emerald Commercial Header Banner
    draw.rectangle([28, 28, width - 28, 200], fill=(6, 35, 26))
    draw.rectangle([28, 192, width - 28, 200], fill=(16, 185, 129))
    brand_txt = "KIRYANA DESK · WHOLESALE & RETAIL TAX INVOICE"
    draw.text((64, 54), brand_txt, fill=(255, 255, 255), font=f_brand)
    sub_hdr = (
        "Verified Order Operations · Deterministic Pricing & Khata Ledger  |  تصدیق شدہ تجارتی بل"
        if is_bi else
        "Verified Order Operations · Deterministic Pricing, Live Stock & Audited Khata Ledger"
    )
    draw.text((64, 104), sub_hdr, fill=(167, 243, 208), font=f_sub)
    draw.text(
        (64, 142),
        f"Issued (UTC): {o['updated_at']}    |    Created: {o['created_at']}    |    Channel: WhatsApp Verified",
        fill=(209, 250, 229),
        font=f_sm,
    )

    # Right-aligned Invoice Badge inside Header
    inv_badge = f"INVOICE #{o['order_id']}" + (f"  [v{ver} UPDATED]" if ver > 1 else "  [v1 ORIGINAL]")
    draw.rounded_rectangle([width - 430, 50, width - 60, 168], radius=12, fill=(15, 107, 74), outline=(110, 231, 183), width=2)
    draw.text((width - 405, 66), inv_badge, fill=(255, 255, 255), font=f_inv_no)
    st_lbl = f"STATUS: {o['status'].upper()}   |   PAY: {o['payment_mode'].upper()}"
    draw.text((width - 405, 118), st_lbl, fill=(254, 243, 199) if o["status"] == "needs_clarification" else (209, 250, 229), font=f_sec)

    # 2. Two-Column Metadata Cards: BILL TO (Left) & KHATA / PAYMENT SUMMARY (Right)
    y_meta = 228
    # Left Card: Customer & Delivery Details
    draw.rounded_rectangle([60, y_meta, 685, y_meta + 195], radius=10, fill=(248, 251, 250), outline=(205, 222, 215), width=2)
    draw.text((84, y_meta + 18), "BILL TO (CUSTOMER DETAILS)" + ("  /  گاہک کی تفصیل" if is_bi else ""), fill=(15, 107, 74), font=f_sec)
    draw.line([84, y_meta + 46, 660, y_meta + 46], fill=(220, 232, 228), width=1)
    draw.text((84, y_meta + 58), f"Customer Name :  {cust.get('name') or o['phone']}", fill=(15, 26, 42), font=f_h)
    draw.text((84, y_meta + 92), f"WhatsApp Phone:  {o['phone']}", fill=(55, 70, 85), font=f_b)
    draw.text((84, y_meta + 124), f"Account Type  :  {str(cust.get('segment') or 'household').title()} Account", fill=(55, 70, 85), font=f_b)
    dn_txt = o.get("delivery_note") or "Standard Store Dispatch / Counter Pickup"
    draw.text((84, y_meta + 156), f"Delivery Note :  {dn_txt[:46]}", fill=(15, 107, 74), font=f_sm)

    # Right Card: Khata & Credit Standing
    draw.rounded_rectangle([715, y_meta, width - 60, y_meta + 195], radius=10, fill=(248, 251, 250), outline=(205, 222, 215), width=2)
    draw.text((739, y_meta + 18), "PAYMENT & KHATA LEDGER" + ("  /  کھاتہ اور ادائیگی" if is_bi else ""), fill=(15, 107, 74), font=f_sec)
    draw.line([739, y_meta + 46, width - 84, y_meta + 46], fill=(220, 232, 228), width=1)

    cur_bal = float(cust.get("credit_balance") or 0.0)
    cred_lim = float(cust.get("credit_limit") or 0.0)
    is_conf_cred = o["payment_mode"] == "credit" and o["status"] in ("confirmed", "packed", "delivered")
    prev_bal = max(0.0, cur_bal - float(o["grand_total"])) if is_conf_cred else cur_bal
    avail_cred = max(0.0, cred_lim - cur_bal)

    draw.text((739, y_meta + 58), f"Payment Method   :  {o['payment_mode'].upper()} ({'Posted to Khata' if o['payment_mode']=='credit' else 'Cash Settlement'})", fill=(15, 26, 42), font=f_b)
    draw.text((739, y_meta + 92), f"Previous Balance :  Rs {prev_bal:,.0f}   |   Closing Khata: Rs {cur_bal:,.0f}", fill=(55, 70, 85), font=f_b)
    draw.text((739, y_meta + 124), f"Credit Limit     :  Rs {cred_lim:,.0f}   |   Available Limit: Rs {avail_cred:,.0f}", fill=(55, 70, 85), font=f_b)
    draw.text((739, y_meta + 156), f"Audit Reference  :  {(o.get('msg_hash') or o['order_id'])[:18].upper()}", fill=(100, 116, 139), font=f_sm)

    # 3. 7-Column Detailed Line-Item Table
    y = y_meta + 225
    draw.rectangle([60, y, width - 60, y + 54], fill=(15, 107, 74))
    cols = [
        (78, "#"),
        (125, "SKU"),
        (255, "Item Description & Brand" + (" / تفصیل" if is_bi else "")),
        (690, "Qty & Unit"),
        (850, "Retail Rate"),
        (1005, "Applied / Bulk"),
        (1170, "Line Total"),
    ]
    for cx, ctitle in cols:
        draw.text((cx, y + 15), ctitle, fill=(255, 255, 255), font=f_sec)
    y += 56

    active_count = 0
    if not lns:
        draw.rectangle([60, y, width - 60, y + 64], fill=(254, 249, 235), outline=(225, 233, 232), width=1)
        q_note = o.get("pending_question") or "Awaiting item confirmation."
        draw.text((84, y + 20), f"Pending Clarification: {q_note[:105]}", fill=(180, 83, 9), font=f_b)
        y += 66
    else:
        for idx, ln in enumerate(lns, 1):
            tag = ln.get("change_tag") or "unchanged"
            if tag != "removed":
                active_count += 1
            zebra = (250, 252, 251) if idx % 2 == 0 else (255, 255, 255)
            row_bg = (
                (254, 242, 242) if tag == "removed"
                else ((254, 249, 195) if tag in ("updated", "added", "substituted") and ver > 1 else zebra)
            )
            draw.rectangle([60, y, width - 60, y + 60], fill=row_bg, outline=(226, 234, 231), width=1)
            txt_col = (185, 28, 28) if tag == "removed" else (15, 26, 42)

            cat_item = cat_by_sku.get(ln["sku"]) or {}
            brand_str = f" [{cat_item['brand']}]" if cat_item.get("brand") else ""
            desc_str = f"{ln['item_name']}{brand_str}"
            if tag != "unchanged":
                desc_str += f"  ({tag.upper()})"

            qty_lbl = f"{ln['prev_qty'] or ln['qty']:g} {ln['unit']}" if tag == "removed" else f"{ln['qty']:g} {ln['unit']}"
            if tag == "updated" and ln.get("prev_qty") is not None:
                qty_lbl += f" (was {ln['prev_qty']:g})"

            base_rate = float(ln.get("base_unit_price") or ln["unit_price_applied"])
            app_rate = float(ln["unit_price_applied"])
            disc_amt = float(ln.get("discount_applied") or 0.0)
            rate_lbl = f"Rs {app_rate:,.0f}" + (f" (-Rs {disc_amt:,.0f})" if disc_amt > 0 else "")

            draw.text((78, y + 18), str(idx), fill=txt_col, font=f_b)
            draw.text((125, y + 18), str(ln["sku"]), fill=(15, 107, 74) if tag != "removed" else txt_col, font=f_sec)
            draw.text((255, y + 18), desc_str[:42], fill=txt_col, font=f_b)
            draw.text((690, y + 18), qty_lbl, fill=txt_col, font=f_b)
            draw.text((850, y + 18), f"Rs {base_rate:,.0f}/{ln['unit']}", fill=(90, 105, 120), font=f_sm)
            draw.text((1005, y + 18), rate_lbl, fill=(15, 107, 74) if disc_amt > 0 else txt_col, font=f_b)
            draw.text((1170, y + 18), "REMOVED" if tag == "removed" else f"Rs {float(ln['line_total']):,.0f}", fill=txt_col, font=f_h)
            y += 60

    # Optional Pending Question Callout Banner
    if o.get("pending_question"):
        y += 14
        draw.rounded_rectangle([60, y, width - 60, y + 60], radius=8, fill=(255, 251, 235), outline=(217, 119, 6), width=2)
        draw.text((84, y + 18), f"PENDING CLARIFICATION: {o['pending_question'][:108]}", fill=(180, 83, 9), font=f_sec)
        y += 64

    # 4. Left Notes + Right Totals Summary Card
    y += 26
    draw.rounded_rectangle([60, y, 710, y + 205], radius=10, fill=(248, 251, 250), outline=(215, 228, 223), width=1)
    draw.text((84, y + 18), "INVOICE NOTES & VERIFICATION", fill=(15, 107, 74), font=f_sec)
    draw.text((84, y + 54), f"• Active Line Items : {active_count} item(s)   |   Invoice Version: v{ver}", fill=(55, 70, 85), font=f_b)
    draw.text((84, y + 88), "• Pricing Engine    : 100% Deterministic Python Math (0 LLM calls on totals)", fill=(55, 70, 85), font=f_sm)
    draw.text((84, y + 118), "• Bulk Discounts    : Auto-applied when line qty meets wholesale tier threshold", fill=(55, 70, 85), font=f_sm)
    draw.text((84, y + 154), "Authorized Store Stamp / Signature: ___________________________", fill=(90, 105, 120), font=f_sm)

    draw.rounded_rectangle([740, y, width - 60, y + 205], radius=10, fill=(255, 255, 255), outline=(15, 107, 74), width=3)
    draw.text((768, y + 20), "Gross Subtotal" + (" / ذیلی کل" if is_bi else ""), fill=(55, 70, 85), font=f_b)
    draw.text((1145, y + 20), f"Rs {float(o['subtotal']):,.0f}", fill=(15, 26, 42), font=f_h)

    draw.text((768, y + 62), "Bulk Tier Savings" + (" / رعایت" if is_bi else ""), fill=(15, 107, 74), font=f_b)
    draw.text((1145, y + 62), f"- Rs {float(o['discount_total']):,.0f}", fill=(15, 107, 74), font=f_h)

    draw.line([764, y + 106, width - 84, y + 106], fill=(205, 222, 215), width=2)
    draw.rectangle([743, y + 114, width - 63, y + 202], fill=(236, 253, 245))
    draw.text((768, y + 140), "NET PAYABLE" + (" / کل قابل ادا" if is_bi else ""), fill=(6, 35, 26), font=f_tot)
    draw.text((1125, y + 140), f"Rs {float(o['grand_total']):,.0f}", fill=(15, 107, 74), font=f_tot)

    y_end = y + 245
    draw.text(
        (60, y_end - 22),
        "Thank you for your business! Computer-generated commercial invoice from Kiryana Desk Order Operations.",
        fill=(110, 125, 140),
        font=f_sm,
    )

    buf = io.BytesIO()
    final_img = img.crop((0, 0, width, min(height, y_end + 18)))
    final_img.save(buf, format="PDF", resolution=165.0)
    return buf.getvalue()


def export_stock_csv(conn):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["SKU", "Item Name", "Category", "Brand", "Base Unit", "Unit Price (Rs)", "Daily Override (Rs)", "Bulk Min Qty", "Bulk Price (Rs)", "Live Stock Qty", "Low Stock Threshold", "Stock Alert"])
    for c in db.get_catalog(conn):
        st_q = float(c["stock_qty"])
        thr = float(c["low_stock_threshold"])
        alert = "OUT_OF_STOCK" if st_q <= 0 else ("LOW_STOCK" if st_q <= thr else "OK")
        w.writerow([
            c["sku"], c["name"], c["category"], c.get("brand") or "", c["base_unit"],
            c["unit_price"], c.get("daily_price_override") or "",
            c.get("bulk_min_qty") or "", c.get("bulk_unit_price") or "",
            st_q, thr, alert,
        ])
    return buf.getvalue()


def export_ledger_csv(conn):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["=== DAILY SALES & CREDIT LEDGER ==="])
    summary = get_daily_summary(conn)
    w.writerow(["Total Confirmed/Packed/Delivered Orders", summary["active_orders_count"]])
    w.writerow(["Gross Sales (Rs)", summary["gross_sales"]])
    w.writerow(["Cash Sales (Rs)", summary["cash_sales"]])
    w.writerow(["Credit Sales (Rs)", summary["credit_sales"]])
    w.writerow(["Bulk Discounts Given (Rs)", summary["discounts_given"]])
    w.writerow([])
    w.writerow(["=== CUSTOMER CREDIT BALANCES ==="])
    w.writerow(["Phone", "Customer Name", "Segment", "Credit Limit (Rs)", "Current Credit Balance (Rs)", "Available Credit (Rs)"])
    for r in conn.execute("SELECT * FROM customers ORDER BY name").fetchall():
        lim = float(r["credit_limit"])
        bal = float(r["credit_balance"])
        w.writerow([r["phone"], r["name"], r["segment"], lim, bal, round(lim - bal, 2)])
    w.writerow([])
    w.writerow(["=== LEDGER TRANSACTIONS ==="])
    w.writerow(["ID", "Timestamp", "Order ID", "Customer Phone", "Entry Type", "Cash Amount (Rs)", "Credit Delta (Rs)", "Customer Balance After (Rs)", "Note"])
    for lr in conn.execute("SELECT * FROM ledger_entries ORDER BY id ASC").fetchall():
        w.writerow([lr["id"], lr["ts"], lr["order_id"], lr["phone"], lr["entry_type"], lr["cash_amount"], lr["credit_delta"], lr["balance_after"], lr["note"]])
    return buf.getvalue()


def get_daily_summary(conn):
    rows = conn.execute(
        "SELECT status, payment_mode, grand_total, discount_total FROM orders WHERE status IN ('confirmed', 'packed', 'delivered') AND msg_hash NOT LIKE 'seed-%'"
    ).fetchall()
    gross = round(sum(float(r["grand_total"]) for r in rows), 2)
    cash = round(sum(float(r["grand_total"]) for r in rows if r["payment_mode"] == "cash"), 2)
    credit = round(sum(float(r["grand_total"]) for r in rows if r["payment_mode"] == "credit"), 2)
    disc = round(sum(float(r["discount_total"]) for r in rows), 2)
    open_q = conn.execute("SELECT COUNT(*) AS c FROM risk_events WHERE status = 'open'").fetchone()["c"]
    return {
        "active_orders_count": len(rows),
        "gross_sales": gross,
        "cash_sales": cash,
        "credit_sales": credit,
        "discounts_given": disc,
        "open_decisions_count": int(open_q),
    }


def build_dashboard_state(conn):
    cat = db.get_catalog(conn)
    low_stock = [
        {
            "sku": c["sku"],
            "name": c["name"],
            "stock_qty": c["stock_qty"],
            "base_unit": c["base_unit"],
            "threshold": c["low_stock_threshold"],
            "severity": "OUT_OF_STOCK" if float(c["stock_qty"]) <= 0 else "LOW_STOCK",
        }
        for c in cat if float(c["stock_qty"]) <= float(c["low_stock_threshold"])
    ]

    cust_map = {r["phone"]: dict(r) for r in conn.execute("SELECT * FROM customers ORDER BY name").fetchall()}

    ord_rows = conn.execute("SELECT * FROM orders WHERE msg_hash NOT LIKE 'seed-%' ORDER BY updated_at DESC, rowid DESC").fetchall()
    all_orders = []
    board = {"new": [], "needs_clarification": [], "confirmed": [], "packed": [], "delivered": []}
    for r in ord_rows:
        od = dict(r)
        od["customer_name"] = (cust_map.get(od["phone"]) or {}).get("name") or od["phone"]
        od["lines"] = [
            dict(lr) for lr in conn.execute("SELECT * FROM order_lines WHERE order_id = ? ORDER BY line_id", (od["order_id"],)).fetchall()
        ]
        all_orders.append(od)
        if od["status"] in board:
            board[od["status"]].append(od)

    hist_rows = conn.execute(
        "SELECT * FROM orders WHERE status IN ('confirmed', 'packed', 'delivered') ORDER BY updated_at DESC, rowid DESC LIMIT 20"
    ).fetchall()
    past_orders = []
    for hr in hist_rows:
        hd = dict(hr)
        hd["customer_name"] = (cust_map.get(hd["phone"]) or {}).get("name") or hd["phone"]
        hd["lines"] = [
            dict(lr) for lr in conn.execute("SELECT * FROM order_lines WHERE order_id = ? AND change_tag != 'removed' ORDER BY line_id", (hd["order_id"],)).fetchall()
        ]
        if hd["lines"]:
            past_orders.append(hd)

    prefs = [dict(pr) for pr in conn.execute("SELECT * FROM customer_preferences ORDER BY order_count DESC").fetchall()]

    ord_by_id = {o["order_id"]: o for o in all_orders}
    decisions = []
    for rr in conn.execute("SELECT * FROM risk_events WHERE status = 'open' ORDER BY id DESC").fetchall():
        d = dict(rr)
        d["customer_name"] = (cust_map.get(d["phone"]) or {}).get("name") or d["phone"]
        det = json.loads(d.get("details_json") or "{}")
        d["details"] = det
        linked_ord = ord_by_id.get(d.get("order_id") or "")
        d["raw_text"] = det.get("raw_text") or det.get("requested_edit") or ""
        d["grand_total"] = linked_ord["grand_total"] if linked_ord else det.get("grand_total")
        d["payment_mode"] = linked_ord["payment_mode"] if linked_ord else det.get("payment_mode")
        if linked_ord and linked_ord.get("lines"):
            d["items_summary"] = [
                f"{ln['qty']:g} {ln['unit']} {ln['item_name']} (Rs {float(ln['line_total']):,.0f})"
                for ln in linked_ord["lines"] if ln.get("change_tag") != "removed"
            ]
        else:
            d["items_summary"] = det.get("items_summary") or []
        d["options"] = det.get("options") or []
        d["summary"] = d.get("question_asked") or d.get("risk_type") or ""
        decisions.append(d)

    traces = []
    for tr in conn.execute("SELECT * FROM trace_logs ORDER BY id DESC LIMIT 50").fetchall():
        td = dict(tr)
        td["extracted"] = json.loads(td.get("extracted_json") or "[]")
        td["steps"] = json.loads(td.get("steps_json") or "[]")
        td["risk_flags"] = json.loads(td.get("risk_flags_json") or "[]")
        traces.append(td)

    ledger = [dict(lr) for lr in conn.execute("SELECT * FROM ledger_entries ORDER BY id DESC LIMIT 100").fetchall()]
    corrections = [dict(cr) for cr in conn.execute("SELECT * FROM owner_corrections ORDER BY id DESC LIMIT 30").fetchall()]
    wa_dir = [dict(wr) for wr in conn.execute("SELECT * FROM whatsapp_directory ORDER BY role, name").fetchall()]
    wa_outbox = [dict(ob) for ob in conn.execute("SELECT * FROM whatsapp_outbox ORDER BY id DESC LIMIT 40").fetchall()]

    return {
        "summary": get_daily_summary(conn),
        "board": board,
        "orders": all_orders,
        "past_orders": past_orders,
        "customer_preferences": prefs,
        "low_stock_alerts": low_stock,
        "decision_queue": decisions,
        "catalog": cat,
        "customers": list(cust_map.values()),
        "whatsapp_directory": wa_dir,
        "whatsapp_outbox": wa_outbox,
        "whatsapp_gateway": whatsapp_dispatch.get_gateway_status(),
        "ledger": ledger,
        "corrections": corrections,
        "traces": traces,
        "memory_sync": supabase_sync.sync_status(),
    }
