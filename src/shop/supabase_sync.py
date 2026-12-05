"""Hybrid Memory Cloud Mirror: non-blocking PostgREST sync to Supabase while SQLite remains the 0.2ms ACID source of truth."""
import json, os, threading, time, urllib.error, urllib.parse, urllib.request
from src.core import llm

_SYNC_STATS = {"enabled": False, "pushed": 0, "errors": 0, "last_error": None, "last_sync_ts": None}


def get_supabase_config():
    llm.load_dotenv()
    url = (os.getenv("SUPABASE_URL") or "").strip().rstrip("/")
    key = (os.getenv("SUPABASE_KEY") or os.getenv("SUPABASE_ANON_KEY") or os.getenv("SUPABASE_SERVICE_ROLE_KEY") or "").strip()
    enabled = os.getenv("SUPABASE_SYNC_ENABLED", "1").strip() not in ("0", "false", "False", "no")
    return {"url": url, "key": key, "active": bool(url and key and enabled)}


def sync_status():
    cfg = get_supabase_config()
    return {
        "mode": "hybrid (SQLite primary + Supabase async mirror)" if cfg["active"] else "hybrid (SQLite primary · Supabase standby — awaiting credentials)",
        "supabase_configured": cfg["active"],
        "supabase_url": (cfg["url"][:36] + "...") if cfg["url"] else None,
        **_SYNC_STATS,
    }


def _upsert_worker(table, rows, conflict_col):
    cfg = get_supabase_config()
    if not cfg["active"] or not rows:
        return
    _SYNC_STATS["enabled"] = True
    q = f"?on_conflict={urllib.parse.quote(conflict_col)}" if conflict_col else ""
    endpoint = f"{cfg['url']}/rest/v1/{table}{q}"
    payload = json.dumps(rows if isinstance(rows, list) else [rows]).encode("utf-8")
    headers = {
        "apikey": cfg["key"],
        "Content-Type": "application/json",
        "Prefer": "resolution=merge-duplicates,return=minimal",
    }
    if not cfg["key"].startswith("sb_publishable_"):
        headers["Authorization"] = f"Bearer {cfg['key']}"
    req = urllib.request.Request(endpoint, data=payload, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=2.5) as _:
            _SYNC_STATS["pushed"] += len(rows) if isinstance(rows, list) else 1
            _SYNC_STATS["last_sync_ts"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    except Exception as e:
        _SYNC_STATS["errors"] += 1
        _SYNC_STATS["last_error"] = str(e)[:180]


def async_upsert(table, rows, conflict_col=None, blocking=False):
    """Mirror rows to Supabase asynchronously so venue Wi-Fi latency/drops NEVER affect checkout latency."""
    cfg = get_supabase_config()
    if not cfg["active"] or not rows:
        return
    if blocking:
        _upsert_worker(table, rows, conflict_col)
    else:
        t = threading.Thread(target=_upsert_worker, args=(table, rows, conflict_col), daemon=True)
        t.start()
