"""Pure-code local South Asian kiryana unit & fraction normalizer (0 LLM calls).
Handles: dedh=1.5, dhai=2.5, sawa=1.25 (+N.25), paune=0.75 (N-0.25), aadha=0.5,
paao=250g (0.25kg), darjan/dozen=12, man/maund=40kg, Urdu script digits & words, and base-unit conversion."""
import re

URDU_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")

WORD_NUMBERS = {
    "ek": 1.0, "aik": 1.0, "one": 1.0, "a": 1.0, "an": 1.0, "ایک": 1.0,
    "do": 2.0, "two": 2.0, "دو": 2.0,
    "teen": 3.0, "three": 3.0, "تین": 3.0,
    "char": 4.0, "chaar": 4.0, "four": 4.0, "چار": 4.0,
    "panch": 5.0, "paanch": 5.0, "five": 5.0, "پانچ": 5.0,
    "chhe": 6.0, "che": 6.0, "six": 6.0, "چھ": 6.0,
    "saat": 7.0, "seven": 7.0, "سات": 7.0,
    "aath": 8.0, "eight": 8.0, "آٹھ": 8.0,
    "nau": 9.0, "nine": 9.0, "نو": 9.0,
    "das": 10.0, "ten": 10.0, "دس": 10.0,
    "gyarah": 11.0, "eleven": 11.0,
    "barah": 12.0, "twelve": 12.0, "بارہ": 12.0,
    "pandrah": 15.0, "fifteen": 15.0,
    "bees": 20.0, "twenty": 20.0,
    "pachees": 25.0, "tees": 30.0, "pachas": 50.0, "sau": 100.0,
}

SPECIAL_FRACTIONS = {
    "aadha": 0.5, "adha": 0.5, "aadhi": 0.5, "half": 0.5, "1/2": 0.5, "آدھا": 0.5, "ادھا": 0.5,
    "dedh": 1.5, "dairh": 1.5, "dearh": 1.5, "1.5": 1.5, "ڈیڑھ": 1.5,
    "dhai": 2.5, "dhaai": 2.5, "adhai": 2.5, "2.5": 2.5, "ڈھائی": 2.5,
    "sawa": 1.25, "سوا": 1.25,
    "paune": 0.75, "ponay": 0.75, "pauna": 0.75, "پونے": 0.75,
}

UNIT_ALIASES = {
    "kg": "kg", "kilo": "kg", "kilogram": "kg", "kilograms": "kg", "kgs": "kg", "کلو": "kg",
    "g": "g", "gm": "g", "gram": "g", "grams": "g", "گرام": "g",
    "paao": "paao", "pao": "paao", "pau": "paao", "پاؤ": "paao", "پاو": "paao",
    "man": "man", "maund": "man", "من": "man",
    "dozen": "dozen", "dozens": "dozen", "dz": "dozen", "darjan": "dozen", "darzan": "dozen", "درجن": "dozen",
    "pack": "pack", "packs": "pack", "packet": "pack", "packets": "pack", "pkt": "pack", "dabba": "pack", "پیک": "pack", "پیکٹ": "pack",
    "l": "litre", "ltr": "litre", "liter": "litre", "litre": "litre", "liters": "litre", "لیٹر": "litre",
    "ml": "ml",
    "piece": "piece", "pieces": "piece", "pc": "piece", "pcs": "piece", "dana": "piece", "danay": "piece", "adad": "piece", "عدد": "piece",
}


def clean_digits(text):
    return str(text or "").translate(URDU_DIGITS)


def parse_local_quantity_and_unit(raw_qty, raw_unit="", raw_phrase=""):
    """Normalize messy quantity/unit tokens into canonical (qty_float, canonical_unit, meta_dict).
    Examples:
      - ('dedh', 'dozen', 'dedh dozen anday') -> (1.5, 'dozen', {'normalized_from': 'dedh dozen'})
      - (1, 'paao', 'ek paao cheeni')         -> (250.0, 'g',   {'kg_equiv': 0.25, 'normalized_from': '1 paao'})
      - ('teen', 'paao', 'teen paao')         -> (750.0, 'g',   {'kg_equiv': 0.75})
      - (1, 'darjan', 'ek darjan anday')      -> (1.0, 'dozen', {'piece_equiv': 12})
      - ('sawa do', 'kg', 'sawa do kilo')     -> (2.25, 'kg',   {})
      - ('paune teen', 'kg', '')              -> (2.75, 'kg',   {})
    """
    phrase = clean_digits(f"{raw_qty if raw_qty is not None else ''} {raw_unit or ''} {raw_phrase or ''}").strip().lower()
    u_tok = clean_digits(raw_unit or "").strip().lower()

    # Resolve canonical unit first
    canon_unit = UNIT_ALIASES.get(u_tok, "")
    if not canon_unit:
        for tok in re.findall(r"[\w\u0600-\u06FF]+", phrase):
            if tok in UNIT_ALIASES:
                canon_unit = UNIT_ALIASES[tok]
                break

    # Resolve numeric quantity (handling compound sawa/paune/sadhe + base number, dedh, dhai, fractions, words)
    qty = None
    if isinstance(raw_qty, (int, float)) and not isinstance(raw_qty, bool):
        qty = float(raw_qty)
        # Check if raw_phrase actually said "dedh" / "dhai" / "sawa" / "aadha" while extractor passed 1
        for k_frac, v_frac in SPECIAL_FRACTIONS.items():
            if re.search(rf"(?<!\w){re.escape(k_frac)}(?!\w)", phrase) and qty == 1.0:
                qty = v_frac
                break

    if qty is None:
        rq_str = clean_digits(str(raw_qty or "")).strip().lower()
        # Compound "sawa 2" / "sawa do" -> 2.25, "paune 3" / "paune teen" -> 2.75, "sadhe 3" -> 3.5
        m_comp = re.search(r"\b(sawa|سوا|paune|ponay|پونے|sadhe|saadhe|ساڑھے)\s+(\d+(?:\.\d+)?|[a-z\u0600-\u06FF]+)", phrase)
        if m_comp:
            mod, base_s = m_comp.group(1), m_comp.group(2)
            base_n = float(base_s) if re.fullmatch(r"\d+(?:\.\d+)?", base_s) else WORD_NUMBERS.get(base_s)
            if base_n is not None:
                if mod in ("sawa", "سوا"):
                    qty = base_n + 0.25
                elif mod in ("paune", "ponay", "پونے"):
                    qty = max(0.25, base_n - 0.25)
                else:
                    qty = base_n + 0.5

        if qty is None:
            if rq_str in SPECIAL_FRACTIONS:
                qty = SPECIAL_FRACTIONS[rq_str]
            elif rq_str in WORD_NUMBERS:
                qty = WORD_NUMBERS[rq_str]
            elif re.fullmatch(r"\d+\s*/\s*\d+", rq_str):
                a, b = [float(x) for x in rq_str.split("/")]
                qty = a / b if b else 1.0
            elif re.fullmatch(r"\d+(?:\.\d+)?", rq_str):
                qty = float(rq_str)
            else:
                for k_frac, v_frac in SPECIAL_FRACTIONS.items():
                    if re.search(rf"(?<!\w){re.escape(k_frac)}(?!\w)", phrase):
                        qty = v_frac
                        break
                if qty is None:
                    m_num = re.search(r"(\d+(?:\.\d+)?)", phrase)
                    if m_num:
                        qty = float(m_num.group(1))
                    else:
                        for tok in re.findall(r"[\w\u0600-\u06FF]+", phrase):
                            if tok in WORD_NUMBERS:
                                qty = WORD_NUMBERS[tok]
                                break

    if qty is None:
        qty = 1.0

    meta = {}
    # Convert local units: paao = 250 g (0.25 kg), man = 40 kg, darjan = dozen (12 pieces)
    if canon_unit == "paao":
        grams = round(qty * 250.0, 3)
        meta["paao_count"] = qty
        meta["grams"] = grams
        meta["kg_equiv"] = round(grams / 1000.0, 4)
        return grams, "g", meta

    if canon_unit == "man":
        kg_val = round(qty * 40.0, 3)
        meta["man_count"] = qty
        return kg_val, "kg", meta

    if canon_unit == "dozen":
        meta["piece_equiv"] = round(qty * 12.0, 2)
        return qty, "dozen", meta

    return qty, canon_unit, meta


def convert_to_sku_unit(qty, unit, sku_row):
    """Convert normalized (qty, unit) to match `sku_row['base_unit']` or sub-unit.
    Returns dict: {qty_in_base, billing_qty, billing_unit, is_sub_unit, unit_conflict, conflict_question}."""
    base_u = (sku_row.get("base_unit") or "unit").lower()
    u = (unit or "").lower()

    # Missing unit: if SKU is 'dozen' (e.g. "2 anday"), flag unit ambiguity ("2 individual eggs or 2 dozen?")!
    if u in ("", "piece"):
        if base_u == "dozen":
            # Note: "2 anday" without 'dozen'/'darjan' vs SKU base_unit='dozen'
            # If user explicitly wrote 'piece'/'dana' or bare integer <= 11 without 'dozen', flag unit conflict if bare!
            is_explicit_piece = (u == "piece")
            sub_factor = float(sku_row.get("sub_unit_factor") or 12.0)
            return {
                "qty_in_base": round(qty / sub_factor, 4),
                "billing_qty": qty,
                "billing_unit": sku_row.get("sub_unit_name") or "piece",
                "is_sub_unit": True,
                "unit_conflict": (u == "" and qty <= 12),
                "conflict_question": (
                    f"Did you mean {qty:g} individual {sku_row.get('sub_unit_name') or 'pieces'} "
                    f"(Rs {qty * float(sku_row.get('sub_unit_price') or (sku_row['unit_price']/sub_factor)):,.0f}) "
                    f"or {qty:g} dozen ({int(qty * sub_factor)} pcs, Rs {qty * float(sku_row['unit_price']):,.0f}) of {sku_row['name']}?"
                ) if (u == "" and qty <= 12) else None,
            }
        return {
            "qty_in_base": qty,
            "billing_qty": qty,
            "billing_unit": base_u,
            "is_sub_unit": False,
            "unit_conflict": False,
            "conflict_question": None,
        }

    if base_u == "kg" and u == "g":
        kg_q = round(qty / 1000.0, 4)
        return {
            "qty_in_base": kg_q,
            "billing_qty": kg_q,
            "billing_unit": "kg",
            "is_sub_unit": False,
            "unit_conflict": False,
            "conflict_question": None,
        }
    if base_u == "g" and u == "kg":
        g_q = round(qty * 1000.0, 2)
        return {
            "qty_in_base": g_q,
            "billing_qty": g_q,
            "billing_unit": "g",
            "is_sub_unit": False,
            "unit_conflict": False,
            "conflict_question": None,
        }
    if base_u == "litre" and u == "ml":
        l_q = round(qty / 1000.0, 4)
        return {
            "qty_in_base": l_q,
            "billing_qty": l_q,
            "billing_unit": "litre",
            "is_sub_unit": False,
            "unit_conflict": False,
            "conflict_question": None,
        }

    # Incompatible unit check (e.g. asking "2 dozen sugar" when sugar is sold in kg)
    incompatible = (
        (base_u in ("kg", "g") and u in ("dozen", "litre", "ml"))
        or (base_u == "dozen" and u in ("kg", "g", "litre", "ml"))
        or (base_u in ("pack", "litre") and u == "dozen")
    )
    if incompatible:
        return {
            "qty_in_base": qty,
            "billing_qty": qty,
            "billing_unit": base_u,
            "is_sub_unit": False,
            "unit_conflict": True,
            "conflict_question": f"'{sku_row['name']}' is sold by {base_u}, not {u}. How many {base_u} would you like?",
        }

    return {
        "qty_in_base": qty,
        "billing_qty": qty,
        "billing_unit": base_u,
        "is_sub_unit": False,
        "unit_conflict": False,
        "conflict_question": None,
    }
