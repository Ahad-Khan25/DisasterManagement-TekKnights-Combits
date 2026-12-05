(() => {
  let shopState = null;
  let fixturesData = {};
  let mediaRecorder = null;
  let audioChunks = [];

  async function apiGet(url) {
    const r = await fetch(url);
    return r.json();
  }

  async function apiPost(url, body) {
    const r = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    });
    return r.json();
  }

  function setLoading(on, msg) {
    const bar = document.getElementById("loadingBar");
    if (msg) document.getElementById("loadingText").textContent = msg;
    if (bar) bar.hidden = !on;
  }

  function fileToBase64(file) {
    return new Promise((resolve, reject) => {
      const r = new FileReader();
      r.onload = () => {
        const s = String(r.result || "");
        resolve(s.slice(s.indexOf(",") + 1));
      };
      r.onerror = reject;
      r.readAsDataURL(file);
    });
  }

  function renderAll() {
    if (!shopState) return;
    const S = shopState.summary || {};
    const sync = shopState.memory_sync || {};

    document.getElementById("sideSyncStatus").textContent = sync.supabase_configured
      ? `Hybrid DB · Supabase Sync (${sync.pushed || 0} pushed)`
      : "Hybrid DB · SQLite Active";
    document.getElementById("sideSalesLabel").textContent = `Rs ${(S.gross_sales || 0).toLocaleString()} gross sales`;
    document.getElementById("sideDecisionsLabel").textContent = `${S.open_decisions_count || 0} open decisions`;
    document.getElementById("queueCountPill").textContent = `${S.open_decisions_count || 0} open`;

    // KPIs
    document.getElementById("summaryKpis").innerHTML = [
      { l: "Gross Sales Today", v: `Rs ${(S.gross_sales || 0).toLocaleString()}`, s: `${S.active_orders_count || 0} active order(s)` },
      { l: "Cash vs Credit", v: `Rs ${(S.cash_sales || 0).toLocaleString()}`, s: `Credit (Khata): Rs ${(S.credit_sales || 0).toLocaleString()}` },
      { l: "Bulk Discounts Given", v: `Rs ${(S.discounts_given || 0).toLocaleString()}`, s: "Computed in pure code" },
      { l: "Needs Owner Decision", v: `${S.open_decisions_count || 0}`, s: `${(shopState.low_stock_alerts || []).length} low/out-of-stock SKU(s)` },
    ]
      .map((k) => `<div class="kpi-card"><span class="kpi-label">${k.l}</span><div class="kpi-value">${k.v}</div><div class="kpi-sub">${k.s}</div></div>`)
      .join("");

    // Low-stock alerts strip
    document.getElementById("lowStockStrip").innerHTML = (shopState.low_stock_alerts || [])
      .map(
        (a) => `<span class="pill-tag ${a.severity === "OUT_OF_STOCK" ? "pill-tag--red" : "pill-tag--amber"}">${a.sku}: ${a.stock_qty} ${a.base_unit} (${a.severity.replace(/_/g, " ")})</span>`
      )
      .join("");

    // Customer & Stakeholder datalist & correction SKU dropdown
    const custs = shopState.customers || [];
    const waDir = shopState.whatsapp_directory || [];
    const phEl = document.getElementById("phoneInput");
    if (phEl && !phEl.value && custs.length) {
      phEl.value = custs[0].phone;
      checkLiveWhatsappBadge();
    }
    const allOpts = [
      ...custs.map((c) => `<option value="${c.phone}">${c.name} (customer · Bal Rs ${c.credit_balance})</option>`),
      ...waDir.filter((w) => w.role !== "customer").map((w) => `<option value="${w.phone}">${w.name} (${w.role} · ${w.whatsapp_status})</option>`),
    ];
    document.getElementById("customerPhonesList").innerHTML = allOpts.join("");

    const waBody = document.getElementById("waDirectoryBody");
    if (waBody) {
      waBody.innerHTML = waDir
        .map((w) => {
          const isOk = w.whatsapp_status === "active";
          return `
          <tr>
            <td class="cell-mono cell-strong">${w.phone}</td>
            <td>${w.name}</td>
            <td><span class="pill-tag pill-tag--blue">${w.role}</span></td>
            <td><span class="pill-tag ${isOk ? "pill-tag--green" : "pill-tag--red"}">${isOk ? "✓ ACTIVE WHATSAPP" : "✕ NO WHATSAPP ACCOUNT"}</span></td>
            <td><button type="button" class="pill-btn pill-btn--ghost btn-sm" data-toggle-wa="${w.phone}" data-wa-name="${w.name}" data-wa-role="${w.role}" data-wa-next="${isOk ? "no_whatsapp" : "active"}">${isOk ? "Mark No WhatsApp" : "Mark Active"}</button></td>
          </tr>`;
        })
        .join("");
    }
    document.getElementById("corrSkuSelect").innerHTML = (shopState.catalog || [])
      .map((c) => `<option value="${c.sku}">${c.sku} — ${c.name} (Rs ${c.unit_price}/${c.base_unit})</option>`)
      .join("");

    // 4-Column Kanban Board (New+Clarification, Confirmed, Packed, Delivered)
    const B = shopState.board || {};
    const cols = [
      { key: "clarify", title: "New / Needs Clarification", items: [...(B.new || []), ...(B.needs_clarification || [])], badge: "pill-tag--amber" },
      { key: "confirmed", title: "Confirmed (Editable)", items: B.confirmed || [], badge: "pill-tag--green" },
      { key: "packed", title: "Packed (Edit-Locked)", items: B.packed || [], badge: "pill-tag--blue" },
      { key: "delivered", title: "Delivered", items: B.delivered || [], badge: "pill-tag--grey" },
    ];

    const skuOptions = (shopState.catalog || [])
      .map((c) => `<option value="${c.sku}">${c.sku} (${c.name.slice(0, 18)})</option>`)
      .join("");

    document.getElementById("kanbanBoard").innerHTML = cols
      .map(
        (col) => `
      <div class="board-col">
        <h3><span>${col.title}</span><span class="pill-tag ${col.badge}">${col.items.length}</span></h3>
        ${
          col.items.length === 0
            ? `<div class="muted-meta">No orders in this stage.</div>`
            : col.items.map((o) => renderOrderCard(o, skuOptions)).join("")
        }
      </div>`
      )
      .join("");

    // Decision Queue
    const dq = shopState.decision_queue || [];
    document.getElementById("decisionQueueList").innerHTML = dq.length
      ? dq
          .map(
            (d) => `
        <div class="detail-row">
          <div class="detail-row__head">
            <strong>[${d.risk_type.toUpperCase()}] ${d.customer_name} (${d.phone})</strong>
            <span class="pill-tag ${d.severity === "high" ? "pill-tag--red" : "pill-tag--amber"}">${d.severity}</span>
          </div>
          <div style="font-size:12.5px;margin:6px 0;">${d.question_asked}</div>
          <div style="display:flex;gap:6px;flex-wrap:wrap;">
            ${d.order_id ? `<button type="button" class="pill-btn pill-btn--primary btn-sm" data-resolve-id="${d.id}" data-resolve-act="approve">✓ Approve Order</button>` : ""}
            <button type="button" class="pill-btn pill-btn--danger btn-sm" data-resolve-id="${d.id}" data-resolve-act="reject">✕ Reject / Dismiss</button>
          </div>
        </div>`
          )
          .join("")
      : `<div class="muted-meta">All clear — 0 open risk decisions.</div>`;

    document.getElementById("correctionsHistoryList").innerHTML = (shopState.corrections || [])
      .map((c) => `<div class="detail-row"><strong>"${c.raw_phrase}" → ${c.corrected_sku}</strong> <span class="muted-meta">(${c.phone})</span></div>`)
      .join("");

    // Editable Stock Table
    document.getElementById("stockTableBody").innerHTML = (shopState.catalog || [])
      .map((c) => {
        const st = Number(c.stock_qty);
        const low = st <= Number(c.low_stock_threshold);
        return `
        <tr>
          <td class="cell-mono cell-strong">${c.sku}</td>
          <td class="cell-strong">${c.name}</td>
          <td>${c.base_unit}</td>
          <td><input type="number" class="inline-num" value="${c.daily_price_override ?? c.unit_price}" data-cat-price="${c.sku}" /></td>
          <td class="muted-meta">${c.bulk_min_qty ? `${c.bulk_min_qty}+ ${c.base_unit}: Rs ${c.bulk_unit_price}` : c.sub_unit_price ? `Rs ${c.sub_unit_price}/${c.sub_unit_name}` : "—"}</td>
          <td><input type="number" step="0.5" class="inline-num" value="${st}" data-cat-stock="${c.sku}" /> ${c.base_unit}</td>
          <td><span class="pill-tag ${st <= 0 ? "pill-tag--red" : low ? "pill-tag--amber" : "pill-tag--green"}">${st <= 0 ? "OUT" : low ? "LOW" : "IN STOCK"}</span></td>
          <td>
            <div class="stepper">
              <button type="button" class="step-btn" data-stock-delta="-1" data-sku="${c.sku}">-</button>
              <button type="button" class="step-btn" data-stock-delta="5" data-sku="${c.sku}">+5</button>
              <button type="button" class="pill-btn pill-btn--ghost btn-sm" data-save-cat="${c.sku}">Save</button>
            </div>
          </td>
        </tr>`;
      })
      .join("");

    // Editable Customers & Ledger
    document.getElementById("customersTableBody").innerHTML = (shopState.customers || [])
      .map(
        (c) => `
      <tr>
        <td><strong>${c.name}</strong><div class="muted-meta">${c.phone}</div></td>
        <td>
          <select class="inline-num" style="width:95px;" data-cust-seg="${c.phone}">
            <option value="household" ${c.segment === "household" ? "selected" : ""}>household</option>
            <option value="wholesale" ${c.segment === "wholesale" ? "selected" : ""}>wholesale</option>
          </select>
        </td>
        <td><input type="number" class="inline-num" style="width:82px;" value="${c.credit_limit}" data-cust-lim="${c.phone}" /></td>
        <td><input type="number" class="inline-num" style="width:82px;" value="${c.credit_balance}" data-cust-bal="${c.phone}" /></td>
        <td><button type="button" class="pill-btn pill-btn--ghost btn-sm" data-save-cust="${c.phone}">Save</button></td>
      </tr>`
      )
      .join("");

    document.getElementById("ledgerTableBody").innerHTML = (shopState.ledger || [])
      .map(
        (l) => `
      <tr>
        <td class="muted-meta">${(l.ts || "").slice(11, 19)}</td>
        <td class="cell-mono">${l.order_id}</td>
        <td>${l.entry_type}</td>
        <td class="cell-mono">Rs ${l.cash_amount}</td>
        <td class="cell-mono">Rs ${l.credit_delta}</td>
        <td class="cell-mono cell-strong">Rs ${l.balance_after}</td>
      </tr>`
      )
      .join("");

    // Pipeline Trace Table
    document.getElementById("shopTraceBody").innerHTML = (shopState.traces || [])
      .map((t) => {
        const tokStr = t.total_tokens !== null && t.total_tokens !== undefined
          ? `${t.input_tokens ?? 0} / ${t.output_tokens ?? 0} / ${t.total_tokens}`
          : "0 (pure-code / local)";
        return `
        <tr>
          <td class="cell-strong">#${t.id}</td>
          <td><strong>${t.input_type}</strong><div class="muted-meta">${t.detected_lang}</div></td>
          <td class="cell-mono">${t.model_used}</td>
          <td class="cell-mono">${tokStr}</td>
          <td class="cell-mono">${t.latency_ms} ms</td>
          <td>${(t.risk_flags || []).map((f) => `<span class="pill-tag pill-tag--amber">${f}</span>`).join(" ") || "—"}</td>
          <td>
            <details>
              <summary style="cursor:pointer;color:var(--brand);font-weight:600;">JSON &amp; Steps</summary>
              <pre class="payload-pre">INPUT: ${t.raw_input}\n\nEXTRACTED JSON:\n${JSON.stringify(t.extracted, null, 2)}\n\nSTEPS:\n${JSON.stringify(t.steps, null, 2)}</pre>
            </details>
          </td>
        </tr>`;
      })
      .join("");
  }

  function renderOrderCard(o, skuOptions) {
    const verBadge = o.version > 1 ? `<span class="pill-tag pill-tag--amber">v${o.version} DIFF</span>` : "";
    const linesHtml = (o.lines || [])
      .map((l) => {
        const cls = l.change_tag === "removed" ? "is-removed" : l.change_tag !== "unchanged" && o.version > 1 ? "is-updated" : "";
        return `
        <div class="order-line-row ${cls}">
          <div>
            <strong>${l.qty} ${l.unit}</strong> ${l.item_name}
            <div class="muted-meta">Rs ${l.unit_price_applied}/${l.unit} = <strong>Rs ${l.line_total}</strong> ${l.change_tag !== "unchanged" ? `[${l.change_tag.toUpperCase()}]` : ""}</div>
          </div>
          ${
            l.change_tag !== "removed"
              ? `<div class="stepper">
                  <button type="button" class="step-btn" data-oid="${o.order_id}" data-line-sku="${l.sku}" data-line-delta="-0.5">-</button>
                  <button type="button" class="step-btn" data-oid="${o.order_id}" data-line-sku="${l.sku}" data-line-delta="1">+</button>
                  <button type="button" class="step-btn" style="color:var(--red);" data-oid="${o.order_id}" data-line-sku="${l.sku}" data-line-rm="1">×</button>
                </div>`
              : ""
          }
        </div>`;
      })
      .join("");

    return `
      <div class="order-card">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
          <strong>#${o.order_id} · ${o.customer_name}</strong>
          ${verBadge}
        </div>
        <div class="muted-meta" style="margin-bottom:6px;">${o.phone} · ${o.payment_mode.toUpperCase()} · <strong>Rs ${o.grand_total.toLocaleString()}</strong></div>
        ${o.pending_question ? `<div style="background:var(--amber-bg);color:var(--amber);padding:8px;border-radius:8px;font-size:12px;margin-bottom:8px;">❓ ${o.pending_question}<div style="display:flex;gap:6px;margin-top:6px;"><button type="button" class="pill-btn pill-btn--primary btn-sm" data-clarify-oid="${o.order_id}" data-clarify-ok="1">Accept</button><button type="button" class="pill-btn pill-btn--ghost btn-sm" data-clarify-oid="${o.order_id}" data-clarify-ok="0">Decline</button></div></div>` : ""}
        <div>${linesHtml}</div>
        <div style="display:flex;gap:4px;margin-top:8px;">
          <select class="inline-num" style="flex:1;width:auto;" id="addSku_${o.order_id}">${skuOptions}</select>
          <button type="button" class="pill-btn pill-btn--ghost btn-sm" data-add-item-oid="${o.order_id}">+ Item</button>
        </div>
        <div style="display:flex;gap:5px;flex-wrap:wrap;margin-top:8px;">
          ${o.status === "confirmed" ? `<button type="button" class="pill-btn pill-btn--primary btn-sm" data-status-oid="${o.order_id}" data-next-status="packed">Mark Packed</button>` : ""}
          ${o.status === "packed" ? `<button type="button" class="pill-btn pill-btn--primary btn-sm" data-status-oid="${o.order_id}" data-next-status="delivered">Mark Delivered</button>` : ""}
          <a href="/api/shop/export/invoice.pdf?order_id=${o.order_id}" class="pill-btn pill-btn--soft btn-sm">PDF (EN/UR)</a>
          <a href="/api/shop/export/whatsapp.txt?order_id=${o.order_id}" class="pill-btn pill-btn--ghost btn-sm">WhatsApp</a>
        </div>
      </div>`;
  }

  function showReply(res) {
    const box = document.getElementById("botReplyBox");
    if (!box) return;
    if (res?.error) {
      box.hidden = false;
      box.textContent = `⚠️ Error: ${res.error}`;
      return;
    }
    const r = res?.result;
    if (!r) return;
    box.hidden = false;
    const hdr = `[${r.input_type} · ${r.detected_lang} · ${r.latency_ms}ms · ${r.models_used}]`;
    box.textContent = `${hdr}\n${r.transcribed_text ? `Input: "${r.transcribed_text}"\n` : ""}\n${r.reply || "Processed."}`;
  }

  async function checkLiveWhatsappBadge() {
    const badge = document.getElementById("waLiveBadge");
    const phone = document.getElementById("phoneInput")?.value.trim() || "";
    const role = document.getElementById("senderRoleSelect")?.value || "customer";
    if (!badge) return;
    if (!phone) {
      badge.className = "pill-tag pill-tag--red";
      badge.textContent = "✕ Missing Number";
      return;
    }
    try {
      const res = await apiGet(`/api/shop/whatsapp/check?phone=${encodeURIComponent(phone)}&role=${encodeURIComponent(role)}`);
      if (res.ok) {
        badge.className = "pill-tag pill-tag--green";
        badge.textContent = `✓ WhatsApp Verified (${res.role})`;
      } else if (res.error_code === "NO_WHATSAPP_ACCOUNT") {
        badge.className = "pill-tag pill-tag--red";
        badge.textContent = "✕ No WhatsApp Account";
      } else {
        badge.className = "pill-tag pill-tag--red";
        badge.textContent = `✕ ${res.error_code || "Invalid Number"}`;
      }
    } catch {
      // ignore
    }
  }

  async function sendTextMessage() {
    const txt = document.getElementById("orderTextInput").value.trim();
    if (!txt) return;
    const phone = document.getElementById("phoneInput").value.trim();
    const role = document.getElementById("senderRoleSelect")?.value || "customer";
    const pmode = document.getElementById("paymentModeSelect").value;
    setLoading(true, "Verifying WhatsApp account & processing message...");
    const data = await apiPost("/api/shop/message", { phone, sender_role: role, text: txt, payment_mode: pmode });
    setLoading(false);
    shopState = data.state;
    renderAll();
    showReply(data);
    if (!data.result?.blocked_whatsapp) {
      document.getElementById("orderTextInput").value = "";
    }
  }

  // Event Delegation
  document.addEventListener("click", async (e) => {
    const nav = e.target.closest("[data-view]");
    if (nav) {
      const v = nav.dataset.view;
      document.querySelectorAll(".view-panel").forEach((p) => p.classList.toggle("active", p.id === `view-${v}`));
      document.querySelectorAll(".nav-item[data-view]").forEach((b) => b.classList.toggle("active", b.dataset.view === v));
      if (nav.dataset.title) document.getElementById("pageTitle").textContent = nav.dataset.title;
      document.getElementById("sidebar")?.classList.remove("is-mobile-open");
      document.getElementById("mobileSidebarBackdrop").hidden = true;
      return;
    }

    const lineBtn = e.target.closest("[data-line-sku]");
    if (lineBtn) {
      const oid = lineBtn.dataset.oid;
      const sku = lineBtn.dataset.lineSku;
      const rm = lineBtn.dataset.lineRm === "1";
      const delta = lineBtn.dataset.lineDelta ? Number(lineBtn.dataset.lineDelta) : null;
      const data = await apiPost("/api/shop/order/edit-line", { order_id: oid, sku, delta_qty: delta, remove: rm });
      shopState = data.state;
      renderAll();
      if (data.result?.blocked_packed) {
        const box = document.getElementById("botReplyBox");
        box.hidden = false;
        box.textContent = `⚠️ ${data.result.owner_warning}`;
      }
      return;
    }

    const addItm = e.target.closest("[data-add-item-oid]");
    if (addItm) {
      const oid = addItm.dataset.addItemOid;
      const sku = document.getElementById(`addSku_${oid}`).value;
      const data = await apiPost("/api/shop/order/edit-line", { order_id: oid, sku, delta_qty: 1 });
      shopState = data.state;
      renderAll();
      if (data.result?.blocked_packed) {
        const box = document.getElementById("botReplyBox");
        box.hidden = false;
        box.textContent = `⚠️ ${data.result.owner_warning}`;
      }
      return;
    }

    const clBtn = e.target.closest("[data-clarify-oid]");
    if (clBtn) {
      const data = await apiPost("/api/shop/order/clarify", {
        order_id: clBtn.dataset.clarifyOid,
        accepted: clBtn.dataset.clarifyOk === "1",
      });
      shopState = data.state;
      renderAll();
      return;
    }

    const stBtn = e.target.closest("[data-status-oid]");
    if (stBtn) {
      const data = await apiPost("/api/shop/order/status", {
        order_id: stBtn.dataset.statusOid,
        status: stBtn.dataset.nextStatus,
      });
      shopState = data.state;
      renderAll();
      return;
    }

    const resBtn = e.target.closest("[data-resolve-id]");
    if (resBtn) {
      const data = await apiPost("/api/shop/decision/resolve", {
        id: Number(resBtn.dataset.resolveId),
        action: resBtn.dataset.resolveAct,
      });
      shopState = data.state;
      renderAll();
      return;
    }

    const stkDelta = e.target.closest("[data-stock-delta]");
    if (stkDelta) {
      const data = await apiPost("/api/shop/catalog/update", {
        sku: stkDelta.dataset.sku,
        delta_stock: Number(stkDelta.dataset.stockDelta),
      });
      shopState = data.state;
      renderAll();
      return;
    }

    const saveCat = e.target.closest("[data-save-cat]");
    if (saveCat) {
      const sku = saveCat.dataset.saveCat;
      const pVal = Number(document.querySelector(`[data-cat-price="${sku}"]`).value);
      const sVal = Number(document.querySelector(`[data-cat-stock="${sku}"]`).value);
      const data = await apiPost("/api/shop/catalog/update", { sku, unit_price: pVal, daily_price_override: null, stock_qty: sVal });
      shopState = data.state;
      renderAll();
      return;
    }

    const saveCust = e.target.closest("[data-save-cust]");
    if (saveCust) {
      const ph = saveCust.dataset.saveCust;
      const seg = document.querySelector(`[data-cust-seg="${ph}"]`).value;
      const lim = Number(document.querySelector(`[data-cust-lim="${ph}"]`).value);
      const bal = Number(document.querySelector(`[data-cust-bal="${ph}"]`).value);
      const data = await apiPost("/api/shop/customer/update", { phone: ph, segment: seg, credit_limit: lim, credit_balance: bal });
      shopState = data.state;
      renderAll();
      return;
    }

    const toggleWa = e.target.closest("[data-toggle-wa]");
    if (toggleWa) {
      const data = await apiPost("/api/shop/whatsapp/upsert", {
        phone: toggleWa.dataset.toggleWa,
        name: toggleWa.dataset.waName,
        role: toggleWa.dataset.waRole,
        whatsapp_status: toggleWa.dataset.waNext,
      });
      shopState = data.state;
      renderAll();
      checkLiveWhatsappBadge();
      return;
    }

    const fixBtn = e.target.closest("[data-fixture-msg]");
    if (fixBtn) {
      document.getElementById("phoneInput").value = fixBtn.dataset.fixturePhone || "";
      document.getElementById("paymentModeSelect").value = fixBtn.dataset.fixtureMode || "cash";
      document.getElementById("orderTextInput").value = fixBtn.dataset.fixtureMsg;
      checkLiveWhatsappBadge();
    }
  });

  document.getElementById("phoneInput")?.addEventListener("input", checkLiveWhatsappBadge);
  document.getElementById("senderRoleSelect")?.addEventListener("change", checkLiveWhatsappBadge);
  document.getElementById("addWaDirBtn")?.addEventListener("click", async () => {
    const phone = document.getElementById("waDirPhone").value.trim();
    const name = document.getElementById("waDirName").value.trim();
    const role = document.getElementById("waDirRole").value;
    const whatsapp_status = document.getElementById("waDirStatus").value;
    const data = await apiPost("/api/shop/whatsapp/upsert", { phone, name, role, whatsapp_status });
    if (data.ok === false) {
      alert(data.error);
      return;
    }
    shopState = data.state;
    document.getElementById("waDirPhone").value = "";
    document.getElementById("waDirName").value = "";
    renderAll();
    checkLiveWhatsappBadge();
  });

  document.getElementById("sendOrderBtn")?.addEventListener("click", sendTextMessage);
  document.getElementById("themeToggleBtn")?.addEventListener("click", () => document.body.classList.toggle("dark"));
  document.getElementById("mobileMenuBtn")?.addEventListener("click", () => {
    const open = document.getElementById("sidebar").classList.toggle("is-mobile-open");
    document.getElementById("mobileSidebarBackdrop").hidden = !open;
  });
  document.getElementById("mobileSidebarBackdrop")?.addEventListener("click", () => {
    document.getElementById("sidebar").classList.remove("is-mobile-open");
    document.getElementById("mobileSidebarBackdrop").hidden = true;
  });

  document.getElementById("resetSeedBtn")?.addEventListener("click", async () => {
    setLoading(true, "Resetting database to clean seed records...");
    shopState = await apiPost("/api/shop/seed", { reset: true });
    setLoading(false);
    document.getElementById("botReplyBox").hidden = true;
    renderAll();
  });

  document.getElementById("seedFileUpload")?.addEventListener("change", async (e) => {
    const f = e.target.files?.[0];
    if (!f) return;
    setLoading(true, `Loading seed file ${f.name}...`);
    const b64 = await fileToBase64(f);
    shopState = await apiPost("/api/shop/seed", { filename: f.name, data_b64: b64, reset: false });
    setLoading(false);
    e.target.value = "";
    renderAll();
  });

  document.getElementById("multiModalUpload")?.addEventListener("change", async (e) => {
    const f = e.target.files?.[0];
    if (!f) return;
    setLoading(true, `Running STT/OCR pipeline on ${f.name}...`);
    const b64 = await fileToBase64(f);
    const phone = document.getElementById("phoneInput").value.trim();
    const role = document.getElementById("senderRoleSelect")?.value || "customer";
    const pmode = document.getElementById("paymentModeSelect").value;
    const data = await apiPost("/api/shop/message", { phone, sender_role: role, filename: f.name, data_b64: b64, payment_mode: pmode });
    setLoading(false);
    e.target.value = "";
    shopState = data.state;
    renderAll();
    showReply(data);
  });

  // Live Browser Microphone Voice Note Recorder
  document.getElementById("micRecordBtn")?.addEventListener("click", async () => {
    const btn = document.getElementById("micRecordBtn");
    if (mediaRecorder && mediaRecorder.state === "recording") {
      mediaRecorder.stop();
      btn.classList.remove("rec-active");
      btn.textContent = "🎤 Record Voice";
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      audioChunks = [];
      mediaRecorder = new MediaRecorder(stream);
      mediaRecorder.ondataavailable = (ev) => { if (ev.data.size > 0) audioChunks.push(ev.data); };
      mediaRecorder.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        const blob = new Blob(audioChunks, { type: "audio/webm" });
        const file = new File([blob], "live_voice_note.webm", { type: "audio/webm" });
        setLoading(true, "Transcribing live voice note (Urdu / Roman Urdu / English)...");
        const b64 = await fileToBase64(file);
        const phone = document.getElementById("phoneInput").value.trim();
        const role = document.getElementById("senderRoleSelect")?.value || "customer";
        const pmode = document.getElementById("paymentModeSelect").value;
        const data = await apiPost("/api/shop/message", { phone, sender_role: role, filename: file.name, data_b64: b64, payment_mode: pmode });
        setLoading(false);
        shopState = data.state;
        renderAll();
        showReply(data);
      };
      mediaRecorder.start();
      btn.classList.add("rec-active");
      btn.textContent = "⏹ Stop & Send Voice";
    } catch (err) {
      alert("Microphone access denied or unavailable: " + err.message);
    }
  });

  document.getElementById("saveCorrectionBtn")?.addEventListener("click", async () => {
    const raw_phrase = document.getElementById("corrPhraseInput").value.trim();
    const corrected_sku = document.getElementById("corrSkuSelect").value;
    const phone = document.getElementById("corrPhoneInput").value.trim();
    if (!raw_phrase || !corrected_sku) return;
    const data = await apiPost("/api/shop/correction", { raw_phrase, corrected_sku, phone });
    shopState = data.state;
    document.getElementById("corrPhraseInput").value = "";
    renderAll();
  });

  async function init() {
    shopState = await apiGet("/api/shop/state");
    fixturesData = await apiGet("/api/shop/fixtures");
    const ts = fixturesData.tariq_scenarios;
    const rb = fixturesData.risk_batch?.scenarios || [];
    const btns = [];
    if (ts) {
      btns.push({ label: "1. Tariq Mixed Order", phone: ts.customer_phone, mode: "credit", msg: ts.voice_transcript });
      btns.push({ label: "2. Edit (5kg rice, -eggs)", phone: ts.customer_phone, mode: "credit", msg: ts.edit_before_packed.raw_text });
      btns.push({ label: "3. Edit After Packed", phone: ts.customer_phone, mode: "credit", msg: ts.edit_after_packed.raw_text });
    }
    rb.forEach((s) => {
      btns.push({ label: s.id.replace("RISK-", "R"), phone: s.phone, mode: s.payment_mode || "cash", msg: s.text });
    });
    document.getElementById("fixtureScenarioBtns").innerHTML = btns
      .map(
        (b) => `<button type="button" class="why-chip" data-fixture-phone="${b.phone}" data-fixture-mode="${b.mode}" data-fixture-msg="${b.msg.replace(/"/g, "&quot;")}">${b.label}</button>`
      )
      .join("");
    renderAll();
  }

  window.addEventListener("DOMContentLoaded", init);
})();
