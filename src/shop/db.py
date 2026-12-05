"""Hybrid Memory Primary Store: SQLite (WAL mode, <0.5ms ACID) + automatic non-blocking Supabase PostgREST sync.
Zero hardcoded catalog items, customers, or prices — all seed data is loaded from external JSON/CSV files."""
import csv, json, os, re, sqlite3, time
from src.core import extract_io
from src.shop import supabase_sync

DEFAULT_DB_PATH = os.getenv("SHOP_DB_PATH", ".state/shop.db")

SCHEMA_SQL = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS catalog (
  sku TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  category TEXT NOT NULL,
  brand TEXT DEFAULT '',
  base_unit TEXT NOT NULL,
  unit_price REAL NOT NULL,
  daily_price_override REAL,
  bulk_min_qty REAL,
  bulk_unit_price REAL,
  sub_unit_name TEXT,
  sub_unit_factor REAL,
  sub_unit_price REAL,
  stock_qty REAL NOT NULL DEFAULT 0,
  low_stock_threshold REAL NOT NULL DEFAULT 5,
  aliases_json TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS customers (
  phone TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  segment TEXT NOT NULL DEFAULT 'household',
  credit_limit REAL NOT NULL DEFAULT 0,
  credit_balance REAL NOT NULL DEFAULT 0,
  is_known INTEGER NOT NULL DEFAULT 1,
  has_whatsapp INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS whatsapp_directory (
  phone TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT 'customer',
  whatsapp_status TEXT NOT NULL DEFAULT 'active',
  verified_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS orders (
  order_id TEXT PRIMARY KEY,
  phone TEXT NOT NULL,
  status TEXT NOT NULL,
  version INTEGER NOT NULL DEFAULT 1,
  subtotal REAL NOT NULL DEFAULT 0,
  discount_total REAL NOT NULL DEFAULT 0,
  grand_total REAL NOT NULL DEFAULT 0,
  payment_mode TEXT NOT NULL DEFAULT 'cash',
  delivery_note TEXT DEFAULT '',
  pending_question TEXT DEFAULT '',
  pending_context_json TEXT DEFAULT '{}',
  whatsapp_text TEXT DEFAULT '',
  msg_hash TEXT DEFAULT '',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS order_lines (
  line_id TEXT PRIMARY KEY,
  order_id TEXT NOT NULL,
  sku TEXT NOT NULL,
  item_name TEXT NOT NULL,
  raw_item TEXT DEFAULT '',
  qty REAL NOT NULL,
  unit TEXT NOT NULL,
  base_unit_price REAL NOT NULL,
  unit_price_applied REAL NOT NULL,
  discount_applied REAL NOT NULL DEFAULT 0,
  line_total REAL NOT NULL,
  change_tag TEXT NOT NULL DEFAULT 'unchanged',
  prev_qty REAL
);

CREATE TABLE IF NOT EXISTS customer_preferences (
  pref_key TEXT PRIMARY KEY,
  phone TEXT NOT NULL,
  generic_term TEXT NOT NULL,
  sku TEXT NOT NULL,
  order_count INTEGER NOT NULL DEFAULT 0,
  last_qty REAL NOT NULL DEFAULT 1,
  last_unit TEXT NOT NULL DEFAULT '',
  owner_boost INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS owner_corrections (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT NOT NULL,
  phone TEXT DEFAULT '',
  raw_phrase TEXT NOT NULL,
  wrong_sku TEXT DEFAULT '',
  corrected_sku TEXT NOT NULL,
  note TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS ledger_entries (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT NOT NULL,
  order_id TEXT NOT NULL,
  phone TEXT NOT NULL,
  entry_type TEXT NOT NULL,
  cash_amount REAL NOT NULL DEFAULT 0,
  credit_delta REAL NOT NULL DEFAULT 0,
  balance_after REAL NOT NULL DEFAULT 0,
  note TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS risk_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT NOT NULL,
  order_id TEXT DEFAULT '',
  phone TEXT NOT NULL,
  risk_type TEXT NOT NULL,
  severity TEXT NOT NULL,
  question_asked TEXT DEFAULT '',
  details_json TEXT DEFAULT '{}',
  status TEXT NOT NULL DEFAULT 'open',
  owner_resolution TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS trace_logs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT NOT NULL,
  phone TEXT DEFAULT '',
  order_id TEXT DEFAULT '',
  input_type TEXT NOT NULL,
  detected_lang TEXT DEFAULT '',
  raw_input TEXT DEFAULT '',
  extracted_json TEXT DEFAULT '[]',
  steps_json TEXT DEFAULT '[]',
  risk_flags_json TEXT DEFAULT '[]',
  model_used TEXT DEFAULT 'pure-code',
  input_tokens INTEGER,
  output_tokens INTEGER,
  total_tokens INTEGER,
  latency_ms REAL NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS whatsapp_outbox (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT NOT NULL,
  phone TEXT NOT NULL,
  e164 TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT 'customer',
  order_id TEXT DEFAULT '',
  message TEXT NOT NULL,
  transport TEXT NOT NULL,
  delivery_status TEXT NOT NULL,
  supabase_realtime_code INTEGER,
  wa_web_url TEXT DEFAULT '',
  detail TEXT DEFAULT ''
);
"""


def now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def normalize_phone(phone):
    raw = str(phone or "").strip()
    if not raw:
        return "UNKNOWN"
    digits = re.sub(r"[^\d+]", "", raw)
    if digits.startswith("03") and len(digits) == 11:
        return "+92-" + digits[1:4] + "-" + digits[4:]
    if digits.startswith("+92") and len(re.sub(r"\D", "", digits)) == 12:
        d = re.sub(r"\D", "", digits)
        return f"+{d[:2]}-{d[2:5]}-{d[5:]}"
    return raw


def connect(db_path=None):
    p = db_path or os.getenv("SHOP_DB_PATH", DEFAULT_DB_PATH)
    os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
    conn = sqlite3.connect(p, timeout=10.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    # Lightweight migration for databases created before the WhatsApp gate existed
    cust_cols = {r["name"] for r in conn.execute("PRAGMA table_info(customers)").fetchall()}
    if "has_whatsapp" not in cust_cols:
        conn.execute("ALTER TABLE customers ADD COLUMN has_whatsapp INTEGER NOT NULL DEFAULT 1")
        conn.commit()
    return conn


def reset_db(db_path=None):
    p = db_path or os.getenv("SHOP_DB_PATH", DEFAULT_DB_PATH)
    for suffix in ("", "-wal", "-shm"):
        if os.path.exists(p + suffix):
            try:
                os.remove(p + suffix)
            except OSError:
                pass
    conn = connect(p)
    conn.close()


def _parse_bulk_rule(rule_text):
    """Parse flexible bulk strings from CSV/JSON like '10+ kg: Rs 300/kg' or 'None (Rs 30/egg)'."""
    s = str(rule_text or "").strip()
    bulk_min, bulk_price, sub_name, sub_price = None, None, None, None
    m_bulk = re.search(r"(\d+(?:\.\d+)?)\s*\+?\s*[a-zA-Z]*\s*:\s*Rs\.?\s*(\d+(?:\.\d+)?)", s, re.I)
    if m_bulk:
        bulk_min = float(m_bulk.group(1))
        bulk_price = float(m_bulk.group(2))
    m_sub = re.search(r"Rs\.?\s*(\d+(?:\.\d+)?)\s*/\s*([a-zA-Z]+)", s, re.I)
    if m_sub and not m_bulk:
        sub_price = float(m_sub.group(1))
        sub_name = m_sub.group(2).lower()
    return bulk_min, bulk_price, sub_name, sub_price


def upsert_catalog_items(conn, items, sync=True):
    rows_for_sync = []
    for it in items:
        aliases = it.get("aliases") or []
        if isinstance(aliases, str):
            aliases = [a.strip() for a in aliases.split(",") if a.strip()]
        bulk_min = it.get("bulk_min_qty")
        bulk_price = it.get("bulk_unit_price")
        sub_name = it.get("sub_unit_name")
        sub_factor = it.get("sub_unit_factor")
        sub_price = it.get("sub_unit_price")
        if bulk_min is None and it.get("bulk_rule"):
            bm, bp, sn, sp = _parse_bulk_rule(it["bulk_rule"])
            bulk_min, bulk_price = bm, bp
            if sn and not sub_name:
                sub_name, sub_price = sn, sp
                if it.get("base_unit", it.get("unit", "")).lower() == "dozen":
                    sub_factor = 12.0

        base_u = str(it.get("base_unit") or it.get("unit") or "unit").strip().lower()
        u_price = float(it.get("unit_price") if it.get("unit_price") is not None else it.get("price", 0))
        stock_raw = it.get("stock_qty") if it.get("stock_qty") is not None else it.get("stock", 0)
        if isinstance(stock_raw, str):
            sm = re.search(r"-?\d+(?:\.\d+)?", stock_raw)
            stock_val = float(sm.group(0)) if sm else 0.0
        else:
            stock_val = float(stock_raw)

        rec = {
            "sku": str(it["sku"]).strip().upper(),
            "name": str(it["name"]).strip(),
            "category": str(it.get("category") or (aliases[0] if aliases else "general")).strip().lower(),
            "brand": str(it.get("brand") or "").strip(),
            "base_unit": base_u,
            "unit_price": u_price,
            "daily_price_override": float(it["daily_price_override"]) if it.get("daily_price_override") is not None else None,
            "bulk_min_qty": float(bulk_min) if bulk_min is not None else None,
            "bulk_unit_price": float(bulk_price) if bulk_price is not None else None,
            "sub_unit_name": sub_name,
            "sub_unit_factor": float(sub_factor) if sub_factor is not None else (12.0 if base_u == "dozen" else None),
            "sub_unit_price": float(sub_price) if sub_price is not None else (round(u_price / 12.0, 2) if base_u == "dozen" else None),
            "stock_qty": stock_val,
            "low_stock_threshold": float(it.get("low_stock_threshold", 5.0)),
            "aliases_json": json.dumps([a.lower() for a in aliases], ensure_ascii=False),
        }
        conn.execute(
            """INSERT INTO catalog (sku, name, category, brand, base_unit, unit_price, daily_price_override,
               bulk_min_qty, bulk_unit_price, sub_unit_name, sub_unit_factor, sub_unit_price, stock_qty, low_stock_threshold, aliases_json)
               VALUES (:sku, :name, :category, :brand, :base_unit, :unit_price, :daily_price_override,
               :bulk_min_qty, :bulk_unit_price, :sub_unit_name, :sub_unit_factor, :sub_unit_price, :stock_qty, :low_stock_threshold, :aliases_json)
               ON CONFLICT(sku) DO UPDATE SET
                 name=excluded.name, category=excluded.category, brand=excluded.brand, base_unit=excluded.base_unit,
                 unit_price=excluded.unit_price, daily_price_override=excluded.daily_price_override,
                 bulk_min_qty=excluded.bulk_min_qty, bulk_unit_price=excluded.bulk_unit_price,
                 sub_unit_name=excluded.sub_unit_name, sub_unit_factor=excluded.sub_unit_factor, sub_unit_price=excluded.sub_unit_price,
                 stock_qty=excluded.stock_qty, low_stock_threshold=excluded.low_stock_threshold, aliases_json=excluded.aliases_json""",
            rec,
        )
        rows_for_sync.append(rec)
    conn.commit()
    if sync:
        supabase_sync.async_upsert("catalog", rows_for_sync, "sku")


def upsert_customers(conn, customers, sync=True):
    cust_sync, ord_sync, line_sync, pref_sync = [], [], [], []
    cat_map = {r["sku"]: dict(r) for r in conn.execute("SELECT * FROM catalog").fetchall()}

    for c in customers:
        phone = normalize_phone(c["phone"])
        ts = c.get("created_at") or now_iso()
        crec = {
            "phone": phone,
            "name": str(c.get("name") or "Walk-in Customer").strip(),
            "segment": str(c.get("segment") or "household").strip().lower(),
            "credit_limit": float(c.get("credit_limit", 0)),
            "credit_balance": float(c.get("credit_balance", 0)),
            "is_known": int(c.get("is_known", 1)),
            "has_whatsapp": int(c.get("has_whatsapp", 1)),
            "created_at": ts,
        }
        conn.execute(
            """INSERT INTO customers (phone, name, segment, credit_limit, credit_balance, is_known, has_whatsapp, created_at)
               VALUES (:phone, :name, :segment, :credit_limit, :credit_balance, :is_known, :has_whatsapp, :created_at)
               ON CONFLICT(phone) DO UPDATE SET
                 name=excluded.name, segment=excluded.segment, credit_limit=excluded.credit_limit,
                 credit_balance=excluded.credit_balance, is_known=excluded.is_known, has_whatsapp=excluded.has_whatsapp""",
            crec,
        )
        conn.execute(
            """INSERT OR REPLACE INTO whatsapp_directory (phone, name, role, whatsapp_status, verified_at)
               VALUES (?, ?, 'customer', ?, ?)""",
            (phone, crec["name"], "active" if crec["has_whatsapp"] else "no_whatsapp", ts),
        )
        cust_sync.append(crec)

        for idx, po in enumerate(c.get("past_orders") or []):
            oid = str(po.get("order_id") or f"HIST-{re.sub(r'[^0-9]', '', phone)[-4:]}-{idx+1}")
            ots = po.get("created_at") or "2026-12-02T10:00:00Z"
            lines = po.get("lines") or []
            tot = 0.0
            for l_idx, ln in enumerate(lines):
                sku = str(ln["sku"]).upper()
                c_item = cat_map.get(sku, {})
                u_p = float(ln.get("unit_price") or c_item.get("unit_price") or 0)
                qty = float(ln["qty"])
                unit = str(ln.get("unit") or c_item.get("base_unit") or "unit").lower()
                ltot = round(qty * u_p, 2)
                tot += ltot
                lrec = {
                    "line_id": f"{oid}-L{l_idx+1}",
                    "order_id": oid,
                    "sku": sku,
                    "item_name": c_item.get("name") or sku,
                    "raw_item": str(ln.get("generic_term") or c_item.get("category") or sku),
                    "qty": qty,
                    "unit": unit,
                    "base_unit_price": u_p,
                    "unit_price_applied": u_p,
                    "discount_applied": 0.0,
                    "line_total": ltot,
                    "change_tag": "unchanged",
                    "prev_qty": None,
                }
                conn.execute(
                    """INSERT OR REPLACE INTO order_lines
                       (line_id, order_id, sku, item_name, raw_item, qty, unit, base_unit_price, unit_price_applied, discount_applied, line_total, change_tag, prev_qty)
                       VALUES (:line_id, :order_id, :sku, :item_name, :raw_item, :qty, :unit, :base_unit_price, :unit_price_applied, :discount_applied, :line_total, :change_tag, :prev_qty)""",
                    lrec,
                )
                line_sync.append(lrec)

                # Populate customer_preferences from historical purchases
                g_terms = set()
                if ln.get("generic_term"):
                    g_terms.add(str(ln["generic_term"]).lower())
                if c_item.get("category"):
                    g_terms.add(c_item["category"].lower())
                for al in json.loads(c_item.get("aliases_json") or "[]"):
                    g_terms.add(al.lower())
                for gt in g_terms:
                    pkey = f"{phone}|{gt}|{sku}"
                    conn.execute(
                        """INSERT INTO customer_preferences (pref_key, phone, generic_term, sku, order_count, last_qty, last_unit, owner_boost)
                           VALUES (?, ?, ?, ?, 1, ?, ?, 0)
                           ON CONFLICT(pref_key) DO UPDATE SET
                             order_count = customer_preferences.order_count + 1,
                             last_qty = excluded.last_qty,
                             last_unit = excluded.last_unit""",
                        (pkey, phone, gt, sku, qty, unit),
                    )
                    pref_sync.append({
                        "pref_key": pkey, "phone": phone, "generic_term": gt, "sku": sku,
                        "order_count": 1, "last_qty": qty, "last_unit": unit, "owner_boost": 0,
                    })

            orec = {
                "order_id": oid,
                "phone": phone,
                "status": str(po.get("status") or "delivered"),
                "version": 1,
                "subtotal": round(tot, 2),
                "discount_total": 0.0,
                "grand_total": round(tot, 2),
                "payment_mode": str(po.get("payment_mode") or "cash"),
                "delivery_note": "",
                "pending_question": "",
                "pending_context_json": "{}",
                "whatsapp_text": "",
                "msg_hash": f"seed-{oid}",
                "created_at": ots,
                "updated_at": ots,
            }
            conn.execute(
                """INSERT OR REPLACE INTO orders
                   (order_id, phone, status, version, subtotal, discount_total, grand_total, payment_mode, delivery_note,
                    pending_question, pending_context_json, whatsapp_text, msg_hash, created_at, updated_at)
                   VALUES (:order_id, :phone, :status, :version, :subtotal, :discount_total, :grand_total, :payment_mode, :delivery_note,
                    :pending_question, :pending_context_json, :whatsapp_text, :msg_hash, :created_at, :updated_at)""",
                orec,
            )
            ord_sync.append(orec)

    conn.commit()
    if sync:
        supabase_sync.async_upsert("customers", cust_sync, "phone")
        supabase_sync.async_upsert("orders", ord_sync, "order_id")
        supabase_sync.async_upsert("order_lines", line_sync, "line_id")
        supabase_sync.async_upsert("customer_preferences", pref_sync, "pref_key")


def load_seed_file(conn, filepath):
    """Ingest catalog or customer records from ANY format (.json, .csv, .tsv, .txt, .md, .docx, .pdf)."""
    ext = os.path.splitext(filepath)[1].lower()
    if ext == ".json":
        with open(filepath, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list) and data:
            if "sku" in data[0]:
                upsert_catalog_items(conn, data)
            elif "phone" in data[0]:
                upsert_customers(conn, data)
        elif isinstance(data, dict):
            if data.get("items") or data.get("catalog"):
                upsert_catalog_items(conn, data.get("items") or data.get("catalog"))
            if data.get("customers"):
                upsert_customers(conn, data["customers"])
            if data.get("stakeholders"):
                upsert_stakeholder_directory(conn, data["stakeholders"])
        return

    if ext in (".csv", ".tsv"):
        sep = "\t" if ext == ".tsv" else ","
        with open(filepath, encoding="utf-8-sig", errors="ignore", newline="") as f:
            rows = [{k.strip().lower(): v.strip() for k, v in r.items() if k} for r in csv.DictReader(f, delimiter=sep)]
        if rows and ("sku" in rows[0] or "item name" in rows[0]):
            norm_items = [
                {
                    "sku": r.get("sku"),
                    "name": r.get("name") or r.get("item name"),
                    "aliases": r.get("aliases", ""),
                    "unit": r.get("base_unit") or r.get("unit", "unit"),
                    "price": r.get("unit_price") or r.get("price") or r.get("price (rs)", 0),
                    "bulk_rule": r.get("bulk_rule") or r.get("bulk rule", ""),
                    "stock": r.get("stock_qty") or r.get("stock", 0),
                }
                for r in rows if r.get("sku")
            ]
            upsert_catalog_items(conn, norm_items)
        elif rows and "phone" in rows[0]:
            upsert_customers(conn, rows)
        return

    # Unstructured / tabular text from .txt, .md, .pdf, .docx
    raw = extract_io.extract_file_text(filepath)
    cat_items = []
    for m in re.finditer(
        r"\b([A-Z]{3,6}-\d{2,3})\s+([^\n|]+?)\s+([a-z,\s']+)\s+(kg|pack|dozen|litre|g|piece)\s+(\d+(?:\.\d+)?)\s+([^\n|]+?)\s+(\d+(?:\.\d+)?)\s*(?:kg|packs?|dozen|litre|g)?",
        raw,
    ):
        cat_items.append({
            "sku": m.group(1),
            "name": m.group(2).strip(),
            "aliases": m.group(3).strip(),
            "unit": m.group(4).strip(),
            "price": float(m.group(5)),
            "bulk_rule": m.group(6).strip(),
            "stock": float(m.group(7)),
        })
    if cat_items:
        upsert_catalog_items(conn, cat_items)


def seed_from_directory(seed_dir="data/seed", db_path=None, reset=True):
    """Reset and populate SQLite (and mirror to Supabase if configured) from external JSON/CSV/TXT/PDF/DOCX seed files."""
    if reset:
        reset_db(db_path)
    conn = connect(db_path)
    if os.path.isdir(seed_dir):
        for fn in sorted(os.listdir(seed_dir)):
            if fn.lower().endswith((".json", ".csv", ".tsv", ".txt", ".docx", ".pdf")):
                load_seed_file(conn, os.path.join(seed_dir, fn))
    return conn


def get_catalog(conn):
    rows = conn.execute("SELECT * FROM catalog ORDER BY sku").fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["aliases"] = json.loads(d.get("aliases_json") or "[]")
        out.append(d)
    return out


def get_customer(conn, phone):
    p = normalize_phone(phone)
    row = conn.execute("SELECT * FROM customers WHERE phone = ?", (p,)).fetchone()
    return dict(row) if row else None


def update_catalog_item_realtime(conn, sku, unit_price=None, daily_price_override="KEEP", stock_qty=None, delta_stock=None, bulk_min_qty="KEEP", bulk_unit_price="KEEP"):
    """Real-time inline editor for catalog stock, unit price, daily price override, and bulk rules."""
    s = str(sku).strip().upper()
    row = conn.execute("SELECT * FROM catalog WHERE sku = ?", (s,)).fetchone()
    if not row:
        return None
    cur = dict(row)
    new_price = float(unit_price) if unit_price is not None else cur["unit_price"]
    new_daily = cur["daily_price_override"] if daily_price_override == "KEEP" else (float(daily_price_override) if daily_price_override is not None else None)
    if stock_qty is not None:
        new_stock = max(0.0, float(stock_qty))
    elif delta_stock is not None:
        new_stock = max(0.0, round(float(cur["stock_qty"]) + float(delta_stock), 4))
    else:
        new_stock = cur["stock_qty"]
    new_bmin = cur["bulk_min_qty"] if bulk_min_qty == "KEEP" else (float(bulk_min_qty) if bulk_min_qty is not None else None)
    new_bprice = cur["bulk_unit_price"] if bulk_unit_price == "KEEP" else (float(bulk_unit_price) if bulk_unit_price is not None else None)

    conn.execute(
        """UPDATE catalog SET unit_price=?, daily_price_override=?, stock_qty=?, bulk_min_qty=?, bulk_unit_price=?
           WHERE sku=?""",
        (new_price, new_daily, new_stock, new_bmin, new_bprice, s),
    )
    conn.commit()
    updated = dict(conn.execute("SELECT * FROM catalog WHERE sku = ?", (s,)).fetchone())
    supabase_sync.async_upsert("catalog", [updated], "sku")
    return updated


def update_customer_realtime(conn, phone, name=None, segment=None, credit_limit=None, credit_balance=None):
    """Real-time inline editor for customer profile, segment, credit limit, and credit balance."""
    p = normalize_phone(phone)
    cur = get_customer(conn, p)
    if not cur:
        ts = now_iso()
        conn.execute(
            "INSERT INTO customers (phone, name, segment, credit_limit, credit_balance, is_known, created_at) VALUES (?, ?, ?, ?, ?, 1, ?)",
            (p, name or p, segment or "household", float(credit_limit or 0), float(credit_balance or 0), ts),
        )
    else:
        conn.execute(
            "UPDATE customers SET name=?, segment=?, credit_limit=?, credit_balance=? WHERE phone=?",
            (
                name if name is not None else cur["name"],
                segment if segment is not None else cur["segment"],
                float(credit_limit) if credit_limit is not None else cur["credit_limit"],
                float(credit_balance) if credit_balance is not None else cur["credit_balance"],
                p,
            ),
        )
    conn.commit()
    updated = get_customer(conn, p)
    supabase_sync.async_upsert("customers", [updated], "phone")
    return updated


def upsert_stakeholder_directory(conn, entries, sync=True):
    """Register or update WhatsApp-verified status for customers, operators, owners, donors, and providers."""
    sync_rows = []
    ts = now_iso()
    for e in entries:
        p = normalize_phone(e["phone"])
        rec = {
            "phone": p,
            "name": str(e.get("name") or p).strip(),
            "role": str(e.get("role") or "customer").strip().lower(),
            "whatsapp_status": str(e.get("whatsapp_status") or "active").strip().lower(),
            "verified_at": e.get("verified_at") or ts,
        }
        conn.execute(
            """INSERT INTO whatsapp_directory (phone, name, role, whatsapp_status, verified_at)
               VALUES (:phone, :name, :role, :whatsapp_status, :verified_at)
               ON CONFLICT(phone) DO UPDATE SET
                 name=excluded.name, role=excluded.role, whatsapp_status=excluded.whatsapp_status, verified_at=excluded.verified_at""",
            rec,
        )
        # Keep customers.has_whatsapp in sync if customer exists
        has_wa = 0 if rec["whatsapp_status"] in ("no_whatsapp", "inactive", "unregistered", "blocked") else 1
        conn.execute("UPDATE customers SET has_whatsapp = ? WHERE phone = ?", (has_wa, p))
        sync_rows.append(rec)
    conn.commit()
    if sync:
        supabase_sync.async_upsert("whatsapp_directory", sync_rows, "phone")
    return sync_rows
