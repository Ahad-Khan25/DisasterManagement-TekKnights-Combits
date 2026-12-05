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
        ["segoeuib.ttf", "arialbd.ttf", "tahomabd.ttf"]
        if bold
        else ["segoeui.ttf", "arial.ttf", "tahoma.ttf"]
    )
    for fn in candidates:
        try:
            return ImageFont.truetype(fn, size)
        except Exception:
            continue
    return ImageFont.load_default()


def generate_invoice_pdf_bytes(conn, order_id, lang="bilingual"):
    """Generate a valid %PDF-1.4 invoice supporting English ('en'), Urdu ('ur'), or Bilingual ('bilingual')
    with highlighted v2 line diffs, bulk discounts, and customer credit balance."""
    bundle = orders.get_order_with_lines(conn, order_id)
    if not bundle:
        return pdf_export.build_plan_pdf_bytes(f"Order {order_id} not found.", title="Invoice Not Found")

    o = bundle["order"]
    lns = bundle["lines"]
    cust = db.get_customer(conn, o["phone"]) or {"name": o["phone"], "credit_balance": 0.0, "credit_limit": 0.0}
    ver = int(o.get("version") or 1)

    # Render crisp 165-DPI page via Pillow so both English AND Urdu Unicode glyphs render cleanly in valid PDF 1.4
    width = 1240
    height = max(1650, 760 + len(lns) * 68)
    img = Image.new("RGB", (width, height), (248, 250, 249))
    draw = ImageDraw.Draw(img)

    f_title = _load_font(34, bold=True)
    f_sub = _load_font(21, bold=False)
    f_h = _load_font(22, bold=True)
    f_b = _load_font(20, bold=False)
    f_sm = _load_font(18, bold=False)

    # Emerald header banner (#04724D)
    draw.rectangle([40, 40, width - 40, 175], fill=(4, 114, 77))
    title_str = (
        f"KIRYANA & WHOLESALE INVOICE  |  بل / رسید  #{o['order_id']}" + (f" (v{ver} UPDATED)" if ver > 1 else "")
        if lang != "en"
        else f"KIRYANA & WHOLESALE STORE — INVOICE #{o['order_id']}" + (f" (v{ver} UPDATED)" if ver > 1 else "")
    )
    draw.text((70, 65), title_str, fill=(255, 255, 255), font=f_title)
    draw.text(
        (70, 120),
        f"Date: {o['updated_at']}   |   Status: {o['status'].upper()}   |   Payment: {o['payment_mode'].upper()}",
        fill=(184, 219, 217),
        font=f_sub,
    )

    # Customer & Credit Summary Card
    draw.rectangle([40, 200, width - 40, 330], fill=(255, 255, 255), outline=(195, 212, 210), width=2)
    draw.text((70, 220), f"Customer / گاہک : {cust.get('name', o['phone'])} ({o['phone']})", fill=(15, 25, 30), font=f_h)
    draw.text(
        (70, 260),
        f"Credit Balance / کھاتہ بقایا : Rs {float(cust.get('credit_balance') or 0):,.0f}   |   Credit Limit / حد : Rs {float(cust.get('credit_limit') or 0):,.0f}",
        fill=(70, 90, 100),
        font=f_b,
    )
    if o.get("delivery_note"):
        draw.text((70, 294), f"Delivery Note: {o['delivery_note']}", fill=(4, 114, 77), font=f_sm)

    # Table Header
    y = 360
    draw.rectangle([40, y, width - 40, y + 52], fill=(230, 242, 240))
    headers = [
        (65, "SKU"),
        (195, "Item / تفصیل"),
        (640, "Qty / مقدار"),
        (800, "Rate / نرخ"),
        (950, "Status"),
        (1080, "Total / کل"),
    ]
    for x_pos, h_txt in headers:
        draw.text((x_pos, y + 13), h_txt, fill=(10, 45, 32), font=f_h)
    y += 58

    for ln in lns:
        tag = ln.get("change_tag") or "unchanged"
        row_bg = (
            (253, 236, 236) if tag == "removed"
            else ((254, 247, 218) if tag in ("updated", "added", "substituted") and ver > 1 else (255, 255, 255))
        )
        draw.rectangle([40, y, width - 40, y + 58], fill=row_bg, outline=(225, 233, 232), width=1)
        txt_col = (165, 50, 40) if tag == "removed" else (18, 28, 34)

        qty_lbl = f"{ln['prev_qty'] or ln['qty']:g} {ln['unit']}" if tag == "removed" else f"{ln['qty']:g} {ln['unit']}"
        if tag == "updated" and ln.get("prev_qty") is not None:
            qty_lbl += f" (was {ln['prev_qty']:g})"

        draw.text((65, y + 16), str(ln["sku"]), fill=txt_col, font=f_b)
        draw.text((195, y + 16), str(ln["item_name"])[:34], fill=txt_col, font=f_b)
        draw.text((640, y + 16), qty_lbl, fill=txt_col, font=f_b)
        draw.text((800, y + 16), f"Rs {ln['unit_price_applied']:g}", fill=txt_col, font=f_b)
        draw.text((950, y + 16), tag.upper(), fill=(4, 114, 77) if tag != "removed" else txt_col, font=f_sm)
        draw.text((1080, y + 16), "REMOVED" if tag == "removed" else f"Rs {ln['line_total']:,.0f}", fill=txt_col, font=f_h)
        y += 60

    # Totals Footer Box
    y += 24
    draw.rectangle([640, y, width - 40, y + 175], fill=(255, 255, 255), outline=(4, 114, 77), width=2)
    draw.text((670, y + 20), f"Subtotal / ذیلی کل : Rs {o['subtotal']:,.0f}", fill=(40, 55, 62), font=f_b)
    draw.text((670, y + 60), f"Bulk Discount / رعایت : -Rs {o['discount_total']:,.0f}", fill=(4, 114, 77), font=f_b)
    draw.line([665, y + 102, width - 65, y + 102], fill=(195, 212, 210), width=2)
    draw.text(
        (670, y + 116),
        f"Grand Total / کل قابل ادا : Rs {o['grand_total']:,.0f}",
        fill=(4, 114, 77),
        font=f_h,
    )

    buf = io.BytesIO()
    img.crop((0, 0, width, min(height, y + 230))).save(buf, format="PDF", resolution=165.0)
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
