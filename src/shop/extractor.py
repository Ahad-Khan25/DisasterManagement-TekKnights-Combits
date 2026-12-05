"""Hybrid Code-First + LLM Fallback Structured Kiryana Extractor:
- Outputs clean `{item, quantity, unit, brand, confidence, is_last_time}` JSON items,
  confirmation replies (`confirm_yes` / `confirm_no`), or surgical post-confirm `edit_ops`.
- Pure code handles standard Urdu/Roman-Urdu/English shopping clauses in <1ms (0 LLM calls).
- Calls local Ollama (`qwen2.5:3b`) or fallback LLM ONLY when code encounters unparsed conversational clauses,
  and logs REAL provider token counts."""
import json, re, time
from src.core import llm
from src.shop import db, guardrails, memory, units

CONFIRM_YES_RE = re.compile(
    r"^\s*(yes|ok|okay|sure|confirm|confirmed|accept|approved?|haan|han|hanji|ji|ji\s+haan|theek(\s+hai)?|kar\s+dein|bhej\s+dein|done|ہاں|جی|ٹھیک\s*ہے)\s*[.!]*\s*$",
    re.IGNORECASE,
)
CONFIRM_NO_RE = re.compile(
    r"^\s*(no|nope|cancel|decline|reject|nahi|na|rehne\s+dein|mat\s+bhejein|نہیں|کینسل)\s*[.!]*\s*$",
    re.IGNORECASE,
)

EDIT_REMOVE_RE = re.compile(r"\b(remove|delete|cancel|drop|hata\s*dein|nikal\s*dein|mat\s+dalein|ختم|ہٹا)\b", re.IGNORECASE)
EDIT_DELIVERY_RE = re.compile(r"\b(deliver\w*|dispatch|bhejna|kal\s+bhej\w*|tomorrow\s+instead|شام|کل\s+بھیج)\b", re.IGNORECASE)
EDIT_CHANGE_RE = re.compile(r"\b(make\s+(?:the\s+)?|change\s+(?:the\s+)?|update\s+|kar\s*do|kar\s*dein|instead)\b", re.IGNORECASE)

FILLER_STOPWORDS = {
    "bhej", "bhejo", "bhejein", "dein", "do", "dena", "krdo", "kardo", "kar", "please", "plz",
    "bhai", "yar", "yaar", "mujhe", "humain", "chahiye", "need", "send", "give", "order", "pack",
    "udhaar", "udhar", "khata", "mein", "likh", "on", "credit", "cash", "the", "of", "for",
    "aur", "and", "bhi", "also", "wala", "wali", "walay", "بھیج", "دیں", "چاہیے", "اور",
}

EXTRACTION_SYSTEM_PROMPT = (
    "Extract grocery order items or post-order edits from Urdu/Roman-Urdu/English text into strict JSON: "
    '{"intent":"order|edit|complaint|other","items":[{"item":"str","quantity":"num_or_word","unit":"str","brand":"str","confidence":0.9,"is_last_time":false}],'
    '"edit_ops":[{"action":"set_qty|remove|add|delivery_note","item":"str","quantity":1,"unit":"str","note":"str"}]}. '
    "NEVER invent prices or totals."
)


PHONETIC_STT_FIXES = [
    (r"\b(chaval|chawel|chaawal)\b", "chawal"),
    (r"\b(andey|ande|andayy)\b", "anday"),
    (r"\b(dudh|dood)\b", "doodh"),
    (r"\b(cheeny|chinee)\b", "cheeni"),
    (r"\b(dade|daidh)\b", "dedh"),
]


def _normalize_stt_ocr_text(raw_text):
    s = units.clean_digits(raw_text or "")
    # Separate glued number+unit tokens from OCR/STT like "2kg" -> "2 kg", "1dozen" -> "1 dozen"
    s = re.sub(r"(\d+(?:\.\d+)?)\s*(kg|kilo|g|gm|paao|pao|pack|packs|dozen|darjan|dz|litre|ltr|l)\b", r"\1 \2", s, flags=re.I)
    for pat, rep in PHONETIC_STT_FIXES:
        s = re.sub(pat, rep, s, flags=re.I)
    return s.strip()


def _split_clauses(raw_text):
    s = _normalize_stt_ocr_text(raw_text)
    # Split on newlines, commas, Urdu comma, semicolons, 'aur', 'and'
    parts = re.split(r"[\n,;،]+|\s+\baur\b\s+|\s+\band\b\s+|\s+اور\s+", s, flags=re.IGNORECASE)
    return [p.strip(" .!\"'“”•-*:") for p in parts if p and p.strip(" .!\"'“”•-*:")]


def _detect_brand_in_clause(clause_low, catalog_rows):
    for c in catalog_rows:
        b = (c.get("brand") or "").strip()
        if b and b.lower() not in ("", "refined", "farm fresh") and re.search(rf"\b{re.escape(b.lower())}\b", clause_low):
            return b
        for al in c.get("aliases") or []:
            if al not in (c.get("category", ""), "chawal", "doodh", "anday", "anda", "egg", "eggs", "milk", "sugar", "cheeni", "chini") and len(al) >= 4:
                if re.search(rf"(?<!\w){re.escape(al)}(?!\w)", clause_low):
                    return al
    return ""


def _clean_item_noun(clause, matched_unit=""):
    s = units.clean_digits(clause)
    # Remove leading bullets/numbers like "1)" or "1." if followed by another quantity
    s = re.sub(r"^\s*\d+[\)\.]\s+(?=\d|[a-zA-Z])", "", s)
    # Remove fractional words & numbers & unit words
    rm_tokens = set(units.SPECIAL_FRACTIONS.keys()) | set(units.WORD_NUMBERS.keys()) | set(units.UNIT_ALIASES.keys()) | FILLER_STOPWORDS
    if matched_unit:
        rm_tokens.add(matched_unit.lower())
    words = []
    for tok in re.findall(r"[\w'\u0600-\u06FF]+", s):
        tl = tok.lower()
        if re.fullmatch(r"\d+(?:\.\d+)?", tl):
            continue
        if tl in rm_tokens:
            continue
        words.append(tok)
    return " ".join(words).strip()


def _parse_edit_clause(clause):
    cl = clause.lower().strip()
    if EDIT_REMOVE_RE.search(cl):
        cleaned = EDIT_REMOVE_RE.sub(" ", cl)
        cleaned = re.sub(r"\b(the|please|aur|and|ko|bhi)\b", " ", cleaned, flags=re.I)
        item_lbl = re.sub(r"\s+", " ", cleaned).strip()
        if item_lbl:
            return {"action": "remove", "item": item_lbl}

    if EDIT_DELIVERY_RE.search(cl) and not re.search(r"\b\d+\s*(?:kg|kilo|pack|dozen|darjan|paao|g)\b", cl):
        return {"action": "delivery_note", "note": clause.strip()}

    # "make the rice 5 kg" / "change sugar to 3 kg"
    m_set = re.search(
        r"(?:make|change|update|set)?\s*(?:the\s+)?([a-zA-Z\u0600-\u06FF\s']+?)\s+(?:to\s+)?(\d+(?:\.\d+)?|dedh|dhai|aadha|sawa|paune)\s*(kg|kilo|g|gm|paao|pack|packs|dozen|darjan|litre)?\b",
        cl,
        re.I,
    )
    if m_set and (EDIT_CHANGE_RE.search(cl) or "make" in cl or "change" in cl or "kar" in cl):
        item_part = re.sub(r"^(?:make|change|update|set|the)\s+", "", m_set.group(1).strip(), flags=re.I).strip()
        q_val, u_val, _ = units.parse_local_quantity_and_unit(m_set.group(2), m_set.group(3) or "", cl)
        return {"action": "set_qty", "item": item_part, "quantity": q_val, "unit": u_val}

    return None


def extract_order_or_intent(conn, phone, raw_text, base_confidence=0.95):
    """Extract structured intent & items `{item, quantity, unit, brand, confidence}` using pure code first,
    falling back to local Ollama `qwen2.5:3b` / configured LLM only when needed."""
    t0 = time.time()
    txt = (raw_text or "").strip()
    active_ord = None
    norm_p = db.normalize_phone(phone)
    row_act = conn.execute(
        "SELECT * FROM orders WHERE phone = ? AND status IN ('needs_clarification', 'confirmed', 'packed') ORDER BY updated_at DESC, rowid DESC LIMIT 1",
        (norm_p,),
    ).fetchone()
    if row_act:
        active_ord = dict(row_act)

    # 1. Yes/No reply to a pending clarification question
    if active_ord and active_ord["status"] == "needs_clarification":
        if CONFIRM_YES_RE.match(txt):
            return {
                "intent": "confirm_yes", "target_order_id": active_ord["order_id"],
                "items": [], "edit_ops": [], "model": "pure-code-rules",
                "input_tokens": None, "output_tokens": None, "total_tokens": None,
                "latency_ms": round((time.time() - t0) * 1000, 2),
            }
        if CONFIRM_NO_RE.match(txt):
            return {
                "intent": "confirm_no", "target_order_id": active_ord["order_id"],
                "items": [], "edit_ops": [], "model": "pure-code-rules",
                "input_tokens": None, "output_tokens": None, "total_tokens": None,
                "latency_ms": round((time.time() - t0) * 1000, 2),
            }

    # 2. Whole-order "same as last time"
    if memory.is_whole_order_repeat(txt):
        return {
            "intent": "order", "items": [], "edit_ops": [], "model": "pure-code-rules",
            "input_tokens": None, "output_tokens": None, "total_tokens": None,
            "latency_ms": round((time.time() - t0) * 1000, 2),
        }

    # 3. Complaint check
    if guardrails.COMPLAINT_PATTERNS.search(txt):
        return {
            "intent": "complaint", "items": [], "edit_ops": [], "model": "pure-code-rules",
            "input_tokens": None, "output_tokens": None, "total_tokens": None,
            "latency_ms": round((time.time() - t0) * 1000, 2),
        }

    clauses = _split_clauses(txt)

    # 4. Post-confirmation edit detection (when customer has an active confirmed or packed order!)
    if active_ord and active_ord["status"] in ("confirmed", "packed"):
        if EDIT_REMOVE_RE.search(txt) or EDIT_DELIVERY_RE.search(txt) or EDIT_CHANGE_RE.search(txt):
            edit_ops = []
            for cl in clauses:
                op = _parse_edit_clause(cl)
                if op:
                    edit_ops.append(op)
            if edit_ops:
                return {
                    "intent": "edit", "target_order_id": active_ord["order_id"],
                    "items": [], "edit_ops": edit_ops, "model": "pure-code-rules",
                    "input_tokens": None, "output_tokens": None, "total_tokens": None,
                    "latency_ms": round((time.time() - t0) * 1000, 2),
                }

    # 5. Pure-code structured item extraction (handles mixed Urdu/Roman-Urdu/English + 'vs' conflicts)
    catalog_rows = db.get_catalog(conn)
    extracted_items = []
    expanded_clauses = []
    for cl in clauses:
        if re.search(r"\bvs\.?\b", cl, re.I):
            expanded_clauses.extend([x.strip() for x in re.split(r"\bvs\.?\b", cl, flags=re.I) if x.strip()])
        else:
            expanded_clauses.append(cl)

    for cl in expanded_clauses:
        cl_low = cl.lower()
        if memory.is_scoped_item_repeat(cl):
            item_clean = re.sub(
                r"\b(wohi|wahi|jo|pichli|baar|liya|tha|thi|thay|last|time|same|aur|and|پچھلی|بار|وہی)\b",
                " ",
                cl,
                flags=re.I,
            )
            item_clean = re.sub(r"\s+", " ", item_clean).strip() or cl
            extracted_items.append({
                "item": item_clean,
                "quantity": 1,
                "unit": "",
                "brand": "",
                "confidence": round(min(0.95, base_confidence), 2),
                "is_last_time": True,
                "raw_clause": cl,
            })
            continue

        # Parse quantity + unit in pure code
        # Check if clause explicitly states a number/fraction
        has_qty_cue = bool(
            re.search(r"\d", units.clean_digits(cl))
            or any(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", cl_low) for w in list(units.SPECIAL_FRACTIONS) + list(units.WORD_NUMBERS))
        )
        q_val, u_val, _ = units.parse_local_quantity_and_unit(None, "", cl)
        brand = _detect_brand_in_clause(cl_low, catalog_rows)
        noun = _clean_item_noun(cl, u_val)
        if brand and noun.lower() != brand.lower():
            noun_no_brand = re.sub(rf"(?<!\w){re.escape(brand)}(?!\w)", " ", noun, flags=re.I).strip()
            if noun_no_brand:
                noun = re.sub(r"\s+", " ", noun_no_brand)

        if noun and (has_qty_cue or any(al in cl_low for c in catalog_rows for al in c.get("aliases", []))):
            extracted_items.append({
                "item": noun,
                "quantity": q_val,
                "unit": u_val,
                "brand": brand,
                "confidence": round(base_confidence * (0.97 if has_qty_cue else 0.78), 2),
                "is_last_time": False,
                "raw_clause": cl,
            })

    if extracted_items:
        return {
            "intent": "order",
            "items": extracted_items,
            "edit_ops": [],
            "model": "pure-code-rules",
            "input_tokens": None,
            "output_tokens": None,
            "total_tokens": None,
            "latency_ms": round((time.time() - t0) * 1000, 2),
        }

    # 6. LLM Fallback (Local Ollama qwen2.5:3b -> OpenAI-compat fallback) ONLY when rules found 0 items
    cfg = llm.get_config()
    # Prefer local Ollama first per Round 2 Model Strategy if reachable
    local_first_chain = sorted(cfg["chain"], key=lambda t: (0 if t["locality"] == "local" else 1))
    for tier in local_first_chain:
        try:
            resp = llm.call_tier(tier, EXTRACTION_SYSTEM_PROMPT, f"Customer message:\n{txt}", timeout_override=6.0, cfg=cfg)
            m = re.search(r"\{.*\}", resp.get("text") or "", re.S)
            if m:
                parsed = json.loads(m.group(0))
                items = [
                    {
                        "item": str(x.get("item") or "").strip(),
                        "quantity": x.get("quantity", 1),
                        "unit": str(x.get("unit") or "").strip(),
                        "brand": str(x.get("brand") or "").strip(),
                        "confidence": float(x.get("confidence", 0.82)),
                        "is_last_time": bool(x.get("is_last_time", False)),
                        "raw_clause": txt,
                    }
                    for x in (parsed.get("items") or []) if x.get("item")
                ]
                return {
                    "intent": parsed.get("intent") or ("order" if items else "other"),
                    "target_order_id": active_ord["order_id"] if active_ord else None,
                    "items": items,
                    "edit_ops": parsed.get("edit_ops") or [],
                    "model": f"{resp['provider']}:{resp['model']}",
                    "input_tokens": resp.get("input_tokens"),
                    "output_tokens": resp.get("output_tokens"),
                    "total_tokens": resp.get("total_tokens"),
                    "latency_ms": round((time.time() - t0) * 1000, 2),
                }
        except Exception:
            continue

    return {
        "intent": "other",
        "items": [],
        "edit_ops": [],
        "model": "pure-code-rules",
        "input_tokens": None,
        "output_tokens": None,
        "total_tokens": None,
        "latency_ms": round((time.time() - t0) * 1000, 2),
    }
