"""Zero-dependency HTTP server for HackSphere Round 2 Kiryana & Wholesale Shop Operations (`python server.py`)."""
import base64, http.server, json, os, shutil, tempfile, urllib.parse
from src.core import llm, orchestrator, state
from src.relief import report
from src.shop import db, exports, memory, orders, pipeline, supabase_sync, whatsapp_validator

STATIC_FILES = {
    "/": ("web/kiryana/index.html", "text/html; charset=utf-8"),
    "/index.html": ("web/kiryana/index.html", "text/html; charset=utf-8"),
    "/shop.html": ("web/kiryana/index.html", "text/html; charset=utf-8"),
    "/home.html": ("web/kiryana/index.html", "text/html; charset=utf-8"),
    "/css/style.css": ("web/kiryana/css/style.css", "text/css; charset=utf-8"),
    "/js/app.js": ("web/kiryana/js/app.js", "application/javascript; charset=utf-8"),
    "/legacy-shop.html": ("web/shop.html", "text/html; charset=utf-8"),
    "/relief.html": ("web/home.html", "text/html; charset=utf-8"),
    "/styles.css": ("web/styles.css", "text/css; charset=utf-8"),
    "/dashboard.css": ("web/dashboard.css", "text/css; charset=utf-8"),
    "/app.js": ("web/app.js", "application/javascript; charset=utf-8"),
    "/dashboard.js": ("web/dashboard.js", "application/javascript; charset=utf-8"),
    "/shop.js": ("web/shop.js", "application/javascript; charset=utf-8"),
    "/file-parser.js": ("web/file-parser.js", "application/javascript; charset=utf-8"),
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
            return self._send(200, json.dumps(h))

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
            for fn in ("tariq_scenarios.json", "risk_batch.json"):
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
                    row = conn.execute("SELECT order_id FROM orders WHERE msg_hash NOT LIKE 'seed-%' ORDER BY updated_at DESC LIMIT 1").fetchone()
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

        # Legacy Round 1 endpoints preserved for backward compatibility
        if p == "/api/state":
            st = state.load_state()
            return self._send(200, json.dumps(report.build_ui_payload(st, include_health=True)))

        if p in STATIC_FILES:
            fpath, ctype = STATIC_FILES[p]
            if os.path.exists(fpath):
                with open(fpath, "rb") as f:
                    return self._send(200, f.read(), ctype)

        return self._send(404, '{"error":"not found"}')

    def do_POST(self):
        p = self.path.split("?")[0]
        length = int(self.headers.get("Content-Length", 0))
        payload = json.loads(self.rfile.read(length) or b"{}")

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
                return self._send(200, json.dumps({"result": res, "state": exports.build_dashboard_state(conn)}, ensure_ascii=False))
            except Exception as e:
                return self._send(200, json.dumps({"error": str(e), "state": exports.build_dashboard_state(conn)}, ensure_ascii=False))
            finally:
                conn.close()

        if p == "/api/shop/order/clarify":
            conn = _get_shop_conn()
            try:
                res = orders.resolve_pending_clarification(conn, payload["order_id"], accepted=bool(payload.get("accepted", True)))
                return self._send(200, json.dumps({"result": res, "state": exports.build_dashboard_state(conn)}, ensure_ascii=False))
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
                if ev:
                    oid = ev["order_id"]
                    if act == "approve" and oid:
                        # Force-confirm credit/flagged order on owner one-tap approval
                        bundle = orders.get_order_with_lines(conn, oid)
                        if bundle and bundle["order"]["status"] == "needs_clarification":
                            o = bundle["order"]
                            cat_by_sku = {c["sku"]: c for c in db.get_catalog(conn)}
                            for ln in bundle["lines"]:
                                if ln["change_tag"] != "removed":
                                    orders._reserve_or_release_stock(conn, ln["sku"], float(ln["qty"]))
                            conn.execute("UPDATE orders SET status='confirmed', pending_question='', pending_context_json='{}', updated_at=? WHERE order_id=?", (db.now_iso(), oid))
                            o["status"] = "confirmed"
                            orders._post_ledger_and_credit(conn, o, float(o["grand_total"]))
                    elif act == "reject" and oid:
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
                return self._send(200, json.dumps({"state": exports.build_dashboard_state(conn)}, ensure_ascii=False))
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
                db.update_customer_realtime(
                    conn,
                    payload["phone"],
                    name=payload.get("name"),
                    segment=payload.get("segment"),
                    credit_limit=payload.get("credit_limit"),
                    credit_balance=payload.get("credit_balance"),
                )
                return self._send(200, json.dumps({"state": exports.build_dashboard_state(conn)}, ensure_ascii=False))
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
