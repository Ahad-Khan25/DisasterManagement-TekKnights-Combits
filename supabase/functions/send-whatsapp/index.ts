// Supabase Edge Function: `supabase functions deploy send-whatsapp`
// Set secrets in Supabase Dashboard -> Edge Functions -> Secrets:
//   WHATSAPP_ACCESS_TOKEN + WHATSAPP_PHONE_NUMBER_ID (Meta WhatsApp Cloud API)
//   OR TWILIO_ACCOUNT_SID + TWILIO_AUTH_TOKEN + TWILIO_WHATSAPP_FROM (Twilio WhatsApp)
import { serve } from "https://deno.land/std@0.177.0/http/server.ts";

serve(async (req: Request) => {
  if (req.method === "OPTIONS") {
    return new Response("ok", {
      headers: {
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
      },
    });
  }

  const { to, digits, message } = await req.json();
  const metaToken = Deno.env.get("WHATSAPP_ACCESS_TOKEN");
  const metaPhoneId = Deno.env.get("WHATSAPP_PHONE_NUMBER_ID");

  if (metaToken && metaPhoneId) {
    const r = await fetch(`https://graph.facebook.com/v21.0/${metaPhoneId}/messages`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${metaToken}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        messaging_product: "whatsapp",
        to: digits || String(to).replace(/^\+/, ""),
        type: "text",
        text: { body: message },
      }),
    });
    const data = await r.json();
    return new Response(JSON.stringify({ ok: r.ok, provider: "meta_cloud_api", data }), {
      status: r.ok ? 200 : 400,
      headers: { "Content-Type": "application/json" },
    });
  }

  const twSid = Deno.env.get("TWILIO_ACCOUNT_SID");
  const twTok = Deno.env.get("TWILIO_AUTH_TOKEN");
  const twFrom = Deno.env.get("TWILIO_WHATSAPP_FROM") || "whatsapp:+14155238886";

  if (twSid && twTok) {
    const body = new URLSearchParams({
      From: twFrom,
      To: `whatsapp:${to}`,
      Body: message,
    });
    const r = await fetch(`https://api.twilio.com/2010-04-01/Accounts/${twSid}/Messages.json`, {
      method: "POST",
      headers: {
        Authorization: "Basic " + btoa(`${twSid}:${twTok}`),
        "Content-Type": "application/x-www-form-urlencoded",
      },
      body,
    });
    const data = await r.json();
    return new Response(JSON.stringify({ ok: r.ok, provider: "twilio_whatsapp", data }), {
      status: r.ok ? 200 : 400,
      headers: { "Content-Type": "application/json" },
    });
  }

  return new Response(
    JSON.stringify({
      ok: false,
      error: "Configure WHATSAPP_ACCESS_TOKEN + WHATSAPP_PHONE_NUMBER_ID or TWILIO_ACCOUNT_SID + TWILIO_AUTH_TOKEN in Supabase Edge Secrets.",
    }),
    { status: 501, headers: { "Content-Type": "application/json" } }
  );
});
