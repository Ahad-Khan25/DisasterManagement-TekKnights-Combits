"""Zero-dependency HTTP server for HackSphere Round 2 Kiryana & Wholesale Shop Operations (`python server.py`)."""
import base64, http.server, json, os, tempfile, urllib.parse
from src.core import llm
from src.shop import db, exports, memory, orders, pipeline, supabase_sync, units, whatsapp_dispatch, whatsapp_validator

STATIC_FILES = {
    "/": ("web/kiryana/index.html", "text/html; charset=utf-8"),
    "/index.html": ("web/kiryana/index.html", "text/html; charset=utf-8"),
    "/shop.html": ("web/kiryana/index.html", "text/html; charset=utf-8"),
    "/home.html": ("web/kiryana/index.html", "text/html; charset=utf-8"),
    "/css/style.css": ("web/kiryana/css/style.css", "text/css; charset=utf-8"),
    "/js/app.js": ("web/kiryana/js/app.js", "application/javascript; charset=utf-8"),
    "/i18n.js": ("web/i18n.js", "application/javascript; charset=utf-8"),
    "/fixture/sample_handwritten_list.png": ("data/fixtures/sample_handwritten_list.png", "image/png"),
    "/fixture/sample_voice_order.wav": ("data/fixtures/sample_voice_order.wav", "audio/wav"),
}


def _get_shop_conn():
    conn = db.connect()
    cnt = conn.execute("SELECT COUNT(*) AS c FROM catalog").fetchone()["c"]
    if cnt == 0 and os.path.isdir("data/seed"):
        conn.close()
        conn = db.seed_from_directory("data/seed", reset=False)
    return conn


class ShopHTTPHandler(http.server.BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json; charset=utf-8", headers=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body.encode("utf-8") if isinstance(body, str) else body)

    def log_message(self, fmt, *args):
        return

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        p = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if p == "/api/health":
            h = llm.health_check()
            h["memory_sync"] = supabase_sync.sync_status()
            h["whatsapp_gateway"] = whatsapp_dispatch.get_gateway_status()
            return self._send(200, json.dumps(h))

        if p == "/api/shop/whatsapp/webhook":
            challenge = (qs.get("hub.challenge") or ["ok"])[0]
            return self._send(200, challenge, "text/plain; charset=utf-8")

        if p == "/api/shop/whatsapp/config":
            return self._send(200, json.dumps(whatsapp_dispatch.get_gateway_status()))

        if p == "/api/shop/whatsapp/check":
            phone = (qs.get("phone") or [""])[0]
            role = (qs.get("role") or ["customer"])[0]
            conn = _get_shop_conn()
            try:
                return self._send(200, json.dumps(whatsapp_validator.verify_whatsapp_participant(conn, phone, expected_role=role)))
            finally:
                conn.close()

        if p == "/api/shop/state":
            conn = _get_shop_conn()
            try:
                return self._send(200, json.dumps(exports.build_dashboard_state(conn), ensure_ascii=False))
            finally:
                conn.close()

        if p == "/api/shop/fixtures":
            out = {}
            for fn in ("order_scenarios.json", "risk_batch.json"):
                fp = os.path.join("data/fixtures", fn)
                if os.path.exists(fp):
                    with open(fp, encoding="utf-8") as f:
                        out[fn.replace(".json", "")] = json.load(f)
            return self._send(200, json.dumps(out, ensure_ascii=False))

        if p == "/api/shop/export/invoice.pdf":
            oid = (qs.get("order_id") or [""])[0]
            lang = (qs.get("lang") or ["bilingual"])[0]
            conn = _get_shop_conn()
            try:
                if not oid:
                    row = conn.execute("SELECT order_id FROM orders WHERE msg_hash NOT LIKE 'seed-%' ORDER BY updated_at DESC, rowid DESC LIMIT 1").fetchone()
                    oid = row["order_id"] if row else ""
                pdf_b = exports.generate_invoice_pdf_bytes(conn, oid, lang=lang)
                return self._send(
                    200, pdf_b, "application/pdf",
                    {"Content-Disposition": f'attachment; filename="invoice_{oid or "latest"}.pdf"'},
                )
            finally:
                conn.close()

        if p == "/api/shop/export/whatsapp.txt":
            oid = (qs.get("order_id") or [""])[0]
            conn = _get_shop_conn()
            try:
                if not oid:
                    row = conn.execute("SELECT order_id FROM orders WHERE msg_hash NOT LIKE 'seed-%' ORDER BY updated_at DESC, rowid DESC LIMIT 1").fetchone()
                    oid = row["order_id"] if row else ""
                bundle = orders.get_order_with_lines(conn, oid)
                txt = (bundle["order"]["whatsapp_text"] if bundle else "No order selected.")
                return self._send(
                    200, txt, "text/plain; charset=utf-8",
                    {"Content-Disposition": f'attachment; filename="whatsapp_{oid or "order"}.txt"'},
                )
            finally:
                conn.close()

        if p == "/api/shop/export/stock.csv":
            conn = _get_shop_conn()
            try:
                return self._send(
                    200, exports.export_stock_csv(conn), "text/csv; charset=utf-8",
                    {"Content-Disposition": 'attachment; filename="live_stock_sheet.csv"'},
                )
            finally:
                conn.close()

        if p == "/api/shop/export/ledger.csv":
            conn = _get_shop_conn()
            try:
                return self._send(
                    200, exports.export_ledger_csv(conn), "text/csv; charset=utf-8",
                    {"Content-Disposition": 'attachment; filename="daily_sales_and_credit_ledger.csv"'},
                )
            finally:
                conn.close()

        if p in STATIC_FILES:
            fpath, ctype = STATIC_FILES[p]
            if os.path.exists(fpath):
                with open(fpath, "rb") as f:
                    return self._send(200, f.read(), ctype)

        return self._send(404, '{"error":"not found"}')

    def do_POST(self):
        p = self.path.split("?")[0]
        length = int(self.headers.get("Content-Length", 0))
        raw_body = self.rfile.read(length) or b"{}"
        ctype_in = (self.headers.get("Content-Type") or "").lower()
        if "application/x-www-form-urlencoded" in ctype_in:
            parsed_form = urllib.parse.parse_qs(raw_body.decode("utf-8", "ignore"))
            payload = {k: v[0] for k, v in parsed_form.items()}
        else:
            try:
                payload = json.loads(raw_body)
            except Exception:
                payload = {}

        if p == "/api/shop/whatsapp/webhook":
            # Real incoming WhatsApp webhook receiver (Meta Cloud API, Twilio WhatsApp, Green-API, Ultramsg)
            in_phone, in_name, in_text = "", "", ""
            if "entry" in payload:  # Meta Cloud API
                val = ((((payload.get("entry") or [{}])[0].get("changes") or [{}])[0]).get("value") or {})
                msg_obj = (val.get("messages") or [{}])[0]
                prof = ((val.get("contacts") or [{}])[0].get("profile") or {})
                in_phone = "+" + str(msg_obj.get("from") or "").lstrip("+")
                in_name = prof.get("name") or ""
                in_text = ((msg_obj.get("text") or {}).get("body") or "").strip()
            elif "From" in payload and "Body" in payload:  # Twilio WhatsApp
                in_phone = str(payload.get("From") or "").replace("whatsapp:", "").strip()
                in_name = str(payload.get("ProfileName") or "").strip()
                in_text = str(payload.get("Body") or "").strip()
            elif "senderData" in payload:  # Green-API
                in_phone = "+" + str((payload.get("senderData") or {}).get("sender") or "").split("@")[0].lstrip("+")
                in_name = str((payload.get("senderData") or {}).get("senderName") or "").strip()
                msg_d = payload.get("messageData") or {}
                in_text = ((msg_d.get("textMessageData") or {}).get("textMessage") or (msg_d.get("extendedTextMessageData") or {}).get("text") or "").strip()
            elif "data" in payload and isinstance(payload["data"], dict):  # Ultramsg
                in_phone = "+" + str(payload["data"].get("from") or "").split("@")[0].lstrip("+")
                in_name = str(payload["data"].get("pushname") or "").strip()
                in_text = str(payload["data"].get("body") or "").strip()
            else:
                in_phone = str(payload.get("phone") or payload.get("from") or "").strip()
                in_name = str(payload.get("name") or "").strip()
                in_text = str(payload.get("text") or payload.get("message") or "").strip()

            if in_phone and in_text:
                conn = _get_shop_conn()
                try:
                    fmt = whatsapp_validator.validate_and_normalize_whatsapp_number(in_phone)
                    if fmt["valid"] and in_name:
                        db.update_customer_realtime(conn, fmt["formatted_phone"], name=in_name)
                    res = pipeline.process_message(conn, in_phone, text=in_text, sender_role="customer")
                    if not res.get("blocked_whatsapp") and res.get("reply"):
                        oid = ((res.get("outcome") or {}).get("order") or {}).get("order_id") or ""
                        whatsapp_dispatch.send_realtime_whatsapp(conn, in_phone, res["reply"], order_id=oid)
                    return self._send(200, json.dumps({"ok": True, "result": res}, ensure_ascii=False))
                finally:
                    conn.close()
            return self._send(200, '{"ok":true}')

        if p == "/api/shop/whatsapp/config":
            st_cfg = whatsapp_dispatch.update_runtime_gateway_config(payload)
            return self._send(200, json.dumps({"ok": True, "whatsapp_gateway": st_cfg}))

        if p == "/api/shop/whatsapp/send":
            conn = _get_shop_conn()
            try:
                disp = whatsapp_dispatch.send_realtime_whatsapp(
                    conn,
                    payload.get("phone") or "",
                    payload.get("message") or "",
                    order_id=payload.get("order_id") or "",
                    role=payload.get("role") or "customer",
                )
                return self._send(200, json.dumps({"dispatch": disp, "state": exports.build_dashboard_state(conn)}, ensure_ascii=False))
            finally:
                conn.close()

        if p == "/api/shop/seed":
            if payload.get("data_b64"):
                ext = os.path.splitext(payload.get("filename") or "seed.json")[1].lower() or ".json"
                tf = tempfile.NamedTemporaryFile("wb", suffix=ext, delete=False)
                tf.write(base64.b64decode(payload["data_b64"]))
                tf.close()
                conn = _get_shop_conn() if not payload.get("reset") else db.seed_from_directory("data/seed", reset=True)
                try:
                    db.load_seed_file(conn, tf.name)
                    return self._send(200, json.dumps(exports.build_dashboard_state(conn), ensure_ascii=False))
                finally:
                    conn.close()
                    os.remove(tf.name)
            else:
                conn = db.seed_from_directory("data/seed", reset=True)
                try:
                    return self._send(200, json.dumps(exports.build_dashboard_state(conn), ensure_ascii=False))
                finally:
                    conn.close()

        if p == "/api/shop/message":
            conn = _get_shop_conn()
            try:
                phone = payload.get("phone") or ""
                role = payload.get("sender_role") or "customer"
                txt = payload.get("text")
                fname = payload.get("filename")
                fbytes = base64.b64decode(payload["data_b64"]) if payload.get("data_b64") else None
                fix_media = os.path.basename(payload.get("fixture_media") or "")
                if fix_media and not fbytes:
                    fp = os.path.join("data/fixtures", fix_media)
                    if os.path.exists(fp):
                        fname = fix_media
                        with open(fp, "rb") as mf:
                            fbytes = mf.read()
                pmode = payload.get("payment_mode")
                res = pipeline.process_message(
                    conn, phone, text=txt, filename=fname, file_bytes=fbytes, payment_mode=pmode, sender_role=role
                )
                # Automatically broadcast/dispatch the full itemized WhatsApp receipt + prompt when sender is valid
                wa_disp = None
                if not res.get("blocked_whatsapp"):
                    ord_out = (res.get("outcome") or {}).get("order")
                    oid = ord_out["order_id"] if ord_out else ""
                    full_wa_msg = (ord_out.get("whatsapp_text") if ord_out else None) or res.get("reply") or ""
                    if full_wa_msg:
                        wa_disp = whatsapp_dispatch.send_realtime_whatsapp(conn, phone, full_wa_msg, order_id=oid, role=role)
                res["whatsapp_dispatch"] = wa_disp
                return self._send(200, json.dumps({"result": res, "state": exports.build_dashboard_state(conn)}, ensure_ascii=False))
            except Exception as e:
                return self._send(200, json.dumps({"error": str(e), "state": exports.build_dashboard_state(conn)}, ensure_ascii=False))
            finally:
                conn.close()

        if p == "/api/shop/order/clarify":
            conn = _get_shop_conn()
            try:
                res = orders.resolve_pending_clarification(
                    conn,
                    payload["order_id"],
                    accepted=bool(payload.get("accepted", True)),
                    choice=payload.get("choice"),
                )
                wa_disp = None
                if res and res.get("order"):
                    msg = res.get("whatsapp_text") or res.get("question") or ""
                    if msg:
                        wa_disp = whatsapp_dispatch.send_realtime_whatsapp(conn, res["order"]["phone"], msg, order_id=res["order"]["order_id"])
                return self._send(200, json.dumps({"result": res, "whatsapp_dispatch": wa_disp, "state": exports.build_dashboard_state(conn)}, ensure_ascii=False))
            finally:
                conn.close()

        if p == "/api/shop/order/status":
            conn = _get_shop_conn()
            try:
                orders.set_order_status(conn, payload["order_id"], payload["status"])
                return self._send(200, json.dumps({"state": exports.build_dashboard_state(conn)}, ensure_ascii=False))
            finally:
                conn.close()

        if p == "/api/shop/order/edit-line":
            conn = _get_shop_conn()
            try:
                res = orders.adjust_order_line_realtime(
                    conn,
                    payload["order_id"],
                    payload["sku"],
                    delta_qty=payload.get("delta_qty"),
                    exact_qty=payload.get("exact_qty"),
                    remove=bool(payload.get("remove", False)),
                    owner_override=bool(payload.get("owner_override", False)),
                )
                return self._send(200, json.dumps({"result": res, "state": exports.build_dashboard_state(conn)}, ensure_ascii=False))
            finally:
                conn.close()

        if p == "/api/shop/decision/resolve":
            conn = _get_shop_conn()
            try:
                rid = int(payload["id"])
                act = payload.get("action")  # approve | reject | correct_sku
                ev = conn.execute("SELECT * FROM risk_events WHERE id = ?", (rid,)).fetchone()
                wa_disp = None
                if ev:
                    oid = ev["order_id"]
                    rtype = ev["risk_type"]
                    details = json.loads(ev["details_json"] or "{}")
                    if act in ("approve", "choose") and oid:
                        opt_choice = payload.get("choice")
                        if opt_choice or rtype in ("out_of_stock_substitute", "quantity_sanity", "unit_conflict", "price_ambiguity", "history_confirm", "low_confidence"):
                            c_res = orders.resolve_pending_clarification(conn, oid, accepted=True, choice=opt_choice)
                            if c_res and c_res.get("order"):
                                wa_disp = whatsapp_dispatch.send_realtime_whatsapp(
                                    conn, c_res["order"]["phone"], c_res.get("whatsapp_text") or c_res.get("question") or "", order_id=oid
                                )
                        elif rtype == "packed_order_edit_blocked":
                            e_ops = details.get("edit_ops") or []
                            if e_ops:
                                e_res = orders.apply_post_confirm_edit(
                                    conn, oid, e_ops, raw_text=details.get("requested_edit") or "", owner_override=True
                                )
                                if e_res.get("ok") and e_res.get("order"):
                                    wa_disp = whatsapp_dispatch.send_realtime_whatsapp(
                                        conn, e_res["order"]["phone"], e_res.get("whatsapp_text") or "", order_id=oid
                                    )
                        else:
                            bundle = orders.get_order_with_lines(conn, oid)
                            if bundle and bundle["order"]["status"] == "needs_clarification":
                                o = bundle["order"]
                                cat_by_sku = {c["sku"]: c for c in db.get_catalog(conn)}
                                active_lns = [ln for ln in bundle["lines"] if ln["change_tag"] != "removed"]
                                for ln in active_lns:
                                    sku_row = cat_by_sku.get(ln["sku"])
                                    if sku_row:
                                        conv = units.convert_to_sku_unit(ln["qty"], ln["unit"], sku_row)
                                        orders._reserve_or_release_stock(conn, ln["sku"], conv["qty_in_base"])
                                o["status"] = "confirmed"
                                o["pending_question"] = ""
                                o["pending_context_json"] = "{}"
                                o["updated_at"] = db.now_iso()
                                cust = db.get_customer(conn, o["phone"])
                                o["whatsapp_text"] = orders.format_whatsapp_confirmation(o, bundle["lines"], cust)
                                conn.execute(
                                    """UPDATE orders SET status='confirmed', pending_question='', pending_context_json='{}',
                                       whatsapp_text=?, updated_at=? WHERE order_id=?""",
                                    (o["whatsapp_text"], o["updated_at"], oid),
                                )
                                orders._post_ledger_and_credit(conn, o, float(o["grand_total"]))
                                memory.record_purchase_history(conn, o["phone"], active_lns)
                                wa_disp = whatsapp_dispatch.send_realtime_whatsapp(conn, o["phone"], o["whatsapp_text"], order_id=oid)
                    elif act == "reject" and oid:
                        if rtype != "packed_order_edit_blocked":
                            orders.set_order_status(conn, oid, "cancelled")
                    elif act == "correct_sku" and payload.get("corrected_sku"):
                        memory.apply_owner_correction(
                            conn,
                            raw_phrase=payload.get("raw_phrase") or "chawal",
                            corrected_sku=payload["corrected_sku"],
                            phone=ev["phone"],
                            wrong_sku=payload.get("wrong_sku") or "",
                            note="Owner 1-tap queue correction",
                        )
                    conn.execute("UPDATE risk_events SET status='resolved', owner_resolution=? WHERE id=?", (act, rid))
                    conn.commit()
                return self._send(200, json.dumps({"whatsapp_dispatch": wa_disp, "state": exports.build_dashboard_state(conn)}, ensure_ascii=False))
            finally:
                conn.close()

        if p == "/api/shop/correction":
            conn = _get_shop_conn()
            try:
                res = memory.apply_owner_correction(
                    conn,
                    raw_phrase=payload["raw_phrase"],
                    corrected_sku=payload["corrected_sku"],
                    phone=payload.get("phone") or "",
                    wrong_sku=payload.get("wrong_sku") or "",
                    note=payload.get("note") or "Owner manual correction",
                )
                return self._send(200, json.dumps({"result": res, "state": exports.build_dashboard_state(conn)}, ensure_ascii=False))
            finally:
                conn.close()

        if p == "/api/shop/catalog/add":
            conn = _get_shop_conn()
            try:
                name = str(payload.get("name") or "").strip()
                if not name:
                    return self._send(200, json.dumps({"ok": False, "error": "Item name is required.", "state": exports.build_dashboard_state(conn)}, ensure_ascii=False))
                try:
                    u_price = float(payload.get("unit_price") or 0)
                    st_qty = float(payload.get("stock_qty") if payload.get("stock_qty") not in (None, "") else 20)
                except ValueError:
                    return self._send(200, json.dumps({"ok": False, "error": "Invalid price or stock quantity.", "state": exports.build_dashboard_state(conn)}, ensure_ascii=False))
                if u_price <= 0:
                    return self._send(200, json.dumps({"ok": False, "error": "Unit price must be greater than Rs 0.", "state": exports.build_dashboard_state(conn)}, ensure_ascii=False))

                raw_sku = str(payload.get("sku") or "").strip().upper()
                existing_skus = {r["sku"] for r in conn.execute("SELECT sku FROM catalog").fetchall()}
                if not raw_sku:
                    import re as _re
                    alpha = _re.sub(r"[^A-Z]", "", name.upper())[:4] or "ITEM"
                    n_idx = 1
                    while f"{alpha}-{n_idx:02d}" in existing_skus:
                        n_idx += 1
                    raw_sku = f"{alpha}-{n_idx:02d}"

                base_unit = str(payload.get("base_unit") or "kg").strip().lower() or "kg"
                brand = str(payload.get("brand") or "").strip()
                raw_aliases = str(payload.get("aliases") or "").strip()
                alias_list = [a.strip().lower() for a in raw_aliases.split(",") if a.strip()]
                for w in name.lower().replace("(", " ").replace(")", " ").split():
                    if len(w) >= 3 and w not in alias_list and not w.isdigit():
                        alias_list.append(w)
                cat_lbl = str(payload.get("category") or (alias_list[0] if alias_list else name.split()[0])).strip().lower()

                b_min = payload.get("bulk_min_qty")
                b_price = payload.get("bulk_unit_price")
                new_item = {
                    "sku": raw_sku,
                    "name": name,
                    "category": cat_lbl,
                    "brand": brand,
                    "base_unit": base_unit,
                    "unit_price": u_price,
                    "stock_qty": max(0.0, st_qty),
                    "low_stock_threshold": float(payload.get("low_stock_threshold") or 5.0),
                    "aliases": alias_list,
                    "bulk_min_qty": float(b_min) if b_min not in (None, "", 0, "0") else None,
                    "bulk_unit_price": float(b_price) if b_price not in (None, "", 0, "0") else None,
                }
                db.upsert_catalog_items(conn, [new_item])
                return self._send(200, json.dumps({"ok": True, "sku": raw_sku, "item": new_item, "state": exports.build_dashboard_state(conn)}, ensure_ascii=False))
            finally:
                conn.close()

        if p == "/api/shop/catalog/update":
            conn = _get_shop_conn()
            try:
                db.update_catalog_item_realtime(
                    conn,
                    payload["sku"],
                    unit_price=payload.get("unit_price"),
                    daily_price_override=payload.get("daily_price_override", "KEEP"),
                    stock_qty=payload.get("stock_qty"),
                    delta_stock=payload.get("delta_stock"),
                )
                return self._send(200, json.dumps({"state": exports.build_dashboard_state(conn)}, ensure_ascii=False))
            finally:
                conn.close()

        if p == "/api/shop/customer/update":
            conn = _get_shop_conn()
            try:
                fmt = whatsapp_validator.validate_and_normalize_whatsapp_number(payload.get("phone"))
                if not fmt["valid"]:
                    return self._send(200, json.dumps({"ok": False, "error": fmt["reason"], "state": exports.build_dashboard_state(conn)}, ensure_ascii=False))
                norm_p = fmt["formatted_phone"]
                db.update_customer_realtime(
                    conn,
                    norm_p,
                    name=payload.get("name") or norm_p,
                    segment=payload.get("segment") or "household",
                    credit_limit=payload.get("credit_limit", 5000),
                    credit_balance=payload.get("credit_balance", 0),
                )
                db.upsert_stakeholder_directory(conn, [{
                    "phone": norm_p,
                    "name": payload.get("name") or norm_p,
                    "role": payload.get("role") or "customer",
                    "whatsapp_status": "active",
                }])
                return self._send(200, json.dumps({"ok": True, "phone": norm_p, "state": exports.build_dashboard_state(conn)}, ensure_ascii=False))
            finally:
                conn.close()

        if p == "/api/shop/whatsapp/upsert":
            conn = _get_shop_conn()
            try:
                fmt = whatsapp_validator.validate_and_normalize_whatsapp_number(payload.get("phone"))
                if not fmt["valid"]:
                    return self._send(200, json.dumps({"ok": False, "error": fmt["reason"], "state": exports.build_dashboard_state(conn)}, ensure_ascii=False))
                db.upsert_stakeholder_directory(conn, [{
                    "phone": fmt["formatted_phone"],
                    "name": payload.get("name") or fmt["formatted_phone"],
                    "role": payload.get("role") or "customer",
                    "whatsapp_status": payload.get("whatsapp_status") or "active",
                }])
                return self._send(200, json.dumps({"ok": True, "state": exports.build_dashboard_state(conn)}, ensure_ascii=False))
            finally:
                conn.close()

        return self._send(400, '{"error":"bad request"}')


if __name__ == "__main__":
    port = int(os.getenv("PORT", "8000"))
    print(f"Kiryana & Wholesale Shop Operations serving on http://localhost:{port}")
    http.server.ThreadingHTTPServer(("0.0.0.0", port), ShopHTTPHandler).serve_forever()
