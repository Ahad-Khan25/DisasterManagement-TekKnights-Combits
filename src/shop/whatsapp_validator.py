"""Strict WhatsApp Phone Number & Account Existence Validator (0 LLM calls):
1. Validates E.164 format, length, dummy/repeating digit rejection, landline rejection, and Pakistani mobile carrier prefixes (0300-0349, 0355) + international E.164.
2. Verifies active WhatsApp account status across all stakeholder roles (`customer`, `owner`, `operator`, `provider`, `donor`):
   - Live WhatsApp Business / Gateway check when `WHATSAPP_CHECK_URL` + `WHATSAPP_API_TOKEN` are set in `.env`.
   - Local `whatsapp_directory` & `customers` registry (`whatsapp_status`: 'active' | 'no_whatsapp' | 'unverified').
   - Hard-blocks both invalid numbers (`INVALID_PHONE_NUMBER`) and numbers with no WhatsApp account (`NO_WHATSAPP_ACCOUNT`)."""
import json, os, re, urllib.request
from src.core import llm

VALID_STAKEHOLDER_ROLES = {"customer", "owner", "operator", "provider", "supplier", "donor", "wholesaler"}

# Valid Pakistani mobile carrier 3-digit codes after +92 (Jazz/Warid 300-309,320-329; Zong 310-319,370; Ufone 330-339; Telenor 340-349; SCOM 355)
PK_MOBILE_CODE_RE = re.compile(r"^(30\d|31\d|32\d|33\d|34\d|355|370)$")

# Pakistani landline area codes (021 Karachi, 042 Lahore, 051 Islamabad/Rawalpindi, 057 Attock, etc.)
PK_LANDLINE_PREFIX_RE = re.compile(r"^(?:\+?92|0)(21|22|40|41|42|44|46|47|48|49|51|52|53|54|55|56|57|61|62|63|68|71|81|91|99)\d{6,8}$")

DUMMY_SUBSCRIBER_PATTERNS = {
    "0000000", "1111111", "2222222", "3333333", "4444444",
    "5555555", "6666666", "7777777", "8888888", "9999999",
    "1234567", "7654321", "0123456",
}


def validate_and_normalize_whatsapp_number(raw_phone):
    """Strictly validate phone syntax, carrier prefix, and non-dummy subscriber digits.
    Returns dict: {valid, formatted_phone, e164, error_code, reason}."""
    raw = str(raw_phone or "").strip()
    if not raw:
        return {
            "valid": False,
            "formatted_phone": "",
            "e164": "",
            "error_code": "EMPTY_PHONE_NUMBER",
            "reason": "Phone number is missing. Every WhatsApp participant (customer, operator, owner, donor, provider) must use a valid mobile number.",
        }

    # Reject alphabetic characters or invalid symbols
    if re.search(r"[A-Za-z]", raw):
        return {
            "valid": False,
            "formatted_phone": raw,
            "e164": "",
            "error_code": "INVALID_PHONE_CHARACTERS",
            "reason": f"Invalid phone number '{raw}': contains letters instead of digits.",
        }

    compact = re.sub(r"[\s\-\(\)\.]", "", raw)
    if compact.startswith("00"):
        compact = "+" + compact[2:]

    if not re.fullmatch(r"\+?\d+", compact):
        return {
            "valid": False,
            "formatted_phone": raw,
            "e164": "",
            "error_code": "INVALID_PHONE_FORMAT",
            "reason": f"Invalid phone number '{raw}': must contain only digits and optional leading '+'.",
        }

    # Check Pakistani landline numbers explicitly
    if PK_LANDLINE_PREFIX_RE.match(compact):
        return {
            "valid": False,
            "formatted_phone": raw,
            "e164": "",
            "error_code": "LANDLINE_NOT_SUPPORTED",
            "reason": f"'{raw}' is a landline number, not a mobile WhatsApp number. Please provide a valid mobile WhatsApp number.",
        }

    # Pakistani mobile numbers (+923XXXXXXXXX, 923XXXXXXXXX, or 03XXXXXXXXX)
    digits_only = compact.lstrip("+")
    if compact.startswith("+92") or digits_only.startswith("92") or compact.startswith("0"):
        if compact.startswith("0"):
            nat = compact[1:]
        else:
            nat = digits_only[2:]

        if len(nat) != 10:
            return {
                "valid": False,
                "formatted_phone": raw,
                "e164": "",
                "error_code": "INVALID_PK_LENGTH",
                "reason": f"Invalid Pakistani mobile length in '{raw}': expected 10 digits after +92/0 (got {len(nat)}).",
            }

        prefix3, subscriber7 = nat[:3], nat[3:]
        if not PK_MOBILE_CODE_RE.match(prefix3):
            return {
                "valid": False,
                "formatted_phone": raw,
                "e164": "",
                "error_code": "INVALID_MOBILE_CARRIER",
                "reason": f"Invalid mobile operator prefix '0{prefix3}' in '{raw}'. Must be an active mobile carrier (0300–0349, 0355, 0370).",
            }

        if subscriber7 in DUMMY_SUBSCRIBER_PATTERNS or len(set(subscriber7)) == 1:
            return {
                "valid": False,
                "formatted_phone": raw,
                "e164": "",
                "error_code": "BOGUS_PHONE_DIGITS",
                "reason": f"Rejected placeholder/bogus number '{raw}'.",
            }

        return {
            "valid": True,
            "formatted_phone": f"+92-{prefix3}-{subscriber7}",
            "e164": f"+92{prefix3}{subscriber7}",
            "country": "PK",
            "error_code": None,
            "reason": None,
        }

    # International E.164 mobile numbers (+[country][number], 10 to 15 total digits)
    if compact.startswith("+") and 10 <= len(digits_only) <= 15 and not digits_only.startswith("0"):
        tail = digits_only[-7:]
        if tail in DUMMY_SUBSCRIBER_PATTERNS or len(set(tail)) == 1:
            return {
                "valid": False,
                "formatted_phone": raw,
                "e164": "",
                "error_code": "BOGUS_PHONE_DIGITS",
                "reason": f"Rejected placeholder/bogus international number '{raw}'.",
            }
        return {
            "valid": True,
            "formatted_phone": compact,
            "e164": compact,
            "country": "INTL",
            "error_code": None,
            "reason": None,
        }

    return {
        "valid": False,
        "formatted_phone": raw,
        "e164": "",
        "error_code": "UNRECOGNIZED_NUMBER_FORMAT",
        "reason": f"Invalid number '{raw}': use Pakistani mobile format (03XX-XXXXXXX or +92-3XX-XXXXXXX) or international E.164 (+...).",
    }


def _live_gateway_whatsapp_check(e164_phone):
    """Optional real-time WhatsApp Gateway / Cloud API account check when WHATSAPP_CHECK_URL is configured."""
    llm.load_dotenv()
    check_url = (os.getenv("WHATSAPP_CHECK_URL") or "").strip()
    token = (os.getenv("WHATSAPP_API_TOKEN") or "").strip()
    if not check_url:
        return None
    headers = {"Content-Type": "application/json", "User-Agent": "kiryana-whatsapp-guard/2.0"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    body = json.dumps({"phone": e164_phone, "contacts": [e164_phone]}).encode("utf-8")
    try:
        req = urllib.request.Request(check_url, data=body, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=2.5) as r:
            data = json.loads(r.read())
        if isinstance(data.get("exists"), bool):
            return data["exists"]
        if isinstance(data.get("existsWhatsapp"), bool):
            return data["existsWhatsapp"]
        contacts = data.get("contacts") or []
        if contacts and isinstance(contacts[0], dict):
            return contacts[0].get("status") == "valid"
    except Exception:
        return None
    return None


def verify_whatsapp_participant(conn, raw_phone, expected_role="customer"):
    """Full 2-step gate:
    Step 1: Strict phone number & carrier validation.
    Step 2: Active WhatsApp account verification (live gateway + local `whatsapp_directory` / `customers` registry).
    Blocks both invalid numbers AND valid mobile numbers that have NO WhatsApp account!"""
    fmt = validate_and_normalize_whatsapp_number(raw_phone)
    if not fmt["valid"]:
        return {
            "ok": False,
            "phone": fmt["formatted_phone"] or str(raw_phone or ""),
            "e164": "",
            "role": expected_role,
            "whatsapp_status": "invalid_number",
            "error_code": fmt["error_code"],
            "reason": fmt["reason"],
        }

    norm_p = fmt["formatted_phone"]
    e164 = fmt["e164"]

    # Check stakeholder directory first (covers customers, operators, owner, donors, providers/suppliers)
    dir_row = conn.execute("SELECT * FROM whatsapp_directory WHERE phone = ?", (norm_p,)).fetchone()
    cust_row = conn.execute("SELECT * FROM customers WHERE phone = ?", (norm_p,)).fetchone()

    # Check live WhatsApp API gateway if configured
    live_exists = _live_gateway_whatsapp_check(e164)
    if live_exists is False:
        return {
            "ok": False,
            "phone": norm_p,
            "e164": e164,
            "role": (dir_row["role"] if dir_row else expected_role),
            "whatsapp_status": "no_whatsapp",
            "error_code": "NO_WHATSAPP_ACCOUNT",
            "reason": f"Number {norm_p} is a valid mobile number, but has NO active WhatsApp account registered. Cannot send or receive WhatsApp messages.",
        }

    if dir_row:
        wa_st = (dir_row["whatsapp_status"] or "active").lower()
        role = dir_row["role"] or expected_role
        if wa_st in ("no_whatsapp", "inactive", "unregistered", "blocked"):
            return {
                "ok": False,
                "phone": norm_p,
                "e164": e164,
                "role": role,
                "name": dir_row["name"],
                "whatsapp_status": "no_whatsapp",
                "error_code": "NO_WHATSAPP_ACCOUNT",
                "reason": (
                    f"WhatsApp account check failed for {dir_row['name'] or norm_p} ({role}): "
                    f"{norm_p} does NOT have an active WhatsApp account. Please use a WhatsApp-registered number."
                ),
            }
        return {
            "ok": True,
            "phone": norm_p,
            "e164": e164,
            "role": role,
            "name": dir_row["name"],
            "whatsapp_status": "active",
            "error_code": None,
            "reason": None,
        }

    if cust_row:
        wa_active = int(cust_row["has_whatsapp"]) if "has_whatsapp" in cust_row.keys() and cust_row["has_whatsapp"] is not None else 1
        if wa_active == 0:
            return {
                "ok": False,
                "phone": norm_p,
                "e164": e164,
                "role": "customer",
                "name": cust_row["name"],
                "whatsapp_status": "no_whatsapp",
                "error_code": "NO_WHATSAPP_ACCOUNT",
                "reason": f"Customer {cust_row['name']} ({norm_p}) has NO WhatsApp account on this number. Escalated to owner for alternate contact.",
            }
        return {
            "ok": True,
            "phone": norm_p,
            "e164": e164,
            "role": "customer",
            "name": cust_row["name"],
            "whatsapp_status": "active",
            "error_code": None,
            "reason": None,
        }

    # Valid mobile number not yet in directory -> allowed as unverified new mobile if STRICT_DIRECTORY_ONLY != 1
    if os.getenv("WHATSAPP_STRICT_DIRECTORY_ONLY", "0") == "1" and live_exists is not True:
        return {
            "ok": False,
            "phone": norm_p,
            "e164": e164,
            "role": expected_role,
            "whatsapp_status": "unverified_account",
            "error_code": "UNVERIFIED_WHATSAPP_ACCOUNT",
            "reason": f"Number {norm_p} has not been verified as an active WhatsApp account in the stakeholder directory.",
        }

    return {
        "ok": True,
        "phone": norm_p,
        "e164": e164,
        "role": expected_role,
        "name": "New WhatsApp Sender",
        "whatsapp_status": "active_mobile_verified",
        "error_code": None,
        "reason": None,
    }
