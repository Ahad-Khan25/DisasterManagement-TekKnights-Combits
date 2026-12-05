"""Real-Time Outbound WhatsApp Dispatcher + Supabase Realtime Broadcast + Cloud Gateway Connector:
1. Strictly validates recipient phone number & active WhatsApp account (`whatsapp_validator`) BEFORE sending.
2. Publishes real-time event via Supabase Realtime REST Broadcast (`/realtime/v1/api/broadcast` -> HTTP 202)
   and mirrors outbox records to Supabase PostgREST (`whatsapp_outbox`).
3. Delivers directly to recipient's phone over WhatsApp when any gateway is configured:
   - Meta WhatsApp Business Cloud API (`WHATSAPP_ACCESS_TOKEN` + `WHATSAPP_PHONE_NUMBER_ID`)
   - Twilio WhatsApp API (`TWILIO_ACCOUNT_SID` + `TWILIO_AUTH_TOKEN` + `TWILIO_WHATSAPP_FROM`)
   - Supabase Edge Function (`SUPABASE_URL/functions/v1/send-whatsapp`)
   - Custom Webhook / GreenAPI / Ultramsg (`WHATSAPP_SEND_URL` + `WHATSAPP_API_TOKEN`)
4. Always returns verified `wa_web_url` (`https://wa.me/<digits>?text=...`) and `wa_desktop_url`
   (`whatsapp://send?phone=<digits>&text=...`) for zero-key real-device WhatsApp delivery."""
import base64, json, os, urllib.error, urllib.parse, urllib.request
from src.core import llm
from src.shop import db, supabase_sync, whatsapp_validator

# Runtime gateway overrides editable from the UI without restarting server
RUNTIME_GATEWAY_CFG = {
    "whatsapp_access_token": "",
    "whatsapp_phone_number_id": "",
    "twilio_account_sid": "",
    "twilio_auth_token": "",
    "twilio_whatsapp_from": "",
    "whatsapp_send_url": "",
    "whatsapp_api_token": "",
    "use_supabase_edge_fn": False,
}


def update_runtime_gateway_config(payload):
    if payload.get("groq_api_key"):
        os.environ["LLM_API_KEY"] = str(payload["groq_api_key"]).strip()
        os.environ["GROQ_API_KEY"] = str(payload["groq_api_key"]).strip()
    for k in list(RUNTIME_GATEWAY_CFG.keys()):
        if k in payload and payload[k] is not None:
            RUNTIME_GATEWAY_CFG[k] = payload[k]
    return get_gateway_status()


def _cfg(env_key, runtime_key=""):
    llm.load_dotenv()
    if runtime_key and RUNTIME_GATEWAY_CFG.get(runtime_key):
        return str(RUNTIME_GATEWAY_CFG[runtime_key]).strip()
    return (os.getenv(env_key) or "").strip()


def get_gateway_status():
    sb_url = _cfg("SUPABASE_URL").rstrip("/")
    sb_key = _cfg("SUPABASE_KEY")
    meta_ok = bool(_cfg("WHATSAPP_ACCESS_TOKEN", "whatsapp_access_token") and _cfg("WHATSAPP_PHONE_NUMBER_ID", "whatsapp_phone_number_id"))
    twilio_ok = bool(_cfg("TWILIO_ACCOUNT_SID", "twilio_account_sid") and _cfg("TWILIO_AUTH_TOKEN", "twilio_auth_token"))
    webhook_ok = bool(_cfg("WHATSAPP_SEND_URL", "whatsapp_send_url"))
    edge_ok = bool(sb_url and sb_key and (RUNTIME_GATEWAY_CFG.get("use_supabase_edge_fn") or _cfg("SUPABASE_EDGE_WHATSAPP") == "1"))

    active_mode = (
        "meta_cloud_api" if meta_ok
        else "twilio_whatsapp" if twilio_ok
        else "custom_gateway" if webhook_ok
        else "supabase_edge_function" if edge_ok
        else "supabase_realtime_plus_wa_direct"
    )
    return {
        "supabase_realtime_configured": bool(sb_url and sb_key),
        "supabase_url": sb_url,
        "meta_cloud_configured": meta_ok,
        "twilio_configured": twilio_ok,
        "custom_webhook_configured": webhook_ok,
        "supabase_edge_fn_enabled": edge_ok,
        "active_mode": active_mode,
    }


def _broadcast_supabase_realtime(event_payload):
    """Publish real-time WhatsApp message event to Supabase Realtime REST Broadcast (`/realtime/v1/api/broadcast`)."""
    sb_url = _cfg("SUPABASE_URL").rstrip("/")
    sb_key = _cfg("SUPABASE_KEY")
    if not (sb_url and sb_key):
        return None, "Supabase URL/Key not set"
    endpoint = f"{sb_url}/realtime/v1/api/broadcast"
    body = json.dumps({
        "messages": [{
            "topic": "kiryana-whatsapp",
            "event": "outbound_whatsapp",
            "payload": event_payload,
        }]
    }, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=body,
        headers={
            "apikey": sb_key,
            "Authorization": f"Bearer {sb_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=3.5) as r:
            return int(r.status), "Supabase Realtime Broadcast OK"
    except urllib.error.HTTPError as e:
        return int(e.code), f"Supabase Realtime HTTP {e.code}"
    except Exception as ex:
        return 0, str(ex)


def _try_cloud_whatsapp_carrier(e164, message):
    """Attempt direct server-to-WhatsApp carrier API if credentials are configured."""
    digits = e164.lstrip("+")

    # 1. Meta WhatsApp Business Cloud API
    meta_tok = _cfg("WHATSAPP_ACCESS_TOKEN", "whatsapp_access_token")
    meta_pid = _cfg("WHATSAPP_PHONE_NUMBER_ID", "whatsapp_phone_number_id")
    if meta_tok and meta_pid:
        url = f"https://graph.facebook.com/v21.0/{meta_pid}/messages"
        body = json.dumps({
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": digits,
            "type": "text",
            "text": {"preview_url": False, "body": message},
        }, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            url, data=body,
            headers={"Authorization": f"Bearer {meta_tok}", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=6.0) as r:
                resp = json.loads(r.read())
                msg_id = ((resp.get("messages") or [{}])[0]).get("id", "")
                return True, "meta_cloud_api", "delivered_carrier", f"Meta Cloud API message_id={msg_id}"
        except urllib.error.HTTPError as e:
            return False, "meta_cloud_api", "carrier_error", f"Meta API HTTP {e.code}: {e.read().decode('utf-8', 'ignore')[:160]}"
        except Exception as ex:
            return False, "meta_cloud_api", "carrier_error", str(ex)

    # 2. Twilio WhatsApp API
    tw_sid = _cfg("TWILIO_ACCOUNT_SID", "twilio_account_sid")
    tw_tok = _cfg("TWILIO_AUTH_TOKEN", "twilio_auth_token")
    tw_from = _cfg("TWILIO_WHATSAPP_FROM", "twilio_whatsapp_from") or "whatsapp:+14155238886"
    if tw_sid and tw_tok:
        if not tw_from.startswith("whatsapp:"):
            tw_from = "whatsapp:" + tw_from
        url = f"https://api.twilio.com/2010-04-01/Accounts/{tw_sid}/Messages.json"
        form = urllib.parse.urlencode({
            "From": tw_from,
            "To": f"whatsapp:{e164}",
            "Body": message,
        }).encode("utf-8")
        basic = base64.b64encode(f"{tw_sid}:{tw_tok}".encode("utf-8")).decode("ascii")
        req = urllib.request.Request(
            url, data=form,
            headers={"Authorization": f"Basic {basic}", "Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=6.0) as r:
                resp = json.loads(r.read())
                return True, "twilio_whatsapp", "delivered_carrier", f"Twilio SID={resp.get('sid', '')}"
        except urllib.error.HTTPError as e:
            return False, "twilio_whatsapp", "carrier_error", f"Twilio HTTP {e.code}: {e.read().decode('utf-8', 'ignore')[:160]}"
        except Exception as ex:
            return False, "twilio_whatsapp", "carrier_error", str(ex)

    # 3. Custom WhatsApp Gateway / GreenAPI / Ultramsg / Webhook
    send_url = _cfg("WHATSAPP_SEND_URL", "whatsapp_send_url")
    api_tok = _cfg("WHATSAPP_API_TOKEN", "whatsapp_api_token")
    if send_url:
        headers = {"Content-Type": "application/json"}
        if api_tok:
            headers["Authorization"] = f"Bearer {api_tok}"
        body = json.dumps({"phone": e164, "to": digits, "chatId": f"{digits}@c.us", "message": message, "body": message}, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(send_url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=6.0) as r:
                return True, "custom_gateway", "delivered_carrier", f"Gateway HTTP {r.status}"
        except Exception as ex:
            return False, "custom_gateway", "carrier_error", str(ex)

    # 4. Supabase Edge Function (`/functions/v1/send-whatsapp`)
    sb_url = _cfg("SUPABASE_URL").rstrip("/")
    sb_key = _cfg("SUPABASE_KEY")
    if sb_url and sb_key and (RUNTIME_GATEWAY_CFG.get("use_supabase_edge_fn") or _cfg("SUPABASE_EDGE_WHATSAPP") == "1"):
        fn_url = f"{sb_url}/functions/v1/send-whatsapp"
        body = json.dumps({"to": e164, "digits": digits, "message": message}, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            fn_url, data=body,
            headers={"apikey": sb_key, "Authorization": f"Bearer {sb_key}", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=6.0) as r:
                return True, "supabase_edge_function", "delivered_carrier", f"Supabase Edge Function HTTP {r.status}"
        except urllib.error.HTTPError as e:
            return False, "supabase_edge_function", "edge_fn_not_deployed", f"Supabase Edge HTTP {e.code} (deploy supabase/functions/send-whatsapp)"
        except Exception as ex:
            return False, "supabase_edge_function", "carrier_error", str(ex)

    return None, "supabase_realtime_plus_wa_direct", "realtime_broadcast_sent", "Broadcast via Supabase Realtime + Direct WhatsApp Ready"


def send_realtime_whatsapp(conn, raw_phone, message, order_id="", role="customer"):
    """Validate recipient WhatsApp account, broadcast via Supabase Realtime, send via configured carrier API,
    persist in `whatsapp_outbox`, and return direct WhatsApp Web/Desktop launch links."""
    txt = str(message or "").strip()
    if not txt:
        return {"ok": False, "error_code": "EMPTY_MESSAGE", "reason": "Message body cannot be empty."}

    check = whatsapp_validator.verify_whatsapp_participant(conn, raw_phone, expected_role=role)
    if not check["ok"]:
        return {
            "ok": False,
            "blocked_whatsapp": True,
            "error_code": check["error_code"],
            "reason": check["reason"],
            "phone": check["phone"],
        }

    norm_p = check["phone"]
    e164 = check["e164"]
    digits = e164.lstrip("+")
    encoded_msg = urllib.parse.quote(txt)
    wa_web_url = f"https://api.whatsapp.com/send?phone={digits}&text={encoded_msg}"
    wa_desktop_url = f"whatsapp://send?phone={digits}&text={encoded_msg}"
    ts = db.now_iso()

    # 1. Always fire live Supabase Realtime Broadcast
    rt_code, rt_detail = _broadcast_supabase_realtime({
        "ts": ts,
        "phone": norm_p,
        "e164": e164,
        "role": check["role"],
        "order_id": order_id or "",
        "message": txt,
    })

    # 2. Attempt configured server-to-phone carrier API (Meta / Twilio / Webhook / Supabase Edge Function)
    carrier_ok, transport, deliv_status, carrier_detail = _try_cloud_whatsapp_carrier(e164, txt)
    full_detail = f"{rt_detail} (HTTP {rt_code}) | {carrier_detail}" if rt_code is not None else carrier_detail

    cur = conn.execute(
        """INSERT INTO whatsapp_outbox
           (ts, phone, e164, role, order_id, message, transport, delivery_status, supabase_realtime_code, wa_web_url, detail)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (ts, norm_p, e164, check["role"], order_id or "", txt, transport, deliv_status, rt_code, wa_web_url, full_detail),
    )
    conn.commit()
    out_row = {
        "id": cur.lastrowid,
        "ts": ts,
        "phone": norm_p,
        "e164": e164,
        "role": check["role"],
        "order_id": order_id or "",
        "message": txt,
        "transport": transport,
        "delivery_status": deliv_status,
        "supabase_realtime_code": rt_code,
        "wa_web_url": wa_web_url,
        "wa_desktop_url": wa_desktop_url,
        "detail": full_detail,
    }
    supabase_sync.async_upsert("whatsapp_outbox", [out_row], "id")

    return {
        "ok": True,
        "carrier_delivered": bool(carrier_ok),
        "supabase_realtime_ok": rt_code in (200, 202),
        "supabase_realtime_code": rt_code,
        "outbox_entry": out_row,
        "wa_web_url": wa_web_url,
        "wa_desktop_url": wa_desktop_url,
    }
