"""Code-enforced numeric grounding check and relative-date resolution (zero LLM guesswork)."""
import datetime, re

WORD_NUMS = {
    "zero": 0, "one": 1, "single": 1, "ek": 1, "a": 1, "an": 1,
    "two": 2, "both": 2, "do": 2, "pair": 2, "twice": 2,
    "three": 3, "teen": 3, "four": 4, "char": 4, "five": 5, "panch": 5,
    "six": 6, "chhe": 6, "seven": 7, "saat": 7, "eight": 8, "aath": 8,
    "nine": 9, "nau": 9, "ten": 10, "das": 10, "eleven": 11, "twelve": 12, "dozen": 12, "barah": 12,
    "fifteen": 15, "pandrah": 15, "twenty": 20, "bees": 20, "thirty": 30, "month": 30, "hafta": 7, "week": 7,
    "half": 0.5, "aadha": 0.5, "quarter": 0.25, "hundred": 100, "thousand": 1000, "hazar": 1000, "lakh": 100000,
}

MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}


def extract_numbers_in_text(source_text):
    """Return a set of float values that literally appear in `source_text` (digits, commas, k/hazar/lakh, number words, 12h->24h clock)."""
    s = (source_text or "").lower()
    allowed = set()
    # Direct numeric literals (with optional commas/decimals)
    for m in re.finditer(r"(?<![a-z])(\d[\d,]*(?:\.\d+)?)\s*(k|hazar|thousand|lakh|lac|m|million)?(?![a-z])", s):
        val = float(m.group(1).replace(",", ""))
        mult = m.group(2) or ""
        allowed.add(val)
        if mult in ("k", "hazar", "thousand"):
            allowed.add(val * 1000)
        elif mult in ("lakh", "lac"):
            allowed.add(val * 100000)
        elif mult in ("m", "million"):
            allowed.add(val * 1000000)
    # AM/PM clock conversions (e.g., "6 pm" -> 18, "8 am" -> 8, "8 pm" -> 20)
    for m in re.finditer(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", s):
        hh = int(m.group(1))
        mm = int(m.group(2) or 0)
        ap = m.group(3)
        if ap == "pm" and hh < 12:
            allowed.add(float(hh + 12))
        elif ap == "am" and hh == 12:
            allowed.add(0.0)
        allowed.add(float(hh))
        if mm:
            allowed.add(float(mm))
    # Date range span (e.g., "20 to 24 Nov" -> 5 days inclusive)
    for m in re.finditer(r"\b(\d{1,2})\s*(?:to|-|se|tak)\s*(\d{1,2})\b", s):
        a, b = int(m.group(1)), int(m.group(2))
        if 1 <= a <= b <= 31:
            allowed.add(float(b - a + 1))
            allowed.add(float(b - a))
    # Number words
    for tok in re.findall(r"[a-z]+", s):
        if tok in WORD_NUMS:
            allowed.add(float(WORD_NUMS[tok]))
    return allowed


def numbers_in_value(val):
    """Extract numeric quantities from a structured fact value (ignoring dates and string identifiers like '4x4')."""
    if isinstance(val, bool) or val is None:
        return []
    if isinstance(val, (int, float)):
        return [float(val)]
    if isinstance(val, str):
        s = val.strip()
        # Ignore ISO/MM-DD dates, HH:MM times, and pure identifiers like 4x4
        if re.fullmatch(r"(?:\d{4}-)?\d{2}-\d{2}", s) or re.fullmatch(r"\d{1,2}:\d{2}(?:-\d{1,2}:\d{2})?", s) or "4x4" in s.lower():
            return []
        return []
    if isinstance(val, list):
        out = []
        for item in val:
            out.extend(numbers_in_value(item))
        return out
    if isinstance(val, dict):
        out = []
        for k, v in val.items():
            if k in ("date", "effective_from", "effective_until", "start_date", "end_date", "open", "close", "window", "id", "msg_id"):
                continue
            out.extend(numbers_in_value(v))
        return out
    return []


def verify_fact_grounding(fact_value, source_text):
    """Check that every numeric value in `fact_value` is grounded in `source_text`."""
    nums = numbers_in_value(fact_value)
    if not nums:
        return True, []
    allowed = extract_numbers_in_text(source_text)
    unverified = []
    for n in nums:
        if n in (0.0, 1.0):
            continue
        # Match exact or percentage fraction (e.g. 0.50 vs 50)
        if any(abs(n - a) < 1e-6 or abs(n * 100 - a) < 1e-6 or abs(n - a * 100) < 1e-6 for a in allowed):
            continue
        unverified.append(n)
    return len(unverified) == 0, unverified


def parse_month_day(text, default_year=2026):
    """Parse '14 Nov', 'Nov 14', '2026-11-14', or '11-14' into 'MM-DD'."""
    s = (text or "").strip()
    if not s:
        return ""
    m = re.search(r"(?:(\d{4})-)?(\d{2})-(\d{2})\b", s)
    if m:
        mm, dd = int(m.group(2)), int(m.group(3))
        if 1 <= mm <= 12 and 1 <= dd <= 31 and not (mm == 1 and dd == 1 and "jan" not in s.lower()):
            return f"{mm:02d}-{dd:02d}"
    m = re.search(r"\b(\d{1,2})\s+([A-Za-z]{3,9})\b", s)
    if m and m.group(2).lower() in MONTHS:
        return f"{MONTHS[m.group(2).lower()]:02d}-{int(m.group(1)):02d}"
    m = re.search(r"\b([A-Za-z]{3,9})\s+(\d{1,2})\b", s)
    if m and m.group(1).lower() in MONTHS:
        return f"{MONTHS[m.group(1).lower()]:02d}-{int(m.group(2)):02d}"
    return ""


def shift_mmdd(mmdd, delta_days, year=2026):
    if not mmdd or not re.fullmatch(r"\d{2}-\d{2}", mmdd):
        return ""
    mm, dd = map(int, mmdd.split("-"))
    dt = datetime.date(year, mm, dd) + datetime.timedelta(days=delta_days)
    return f"{dt.month:02d}-{dt.day:02d}"


def resolve_relative_date(rel_text, msg_date, fallback_anchor_date):
    """Resolve 'kal', 'kal se', 'tomorrow', 'aaj', 'today', 'parson' in pure code and return (mmdd, assumption_note_or_None)."""
    rt = (rel_text or "").strip().lower()
    if not rt:
        return "", None
    direct = parse_month_day(rt)
    if direct:
        return direct, None

    anchor = msg_date or fallback_anchor_date
    assumed_anchor = None
    if not msg_date and fallback_anchor_date:
        assumed_anchor = f"Message had no explicit date; anchored relative expression '{rel_text}' to latest known message date {fallback_anchor_date}."

    if not anchor:
        return "", f"Could not anchor relative date '{rel_text}' (no known date yet)."

    if any(w in rt for w in ("parson", "day after tomorrow")):
        return shift_mmdd(anchor, 2), assumed_anchor
    if any(w in rt for w in ("kal", "tomorrow", "next day", "agle din")):
        return shift_mmdd(anchor, 1), assumed_anchor
    if any(w in rt for w in ("aaj", "today", "abhi", "now", "immediately", "foran")):
        return anchor, assumed_anchor
    return "", None
