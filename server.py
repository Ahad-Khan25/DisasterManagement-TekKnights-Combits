"""Built-in zero-dependency HTTP server for local UI (`python server.py`) and Render Docker deployment."""
import base64, http.server, json, os, shutil, tempfile
from src.core import llm, orchestrator, state
from src.relief import report

STATIC_FILES = {
    "/": ("web/index.html", "text/html; charset=utf-8"),
    "/index.html": ("web/index.html", "text/html; charset=utf-8"),
    "/home.html": ("web/home.html", "text/html; charset=utf-8"),
    "/app.html": ("web/home.html", "text/html; charset=utf-8"),
    "/report.html": ("web/home.html", "text/html; charset=utf-8"),
    "/styles.css": ("web/styles.css", "text/css; charset=utf-8"),
    "/dashboard.css": ("web/dashboard.css", "text/css; charset=utf-8"),
    "/app.js": ("web/app.js", "application/javascript; charset=utf-8"),
    "/dashboard.js": ("web/dashboard.js", "application/javascript; charset=utf-8"),
    "/file-parser.js": ("web/file-parser.js", "application/javascript; charset=utf-8"),
    "/i18n.js": ("web/i18n.js", "application/javascript; charset=utf-8"),
}


class ReliefHTTPHandler(http.server.BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="text/html; charset=utf-8", headers=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body.encode("utf-8") if isinstance(body, str) else body)

    def log_message(self, fmt, *args):
        return  # Keep server stdout clean

    def do_GET(self):
        p = self.path.split("?")[0]
        if p == "/api/health":
            return self._send(200, json.dumps(llm.health_check()), "application/json")
        if p == "/api/state":
            st = state.load_state()
            return self._send(200, json.dumps(report.build_ui_payload(st, include_health=True)), "application/json")
        if p == "/api/download-pdf":
            st = state.load_state()
            report.render_all(st, print_stdout=False)
            if os.path.exists("out/final_plan.pdf"):
                return self._send(
                    200,
                    open("out/final_plan.pdf", "rb").read(),
                    "application/pdf",
                    {"Content-Disposition": 'attachment; filename="final_relief_plan.pdf"'},
                )
        if p == "/api/download":
            st = state.load_state()
            report.render_all(st, print_stdout=False)
            if os.path.exists("out/full_trace.txt"):
                return self._send(
                    200,
                    open("out/full_trace.txt", "rb").read(),
                    "text/plain; charset=utf-8",
                    {"Content-Disposition": 'attachment; filename="full_trace.txt"'},
                )
        if p in STATIC_FILES:
            fpath, ctype = STATIC_FILES[p]
            if os.path.exists(fpath):
                return self._send(200, open(fpath, "rb").read(), ctype)
        return self._send(404, "Not found", "text/plain; charset=utf-8")

    def do_POST(self):
        p = self.path.split("?")[0]
        length = int(self.headers.get("Content-Length", 0))
        payload = json.loads(self.rfile.read(length) or b"{}")

        if p == "/api/reset":
            shutil.rmtree(".state", ignore_errors=True)
            shutil.rmtree("out", ignore_errors=True)
            return self._send(200, json.dumps(report.build_ui_payload(state.empty_state(), include_health=True)), "application/json")

        if p == "/api/use-sample":
            shutil.rmtree(".state", ignore_errors=True)
            st = orchestrator.run_file("data/sample_pack.txt")
            report.render_all(st, print_stdout=False)
            return self._send(200, json.dumps(report.build_ui_payload(st, include_health=True)), "application/json")

        if p == "/api/upload" and payload.get("data_b64"):
            if payload.get("reset"):
                shutil.rmtree(".state", ignore_errors=True)
            ext = os.path.splitext(payload.get("filename") or "pack.txt")[1].lower() or ".txt"
            with tempfile.NamedTemporaryFile("wb", suffix=ext, delete=False) as tf:
                tf.write(base64.b64decode(payload["data_b64"]))
                tmp = tf.name
            try:
                st = orchestrator.run_file(tmp)
                report.render_all(st, print_stdout=False)
            finally:
                os.remove(tmp)
            return self._send(200, json.dumps(report.build_ui_payload(st, include_health=True)), "application/json")

        if p == "/api/run":
            txt = (payload.get("text") or "").strip()
            if txt:
                if payload.get("reset"):
                    shutil.rmtree(".state", ignore_errors=True)
                elif not state.load_state().get("plan"):
                    # If container restarted before a live update, hydrate baseline sample pack first
                    orchestrator.run_file("data/sample_pack.txt")
                with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as tf:
                    tf.write(txt)
                    tmp = tf.name
                try:
                    is_live_msg = not bool(payload.get("reset"))
                    st = orchestrator.run_file(tmp, force_update=is_live_msg)
                    report.render_all(st, print_stdout=False)
                finally:
                    os.remove(tmp)
                return self._send(200, json.dumps(report.build_ui_payload(st, include_health=True)), "application/json")

        return self._send(400, '{"error":"bad request"}', "application/json")


if __name__ == "__main__":
    port = int(os.getenv("PORT", "8000"))
    print(f"Relief Operations Planner serving on http://localhost:{port}")
    http.server.ThreadingHTTPServer(("0.0.0.0", port), ReliefHTTPHandler).serve_forever()
