"""Customer Memory Engine:
1. Resolve 'same as last time' / 'the usual' (whole-order) and 'wohi <item> jo pichli baar liya tha' (item-scoped).
2. Persist owner corrections into `owner_corrections`, `customer_preferences`, and `catalog.aliases_json` so future matching learns immediately."""
import json, re
from rapidfuzz import fuzz
from src.shop import db, supabase_sync

WHOLE_REPEAT_RE = re.compile(
    r"\b(same\s+as\s+last\s+time|the\s+usual|usual\s+order|repeat\s+last\s+order|"
    r"pichli\s+baar\s+wala\s+order|wohi\s+purana\s+order|پچھلی\s+بار\s+والا\s+آرڈر)\b",
    re.IGNORECASE,
)

SCOPED_REPEAT_RE = re.compile(
    r"\b(pichli\s+baar|pichla|last\s+time|wohi\s+\w+|same\s+\w+\s+as\s+last|پچھلی\s+بار|وہی)\b",
    re.IGNORECASE,
)


def get_last_order(conn, phone):
    norm_p = db.normalize_phone(phone)
    ord_row = conn.execute(
        """SELECT * FROM orders
           WHERE phone = ? AND status IN ('confirmed', 'packed', 'delivered')
           ORDER BY created_at DESC LIMIT 1""",
        (norm_p,),
    ).fetchone()
    if not ord_row:
        return None
    lines = [
        dict(r)
        for r in conn.execute("SELECT * FROM order_lines WHERE order_id = ? AND change_tag != 'removed'", (ord_row["order_id"],)).fetchall()
    ]
    return {"order": dict(ord_row), "lines": lines}


def is_whole_order_repeat(raw_text):
    txt = (raw_text or "").strip()
    if not WHOLE_REPEAT_RE.search(txt):
        return False
    # Ensure it's a whole-order repeat rather than a multi-item list with one pichli-baar item
    comma_parts = [p.strip() for p in re.split(r"[,،]|\baur\b|\band\b", txt, flags=re.I) if p.strip()]
    return len(comma_parts) <= 1


def is_scoped_item_repeat(raw_clause):
    return bool(SCOPED_REPEAT_RE.search(raw_clause or ""))


def resolve_whole_last_order(conn, phone):
    last = get_last_order(conn, phone)
    if not last or not last["lines"]:
        return None
    summary = ", ".join(f"{ln['qty']:g} {ln['unit']} {ln['item_name']}" for ln in last["lines"])
    return {
        "last_order_id": last["order"]["order_id"],
        "lines": last["lines"],
        "confirmation_prompt": f"Last time: {summary}. Same?",
    }


def resolve_scoped_last_item(conn, phone, item_hint):
    """Resolve e.g. 'wohi doodh jo pichli baar liya tha' against the customer's past order lines."""
    norm_p = db.normalize_phone(phone)
    past_lines = conn.execute(
        """SELECT ol.*, c.category, c.aliases_json, c.name AS cat_name
           FROM order_lines ol
           JOIN orders o ON o.order_id = ol.order_id
           LEFT JOIN catalog c ON c.sku = ol.sku
           WHERE o.phone = ? AND o.status IN ('confirmed', 'packed', 'delivered')
           ORDER BY o.created_at DESC""",
        (norm_p,),
    ).fetchall()
    if not past_lines:
        return None

    hint = (item_hint or "").strip().lower()
    # Strip repeat filler words to isolate the commodity noun (e.g., "doodh")
    clean_hint = re.sub(
        r"\b(wohi|wahi|jo|pichli|baar|liya|tha|thi|thay|last|time|same|wala|wali|aur|and)\b",
        " ",
        hint,
        flags=re.I,
    )
    clean_hint = re.sub(r"\s+", " ", clean_hint).strip() or hint

    best_row = None
    best_score = 0.0
    for r in past_lines:
        d = dict(r)
        aliases = json.loads(d.get("aliases_json") or "[]")
        targets = [d.get("raw_item") or "", d.get("item_name") or "", d.get("category") or ""] + aliases
        sc = max((fuzz.WRatio(clean_hint, t.lower()) for t in targets if t), default=0.0)
        if sc > best_score:
            best_score = sc
            best_row = d

    if best_row and best_score >= 65.0:
        return {
            "sku": best_row["sku"],
            "item_name": best_row["item_name"],
            "qty": float(best_row["qty"]),
            "unit": best_row["unit"],
            "confirmation_prompt": f"Last time you ordered {best_row['qty']:g} {best_row['unit']} {best_row['item_name']}. Same?",
        }
    return None


def record_purchase_history(conn, phone, order_lines_rows):
    """Increment `customer_preferences.order_count` when an order is confirmed."""
    norm_p = db.normalize_phone(phone)
    cat_map = {r["sku"]: r for r in db.get_catalog(conn)}
    sync_rows = []
    for ln in order_lines_rows:
        if ln.get("change_tag") == "removed":
            continue
        sku = ln["sku"]
        c = cat_map.get(sku, {})
        terms = {str(ln.get("raw_item") or "").lower(), str(c.get("category") or "").lower()} - {""}
        for t in terms:
            pkey = f"{norm_p}|{t}|{sku}"
            conn.execute(
                """INSERT INTO customer_preferences (pref_key, phone, generic_term, sku, order_count, last_qty, last_unit, owner_boost)
                   VALUES (?, ?, ?, ?, 1, ?, ?, 0)
                   ON CONFLICT(pref_key) DO UPDATE SET
                     order_count = customer_preferences.order_count + 1,
                     last_qty = excluded.last_qty,
                     last_unit = excluded.last_unit""",
                (pkey, norm_p, t, sku, float(ln["qty"]), ln["unit"]),
            )
            row = dict(conn.execute("SELECT * FROM customer_preferences WHERE pref_key = ?", (pkey,)).fetchone())
            sync_rows.append(row)
    conn.commit()
    supabase_sync.async_upsert("customer_preferences", sync_rows, "pref_key")


def apply_owner_correction(conn, raw_phrase, corrected_sku, phone="", wrong_sku="", note=""):
    """Persist an owner's SKU mapping correction so future orders for `raw_phrase` rank `corrected_sku` #1."""
    phrase = str(raw_phrase or "").strip().lower()
    sku = str(corrected_sku or "").strip().upper()
    norm_p = db.normalize_phone(phone) if phone else "*"
    ts = db.now_iso()

    cur = conn.execute(
        """INSERT INTO owner_corrections (ts, phone, raw_phrase, wrong_sku, corrected_sku, note)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (ts, norm_p, phrase, str(wrong_sku or "").upper(), sku, note),
    )
    cid = cur.lastrowid

    # Boost both customer-specific (if phone provided) and global ('*') preference weights
    scopes = [norm_p, "*"] if norm_p != "*" else ["*"]
    pref_sync = []
    for sc_phone in scopes:
        pkey = f"{sc_phone}|{phrase}|{sku}"
        conn.execute(
            """INSERT INTO customer_preferences (pref_key, phone, generic_term, sku, order_count, last_qty, last_unit, owner_boost)
               VALUES (?, ?, ?, ?, 0, 1, '', 3)
               ON CONFLICT(pref_key) DO UPDATE SET owner_boost = customer_preferences.owner_boost + 3""",
            (pkey, sc_phone, phrase, sku),
        )
        pref_sync.append(dict(conn.execute("SELECT * FROM customer_preferences WHERE pref_key = ?", (pkey,)).fetchone()))

    # Also append `phrase` to catalog aliases if not already present
    cat_row = conn.execute("SELECT * FROM catalog WHERE sku = ?", (sku,)).fetchone()
    if cat_row and phrase:
        aliases = json.loads(cat_row["aliases_json"] or "[]")
        if phrase not in [a.lower() for a in aliases]:
            aliases.append(phrase)
            conn.execute("UPDATE catalog SET aliases_json = ? WHERE sku = ?", (json.dumps(aliases, ensure_ascii=False), sku))

    conn.commit()
    supabase_sync.async_upsert(
        "owner_corrections",
        [{"id": cid, "ts": ts, "phone": norm_p, "raw_phrase": phrase, "wrong_sku": wrong_sku, "corrected_sku": sku, "note": note}],
        "id",
    )
    supabase_sync.async_upsert("customer_preferences", pref_sync, "pref_key")
    return {"correction_id": cid, "phrase": phrase, "corrected_sku": sku, "phone": norm_p}
