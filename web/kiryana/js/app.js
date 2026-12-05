const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];

let APP = {
  state: null,
  fixtures: null,
  activePhone: '',
  threads: {},
  sessionContacts: [],
  selectedOrderId: null,
  pendingVoiceB64: null,
  pendingVoiceName: null,
  pendingVoiceTranscript: '',
  pendingPhotoB64: null,
  pendingPhotoName: null,
  mediaRecorder: null,
  audioChunks: [],
  lastChangedSkus: []
};

function normalizeClientPhone(raw) {
  const s = String(raw || '').trim();
  if (!s) return '';
  const d = s.replace(/[^\d+]/g, '');
  if (/^03\d{9}$/.test(d)) return `+92-${d.slice(1, 4)}-${d.slice(4)}`;
  const digits = d.replace(/\D/g, '');
  if (/^923\d{9}$/.test(digits)) return `+92-${digits.slice(2, 5)}-${digits.slice(5)}`;
  return s;
}

function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

async function apiGet(url) {
  const r = await fetch(url);
  return r.json();
}

async function apiPost(url, body) {
  const r = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body || {})
  });
  const txt = await r.text();
  try {
    return JSON.parse(txt);
  } catch {
    throw new Error(`Server returned HTTP ${r.status} (${txt.slice(0, 80)})`);
  }
}

function fileToBase64(file) {
  return new Promise((resolve, reject) => {
    const rd = new FileReader();
    rd.onload = () => {
      const res = String(rd.result || '');
      resolve(res.includes(',') ? res.split(',')[1] : res);
    };
    rd.onerror = reject;
    rd.readAsDataURL(file);
  });
}

function compressImageToBase64(file, maxDim = 960) {
  if (!file.type || !file.type.startsWith('image/')) return fileToBase64(file);
  return new Promise(resolve => {
    const img = new Image();
    const objUrl = URL.createObjectURL(file);
    img.onload = () => {
      URL.revokeObjectURL(objUrl);
      let w = img.width, h = img.height;
      if (Math.max(w, h) > maxDim) {
        const sc = maxDim / Math.max(w, h);
        w = Math.round(w * sc);
        h = Math.round(h * sc);
      }
      const cv = document.createElement('canvas');
      cv.width = w;
      cv.height = h;
      const ctx = cv.getContext('2d');
      ctx.drawImage(img, 0, 0, w, h);
      const dataUrl = cv.toDataURL('image/jpeg', 0.82);
      resolve(dataUrl.split(',')[1]);
    };
    img.onerror = () => {
      URL.revokeObjectURL(objUrl);
      fileToBase64(file).then(resolve);
    };
    img.src = objUrl;
  });
}

function getActiveThreadKey() {
  return normalizeClientPhone(APP.activePhone || $('#active-phone')?.value || '') || '__unselected__';
}

function renderChatThread() {
  const box = $('#msgs');
  if (!box) return;
  const key = getActiveThreadKey();
  if (key === '__unselected__') {
    box.innerHTML = '<div class="m">Enter a real customer WhatsApp number above (e.g. <b>03XX-XXXXXXX</b>) and click <b>+ Add / Switch</b> to start an isolated chat session.</div>';
    return;
  }
  if (!APP.threads[key] || !APP.threads[key].length) {
    const cust = (APP.state?.customers || []).find(c => c.phone === key);
    const dir = (APP.state?.whatsapp_directory || []).find(w => w.phone === key);
    const sess = APP.sessionContacts.find(x => x.phone === key);
    const nm = cust?.name || dir?.name || sess?.name || key;
    APP.threads[key] = [{
      html: `Assalam o Alaikum <b>${esc(nm)}</b> (${esc(key)})! Isolated chat active — send your order via text, voice note, or handwritten photo.`,
      cls: ''
    }];
  }
  box.innerHTML = APP.threads[key].map(m => `<div class="m ${m.cls || ''}">${m.html}</div>`).join('');
  box.scrollTop = 1e9;
}

const say = (html, cls = '', forPhone = null) => {
  const key = forPhone ? normalizeClientPhone(forPhone) : getActiveThreadKey();
  if (!APP.threads[key]) APP.threads[key] = [];
  APP.threads[key].push({ html, cls });
  if (key === getActiveThreadKey()) {
    renderChatThread();
  }
};

// View Routing: Direct top-of-viewport Owner Dashboard without downward scrolling + live sync
let boardPollTimer = null;

async function syncStateNow() {
  try {
    const st = await apiGet('/api/shop/state');
    renderAll(st);
  } catch (e) {}
}

function switchView(viewName, hashTarget) {
  const ownerView = $('#owner-view');
  const opsView = $('#ops-view');

  if (viewName === 'board') {
    opsView.classList.remove('active');
    ownerView.classList.add('active');
    window.scrollTo({ top: 0, behavior: 'instant' });
    $$('#nav a').forEach(a => a.classList.toggle('on', a.dataset.view === 'board'));
    syncStateNow();
    if (!boardPollTimer) {
      boardPollTimer = setInterval(() => {
        if ($('#owner-view')?.classList.contains('active')) syncStateNow();
      }, 3500);
    }
  } else {
    ownerView.classList.remove('active');
    opsView.classList.add('active');
    if (boardPollTimer) {
      clearInterval(boardPollTimer);
      boardPollTimer = null;
    }
    if (hashTarget && hashTarget !== '#overview') {
      const el = $(hashTarget);
      if (el) el.scrollIntoView({ behavior: 'smooth' });
    } else {
      window.scrollTo({ top: 0, behavior: 'smooth' });
    }
    $$('#nav a').forEach(a => a.classList.toggle('on', a.hash === (hashTarget || '#overview')));
  }
  $('#side').classList.remove('open');
}

$$('#nav a').forEach(a => {
  a.addEventListener('click', e => {
    e.preventDefault();
    switchView(a.dataset.view, a.hash);
  });
});

$('#open-owner-hero').onclick = () => switchView('board');
$('#back-to-ops').onclick = () => switchView('overview', '#overview');

// 3D Parallax on Hero
const sc = $('.scene');
if ($('.hero') && sc) {
  $('.hero').addEventListener('mousemove', e => {
    const r = e.currentTarget.getBoundingClientRect();
    sc.style.animation = 'none';
    sc.style.transform = `rotateY(${(e.clientX - r.left - r.width / 2) / 18}deg) rotateX(${-(e.clientY - r.top - r.height / 2) / 18}deg)`;
  });
}

// Scrollspy for Operations View
const spy = new IntersectionObserver(e => e.forEach(x => {
  if (x.isIntersecting && $('#ops-view').classList.contains('active')) {
    $$('#nav a').forEach(a => a.classList.toggle('on', a.hash === '#' + x.target.id));
  }
}), { rootMargin: '-35% 0px -55%' });
$$('#ops-view section').forEach(s => spy.observe(s));

// Live WhatsApp Gate Check
async function checkWhatsAppLive() {
  const phone = ($('#active-phone').value || '').trim();
  const role = $('#active-role').value || 'customer';
  const badge = $('#wa-live-badge');
  if (!phone) {
    badge.className = 'wa-badge wa-bad';
    badge.textContent = '✕ Enter Phone';
    return;
  }
  try {
    const res = await apiGet(`/api/shop/whatsapp/check?phone=${encodeURIComponent(phone)}&role=${encodeURIComponent(role)}`);
    const normPh = res.phone || phone;
    if (res.ok) {
      badge.className = 'wa-badge wa-ok';
      badge.textContent = `✓ WhatsApp Active (${res.role})`;
      $('#chat-header-wa').textContent = `✓ WhatsApp (${normPh})`;
    } else {
      badge.className = 'wa-badge wa-bad';
      badge.textContent = res.error_code === 'NO_WHATSAPP_ACCOUNT' ? '✕ No WhatsApp Account' : '✕ Invalid Mobile Number';
      $('#chat-header-wa').textContent = `✕ ${res.error_code || 'Blocked'}`;
    }
    const cust = (APP.state?.customers || []).find(c => c.phone === normPh || c.phone === phone);
    const dir = (APP.state?.whatsapp_directory || []).find(w => w.phone === normPh || w.phone === phone);
    const sess = APP.sessionContacts.find(x => x.phone === normPh);
    const nm = cust?.name || dir?.name || sess?.name || ($('#active-name')?.value || '').trim() || 'Customer';
    $('#chat-header-title').textContent = `${nm} · ${normPh}`;
  } catch (e) {
    badge.className = 'wa-badge wa-bad';
    badge.textContent = '✕ Check Failed';
  }
}

async function switchToCustomer(rawPhone, rawName = '', role = 'customer', persistToDb = false) {
  const norm = normalizeClientPhone(rawPhone);
  if (!norm) return;
  if (persistToDb) {
    const uRes = await apiPost('/api/shop/customer/update', {
      phone: norm,
      name: rawName || norm,
      role
    });
    if (uRes && uRes.ok === false) {
      alert(`Invalid WhatsApp Number: ${uRes.error}`);
      return;
    }
    if (uRes?.state) APP.state = uRes.state;
  }

  APP.activePhone = norm;
  APP.selectedOrderId = null;
  APP.lastChangedSkus = [];

  if (!APP.sessionContacts.some(x => x.phone === norm)) {
    APP.sessionContacts.push({ phone: norm, name: rawName || norm, role });
  } else if (rawName) {
    const found = APP.sessionContacts.find(x => x.phone === norm);
    if (found) found.name = rawName;
  }

  $('#active-phone').value = norm;
  if ($('#active-name')) {
    const cust = (APP.state?.customers || []).find(c => c.phone === norm);
    $('#active-name').value = rawName || (cust?.name && cust.name !== norm ? cust.name : '');
  }
  $('#active-role').value = role || 'customer';
  if ($('#wa-send-phone')) $('#wa-send-phone').value = norm;

  await checkWhatsAppLive();
  renderChatThread();
  if (APP.state) renderAll(APP.state);
}

$('#active-phone').addEventListener('input', () => {
  if ($('#wa-send-phone')) $('#wa-send-phone').value = $('#active-phone').value;
  checkWhatsAppLive();
});
$('#active-phone').addEventListener('keydown', e => {
  if (e.key === 'Enter') $('#btn-switch-cust')?.click();
});
$('#active-role').addEventListener('change', checkWhatsAppLive);

if ($('#btn-switch-cust')) {
  $('#btn-switch-cust').onclick = async () => {
    const nm = ($('#active-name')?.value || '').trim();
    const ph = ($('#active-phone').value || '').trim();
    const rl = $('#active-role').value || 'customer';
    if (!nm) {
      alert('Please enter the Customer Full Name.');
      $('#active-name')?.focus();
      return;
    }
    if (!ph) {
      alert('Please enter a valid mobile WhatsApp number (e.g. 03XX-XXXXXXX).');
      $('#active-phone').focus();
      return;
    }
    await switchToCustomer(ph, nm, rl, true);
  };
}

function openNewCustomerModal() {
  const m = $('#new-cust-modal');
  if (!m) return;
  m.style.display = 'grid';
  if ($('#modal-cust-name')) {
    $('#modal-cust-name').value = '';
    setTimeout(() => $('#modal-cust-name').focus(), 40);
  }
  if ($('#modal-cust-phone')) $('#modal-cust-phone').value = '';
}

function closeNewCustomerModal() {
  const m = $('#new-cust-modal');
  if (m) m.style.display = 'none';
}

if ($('#btn-new-cust-chat')) $('#btn-new-cust-chat').onclick = openNewCustomerModal;
if ($('#btn-close-cust-modal')) $('#btn-close-cust-modal').onclick = closeNewCustomerModal;
if ($('#btn-cancel-cust-modal')) $('#btn-cancel-cust-modal').onclick = closeNewCustomerModal;
if ($('#btn-confirm-cust-modal')) {
  $('#btn-confirm-cust-modal').onclick = async () => {
    const nm = ($('#modal-cust-name')?.value || '').trim();
    const ph = ($('#modal-cust-phone')?.value || '').trim();
    const seg = $('#modal-cust-segment')?.value || 'household';
    if (!nm) {
      alert('Please enter the Customer Full Name.');
      $('#modal-cust-name')?.focus();
      return;
    }
    if (!ph) {
      alert('Please enter a valid WhatsApp mobile number (e.g. 03XX-XXXXXXX).');
      $('#modal-cust-phone')?.focus();
      return;
    }
    const uRes = await apiPost('/api/shop/customer/update', {
      phone: ph,
      name: nm,
      segment: seg,
      credit_limit: seg === 'wholesale' ? 25000 : 5000,
      credit_balance: 0,
      role: 'customer'
    });
    if (uRes && uRes.ok === false) {
      alert(`Invalid WhatsApp Number: ${uRes.error}`);
      return;
    }
    if (uRes?.state) APP.state = uRes.state;
    closeNewCustomerModal();
    await switchToCustomer(uRes?.phone || ph, nm, 'customer', false);
  };
}

// Render 1-Click Customer Switcher Pills above Intake & Chat
function renderStakeholderSelector() {
  const contacts = [];
  (APP.state?.customers || []).forEach(c => {
    contacts.push({ phone: c.phone, name: c.name || c.phone, role: 'customer' });
  });
  (APP.state?.whatsapp_directory || []).forEach(w => {
    if (w.whatsapp_status === 'active' && !contacts.some(x => x.phone === w.phone)) {
      contacts.push({ phone: w.phone, name: w.name || w.phone, role: w.role || 'customer' });
    }
  });
  APP.sessionContacts.forEach(s => {
    if (!contacts.some(x => x.phone === s.phone)) contacts.push(s);
  });

  const cur = normalizeClientPhone(APP.activePhone || $('#active-phone')?.value || '');
  const pillsOnly = contacts.map(c => {
    const isAct = c.phone === cur;
    const disp = c.name && c.name !== c.phone ? `${c.name} · ${c.phone}` : c.phone;
    return `<button type="button" class="cust-pill ${isAct ? 'active' : ''}" data-cph="${esc(c.phone)}" data-cnm="${esc(c.name)}" data-crl="${esc(c.role)}">🟢 ${esc(disp)}</button>`;
  }).join('');
  const addNewPill = `<button type="button" class="cust-pill-new" data-add-new="1">+ Add New Customer (Name &amp; #)</button>`;

  ['#cust-tabs-top', '#cust-tabs-chat'].forEach(sel => {
    const box = $(sel);
    if (!box) return;
    box.innerHTML = (contacts.length ? pillsOnly : '<span class="muted" style="font-size:13px">No customers added yet —</span> ') + addNewPill;
    box.querySelectorAll('.cust-pill').forEach(btn => {
      btn.onclick = () => switchToCustomer(btn.dataset.cph, btn.dataset.cnm, btn.dataset.crl, false);
    });
    const addBtn = box.querySelector('[data-add-new]');
    if (addBtn) addBtn.onclick = openNewCustomerModal;
  });

  // Also populate Left-Pane Operator WhatsApp Contact Sidebar (#wa-contact-list)
  const sideList = $('#wa-contact-list');
  if (sideList) {
    if (!contacts.length) {
      sideList.innerHTML = '<div style="padding:14px;font-size:12.5px;color:var(--m)">Enter <b>Customer Name</b> &amp; <b>WhatsApp #</b> above and click <b>+ Add</b> to start an isolated chat.</div>';
    } else {
      sideList.innerHTML = contacts.map(c => {
        const isAct = c.phone === cur;
        const initials = String(c.name || 'C').replace(/[^A-Za-z0-9]/g, '').slice(0, 2).toUpperCase() || 'WA';
        const latestOrd = (APP.state?.orders || []).find(o => o.phone === c.phone);
        const subLine = latestOrd ? `${latestOrd.order_id} · ${latestOrd.status} (Rs ${Math.round(latestOrd.grand_total || 0)})` : c.phone;
        return `
          <div class="wa-c-row ${isAct ? 'active' : ''}" data-cph="${esc(c.phone)}" data-cnm="${esc(c.name)}" data-crl="${esc(c.role)}">
            <div class="wa-av">${esc(initials)}</div>
            <div class="wa-c-meta">
              <b>${esc(c.name && c.name !== c.phone ? c.name : c.phone)}</b>
              <small>${esc(subLine)}</small>
            </div>
          </div>
        `;
      }).join('');
      sideList.querySelectorAll('.wa-c-row').forEach(row => {
        row.onclick = () => switchToCustomer(row.dataset.cph, row.dataset.cnm, row.dataset.crl, false);
      });
    }
  }
}

if ($('#btn-side-add')) {
  $('#btn-side-add').onclick = async () => {
    const nm = ($('#wa-side-name')?.value || '').trim();
    const ph = ($('#wa-side-phone')?.value || '').trim();
    if (!nm) {
      alert('Please enter the Customer Name.');
      $('#wa-side-name')?.focus();
      return;
    }
    if (!ph) {
      alert('Please enter a valid WhatsApp number (03XX-XXXXXXX).');
      $('#wa-side-phone')?.focus();
      return;
    }
    $('#wa-side-phone').value = '';
    $('#wa-side-name').value = '';
    await switchToCustomer(ph, nm, 'customer', true);
  };
}
if ($('#wa-side-phone')) {
  $('#wa-side-phone').addEventListener('keydown', e => {
    if (e.key === 'Enter') $('#btn-side-add')?.click();
  });
}

function openDockedOperatorWhatsApp(targetUrl) {
  const w = 480, h = Math.min(860, window.screen.availHeight - 60);
  const left = Math.max(0, window.screen.availWidth - w - 16);
  return window.open(targetUrl || 'https://web.whatsapp.com', 'OperatorWhatsApp', `width=${w},height=${h},left=${left},top=30,resizable=yes,scrollbars=yes`);
}

if ($('#btn-dock-real-wa')) {
  $('#btn-dock-real-wa').onclick = () => {
    const curPh = normalizeClientPhone(APP.activePhone || $('#active-phone')?.value || '');
    const digits = curPh.replace(/\D/g, '');
    const url = digits.length >= 10 ? `https://web.whatsapp.com/send?phone=${digits}` : 'https://web.whatsapp.com';
    openDockedOperatorWhatsApp(url);
  };
}

if ($('#btn-chat-send-real')) {
  $('#btn-chat-send-real').onclick = async () => {
    const ph = normalizeClientPhone(APP.activePhone || $('#active-phone')?.value || '');
    if (!ph) {
      alert('Select or enter a customer WhatsApp number first.');
      return;
    }
    let msg = ($('#in')?.value || '').trim();
    if (!msg) {
      const ord = getSelectedOrder();
      msg = ord?.whatsapp_text || 'Assalam o Alaikum! Your Kiryana Desk order is confirmed.';
    } else {
      $('#in').value = '';
    }
    await sendRealWhatsAppNow(ph, msg, APP.selectedOrderId || '', 'customer', true);
  };
}

// Render All UI Panels from Live Backend State
function renderAll(st) {
  if (!st) return;
  APP.state = st;

  const cat = st.catalog || [];
  const lowAlerts = st.low_stock_alerts || [];
  const decisions = st.decision_queue || [];
  const summary = st.summary || {};

  // Sidebar Mini Stats
  $('#sku-live').textContent = cat.length;
  $('#await-cnt').textContent = decisions.length;
  $('#low-alert').textContent = `● ${lowAlerts.length} low/out-stock alert${lowAlerts.length === 1 ? '' : 's'}`;
  if (st.memory_sync) {
    $('#sync-status-lbl').textContent = st.memory_sync.supabase_enabled
      ? `● SQLite WAL + Supabase (${st.memory_sync.mirrored_ok || 0} synced)`
      : '● SQLite WAL Local ACID';
  }

  // Overview Hero KPIs
  $('#kpi-orders').textContent = summary.active_orders_count ?? 0;
  const pCnt = (st.board?.packed || []).length;
  const cCnt = (st.board?.confirmed || []).length;
  $('#kpi-orders-sub').textContent = `${cCnt} confirmed · ${pCnt} packed`;
  $('#kpi-sales').textContent = `Rs ${(summary.gross_sales || 0).toLocaleString()}`;
  $('#kpi-sales-sub').textContent = `Cash Rs ${(summary.cash_sales || 0).toLocaleString()} · Khata Rs ${(summary.credit_sales || 0).toLocaleString()}`;

  const latestTrace = (st.traces || [])[0];
  if (latestTrace && latestTrace.extracted && latestTrace.extracted.length) {
    const avgC = Math.round(
      (latestTrace.extracted.reduce((s, x) => s + (Number(x.confidence) || 0.92), 0) / latestTrace.extracted.length) * 100
    );
    $('#kpi-conf').textContent = `${avgC}%`;
    $('#kpi-conf-sub').textContent = `${latestTrace.detected_lang || 'mixed'} · ${latestTrace.latency_ms || 0}ms`;
    $('#fp-conf').textContent = `✓ ${avgC}% AI Conf`;
  }
  $('#kpi-flags').textContent = decisions.length;

  renderStakeholderSelector();
  renderStockTable(cat);
  renderPastOrders(st.past_orders || []);
  renderPreferenceBars(st.customer_preferences || [], cat);
  renderInvoicePanel();
  renderExportOrderSelector(st);
  renderPendingBanner();
  renderOwnerDashboard(st);
  renderWhatsAppOutbox(st);
  renderTraces(st.traces || []);
}

// Live Stock & Pricing Table (Inline Real-Time Editable!)
function renderStockTable(cat) {
  const tbody = $('#st tbody');
  if (!tbody) return;
  tbody.innerHTML = cat.map(c => {
    const effPrice = c.daily_price_override != null ? c.daily_price_override : c.unit_price;
    const stQty = Number(c.stock_qty || 0);
    const thr = Number(c.low_stock_threshold || 5);
    const statusHtml = stQty <= 0
      ? '<span class="low">OUT</span>'
      : (stQty <= thr ? '<span class="low">LOW</span>' : '<span style="color:var(--g);font-weight:600">OK</span>');
    const bulkTxt = c.bulk_min_qty ? `${c.bulk_min_qty}+ ${esc(c.base_unit)} → Rs ${c.bulk_unit_price}` : '—';
    return `
      <tr>
        <td><b>${esc(c.sku)}</b></td>
        <td>${esc(c.name)}</td>
        <td>
          Rs <input type="number" step="1" class="num-in cat-price-in" data-sku="${esc(c.sku)}" value="${effPrice}">
          <small style="color:var(--m)">/${esc(c.base_unit)}</small>
        </td>
        <td>${bulkTxt}</td>
        <td class="${stQty <= thr ? 'low' : ''}">
          <button type="button" class="step-btn cat-delta-btn" data-sku="${esc(c.sku)}" data-d="-1">-1</button>
          <input type="number" step="0.5" class="num-in cat-stock-in" data-sku="${esc(c.sku)}" value="${stQty}">
          <button type="button" class="step-btn cat-delta-btn" data-sku="${esc(c.sku)}" data-d="5">+5</button>
          <small>${esc(c.base_unit)}</small>
        </td>
        <td>${statusHtml}</td>
        <td><button type="button" class="step-btn cat-save-btn" data-sku="${esc(c.sku)}">Save</button></td>
      </tr>
    `;
  }).join('');

  $$('.cat-delta-btn').forEach(btn => {
    btn.onclick = async () => {
      const res = await apiPost('/api/shop/catalog/update', {
        sku: btn.dataset.sku,
        delta_stock: Number(btn.dataset.d)
      });
      if (res.state) renderAll(res.state);
    };
  });

  $$('.cat-save-btn').forEach(btn => {
    btn.onclick = async () => {
      const sku = btn.dataset.sku;
      const pIn = $(`.cat-price-in[data-sku="${sku}"]`);
      const sIn = $(`.cat-stock-in[data-sku="${sku}"]`);
      const res = await apiPost('/api/shop/catalog/update', {
        sku,
        unit_price: Number(pIn.value),
        daily_price_override: null,
        stock_qty: Number(sIn.value)
      });
      if (res.state) renderAll(res.state);
      say(`Updated catalog <b>${esc(sku)}</b> → Rs ${esc(pIn.value)}, Stock ${esc(sIn.value)}.`);
    };
  });

  // Populate Add-Line & Owner Correction SKU dropdowns
  const skuOpts = cat.map(c => `<option value="${esc(c.sku)}">${esc(c.sku)} · ${esc(c.name)} (Rs ${c.unit_price}/${esc(c.base_unit)})</option>`).join('');
  if ($('#add-line-sku')) $('#add-line-sku').innerHTML = skuOpts;
  if ($('#corr-sku')) $('#corr-sku').innerHTML = skuOpts;
}

// Expandable Past Orders Memory Accordion (Isolated to Active Customer!)
function renderPastOrders(pastOrders) {
  const container = $('#past-orders-list');
  if (!container) return;
  const curPh = normalizeClientPhone(APP.activePhone || $('#active-phone')?.value || '');
  const filtered = curPh ? pastOrders.filter(o => o.phone === curPh) : [];
  if (!filtered.length) {
    container.innerHTML = curPh
      ? `<p class="muted">No past orders for <b>${esc(curPh)}</b> yet.</p>`
      : '<p class="muted">Select or add a customer number to view their past orders.</p>';
    return;
  }
  container.innerHTML = filtered.map((ord, idx) => {
    const lns = ord.lines || [];
    const summaryTxt = lns.map(l => `${l.qty} ${l.unit} ${l.item_name}`).join(', ').slice(0, 52);
    const total = Math.round(Number(ord.grand_total || lns.reduce((s, l) => s + Number(l.line_total || 0), 0)));
    return `
      <div class="past-item ${idx === 0 ? 'open' : ''}" data-ord="${esc(ord.order_id)}">
        <button type="button" class="past-head" aria-expanded="${idx === 0 ? 'true' : 'false'}">
          <div class="past-meta">
            <strong>${esc(ord.order_id)} · ${esc(summaryTxt)}</strong>
            <span>${esc(ord.customer_name || ord.phone)} · ${esc(ord.created_at || ord.updated_at || '')}</span>
          </div>
          <div class="past-right">
            <span class="past-total">Rs ${total.toLocaleString()}</span>
            <span class="past-chev">▼</span>
          </div>
        </button>
        <div class="past-body">
          <ul class="past-lines">
            ${lns.map(it => `
              <li>
                <span>${esc(it.item_name)} (${it.qty} ${esc(it.unit)})</span>
                <b>Rs ${Math.round(Number(it.line_total || 0)).toLocaleString()}</b>
              </li>
            `).join('')}
          </ul>
          <div class="past-actions">
            <span class="muted">Status: ${esc(ord.status)} · v${ord.version || 1}</span>
            <button type="button" class="btn-repeat" data-repeat-idx="${idx}">↻ Repeat This Order</button>
          </div>
        </div>
      </div>
    `;
  }).join('');

  $$('.past-head').forEach(btn => {
    btn.onclick = () => {
      const card = btn.closest('.past-item');
      const isOpen = card.classList.contains('open');
      $$('.past-item').forEach(el => {
        el.classList.remove('open');
        el.querySelector('.past-head')?.setAttribute('aria-expanded', 'false');
      });
      if (!isOpen) {
        card.classList.add('open');
        btn.setAttribute('aria-expanded', 'true');
      }
    };
  });

  $$('.btn-repeat').forEach(btn => {
    btn.onclick = () => {
      const ord = filtered[+btn.dataset.repeatIdx];
      if (!ord) return;
      const cmd = (ord.lines || []).map(l => `${l.qty} ${l.unit} ${l.item_name}`).join(', ');
      submitToBackend({ text: cmd, sourceLabel: `Memory Repeat (${ord.order_id})` });
    };
  });
}

// Dynamic Preference Bars ("chawal" ranked by active customer's history & owner corrections)
function renderPreferenceBars(prefs, cat) {
  const box = $('#pref-bars');
  if (!box) return;
  const curPh = normalizeClientPhone(APP.activePhone || $('#active-phone')?.value || '');
  const custPrefs = curPh ? prefs.filter(p => !p.phone || p.phone === curPh) : prefs;
  const riceCat = cat.filter(c => (c.category || '').toLowerCase() === 'rice' || /rice|chawal/i.test(c.name));
  if (!riceCat.length) {
    box.innerHTML = '<p class="muted">Catalog rice items will rank here.</p>';
    return;
  }
  const scores = riceCat.map(c => {
    const pMatch = custPrefs.filter(p => p.sku === c.sku).reduce((s, p) => s + Number(p.order_count || 0) * 35 + Number(p.owner_boost || 0) * 50, 0);
    return { name: c.name, sku: c.sku, raw: Math.max(10, pMatch || 12) };
  });
  const sum = scores.reduce((s, x) => s + x.raw, 0) || 1;
  box.innerHTML = scores
    .sort((a, b) => b.raw - a.raw)
    .map(s => {
      const pct = Math.min(96, Math.max(8, Math.round((s.raw / sum) * 100)));
      return `<div class="bar"><span style="--w:${pct}%">${esc(s.name)} (${esc(s.sku)}) · ${pct}%</span></div>`;
    }).join('');
}

// Real-Time Editable Live Invoice & Stock Sync Panel (Isolated to Active Customer!)
function getCustomerOrders() {
  const all = APP.state?.orders || [];
  const curPh = normalizeClientPhone(APP.activePhone || $('#active-phone')?.value || '');
  return curPh ? all.filter(o => o.phone === curPh) : [];
}

function getSelectedOrder() {
  const orders = getCustomerOrders();
  if (!orders.length) return null;
  let ord = orders.find(o => o.order_id === APP.selectedOrderId);
  if (!ord) {
    ord = orders[0];
    APP.selectedOrderId = ord.order_id;
  }
  return ord;
}

function renderInvoicePanel() {
  const orders = getCustomerOrders();
  const sel = $('#active-order-select');
  if (sel) {
    if (!orders.length) {
      sel.innerHTML = '<option value="">No live order yet</option>';
    } else {
      sel.innerHTML = orders.map(o =>
        `<option value="${esc(o.order_id)}" ${o.order_id === APP.selectedOrderId ? 'selected' : ''}>${esc(o.order_id)} · ${esc(o.status)} (v${o.version || 1})</option>`
      ).join('');
    }
    sel.onchange = () => {
      APP.selectedOrderId = sel.value;
      renderInvoicePanel();
      renderPendingBanner();
    };
  }

  const ord = getSelectedOrder();
  const tbody = $('#inv tbody');
  if (!ord) {
    tbody.innerHTML = '<tr><td colspan="5" class="muted">Submit a text, voice note, or handwritten photo order to generate a live editable invoice.</td></tr>';
    $('#tot').textContent = 'Rs 0';
    $('#disc-lbl').textContent = '';
    $('#ver').textContent = '—';
    $('#ord-status-lbl').textContent = 'ready';
    const activeCust = (APP.state?.customers || []).find(c => c.phone === $('#active-phone').value) || (APP.state?.customers || [])[0];
    if (activeCust) {
      $('#credit-ver-line').innerHTML = `Credit: Rs ${Number(activeCust.credit_balance || 0).toLocaleString()} / ${Number(activeCust.credit_limit || 0).toLocaleString()} · Version <b id="ver">—</b> · Status: <b id="ord-status-lbl">ready</b>`;
    }
    return;
  }

  const lines = ord.lines || [];
  tbody.innerHTML = lines.map(l => {
    const isRm = l.change_tag === 'removed';
    const isHl = !isRm && ((ord.version > 1 && ['updated', 'added', 'substituted'].includes(l.change_tag)) || APP.lastChangedSkus.includes(l.sku));
    return `
      <tr class="${isRm ? 'rm' : (isHl ? 'hl' : '')}">
        <td>
          <b>${esc(l.item_name)}</b>
          ${l.change_tag && l.change_tag !== 'unchanged' ? `<br><small style="color:var(--am);font-weight:700">[${esc(l.change_tag.toUpperCase())}]</small>` : ''}
        </td>
        <td>
          ${isRm ? `${l.prev_qty || l.qty} ${esc(l.unit)}` : `
            <button type="button" class="step-btn inv-step" data-sku="${esc(l.sku)}" data-d="-0.5">−</button>
            <input type="number" step="0.25" min="0" class="num-in inv-qty-in" data-sku="${esc(l.sku)}" value="${l.qty}">
            <button type="button" class="step-btn inv-step" data-sku="${esc(l.sku)}" data-d="1">+</button>
            <small>${esc(l.unit)}</small>
          `}
        </td>
        <td>Rs ${l.unit_price_applied}</td>
        <td><b>${isRm ? 'REMOVED' : 'Rs ' + Math.round(Number(l.line_total || 0)).toLocaleString()}</b></td>
        <td>
          ${isRm ? '' : `<button type="button" class="step-btn step-del inv-rm" data-sku="${esc(l.sku)}" title="Remove line">×</button>`}
        </td>
      </tr>
    `;
  }).join('');

  $('#tot').textContent = 'Rs ' + Math.round(Number(ord.grand_total || 0)).toLocaleString();
  $('#disc-lbl').textContent = Number(ord.discount_total || 0) > 0 ? `Bulk Discount: -Rs ${Math.round(Number(ord.discount_total)).toLocaleString()}` : '';

  const cust = (APP.state?.customers || []).find(c => c.phone === ord.phone);
  const credTxt = cust
    ? `Rs ${Number(cust.credit_balance || 0).toLocaleString()} / ${Number(cust.credit_limit || 0).toLocaleString()}`
    : 'Unregistered';
  $('#credit-ver-line').innerHTML = `Credit: ${credTxt} · Version <b id="ver">v${ord.version || 1}</b> · Status: <b id="ord-status-lbl">${esc(ord.status)}</b>`;

  // Wire real-time line +/-/exact/remove handlers
  $$('.inv-step').forEach(btn => {
    btn.onclick = () => editOrderLineRealtime(ord.order_id, btn.dataset.sku, { delta_qty: Number(btn.dataset.d) });
  });
  $$('.inv-qty-in').forEach(inp => {
    inp.onchange = () => editOrderLineRealtime(ord.order_id, inp.dataset.sku, { exact_qty: Number(inp.value) });
  });
  $$('.inv-rm').forEach(btn => {
    btn.onclick = () => editOrderLineRealtime(ord.order_id, btn.dataset.sku, { remove: true });
  });
}

async function editOrderLineRealtime(orderId, sku, params) {
  const res = await apiPost('/api/shop/order/edit-line', {
    order_id: orderId,
    sku,
    ...params
  });
  const r = res.result || {};
  if (r.blocked_packed) {
    say(`🔒 <b>Packed Order Lock:</b> ${esc(r.customer_reply || r.owner_warning || 'Order is packed.')}`, 'w');
    if (confirm('Order is already PACKED. Apply Owner Override to force-edit anyway?')) {
      const ov = await apiPost('/api/shop/order/edit-line', { order_id: orderId, sku, ...params, owner_override: true });
      if (ov.state) renderAll(ov.state);
      say(`✓ Owner override applied on <b>${esc(orderId)}</b> (v${ov.result?.version || 2}).`);
      return;
    }
  } else if (r.error) {
    say(`⚠ ${esc(r.error)}`, 'err');
  } else if (r.ok) {
    APP.lastChangedSkus = [sku];
    const diffMsg = (r.diff_summary || []).join(' · ') || `Updated ${sku}`;
    say(`✓ <b>${esc(orderId)} (v${r.version}):</b> ${esc(diffMsg)}`);
  }
  if (res.state) renderAll(res.state);
}

$('#btn-add-line').onclick = async () => {
  const sku = $('#add-line-sku').value;
  const qty = Number($('#add-line-qty').value || 1);
  const ord = getSelectedOrder();
  if (!ord) {
    // No order yet -> submit as new order for active customer!
    const catItem = (APP.state?.catalog || []).find(c => c.sku === sku);
    if (catItem) {
      await submitToBackend({ text: `${qty} ${catItem.base_unit} ${catItem.name}`, sourceLabel: 'Manual Invoice Add' });
    }
    return;
  }
  await editOrderLineRealtime(ord.order_id, sku, { delta_qty: qty });
};

$('#btn-mark-packed').onclick = async () => {
  const ord = getSelectedOrder();
  if (!ord) return;
  const res = await apiPost('/api/shop/order/status', { order_id: ord.order_id, status: 'packed' });
  if (res.state) renderAll(res.state);
  say(`📦 Order <b>${esc(ord.order_id)}</b> marked as <b>PACKED</b>. Further customer edits will now be blocked & routed to Owner.`);
};

$('#btn-mark-delivered').onclick = async () => {
  const ord = getSelectedOrder();
  if (!ord) return;
  const res = await apiPost('/api/shop/order/status', { order_id: ord.order_id, status: 'delivered' });
  if (res.state) renderAll(res.state);
  say(`✅ Order <b>${esc(ord.order_id)}</b> marked as <b>DELIVERED</b>.`);
};

// Dynamic Pending Clarification / Multi-Option Choice Banner (Strictly Isolated to Active Selected Order!)
function renderPendingBanner() {
  const banner = $('#sub-banner');
  const txtBox = $('#sub-banner-text');
  const actBox = $('#sub-banner-actions');
  if (!banner || !txtBox || !actBox) return;
  const curOrd = getSelectedOrder();
  if (!curOrd || curOrd.status !== 'needs_clarification' || !curOrd.pending_question) {
    banner.style.display = 'none';
    return;
  }
  banner.style.display = 'flex';
  let ctx = {};
  try { ctx = JSON.parse(curOrd.pending_context_json || '{}'); } catch {}
  const opts = ctx?.primary?.options || [];
  txtBox.innerHTML = `<b>Action Needed (${esc(curOrd.order_id)}):</b> ${esc(curOrd.pending_question)}`;

  if (opts.length) {
    actBox.innerHTML = opts.map((op, idx) =>
      `<button type="button" class="ok sub-opt-btn" data-opt="${idx}">${esc(op.label)}</button>`
    ).join('') + `<button type="button" class="no" id="sub-cancel-btn">✕ Cancel Order</button>`;
    actBox.querySelectorAll('.sub-opt-btn').forEach(btn => {
      btn.onclick = async () => {
        const chosen = opts[+btn.dataset.opt];
        const res = await apiPost('/api/shop/order/clarify', { order_id: curOrd.order_id, accepted: true, choice: chosen });
        const r = res.result || {};
        if (r.order?.whatsapp_text && $('#wa-send-msg')) $('#wa-send-msg').value = r.order.whatsapp_text;
        say(esc(r.question || r.whatsapp_text || 'Confirmed.'), r.question ? 'w' : '', curOrd.phone);
        if (res.state) renderAll(res.state);
      };
    });
    const cBtn = $('#sub-cancel-btn');
    if (cBtn) {
      cBtn.onclick = async () => {
        const res = await apiPost('/api/shop/order/clarify', { order_id: curOrd.order_id, accepted: false });
        say(`Order ${esc(curOrd.order_id)} cancelled.`, 'w', curOrd.phone);
        if (res.state) renderAll(res.state);
      };
    }
  } else {
    actBox.innerHTML = `<button type="button" class="ok" id="sub-yes">✓ Confirm / Accept</button><button type="button" class="no" id="sub-no">✕ Cancel</button>`;
    $('#sub-yes').onclick = async () => {
      const res = await apiPost('/api/shop/order/clarify', { order_id: curOrd.order_id, accepted: true });
      const r = res.result || {};
      if (r.order?.whatsapp_text && $('#wa-send-msg')) $('#wa-send-msg').value = r.order.whatsapp_text;
      say(esc(r.question || r.whatsapp_text || 'Confirmed.'), r.question ? 'w' : '', curOrd.phone);
      if (res.state) renderAll(res.state);
    };
    $('#sub-no').onclick = async () => {
      const res = await apiPost('/api/shop/order/clarify', { order_id: curOrd.order_id, accepted: false });
      say(`Declined option on ${esc(curOrd.order_id)}.`, 'w', curOrd.phone);
      if (res.state) renderAll(res.state);
    };
  }
}

// Dedicated Owner Dashboard Rendering (Kanban + Decision Queue + Radar Pulse + Directory)
function renderOwnerDashboard(st) {
  const b = st.board || {};
  const newConfirmed = [...(b.new || []), ...(b.confirmed || [])];
  const clar = b.needs_clarification || [];
  const pack = b.packed || [];
  const deliv = b.delivered || [];

  $('#kan-cnt-new').textContent = newConfirmed.length;
  $('#kan-cnt-clar').textContent = clar.length;
  $('#kan-cnt-pack').textContent = pack.length;
  $('#kan-cnt-deliv').textContent = deliv.length;

  const renderKanCol = (list, nextStatus, nextLbl) => {
    if (!list.length) return '<p class="muted" style="font-size:12.5px">Empty</p>';
    return list.map(o => `
      <div class="k ${o.status === 'needs_clarification' ? 'am' : ''}">
        <div><b>${esc(o.order_id)}</b> · ${esc(o.customer_name)}</div>
        <div style="color:var(--m);font-size:12.5px">Rs ${Math.round(Number(o.grand_total || 0)).toLocaleString()} · v${o.version || 1} (${esc(o.payment_mode)})</div>
        ${o.pending_question ? `<div style="color:var(--am);font-size:12px;margin-top:3px">${esc(o.pending_question.slice(0, 65))}</div>` : ''}
        <div class="k-acts">
          <button type="button" class="b2-sm kan-inspect" data-oid="${esc(o.order_id)}">Inspect</button>
          ${nextStatus ? `<button type="button" class="ok kan-move" data-oid="${esc(o.order_id)}" data-st="${nextStatus}">${nextLbl}</button>` : ''}
        </div>
      </div>
    `).join('');
  };

  $('#kan-col-new').innerHTML = renderKanCol(newConfirmed, 'packed', 'Pack →');
  $('#kan-col-clar').innerHTML = renderKanCol(clar, '', '');
  $('#kan-col-pack').innerHTML = renderKanCol(pack, 'delivered', 'Deliver →');
  $('#kan-col-deliv').innerHTML = renderKanCol(deliv, '', '');

  $$('.kan-inspect').forEach(btn => {
    btn.onclick = () => {
      APP.selectedOrderId = btn.dataset.oid;
      renderInvoicePanel();
      switchView('overview', '#extracted-sync-panel');
    };
  });
  $$('.kan-move').forEach(btn => {
    btn.onclick = async () => {
      const res = await apiPost('/api/shop/order/status', { order_id: btn.dataset.oid, status: btn.dataset.st });
      if (res.state) renderAll(res.state);
    };
  });

  // Decision Queue (Rich Detailed Description: Transcript + Items + Total + Exact Reason)
  const RISK_LABELS = {
    new_number_credit: '💳 New Customer Credit Approval',
    credit_limit_exceeded: '💳 Credit Limit Exceeded',
    out_of_stock_substitute: '🔄 Out-of-Stock Substitute Approval',
    price_ambiguity: '🏷 Brand / Price Selection Needed',
    quantity_sanity: '⚖ Large Household Quantity Check',
    unit_conflict: '📏 Unit Clarification Needed',
    duplicate_order: '🔁 Duplicate Order Check',
    packed_order_edit_blocked: '📦 Edit Requested After Packing',
    complaint: '🚨 Customer Complaint / Quality Issue',
    out_of_scope: '💬 Unmatched / General Customer Message',
    low_confidence: '🔎 Low OCR/Voice Confidence Check'
  };
  const dq = st.decision_queue || [];
  $('#dq-badge').textContent = `${dq.length} Open`;
  const dqBox = $('#owner-decisions');
  if (!dq.length) {
    dqBox.innerHTML = '<p class="muted">All clear — 0 pending risk/credit/complaint items.</p>';
  } else {
    dqBox.innerHTML = dq.map((d, dIdx) => {
      const rLbl = RISK_LABELS[d.risk_type] || `[${(d.risk_type || 'APPROVAL').toUpperCase()}]`;
      const sumTxt = String(d.summary || d.question_asked || d.risk_type || '');
      const rawMsg = String(d.raw_text || '').trim();
      const itemsArr = d.items_summary || [];
      const opts = d.options || [];
      const totBadge = d.grand_total != null
        ? ` · <b style="color:var(--g)">Rs ${Math.round(Number(d.grand_total)).toLocaleString()}</b> (${esc(d.payment_mode || 'cash')})`
        : '';
      const optBtnsHtml = opts.length
        ? opts.map((op, oIdx) => `<button type="button" class="ok dq-opt-act" data-didx="${dIdx}" data-oidx="${oIdx}">${esc(op.label)}</button>`).join('')
        : `<button type="button" class="ok dq-act" data-id="${d.id}" data-act="approve">✓ Approve / Confirm</button>`;

      return `
      <div class="row" style="align-items:flex-start;padding:12px 0">
        <div style="flex:1;min-width:240px;line-height:1.5">
          <div>
            <strong style="color:var(--am)">${esc(rLbl)}</strong> ·
            <b>${esc(d.customer_name)}</b> <small>(${esc(d.phone)})</small>
            ${d.order_id ? ` · <b>${esc(d.order_id)}</b>` : ''}${totBadge}
          </div>
          ${rawMsg ? `<div style="margin-top:4px;font-size:13.5px;background:var(--bg);padding:6px 10px;border-radius:7px;border-left:3px solid var(--g)">📝 <b>Customer Voice/Photo/Text:</b> “${esc(rawMsg)}”</div>` : ''}
          ${itemsArr.length ? `<div style="margin-top:4px;font-size:13px">🛒 <b>Order Items:</b> ${itemsArr.map(x => esc(x)).join(' · ')}</div>` : ''}
          <div style="margin-top:4px;color:var(--m);font-size:13.5px">⚠ <b>Reason / Prompt:</b> ${esc(sumTxt)}</div>
        </div>
        <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">
          <button type="button" class="b2-sm dq-chat" data-ph="${esc(d.phone)}" data-oid="${esc(d.order_id || '')}">Open Chat</button>
          ${optBtnsHtml}
          <button type="button" class="no dq-act" data-id="${d.id}" data-act="reject">✕ Reject</button>
        </div>
      </div>`;
    }).join('');

    $$('.dq-opt-act').forEach(btn => {
      btn.onclick = async () => {
        const dItem = dq[+btn.dataset.didx];
        const chosen = (dItem?.options || [])[+btn.dataset.oidx];
        if (!dItem) return;
        const res = await apiPost('/api/shop/decision/resolve', {
          id: Number(dItem.id),
          action: 'choose',
          choice: chosen
        });
        if (res.state) renderAll(res.state);
      };
    });

    $$('.dq-chat').forEach(btn => {
      btn.onclick = async () => {
        if (btn.dataset.oid) APP.selectedOrderId = btn.dataset.oid;
        await switchToCustomer(btn.dataset.ph, '', 'customer', false);
        switchView('overview', '#chat');
      };
    });
    $$('.dq-act').forEach(btn => {
      btn.onclick = async () => {
        const res = await apiPost('/api/shop/decision/resolve', { id: Number(btn.dataset.id), action: btn.dataset.act });
        if (res.state) renderAll(res.state);
      };
    });
  }

  // Live Orders Master Table (shows all live orders + seeded historical orders clearly)
  const masterOrders = [...(st.orders || [])];
  (st.past_orders || []).forEach(po => {
    if (!masterOrders.some(x => x.order_id === po.order_id)) masterOrders.push(po);
  });
  if ($('#owner-orders-cnt')) $('#owner-orders-cnt').textContent = `${masterOrders.length} Total (${(st.orders || []).length} Live)`;
  const ordTbody = $('#owner-orders-table tbody');
  if (ordTbody) {
    if (!masterOrders.length) {
      ordTbody.innerHTML = '<tr><td colspan="6" class="muted">No orders yet. Submit any order from Operations View to watch it appear here live.</td></tr>';
    } else {
      ordTbody.innerHTML = masterOrders.map(o => {
        const activeLines = (o.lines || []).filter(l => l.change_tag !== 'removed');
        const itemsTxt = activeLines.map(l => `${l.qty} ${l.unit} ${l.item_name}`).join(', ') || (o.pending_question ? 'Pending clarification' : '—');
        const statuses = ['confirmed', 'needs_clarification', 'packed', 'delivered', 'cancelled'];
        return `
          <tr>
            <td><b>${esc(o.order_id)}</b><br><small style="color:var(--m)">v${o.version || 1} · ${esc(o.payment_mode)}</small></td>
            <td>${esc(o.customer_name || o.phone)}<br><small style="color:var(--m)">${esc(o.phone)}</small></td>
            <td style="max-width:260px;font-size:13px">${esc(itemsTxt)}</td>
            <td><b>Rs ${Math.round(Number(o.grand_total || 0)).toLocaleString()}</b></td>
            <td>
              <select class="ord-st-sel" data-oid="${esc(o.order_id)}" style="padding:4px 6px;font-size:12.5px">
                ${statuses.map(s => `<option value="${s}" ${o.status === s ? 'selected' : ''}>${s}</option>`).join('')}
              </select>
            </td>
            <td>
              <div style="display:flex;gap:5px;flex-wrap:wrap">
                <button type="button" class="step-btn kan-inspect" data-oid="${esc(o.order_id)}">Edit</button>
                <button type="button" class="step-btn ord-pdf-btn" data-oid="${esc(o.order_id)}">PDF</button>
                <button type="button" class="step-btn ok ord-wa-btn" data-oid="${esc(o.order_id)}" data-ph="${esc(o.phone)}" style="color:#fff">📲 WA</button>
              </div>
            </td>
          </tr>
        `;
      }).join('');

      $$('#owner-orders-table .kan-inspect').forEach(btn => {
        btn.onclick = () => {
          APP.selectedOrderId = btn.dataset.oid;
          renderInvoicePanel();
          switchView('overview', '#extracted-sync-panel');
        };
      });
      $$('.ord-st-sel').forEach(sel => {
        sel.onchange = async () => {
          const res = await apiPost('/api/shop/order/status', { order_id: sel.dataset.oid, status: sel.value });
          if (res.state) renderAll(res.state);
        };
      });
      $$('.ord-pdf-btn').forEach(btn => {
        btn.onclick = () => window.open(`/api/shop/export/invoice.pdf?order_id=${encodeURIComponent(btn.dataset.oid)}&lang=bilingual`, '_blank');
      });
      $$('.ord-wa-btn').forEach(btn => {
        btn.onclick = async () => {
          const oid = btn.dataset.oid;
          const ordObj = masterOrders.find(x => x.order_id === oid);
          const msg = ordObj?.whatsapp_text || `Order ${oid} status: ${ordObj?.status || 'confirmed'} · Total Rs ${ordObj?.grand_total || 0}`;
          await sendRealWhatsAppNow(btn.dataset.ph, msg, oid, 'customer', true);
        };
      });
    }
  }

  // Owner Corrections History
  const corrs = st.corrections || [];
  $('#corr-history').innerHTML = corrs.length
    ? 'Active rules: ' + corrs.slice(0, 4).map(c => `<b>"${esc(c.raw_phrase)}" → ${esc(c.corrected_sku)}</b>`).join(' · ')
    : 'No manual SKU overrides recorded yet.';

  // Customer Credit Inline Editor
  const custBox = $('#cust-credit-editor');
  if (custBox) {
    custBox.innerHTML = (st.customers || []).map(c => `
      <div style="display:flex;align-items:center;justify-content:space-between;gap:6px;padding:4px 0;border-bottom:1px dashed var(--bd)">
        <span><b>${esc(c.name)}</b> <small>(${esc(c.phone)})</small></span>
        <span>
          Bal <input type="number" class="num-in cust-bal-in" data-ph="${esc(c.phone)}" value="${c.credit_balance}">
          Lim <input type="number" class="num-in cust-lim-in" data-ph="${esc(c.phone)}" value="${c.credit_limit}">
          <button type="button" class="step-btn cust-save-btn" data-ph="${esc(c.phone)}">Save</button>
        </span>
      </div>
    `).join('');

    $$('.cust-save-btn').forEach(btn => {
      btn.onclick = async () => {
        const ph = btn.dataset.ph;
        const bal = Number($(`.cust-bal-in[data-ph="${ph}"]`).value);
        const lim = Number($(`.cust-lim-in[data-ph="${ph}"]`).value);
        const res = await apiPost('/api/shop/customer/update', { phone: ph, credit_balance: bal, credit_limit: lim });
        if (res.state) renderAll(res.state);
      };
    });
  }

  // Radar Pulse & Live Event Ticker
  const gross = Number(st.summary?.gross_sales || 0);
  $('#owner-rev').textContent = gross >= 1000 ? `Rs ${(gross / 1000).toFixed(1)}k` : `Rs ${gross}`;
  $('#fp-flags').textContent = `⚡ ${dq.length} Flag${dq.length === 1 ? '' : 's'} Open`;

  const ticks = [];
  (st.orders || []).slice(0, 2).forEach(o => {
    ticks.push(`<div class="tick-item"><span>●</span> ${esc(o.order_id)} (${esc(o.status)}) · Rs ${Math.round(Number(o.grand_total || 0)).toLocaleString()}</div>`);
  });
  (st.low_stock_alerts || []).slice(0, 2).forEach(a => {
    ticks.push(`<div class="tick-item am"><span>▲</span> ${esc(a.name)}: ${a.stock_qty} ${esc(a.base_unit)} (${esc(a.severity)})</div>`);
  });
  dq.slice(0, 2).forEach(d => {
    const dSum = String(d.summary || d.question_asked || d.risk_type || '');
    ticks.push(`<div class="tick-item red"><span>■</span> ${esc(d.risk_type)}: ${esc(dSum.slice(0, 44))}</div>`);
  });
  if (!ticks.length) {
    ticks.push('<div class="tick-item"><span>●</span> Shop ready — awaiting live WhatsApp orders</div>');
  }
  $('#owner-ticker').innerHTML = ticks.slice(0, 5).join('');

  // WhatsApp Stakeholder Directory Summary
  const waDir = st.whatsapp_directory || [];
  $('#wa-dir-summary').innerHTML = `<b>WhatsApp Gate Directory (${waDir.length} registered):</b><br>` +
    waDir.slice(0, 6).map(w => {
      const icon = w.whatsapp_status === 'active' ? '🟢' : '🔴';
      return `${icon} [${esc(w.role)}] ${esc(w.name)} (${esc(w.phone)})`;
    }).join('<br>');
}

// Owner Teach Bot & WhatsApp Directory Save Buttons
$('#btn-teach-sku').onclick = async () => {
  const phrase = ($('#corr-phrase').value || '').trim();
  const sku = $('#corr-sku').value;
  if (!phrase || !sku) return;
  const res = await apiPost('/api/shop/correction', {
    raw_phrase: phrase,
    corrected_sku: sku,
    phone: $('#active-phone').value || ''
  });
  $('#corr-phrase').value = '';
  if (res.state) renderAll(res.state);
  say(`🧠 Owner taught bot: <b>"${esc(phrase)}" → ${esc(sku)}</b>. Future ambiguous orders will auto-select ${esc(sku)}!`);
};

$('#btn-save-dir').onclick = async () => {
  const phone = ($('#dir-phone').value || '').trim();
  const name = ($('#dir-name').value || '').trim();
  const role = $('#dir-role').value;
  const wa = $('#dir-wa').value;
  if (!phone) return;
  const res = await apiPost('/api/shop/whatsapp/upsert', {
    phone, name, role, whatsapp_status: wa
  });
  if (!res.ok) {
    alert(`Invalid WhatsApp Mobile Number: ${res.error}`);
    return;
  }
  $('#dir-phone').value = '';
  $('#dir-name').value = '';
  if (res.state) renderAll(res.state);
  checkWhatsAppLive();
};

// Pipeline Trace Renderer (Real Provider Tokens & Latency ms)
function renderTraces(traces) {
  const box = $('#log');
  if (!box) return;
  if (!traces.length) {
    box.textContent = 'Ready — submit any Text, Voice Note, or Handwritten List Photo to inspect real pipeline trace & provider tokens.';
    return;
  }
  box.textContent = traces.slice(0, 12).map(t => {
    const stepsStr = (t.steps || []).map(s => `${s.stage || s.step}${s.latency_ms != null ? ':' + s.latency_ms + 'ms' : ''}`).join(' → ');
    const flagsStr = (t.risk_flags || []).length ? ` | flags=${JSON.stringify(t.risk_flags)}` : '';
    const tokStr = t.total_tokens != null
      ? `${t.total_tokens} (in:${t.input_tokens}, out:${t.output_tokens})`
      : '0 (deterministic / local)';
    return `[${t.ts}] phone=${t.phone} | input=${t.input_type} | lang=${t.detected_lang} | models=${t.model_used} | REAL_TOKENS=${tokStr} | total=${t.latency_ms}ms${flagsStr}\n  steps: ${stepsStr}\n  extracted: ${JSON.stringify(t.extracted)}`;
  }).join('\n\n');
}

// Pipeline Visualizer Bar Animation
function animatePipelineStart(sourceLabel, previewText) {
  ['#ps-1', '#ps-2', '#ps-3', '#ps-4'].forEach(s => $(s)?.classList.remove('active'));
  $('#ps-1')?.classList.add('active');
  $('#ps-1-val').textContent = `${sourceLabel}: "${String(previewText || '').slice(0, 26)}…"`;
  $('#ps-2-val').textContent = 'Detecting…';
  $('#ps-3-val').textContent = 'Extracting JSON…';
  $('#ps-4-val').textContent = 'Running Python math…';
}

function animatePipelineFinish(res) {
  if (!res) return;
  if (res.blocked_whatsapp) {
    $('#ps-1-val').textContent = '⛔ Blocked at WhatsApp Gate (0 tokens)';
    $('#ps-2-val').textContent = 'Skipped';
    $('#ps-3-val').textContent = 'Skipped';
    $('#ps-4-val').textContent = 'Rejected';
    return;
  }
  ['#ps-1', '#ps-2', '#ps-3', '#ps-4'].forEach(s => $(s)?.classList.add('active'));
  const eng = res.models_used || res.input_type || 'text';
  $('#ps-1-val').textContent = `✓ ${eng.slice(0, 28)} (${res.latency_ms || 0}ms)`;
  $('#ps-2-val').textContent = `✓ ${res.detected_lang || 'mixed'}`;
  const cnt = (res.extracted_items || []).length || (res.edit_ops || []).length;
  const tok = res.tokens?.total ?? 0;
  $('#ps-3-val').textContent = `✓ ${cnt} item/op(s) · ${tok} tokens`;
  const ord = res.outcome?.order;
  const stName = res.outcome?.status || (res.outcome?.blocked_packed ? 'blocked_packed' : 'done');
  $('#ps-4-val').textContent = ord
    ? `✓ ${ord.order_id} (${stName} · Rs ${Math.round(Number(ord.grand_total || 0))})`
    : `✓ ${stName}`;
}

// Core Live Backend Submission Handler (Text, Voice STT, Handwritten OCR, Chat, Quick Chips)
async function submitToBackend({ text, filename, data_b64, fixture_media, sourceLabel, overridePhone, overrideRole, overridePay }) {
  const rawPh = (overridePhone || $('#active-phone').value || '').trim();
  if (!rawPh) {
    alert('Please enter a real WhatsApp mobile number first (e.g. 03XX-XXXXXXX) in the Active Customer bar.');
    $('#active-phone')?.focus();
    return;
  }
  const phone = normalizeClientPhone(rawPh);
  const role = overrideRole || $('#active-role').value || 'customer';
  const pay = overridePay !== undefined ? overridePay : ($('#active-pay').value || null);
  const typedName = ($('#active-name')?.value || '').trim();

  if (APP.activePhone !== phone) {
    APP.activePhone = phone;
    APP.selectedOrderId = null;
    if (!APP.sessionContacts.some(x => x.phone === phone)) {
      APP.sessionContacts.push({ phone, name: typedName || phone, role });
    }
    $('#active-phone').value = phone;
    if ($('#wa-send-phone')) $('#wa-send-phone').value = phone;
    renderChatThread();
    checkWhatsAppLive();
  }

  // Save customer name automatically if user provided one
  if (typedName && !(APP.state?.customers || []).some(c => c.phone === phone && c.name === typedName)) {
    apiPost('/api/shop/customer/update', { phone, name: typedName, role }).catch(() => {});
  }

  const label = sourceLabel || 'WhatsApp Message';
  const dispText = text || filename || fixture_media || 'Media attachment';
  say(`<small style="opacity:.65">[${esc(label)} · ${esc(role)}]</small><br>${esc(dispText)}`, 'u', phone);
  animatePipelineStart(label, dispText);

  // Quick yes/no intercept if active customer is answering a pending clarification
  const norm = String(text || '').trim().toLowerCase();
  const openClar = (APP.state?.orders || []).find(o => o.phone === phone && o.status === 'needs_clarification');
  if (openClar && !data_b64 && !fixture_media && ['yes', 'y', 'haan', 'ji', 'ok', 'jee', 'no', 'n', 'nahi', 'cancel'].includes(norm)) {
    const accepted = ['yes', 'y', 'haan', 'ji', 'ok', 'jee'].includes(norm);
    const cRes = await apiPost('/api/shop/order/clarify', { order_id: openClar.order_id, accepted });
    const cr = cRes.result || {};
    if (cr.order) APP.selectedOrderId = cr.order.order_id;
    say(esc(cr.question || cr.whatsapp_text || 'Updated order.'), cr.question ? 'w' : '');
    if (cRes.state) renderAll(cRes.state);
    animatePipelineFinish({
      input_type: 'clarification_reply',
      detected_lang: 'en/ur',
      extracted_items: [],
      outcome: { status: cr.status || 'updated', order: cr.order }
    });
    return;
  }

  let loadingEl = null;
  if (data_b64 || fixture_media) {
    loadingEl = document.createElement('div');
    loadingEl.className = 'm';
    loadingEl.innerHTML = '⏳ <i>Transcribing &amp; matching items…</i>';
    $('#msgs')?.append(loadingEl);
    if ($('#msgs')) $('#msgs').scrollTop = 1e9;
  }

  let resp;
  try {
    resp = await apiPost('/api/shop/message', {
      phone,
      sender_role: role,
      text: text || null,
      filename: filename || null,
      data_b64: data_b64 || null,
      fixture_media: fixture_media || null,
      payment_mode: pay || null
    });
  } catch (netErr) {
    if (loadingEl) loadingEl.remove();
    say(`⚠ Network / Server timeout: ${esc(netErr.message)}`, 'err');
    return;
  }
  if (loadingEl) loadingEl.remove();

  if (resp.error) {
    say(`⚠ Error: ${esc(resp.error)}`, 'err');
    if (resp.state) renderAll(resp.state);
    return;
  }

  const res = resp.result || {};
  const outcome = res.outcome || {};
  const ord = outcome.order || null;
  animatePipelineFinish(res);

  // Update OCR preview note if media was transcribed/scanned
  if ((filename || fixture_media) && res.transcribed_text && /photo|image|ocr|png|jpg|jpeg|webp|pdf|docx|document/i.test(`${res.input_type} ${filename || ''} ${fixture_media || ''}`)) {
    $('#ocr-note-text').innerHTML = esc(res.transcribed_text).replace(/\n/g, '<br>') +
      `<br><small style="color:#0f6b4a">[Engine: ${esc(res.models_used || 'RapidOCR')}]</small>`;
  }
  if ((filename || fixture_media) && res.transcribed_text && /voice|audio|wav|mp3|webm|ogg/i.test(`${res.input_type} ${filename || ''} ${fixture_media || ''}`)) {
    $('#voice-lang-badge').textContent = `STT (${res.detected_lang || 'mixed'}): "${res.transcribed_text.slice(0, 26)}…"`;
  }

  if (ord?.order_id) {
    APP.selectedOrderId = ord.order_id;
    APP.exportOrderId = ord.order_id;
    if (ord.whatsapp_text && $('#wa-send-msg')) $('#wa-send-msg').value = ord.whatsapp_text;
    APP.lastChangedSkus = (outcome.lines || [])
      .filter(l => ['updated', 'added', 'substituted'].includes(l.change_tag))
      .map(l => l.sku);
  }

  // Update Structured Extraction JSON View
  $('#json').textContent = JSON.stringify({
    source: label,
    order_id: ord?.order_id || null,
    status: outcome.status || (res.blocked_whatsapp ? 'blocked_whatsapp' : 'processed'),
    detected_language: res.detected_lang,
    transcribed_text: res.transcribed_text,
    models_used: res.models_used,
    real_tokens: res.tokens,
    latency_ms: res.latency_ms,
    risk_flags: res.risk_flags || [],
    items: res.extracted_items || [],
    edit_ops: (res.edit_ops && res.edit_ops.length) ? res.edit_ops : undefined
  }, null, 2);

  if (res.blocked_whatsapp) {
    say(`⛔ <b>WhatsApp Gate Blocked:</b> ${esc(res.reply)}`, 'err');
  } else if (outcome.status === 'needs_clarification' || outcome.status === 'routed_to_owner' || outcome.blocked_packed || (res.risk_flags || []).length) {
    say(esc(res.reply), 'w');
  } else if (res.reply) {
    say(esc(res.reply));
  }

  if (resp.state) renderAll(resp.state);
}

// Card 1: Text Order Submit
$('#btn-submit-text').onclick = () => {
  const val = ($('#txt-intake').value || '').trim();
  if (val) submitToBackend({ text: val, sourceLabel: 'Text Order Intake' });
};

// Card 2: Voice Note — Instant Browser SpeechRecognition + Audio File Upload + Preset / WAV Fixture
$('#btn-mic-rec').onclick = async () => {
  const btn = $('#btn-mic-rec');
  const wave = $('#voice-wave');
  if (APP.mediaRecorder && APP.mediaRecorder.state === 'recording') {
    if (APP.speechRec) { try { APP.speechRec.stop(); } catch {} }
    APP.mediaRecorder.stop();
    return;
  }
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    alert('Microphone API not available in this browser context; use Audio upload or Voice sample.');
    return;
  }
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    APP.audioChunks = [];
    APP.pendingVoiceTranscript = '';

    // Instant client-side Web Speech API (<100ms!) alongside MediaRecorder fallback
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (SR) {
      const rec = new SR();
      rec.continuous = true;
      rec.interimResults = true;
      rec.lang = 'en-PK';
      rec.onresult = ev => {
        let tr = '';
        for (let i = 0; i < ev.results.length; i++) tr += ev.results[i][0].transcript + ' ';
        APP.pendingVoiceTranscript = tr.trim();
        if (APP.pendingVoiceTranscript) {
          $('#voice-lang-badge').textContent = `🎤 "${APP.pendingVoiceTranscript.slice(0, 24)}…"`;
        }
      };
      try { rec.start(); APP.speechRec = rec; } catch {}
    }

    const mr = new MediaRecorder(stream);
    APP.mediaRecorder = mr;
    mr.ondataavailable = e => { if (e.data.size > 0) APP.audioChunks.push(e.data); };
    mr.onstop = async () => {
      stream.getTracks().forEach(t => t.stop());
      wave.classList.remove('rec');
      btn.classList.remove('recording');
      btn.textContent = '🎤 Record';
      const blob = new Blob(APP.audioChunks, { type: mr.mimeType || 'audio/webm' });
      const file = new File([blob], 'live_mic_order.webm', { type: blob.type });
      APP.pendingVoiceB64 = await fileToBase64(file);
      APP.pendingVoiceName = file.name;
      $('#voice-lang-badge').textContent = APP.pendingVoiceTranscript
        ? `🎤 Ready: "${APP.pendingVoiceTranscript.slice(0, 24)}…"`
        : '🎤 Mic Ready (Click Submit)';
    };
    mr.start();
    wave.classList.add('rec');
    btn.classList.add('recording');
    btn.textContent = '⏹ Stop';
    $('#voice-lang-badge').textContent = 'Recording live voice…';
  } catch (err) {
    alert('Microphone permission denied or unavailable: ' + err.message);
  }
};

$('#voice-file').onchange = async e => {
  const f = e.target.files[0];
  if (!f) return;
  APP.pendingVoiceTranscript = '';
  APP.pendingVoiceB64 = await fileToBase64(f);
  APP.pendingVoiceName = f.name;
  $('#voice-lang-badge').textContent = '📎 ' + f.name;
};

$('#btn-submit-voice').onclick = async () => {
  if (APP.pendingVoiceTranscript) {
    const tr = APP.pendingVoiceTranscript;
    APP.pendingVoiceTranscript = '';
    APP.pendingVoiceB64 = null;
    APP.pendingVoiceName = null;
    await submitToBackend({ text: tr, sourceLabel: 'Live Mic Instant STT' });
    return;
  }
  if (APP.pendingVoiceB64) {
    const b64 = APP.pendingVoiceB64;
    const nm = APP.pendingVoiceName || 'voice_order.wav';
    APP.pendingVoiceB64 = null;
    APP.pendingVoiceName = null;
    await submitToBackend({ filename: nm, data_b64: b64, sourceLabel: 'Voice Note Audio STT' });
    return;
  }
  const presetVal = $('#voice-preset').value;
  if (presetVal === '__WAV_FIXTURE__') {
    await submitToBackend({ fixture_media: 'sample_voice_order.wav', sourceLabel: 'Voice WAV Fixture STT' });
  } else if (presetVal) {
    await submitToBackend({ text: presetVal, sourceLabel: 'Voice Transcript Sample' });
  }
};

// Card 3: Handwritten List Photo / Multi-Format Doc Upload (Fast <960px Compressed JPEG + RapidOCR)
$('#photo-file').onchange = async e => {
  const f = e.target.files[0];
  if (!f) return;
  const isImg = f.type && f.type.startsWith('image/');
  APP.pendingPhotoB64 = isImg ? await compressImageToBase64(f, 960) : await fileToBase64(f);
  APP.pendingPhotoName = isImg ? f.name.replace(/\.[^.]+$/, '.jpg') : f.name;
  $('#ocr-note-text').innerHTML = `<b>Optimized &amp; ready:</b> ${esc(f.name)}<br><small style="color:#0f6b4a">Click "Submit Photo →" for fast OCR</small>`;
};

$('#btn-submit-photo').onclick = async () => {
  if (APP.pendingPhotoB64) {
    const b64 = APP.pendingPhotoB64;
    const nm = APP.pendingPhotoName || 'handwritten_list.png';
    APP.pendingPhotoB64 = null;
    APP.pendingPhotoName = null;
    await submitToBackend({ filename: nm, data_b64: b64, sourceLabel: 'Uploaded Photo / Doc OCR' });
  } else {
    await submitToBackend({ fixture_media: 'sample_handwritten_list.png', sourceLabel: 'Handwritten Photo RapidOCR' });
  }
};

// Customer WhatsApp Chat Input
const sendChat = () => {
  const v = ($('#in').value || '').trim();
  if (!v) return;
  $('#in').value = '';
  submitToBackend({ text: v, sourceLabel: 'WhatsApp Chat' });
};
$('#send').onclick = sendChat;
$('#in').onkeydown = e => { if (e.key === 'Enter') sendChat(); };

// Multi-Format Seed Upload & Reset Seed
$('#seed-file-in').onchange = async e => {
  const f = e.target.files[0];
  if (!f) return;
  const b64 = await fileToBase64(f);
  const st = await apiPost('/api/shop/seed', { filename: f.name, data_b64: b64, reset: false });
  renderAll(st);
  say(`📤 Seed file <b>${esc(f.name)}</b> loaded into live catalog/customers!`);
};

$('#btn-reset-seed').onclick = async () => {
  const st = await apiPost('/api/shop/seed', { reset: true });
  APP.activePhone = '';
  APP.threads = {};
  APP.sessionContacts = [];
  APP.selectedOrderId = null;
  APP.lastChangedSkus = [];
  $('#active-phone').value = '';
  if ($('#active-name')) $('#active-name').value = '';
  if ($('#wa-send-phone')) $('#wa-send-phone').value = '';
  renderAll(st);
  renderChatThread();
};

// Order Picker for Verified Outputs (Allows Generating Invoice / Receipt for ANY Store Order!)
function getAllStoreOrders() {
  const list = [...(APP.state?.orders || [])];
  (APP.state?.past_orders || []).forEach(po => {
    if (!list.some(x => x.order_id === po.order_id)) list.push(po);
  });
  return list;
}

function renderExportOrderSelector(st) {
  const sel = $('#export-order-select');
  const meta = $('#export-order-meta');
  if (!sel) return;
  const all = getAllStoreOrders();
  if (!all.length) {
    sel.innerHTML = '<option value="">No orders created yet</option>';
    if (meta) meta.textContent = '';
    return;
  }
  const curExportId = APP.exportOrderId && all.some(o => o.order_id === APP.exportOrderId)
    ? APP.exportOrderId
    : (APP.selectedOrderId && all.some(o => o.order_id === APP.selectedOrderId) ? APP.selectedOrderId : all[0].order_id);
  APP.exportOrderId = curExportId;

  sel.innerHTML = all.map(o => {
    const lns = (o.lines || []).filter(l => l.change_tag !== 'removed');
    return `<option value="${esc(o.order_id)}" ${o.order_id === curExportId ? 'selected' : ''}>${esc(o.order_id)} · ${esc(o.customer_name || o.phone)} · Rs ${Math.round(Number(o.grand_total || 0)).toLocaleString()} · ${esc(o.status.toUpperCase())} (v${o.version || 1}, ${lns.length} items)</option>`;
  }).join('');

  const picked = all.find(o => o.order_id === curExportId);
  if (meta && picked) {
    meta.textContent = `Phone: ${picked.phone} · Updated: ${picked.updated_at || picked.created_at || ''}`;
  }
  sel.onchange = () => {
    APP.exportOrderId = sel.value;
    renderExportOrderSelector(st);
  };
}

// 4 Verified Backend Exports (PDF English, PDF Urdu/Bilingual, WhatsApp Receipt, Stock CSV, Ledger CSV)
$('#dl-pdf-en').onclick = () => {
  const oid = $('#export-order-select')?.value || APP.exportOrderId || APP.selectedOrderId || '';
  window.open(`/api/shop/export/invoice.pdf?order_id=${encodeURIComponent(oid)}&lang=en`, '_blank');
};
$('#dl-pdf-ur').onclick = () => {
  const oid = $('#export-order-select')?.value || APP.exportOrderId || APP.selectedOrderId || '';
  window.open(`/api/shop/export/invoice.pdf?order_id=${encodeURIComponent(oid)}&lang=bilingual`, '_blank');
};
$('#btn-wa-copy').onclick = async () => {
  const oid = $('#export-order-select')?.value || APP.exportOrderId || APP.selectedOrderId || '';
  const ord = getAllStoreOrders().find(o => o.order_id === oid) || getSelectedOrder();
  if (ord?.whatsapp_text && navigator.clipboard) {
    navigator.clipboard.writeText(ord.whatsapp_text).catch(() => {});
  }
  window.open(`/api/shop/export/whatsapp.txt?order_id=${encodeURIComponent(oid)}`, '_blank');
};
$('#btn-stock-csv').onclick = () => {
  window.open('/api/shop/export/stock.csv', '_blank');
};
const triggerLedger = () => window.open('/api/shop/export/ledger.csv', '_blank');
$('#btn-ledger-csv').onclick = triggerLedger;
$('#owner-export-ledger').onclick = triggerLedger;
if ($('#btn-refresh-board')) $('#btn-refresh-board').onclick = syncStateNow;

// Real-Time Outbound WhatsApp Messenger (Supabase Realtime Broadcast + Cloud Carrier / Direct WhatsApp)
function renderWhatsAppOutbox(st) {
  const gw = st.whatsapp_gateway || {};
  const badge = $('#wa-gw-mode-badge');
  if (badge) {
    const modeMap = {
      meta_cloud_api: '🟢 Meta Cloud API + Supabase Realtime',
      twilio_whatsapp: '🟢 Twilio WhatsApp + Supabase Realtime',
      custom_gateway: '🟢 Custom Gateway + Supabase Realtime',
      supabase_edge_function: '🟢 Supabase Edge Fn + Realtime',
      supabase_realtime_plus_wa_direct: gw.supabase_realtime_configured
        ? '🟢 Supabase Realtime (Live) + Direct WhatsApp'
        : 'Direct WhatsApp Mode'
    };
    badge.textContent = modeMap[gw.active_mode] || 'Supabase Realtime + Direct WhatsApp';
  }

  const outbox = st.whatsapp_outbox || [];
  const box = $('#wa-outbox-list');
  if (!box) return;
  if (!outbox.length) {
    box.innerHTML = '<span class="muted">No outbound WhatsApp dispatches yet. Send an order or click "📲 Send Real WhatsApp →" above.</span>';
    return;
  }
  box.innerHTML = '<b>Live Outbound WhatsApp Stream (Supabase Realtime + Outbox):</b>' + outbox.slice(0, 8).map(o => `
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;padding:5px 0;border-bottom:1px dashed var(--bd)">
      <span>
        <b style="color:var(--g)">[${esc(o.ts.slice(11, 19))}] → ${esc(o.phone)}</b>
        <small>(${esc(o.transport)} · Supabase RT: ${o.supabase_realtime_code || 'local'})</small><br>
        <span style="color:var(--m)">${esc(String(o.message || '').slice(0, 78))}…</span>
      </span>
      ${o.wa_web_url ? `<a href="${esc(o.wa_web_url)}" target="_blank" rel="noopener" class="b2-sm" style="text-decoration:none;padding:4px 9px;font-size:12px;white-space:nowrap">📲 Open in WhatsApp</a>` : ''}
    </div>
  `).join('');
}

async function sendRealWhatsAppNow(phone, message, orderId = '', role = 'customer', forceOpenDirect = null) {
  const openDirect = forceOpenDirect !== null ? forceOpenDirect : Boolean($('#wa-open-direct')?.checked);
  const gwMode = APP.state?.whatsapp_gateway?.active_mode || 'supabase_realtime_plus_wa_direct';
  const hasCloudCarrier = ['meta_cloud_api', 'twilio_whatsapp', 'custom_gateway'].includes(gwMode);
  // Open/reuse docked OperatorWhatsApp window synchronously inside click gesture so Chrome/Edge never blocks it!
  const waPopup = (openDirect && !hasCloudCarrier) ? openDockedOperatorWhatsApp('about:blank') : null;

  const resp = await apiPost('/api/shop/whatsapp/send', {
    phone,
    message,
    order_id: orderId,
    role
  });
  const d = resp.dispatch || {};
  if (resp.state) renderAll(resp.state);

  if (!d.ok) {
    if (waPopup) waPopup.close();
    say(`⛔ <b>Outbound WhatsApp Blocked [${esc(d.error_code)}]:</b> ${esc(d.reason)}`, 'err');
    alert(`WhatsApp Gate Blocked: ${d.reason}`);
    return;
  }

  const rtTag = d.supabase_realtime_ok ? `Supabase Realtime HTTP ${d.supabase_realtime_code} ✓` : 'Outbox Logged ✓';
  const carrierTag = d.carrier_delivered ? 'Delivered Directly via Cloud Carrier API ✓' : 'Launching Real WhatsApp Chat ✓';
  say(`📲 <b>Real-Time WhatsApp Dispatched → ${esc(d.outbox_entry?.phone || phone)}</b><br><small>${esc(rtTag)} · ${esc(carrierTag)}</small>`);

  if (d.carrier_delivered) {
    if (waPopup) waPopup.close();
  } else if (waPopup && d.wa_web_url) {
    waPopup.location.href = d.wa_web_url;
  } else if (openDirect && d.wa_web_url) {
    window.location.href = d.wa_desktop_url || d.wa_web_url;
  }
}

if ($('#btn-fill-wa-invoice')) {
  $('#btn-fill-wa-invoice').onclick = () => {
    const ord = getSelectedOrder() || (APP.state?.past_orders || [])[0];
    if (!ord) {
      $('#wa-send-msg').value = 'Assalam o Alaikum! Your Kiryana Desk order is ready for confirmation.';
      return;
    }
    if (ord.phone) $('#wa-send-phone').value = ord.phone;
    $('#wa-send-msg').value = ord.whatsapp_text || `Kiryana Desk Order ${ord.order_id} (${ord.status}) — Total Rs ${ord.grand_total}`;
  };
}

if ($('#btn-send-real-wa')) {
  $('#btn-send-real-wa').onclick = async () => {
    const ph = ($('#wa-send-phone').value || $('#active-phone').value || '').trim();
    const role = $('#wa-send-role')?.value || 'customer';
    let msg = ($('#wa-send-msg').value || '').trim();
    if (!msg) {
      const ord = getSelectedOrder();
      msg = ord?.whatsapp_text || 'Assalam o Alaikum from Kiryana Desk! Your order update is ready.';
      $('#wa-send-msg').value = msg;
    }
    await sendRealWhatsAppNow(ph, msg, APP.selectedOrderId || '', role, null);
  };
}

if ($('#btn-toggle-wa-cfg')) {
  $('#btn-toggle-wa-cfg').onclick = () => {
    const p = $('#wa-cfg-panel');
    if (p) p.style.display = p.style.display === 'none' ? 'block' : 'none';
  };
}

if ($('#btn-save-wa-cfg')) {
  $('#btn-save-wa-cfg').onclick = async () => {
    const res = await apiPost('/api/shop/whatsapp/config', {
      whatsapp_access_token: $('#cfg-meta-token').value.trim(),
      whatsapp_phone_number_id: $('#cfg-meta-pid').value.trim(),
      twilio_account_sid: $('#cfg-tw-sid').value.trim(),
      twilio_auth_token: $('#cfg-tw-tok').value.trim(),
      whatsapp_send_url: $('#cfg-webhook-url').value.trim(),
      groq_api_key: $('#cfg-groq-key') ? $('#cfg-groq-key').value.trim() : '',
      use_supabase_edge_fn: $('#cfg-sb-edge').checked
    });
    $('#wa-cfg-status-txt').textContent = `✓ Saved! Active mode: ${res.whatsapp_gateway?.active_mode}`;
    syncStateNow();
  };
}

// Boot Hydration from Backend Seed & Fixtures (Zero Dummy Customers or Imaginary Numbers!)
async function initApp() {
  if (window.KiryanaI18n) {
    window.KiryanaI18n.mountSwitcher('i18n-switcher');
    window.KiryanaI18n.applyTranslations();
  }

  const [st, fx] = await Promise.all([
    apiGet('/api/shop/state'),
    apiGet('/api/shop/fixtures')
  ]);
  APP.fixtures = fx;

  const firstCust = (st.customers || [])[0];
  const defaultPhone = firstCust?.phone || '';
  APP.activePhone = defaultPhone;
  $('#active-phone').value = defaultPhone;
  if ($('#active-name') && firstCust?.name) $('#active-name').value = firstCust.name;
  if ($('#wa-send-phone')) $('#wa-send-phone').value = defaultPhone;
  $('#active-role').value = 'customer';

  // Hydrate Intake Sample Text & Voice Presets Dynamically from Fixtures
  const scen = fx?.order_scenarios || {};
  const sampleTxt = scen.voice_transcript || '';
  const editTxt = scen.edit_before_packed?.raw_text || '';
  if (sampleTxt) $('#txt-intake').value = sampleTxt;

  const vp = $('#voice-preset');
  if (vp) {
    const vOpts = [
      { val: '__WAV_FIXTURE__', lbl: '🎙 Real WAV Audio File (sample_voice_order.wav → faster-whisper STT)' }
    ];
    if (sampleTxt) vOpts.push({ val: sampleTxt, lbl: `Clip 1: "${sampleTxt.slice(0, 56)}…"` });
    if (editTxt) vOpts.push({ val: editTxt, lbl: `Clip 2 (Edit): "${editTxt}"` });
    vOpts.push({ val: 'same as last time', lbl: 'Clip 3 (Memory): "same as last time"' });
    vp.innerHTML = vOpts.map(o => `<option value="${esc(o.val)}">${esc(o.lbl)}</option>`).join('');
  }

  // Hydrate Quick Chat Chips (always runs on your currently selected real customer number!)
  const qk = $('#quick-chips');
  const risks = fx?.risk_batch?.scenarios || [];
  if (qk) {
    const chips = [];
    if (sampleTxt) chips.push({ lbl: 'Sample order', txt: sampleTxt });
    if (editTxt) chips.push({ lbl: 'Edit order (v2)', txt: editTxt });
    if (scen.edit_after_packed?.raw_text) {
      chips.push({ lbl: 'After-pack edit', txt: scen.edit_after_packed.raw_text });
    }
    risks.forEach(r => {
      const shortLbl = r.expected_risk.replace(/_/g, ' ');
      chips.push({ lbl: `⚠ ${shortLbl}`, txt: r.text, pay: r.payment_mode });
    });
    qk.innerHTML = chips.map((c, i) => `<button type="button" data-chip="${i}">${esc(c.lbl)}</button>`).join('');
    $$('#quick-chips button').forEach(b => {
      b.onclick = () => {
        const c = chips[+b.dataset.chip];
        if (c) {
          submitToBackend({
            text: c.txt,
            sourceLabel: `Quick Scenario (${c.lbl})`,
            overridePay: c.pay || null
          });
        }
      };
    });
  }

  // Wire clickable Risk Guard cards to run on your currently active customer number
  $$('#risk-cards-grid .card').forEach(card => {
    card.onclick = () => {
      const r = risks[+card.dataset.riskIdx];
      if (!r) return;
      $('#chat')?.scrollIntoView({ behavior: 'smooth' });
      submitToBackend({
        text: r.text,
        sourceLabel: `Risk Test (${r.expected_risk})`,
        overridePay: r.payment_mode || null
      });
    };
  });

  renderAll(st);
  renderChatThread();
  if (defaultPhone) await checkWhatsAppLive();

  $('#json').textContent = JSON.stringify({
    status: 'ready',
    engine: 'Hybrid Code Math + Whisper STT / RapidOCR',
    customer_isolation: 'Per-phone isolated chat, invoice & past-order memory',
    schema: '{ item, quantity, unit, brand, confidence }'
  }, null, 2);
}

// Add Brand-New Catalog Item Directly from Live Stock & Pricing Section
const btnAddCat = $('#btn-add-catalog-item');
if (btnAddCat) {
  const submitNewCatalogItem = async () => {
    const name = ($('#new-cat-name')?.value || '').trim();
    const brand = ($('#new-cat-brand')?.value || '').trim();
    const base_unit = ($('#new-cat-unit')?.value || 'kg').trim();
    const unit_price = Number($('#new-cat-price')?.value || 0);
    const stock_qty = $('#new-cat-stock')?.value === '' ? 25 : Number($('#new-cat-stock')?.value || 0);
    const aliases = ($('#new-cat-aliases')?.value || '').trim();
    const sku = ($('#new-cat-sku')?.value || '').trim();
    const bulk_min_qty = $('#new-cat-bulk-min')?.value || '';
    const bulk_unit_price = $('#new-cat-bulk-price')?.value || '';
    const statusEl = $('#add-cat-status');

    if (!name) {
      if (statusEl) statusEl.innerHTML = '<span style="color:var(--r)">⚠ Enter Item Name first.</span>';
      $('#new-cat-name')?.focus();
      return;
    }
    if (!unit_price || unit_price <= 0) {
      if (statusEl) statusEl.innerHTML = '<span style="color:var(--r)">⚠ Enter valid Price (Rs > 0).</span>';
      $('#new-cat-price')?.focus();
      return;
    }

    btnAddCat.disabled = true;
    const res = await apiPost('/api/shop/catalog/add', {
      name,
      brand,
      base_unit,
      unit_price,
      stock_qty,
      aliases,
      sku,
      bulk_min_qty,
      bulk_unit_price
    });
    btnAddCat.disabled = false;

    if (!res.ok) {
      if (statusEl) statusEl.innerHTML = `<span style="color:var(--r)">⚠ ${esc(res.error || 'Could not add item.')}</span>`;
      return;
    }

    if (res.state) renderAll(res.state);
    if (statusEl) {
      statusEl.innerHTML = `<span style="color:var(--g);font-weight:700">✓ Added ${esc(res.sku)} (${esc(name)}) — ready for orders!</span>`;
    }
    ['#new-cat-name', '#new-cat-brand', '#new-cat-price', '#new-cat-aliases', '#new-cat-sku', '#new-cat-bulk-min', '#new-cat-bulk-price'].forEach(sel => {
      const el = $(sel);
      if (el) el.value = '';
    });
  };

  btnAddCat.onclick = submitNewCatalogItem;
  ['#new-cat-name', '#new-cat-price', '#new-cat-aliases'].forEach(sel => {
    const el = $(sel);
    if (el) el.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); submitNewCatalogItem(); } });
  });
}

initApp();
