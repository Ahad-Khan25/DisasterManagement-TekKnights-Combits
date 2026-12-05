/* Zero-CDN 3-Language Toggle for Kiryana Desk Order Operations: English (en) · Urdu (ur) · Roman Urdu (ro) */
window.KiryanaI18n = (() => {
  const LANG_KEY = "kiryana_desk_lang_v2";

  const PHRASES = {
    "Operations Overview": ["آرڈر آپریشنز کا جائزہ", "Order Operations Jaiza"],
    "Owner Dashboard": ["مالک ڈیش بورڈ", "Malik Dashboard"],
    "Needs your decision": ["آپ کے فیصلے کا منتظر", "Aap ke Faislay ka Muntazir"],
    "1-Tap Teach Bot (SKU Correction)": ["بوٹ کو سکھائیں (SKU درستگی)", "Bot ko Sikhayein (SKU Fix)"],
    "Orders today": ["آج کے آرڈرز", "Aaj ke Orders"],
    "Rs sales": ["کل فروخت (روپے)", "Kul Farokht (Rs)"],
    "Live Stock & Pricing": ["لائیو اسٹاک اور قیمتیں", "Live Stock aur Qeematein"],
    "Pipeline Trace": ["پائپ لائن ٹریس اور ٹوکنز", "Pipeline Trace aur Tokens"],
    "Send": ["بھیجیں", "Bhejein"],
    "Try the chat": ["چیٹ آزمائیں", "Chat Aazmayein"],
    "Owner Dashboard →": ["مالک ڈیش بورڈ ←", "Owner Dashboard →"],
    "← Back to Operations": ["→ آپریشنز پر واپس", "← Operations par Wapas"],
    "⇩ Export Daily Ledger": ["⇩ روزانہ کھاتہ ڈاؤن لوڈ", "⇩ Rozana Khata Export"],
  };

  let currentLang = "en";
  try {
    const saved = localStorage.getItem(LANG_KEY);
    if (saved === "en" || saved === "ur" || saved === "ro") currentLang = saved;
  } catch {}

  function injectStyles() {
    if (document.getElementById("kiryana-i18n-styles")) return;
    const s = document.createElement("style");
    s.id = "kiryana-i18n-styles";
    s.textContent = `
      .lang-switch{display:inline-flex;background:#ffffff18;border:1px solid #ffffff30;border-radius:999px;padding:2px;gap:2px}
      .lang-btn{border:0;background:transparent;color:#def3ea;font-size:12px;font-weight:600;padding:4px 9px;border-radius:999px;cursor:pointer}
      .lang-btn.is-active{background:#10b981;color:#042419}
    `;
    document.head.appendChild(s);
  }

  function applyTranslations(lang = currentLang) {
    currentLang = lang;
    document.body.setAttribute("data-lang", lang);
    try { localStorage.setItem(LANG_KEY, lang); } catch {}

    document.querySelectorAll(".lang-btn").forEach(b => {
      b.classList.toggle("is-active", b.dataset.setlang === lang);
    });

    document.querySelectorAll("h1,h2,h3,a,button,span").forEach(el => {
      if (el.children.length > 0) return;
      const orig = el.dataset.i18nOrig !== undefined ? el.dataset.i18nOrig : el.textContent.trim();
      if (!orig) return;
      if (el.dataset.i18nOrig === undefined && PHRASES[orig]) el.dataset.i18nOrig = orig;
      const base = el.dataset.i18nOrig;
      if (!base || !PHRASES[base]) return;
      el.textContent = lang === "en" ? base : (lang === "ur" ? PHRASES[base][0] : PHRASES[base][1]);
    });
  }

  function mountSwitcher(containerId) {
    injectStyles();
    const host = document.getElementById(containerId) || document.querySelector(containerId);
    if (!host || host.querySelector(".lang-switch")) return;
    const wrap = document.createElement("div");
    wrap.className = "lang-switch";
    wrap.innerHTML = `
      <button type="button" class="lang-btn" data-setlang="en">EN</button>
      <button type="button" class="lang-btn" data-setlang="ur">اردو</button>
      <button type="button" class="lang-btn" data-setlang="ro">Roman</button>
    `;
    wrap.addEventListener("click", e => {
      const btn = e.target.closest("[data-setlang]");
      if (btn) applyTranslations(btn.dataset.setlang);
    });
    host.appendChild(wrap);
    applyTranslations(currentLang);
  }

  return { mountSwitcher, applyTranslations, getLang: () => currentLang };
})();
