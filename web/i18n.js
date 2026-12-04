/* Zero-CDN 3-Language Toggle: English (en) · Urdu (ur) · Roman Urdu (ro) */
window.ReliefI18n = (() => {
  const LANG_KEY = "relief_ops_lang_v1";

  // Exact text phrase map: English -> [Urdu, Roman Urdu]
  const PHRASES = {
    // Navbar & Common
    "Relief Operations Planner": ["ریلیف آپریشنز پلانر", "Relief Operations Planner"],
    "Relief Planner": ["ریلیف پلانر", "Relief Planner"],
    "How it works": ["طریقہ کار", "Kaise kaam karta hai"],
    "Six Areas": ["چھ شعبے", "Chay Shu'bay"],
    "Live Plan": ["لائیو پلان", "Live Plan"],
    "Launch": ["شروع کریں", "Shuru karein"],
    "Replay Intro": ["انٹرو دوبارہ چلائیں", "Intro dobara chalayein"],
    "Skip Intro →": ["انٹرو چھوڑیں ←", "Intro skip karein →"],
    "Use sample pack": ["سیمپل پیک چلائیں", "Sample pack chalayein"],
    "Use sample": ["سیمپل پیک", "Sample pack"],
    "Load message pack": ["میسج پیک اپ لوڈ کریں", "Message pack load karein"],
    "Paste messages": ["میسجز پیسٹ کریں", "Messages paste karein"],
    "How it works ↓": ["طریقہ کار ↓", "Kaise kaam karta hai ↓"],

    // Landing Hero & Sections
    "FLOOD RELIEF CAMP & SUPPLY DISTRIBUTION · 5-DAY OPERATIONS": [
      "سیلاب ریلیف کیمپ اور راشن کی تقسیم · پانچ روزہ آپریشنز",
      "Sailab Relief Camp aur Supply Distribution · 5-Roza Operations",
    ],
    "Messy field messages in.": ["بکھرے ہوئے فیلڈ میسجز اندر۔", "Bikhray field messages andar."],
    "A valid": ["ایک مستند", "Ek mustanad"],
    "5-day relief plan out.": ["5 روزہ ریلیف پلان باہر۔", "5-roza relief plan bahar."],
    "HOW IT WORKS": ["یہ کیسے کام کرتا ہے", "YEH KAISE KAAM KARTA HAI"],
    "Read": ["پڑھیں (Read)", "Parhein (Read)"],
    "Plan": ["پلان بنائیں (Plan)", "Plan Banayein"],
    "Check": ["تصدیق کریں (Check)", "Tasdeeq Karein"],

    // Sidebar Navigation
    "Plan Views": ["پلان کے شعبے", "Plan Views"],
    "Audit & Logs": ["آڈٹ اور ریکارڈ", "Audit aur Record"],
    "Overview": ["مجموعی جائزہ", "Jaiza (Overview)"],
    "Shelter": ["پناہ گاہیں", "Panahgah (Shelter)"],
    "Food": ["راشن اور خوراک", "Ration aur Khurak"],
    "Transport": ["ٹرانسپورٹ", "Transport"],
    "Medical": ["طبی امداد", "Tibbi Imdad"],
    "Shifts": ["شفٹیں اور عملہ", "Shifts aur Amla"],
    "Budget": ["مخصوص بجٹ", "Makhsoos Budget"],
    "Messages": ["فیلڈ میسجز", "Field Messages"],
    "Trace": ["ٹریس اور ٹوکنز", "Trace aur Tokens"],

    // Topbar & Page Titles
    "Operations Overview": ["آپریشنز کا مجموعی جائزہ", "Operations ka Majmooi Jaiza"],
    "Shelter & Camps": ["پناہ گاہیں اور کیمپس", "Panahgah aur Camps"],
    "Food & Rations": ["خوراک اور راشن شیڈول", "Khurak aur Ration"],
    "Transport & Fleet": ["ٹرانسپورٹ اور گاڑیاں", "Transport aur Fleet"],
    "Medical & Cold-Chain": ["طبی امداد اور کولڈ چین", "Medical aur Cold-Chain"],
    "Volunteer & Doctor Shifts": ["رضاکار اور ڈاکٹر شفٹیں", "Volunteer aur Doctor Shifts"],
    "Restricted Budget Pools": ["مخصوص ڈونر بجٹ پولز", "Makhsoos Budget Pools"],
    "Field Messages": ["فیلڈ میسجز کا ریکارڈ", "Field Messages Record"],
    "Execution Trace & Tokens": ["ٹریس اور ٹوکن استعمال", "Execution Trace aur Tokens"],
    "Load pack": ["پیک اپ لوڈ کریں", "Pack load karein"],
    "Download PDF": ["پی ڈی ایف ڈاؤن لوڈ", "PDF Download"],
    "+ Add message": ["+ نیا میسج شامل کریں", "+ Naya message dalein"],
    "Clear All": ["سب صاف کریں", "Sab saaf karein"],
    "No plan": ["کوئی پلان نہیں", "Koi plan nahi"],
    "Plan valid": ["پلان درست ہے", "Plan durust hai"],
    "Plan valid · Open issues": ["پلان درست · توجہ طلب مسائل", "Plan durust · Open issues"],
    "Invalid": ["خلاف ورزی", "Khilaf-warzi"],

    // Rubric Check Strip
    "Rubric Checks": ["جانچ کے اصول", "Rubric Checks"],
    "C1 Figures": ["C1 اعداد و شمار", "C1 Adaad-o-Shumar"],
    "C2 Restricted funds": ["C2 مخصوص فنڈز", "C2 Makhsoos Funds"],
    "C3 Shelter": ["C3 پناہ گاہ", "C3 Panahgah"],
    "C4 Transport": ["C4 ٹرانسپورٹ", "C4 Transport"],
    "C5 Coverage": ["C5 مکمل کوریج", "C5 Coverage"],
    'Click any check for “Why?”': ["تفصیل کے لیے کسی بھی اصول پر کلک کریں", "Wajah jannay ke liye click karein"],

    // Overview & Cards
    "Six-Area Operational Plan": ["چھ شعبوں کا آپریشنل پلان", "Chay Shu'bon ka Operational Plan"],
    "View trace ↗": ["ٹریس دیکھیں ↗", "Trace dekhein ↗"],
    "Capacity & Pool Health": ["کیمپ گنجائش اور بجٹ صورتحال", "Camp Gunjaish aur Budget"],
    "Open Issues": ["توجہ طلب مسائل", "Open Issues (Masail)"],
    "Shortage Priority Ladder (5 rules)": ["کمی کی صورت میں ترجیحی اصول (5)", "Kami ki Tarjeehi Usool (5)"],
    "Families Planned": ["متاثرہ خاندان", "Mutasira Khandaan"],
    "Daily Ration": ["روزانہ راشن", "Rozana Ration"],
    "Heavy Trucks": ["بڑے ٹرک", "Baray Trucks"],
    "Shift Capacity": ["شفٹ گنجائش", "Shift Gunjaish"],
    "Camp Fill": ["کیمپ بھراؤ", "Camp Bharao"],
    "Total People": ["کل افراد", "Kul Afraad"],
    "Women & Children": ["خواتین اور بچے", "Khawateen aur Bachay"],
    "5-Day Ration Total": ["5 روزہ کل راشن", "5-Roza Kul Ration"],
    "Total Food Cost": ["راشن کی کل لاگت", "Ration ki Kul Laagat"],
    "Heavy Trucks Needed": ["درکار بڑے ٹرک", "Darkaar Baray Trucks"],
    "Total Dispatches": ["کل پھیرے (Trips)", "Kul Trips"],
    "Transport Cost": ["ٹرانسپورٹ لاگت", "Transport Laagat"],
    "Medicine Packs": ["ادویات کے پیکٹ", "Medicine Packs"],
    "Medical Pool Spend": ["طبی فنڈ خرچ", "Medical Fund Kharch"],
    "Doctor Window": ["ڈاکٹر کے اوقات", "Doctor ke Auqaat"],
    "Volunteers Available": ["دستیاب رضاکار", "Dastiyab Volunteers"],
    "Daily Shift Capacity": ["روزانہ شفٹ سلاٹ", "Rozana Shift Slots"],
    "Doctor Coverage": ["ڈاکٹر کوریج", "Doctor Coverage"],
    "Total Restricted Funds": ["کل مخصوص فنڈز", "Kul Makhsoos Funds"],
    "Total Planned Spend": ["کل طے شدہ خرچ", "Kul Kharch"],
    "Unspent (Restricted)": ["بقایا محفوظ رقم", "Baqaya Raqam"],
    "Initial Pack Tokens": ["ابتدائی پیک ٹوکنز", "Initial Pack Tokens"],
    "Cumulative Tokens": ["مجموعی ٹوکنز", "Majmooi Tokens"],
    "Small-Model Bonus": ["سمال ماڈل بونس", "Small-Model Bonus"],
    "Valid": ["درست", "Durust"],
    "Violation": ["خلاف ورزی", "Khilaf-warzi"],
    "Open →": ["کھولیں ←", "Kholein →"],
    "No plan yet: load a message pack": ["ابھی کوئی پلان نہیں: میسج پیک لوڈ کریں", "Abhi koi plan nahi: message pack load karein"],

    // Drawer & Trace Tabs
    "Add New Field Message": ["نیا فیلڈ میسج شامل کریں", "Naya Field Message Shamil Karein"],
    "Message text (editable before update)": ["میسج کا متن (تبدیلی سے پہلے ایڈٹ کریں)", "Message likhein ya edit karein"],
    "Quick test scenarios": ["فوری ٹیسٹ میسجز", "Fauri Test Scenarios"],
    "Clear": ["صاف کریں", "Saaf karein"],
    "Update plan": ["پلان اپ ڈیٹ کریں", "Plan Update Karein"],
    "Model Calls": ["ماڈل کالز", "Model Calls"],
    "Decision Log (Code)": ["فیصلہ جات (کوڈ)", "Faisla Log (Code)"],
    "Priorities & Assumptions": ["ترجیحات اور مفروضے", "Tarjeehat aur Mafroozay"],
    "Token Totals Ledger (Full Run · Each Update · Cumulative)": [
      "ٹوکن استعمال کا مکمل ریکارڈ (ابتدائی · ہر اپ ڈیٹ · مجموعی)",
      "Token Usage Record (Initial · Har Update · Majmooi)",
    ],
  };

  let currentLang = "en";
  try {
    const saved = localStorage.getItem(LANG_KEY);
    if (saved === "en" || saved === "ur" || saved === "ro") currentLang = saved;
  } catch {
    // ignore
  }

  function injectToggleStyles() {
    if (document.getElementById("relief-i18n-styles")) return;
    const style = document.createElement("style");
    style.id = "relief-i18n-styles";
    style.textContent = `
      .lang-switch {
        display: inline-flex;
        align-items: center;
        background: rgba(4, 114, 77, 0.08);
        border: 1px solid rgba(4, 114, 77, 0.24);
        border-radius: 999px;
        padding: 2px;
        gap: 2px;
      }
      body.dark .lang-switch {
        background: rgba(184, 219, 217, 0.1);
        border-color: rgba(184, 219, 217, 0.24);
      }
      .lang-btn {
        border: none;
        background: transparent;
        color: inherit;
        font-size: 12px;
        font-weight: 600;
        padding: 4px 9px;
        border-radius: 999px;
        cursor: pointer;
        line-height: 1.2;
        transition: background 0.18s ease, color 0.18s ease;
      }
      .lang-btn.is-active {
        background: #04724d;
        color: #ffffff;
      }
      body[data-lang="ur"] h1,
      body[data-lang="ur"] h2,
      body[data-lang="ur"] .nav-item span,
      body[data-lang="ur"] .kpi-label,
      body[data-lang="ur"] .pill-btn span,
      body[data-lang="ur"] .btn {
        font-family: "Jameel Noori Nastaleeq", "Noto Nastaliq Urdu", "Segoe UI", Tahoma, sans-serif;
      }
    `;
    document.head.appendChild(style);
  }

  function translateElementText(el, lang) {
    if (!el || el.children.length > 0) return;
    const orig = el.dataset.i18nOrig !== undefined ? el.dataset.i18nOrig : el.textContent.trim();
    if (!orig) return;
    if (el.dataset.i18nOrig === undefined && PHRASES[orig]) {
      el.dataset.i18nOrig = orig;
    }
    const base = el.dataset.i18nOrig;
    if (!base || !PHRASES[base]) return;
    if (lang === "en") {
      el.textContent = base;
    } else if (lang === "ur") {
      el.textContent = PHRASES[base][0];
    } else if (lang === "ro") {
      el.textContent = PHRASES[base][1];
    }
  }

  function apply(lang = currentLang) {
    currentLang = lang;
    document.body.setAttribute("data-lang", lang);
    try {
      localStorage.setItem(LANG_KEY, lang);
    } catch {
      // ignore
    }

    document.querySelectorAll(".lang-btn").forEach((btn) => {
      btn.classList.toggle("is-active", btn.dataset.setlang === lang);
    });

    const selectors = [
      "h1", "h2", "h3", "p", "span", "a", "button", "summary", "th", "td", "label", ".kpi-label", ".sidebar-section-label",
    ];
    document.querySelectorAll(selectors.join(",")).forEach((el) => {
      translateElementText(el, lang);
    });

    // Update nav-item data-title attributes for dynamic pageTitle changes
    document.querySelectorAll(".nav-item[data-title]").forEach((btn) => {
      if (!btn.dataset.titleOrig) btn.dataset.titleOrig = btn.dataset.title;
      const base = btn.dataset.titleOrig;
      if (PHRASES[base]) {
        btn.dataset.title = lang === "en" ? base : lang === "ur" ? PHRASES[base][0] : PHRASES[base][1];
      }
    });

    // Update textarea placeholder if present
    const msgTa = document.getElementById("newMsgInput");
    if (msgTa) {
      if (lang === "ur") {
        msgTa.placeholder = "یہاں فیلڈ میسج لکھیں، مثلاً: مزید 4 خاندان (20 افراد) کیمپ میں آ گئے ہیں...";
      } else if (lang === "ro") {
        msgTa.placeholder = "Yahan live field message likhein, maslan: Mazeed 4 families camps mein aa gayi hain...";
      } else {
        msgTa.placeholder = "Paste or type a field message (English or Roman Urdu)...";
      }
    }
  }

  function mountSwitcher(containerSelector, prepend = false) {
    const host = document.querySelector(containerSelector);
    if (!host || host.querySelector(".lang-switch")) return;
    const wrap = document.createElement("div");
    wrap.className = "lang-switch";
    wrap.setAttribute("role", "group");
    wrap.setAttribute("aria-label", "Language selector");
    wrap.innerHTML = `
      <button type="button" class="lang-btn" data-setlang="en" title="English">EN</button>
      <button type="button" class="lang-btn" data-setlang="ur" title="اردو">اردو</button>
      <button type="button" class="lang-btn" data-setlang="ro" title="Roman Urdu">Roman</button>
    `;
    if (prepend && host.firstChild) host.insertBefore(wrap, host.firstChild);
    else host.appendChild(wrap);
  }

  function init() {
    injectToggleStyles();
    mountSwitcher(".nav-actions", true);
    mountSwitcher(".topbar-actions", true);
    apply(currentLang);

    document.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-setlang]");
      if (btn) {
        apply(btn.dataset.setlang);
      }
    });
  }

  if (document.readyState === "loading") {
    window.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }

  return { apply, getLang: () => currentLang };
})();
