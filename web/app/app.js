/* Relief Operations Planner — Zero-CDN Frontend Controller */
(function () {
  var state = {
    data: window.__RELIEF_DATA__ || null,
    viewMode: "landing", // "landing" | "display"
    tab: "overview",
    msgFilter: "ALL",
    traceSubTab: "calls",
    health: (window.__RELIEF_DATA__ && window.__RELIEF_DATA__.health) || null
  };

  var ICONS = {
    shelter: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 19L12 5L21 19H3Z"/><path d="M12 12V19"/></svg>',
    food: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 3C8 7 6 11 6 14.5a6 6 0 0012 0C18 11 16 7 12 3z"/></svg>',
    transport: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="2" y="7" width="13" height="9" rx="1"/><path d="M15 10h4l3 3v3h-7v-6z"/><circle cx="6.5" cy="17.5" r="2"/><circle cx="18.5" cy="17.5" r="2"/></svg>',
    medical: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="4" y="4" width="16" height="16" rx="3"/><path d="M12 8v8M8 12h8"/></svg>',
    budget: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="6" width="18" height="13" rx="2"/><path d="M16 12.5h.01M3 10h18"/></svg>',
    shifts: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="8" r="3.5"/><path d="M5 19c1.5-3 4-4.5 7-4.5s5.5 1.5 7 4.5"/></svg>'
  };

  function $(id) { return document.getElementById(id); }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }
  function rs(n) { return "Rs " + Math.round(Number(n || 0)).toLocaleString("en-US"); }
  function titleCase(s) {
    return String(s || "").replace(/_/g, " ").replace(/\b\w/g, function (c) { return c.toUpperCase(); });
  }

  function whyBtn(title, sources, ruleId, extraNote) {
    var payload = encodeURIComponent(JSON.stringify({
      title: title,
      sources: sources || [],
      rule: ruleId || "",
      note: extraNote || ""
    }));
    return '<button type="button" class="why-btn" onclick="window.__openWhy(\'' + payload + '\')">Why? ' +
      ((sources && sources.length) ? "M" + sources.join(",") : "Rule") + "</button>";
  }

  window.__openWhy = function (encoded) {
    var info = JSON.parse(decodeURIComponent(encoded));
    var d = state.data || {};
    var msgs = d.messages || [];
    var rules = d.rule_definitions || {};
    $("whyModalTitle").textContent = info.title || "Decision Provenance";
    var html = "";
    if (info.rule) {
      var rIds = String(info.rule).split(/,\s*/);
      html += '<div style="margin-bottom:12px"><strong>Rule(s) applied:</strong><ul>';
      rIds.forEach(function (rid) {
        html += "<li><code>" + esc(rid) + "</code> — " + esc(rules[rid] || "Standing operational constraint") + "</li>";
      });
      html += "</ul></div>";
    }
    if (info.note) {
      html += '<p style="background:var(--surface-alt);padding:10px;border-radius:8px;font-size:13px">' + esc(info.note) + "</p>";
    }
    if (info.sources && info.sources.length) {
      html += "<strong>Source Message(s):</strong>";
      info.sources.forEach(function (mid) {
        var m = msgs.find(function (x) { return x.id === mid; });
        if (m) {
          html += '<div style="border:1px solid var(--border);border-radius:8px;padding:10px;margin-top:8px;font-size:13px">' +
            "<div><strong>Msg #" + m.id + " · " + esc(m.sender) + "</strong> (" + esc(m.role) + ", date: " + esc(m.date || "n/a") + ') <span class="pill pill-blue">' + esc(m.status) + "</span></div>" +
            '<div style="color:var(--muted);margin-top:4px">' + esc(m.raw_text) + "</div></div>";
        }
      });
    } else {
      html += '<p style="color:var(--muted)">Derived deterministically from active resolved state.</p>';
    }
    $("whyModalBody").innerHTML = html;
    $("whyModal").classList.add("open");
  };

  function renderLandingTiles() {
    var areas = [
      ["shelter", "Shelter", "Proportional camp allocation & separate women-and-children sections."],
      ["food", "Food", "Daily family rations, effective-dated supplier timelines & tranche batching."],
      ["transport", "Transport", "Weight-checked dispatches, closed-road routing & visible trucks formula."],
      ["medical", "Medical", "Per-person medicine packs, cold-chain generator checks & escalations."],
      ["budget", "Budget", "Category-isolated donor pools, release schedules & running balances."],
      ["shifts", "Volunteer Shifts", "8-hour volunteer caps, fair rotation & clinical doctor windows."]
    ];
    $("landingAreaTiles").innerHTML = areas.map(function (a) {
      return '<div class="card" style="cursor:pointer" onclick="window.__jumpTab(\'' + a[0] + '\')">' +
        '<div style="display:flex;align-items:center;gap:8px;color:var(--teal);margin-bottom:6px">' + ICONS[a[0]] +
        '<h3 style="margin:0;color:var(--primary)">' + a[1] + "</h3></div>" +
        '<p style="color:var(--muted);font-size:13px;margin:0">' + a[2] + "</p></div>";
    }).join("");
  }

  window.__jumpTab = function (tabName) {
    if (state.data && state.data.plan) {
      state.viewMode = "display";
      state.tab = tabName;
      renderAll();
    }
  };

  function renderModelHealth() {
    var h = state.health;
    if (!h) {
      $("landingModelDetail").textContent = "Static report mode — run `python server.py` for live 0-token local server probe.";
      return;
    }
    var loadedNames = (h.loaded_models || []).map(function (m) { return m.name + " [" + m.processor + "]"; }).join(", ") || "none preloaded in RAM";
    var chainStr = (h.chain || []).map(function (c) { return c.tier + ":" + c.model + "(" + c.locality + ")"; }).join(" → ");
    $("landingModelDetail").innerHTML =
      "Local server (<code>" + esc(h.ollama_host) + "</code>): <strong>" + (h.local_reachable ? "REACHABLE" : "UNREACHABLE") + "</strong> · " +
      "Installed: <code>" + esc((h.installed_models || []).join(", ") || "none") + "</code> · Loaded: <code>" + esc(loadedNames) + "</code><br>" +
      "Active chain: <code>" + esc(chainStr || "none") + "</code>";
    $("landingBonusProfile").textContent = h.bonus_profile || "Local-first";
    $("landingBonusProfile").className = "pill " + (h.allow_cloud_fallback ? "pill-blue" : "pill-green");
  }

  function renderHeader() {
    var d = state.data || {};
    var p = d.plan;
    var checks = d.checks || [];
    var cum = d.cumulative || {};
    var traceList = d.trace || [];

    if (!p) {
      $("hdrDates").textContent = "No plan yet";
      $("hdrPlanStatus").textContent = "Load a message pack";
      $("hdrPlanStatus").className = "pill pill-grey";
      $("goToPlanBtn").style.display = "none";
    } else {
      $("goToPlanBtn").style.display = "inline-flex";
      var dates = p.operation_dates || [];
      $("hdrDates").textContent = "Operation: " + (dates[0] || "") + " → " + (dates[dates.length - 1] || "") + " (" + (p.days || 5) + " days)";
      var allPass = checks.length > 0 && checks.every(function (c) { return c.ok; });
      var hasOpen = (d.open_issues || []).length > 0;
      if (!allPass) {
        $("hdrPlanStatus").textContent = "Invalid";
        $("hdrPlanStatus").className = "pill pill-red";
      } else if (hasOpen) {
        $("hdrPlanStatus").textContent = "Plan valid · Needs attention (" + d.open_issues.length + " open issue)";
        $("hdrPlanStatus").className = "pill pill-amber";
      } else {
        $("hdrPlanStatus").textContent = "Plan valid (5/5 checks)";
        $("hdrPlanStatus").className = "pill pill-green";
      }
    }

    var lastCall = traceList.length ? traceList[traceList.length - 1] : null;
    var modLabel = lastCall ? (lastCall.model + " (" + lastCall.locality + ")") : "none yet";
    var bonusLabel = cum.bonus_status === "FORFEITED"
      ? ("Bonus: forfeited (" + cum.bonus_detail + ")")
      : "Bonus: eligible";
    $("hdrModelBonus").textContent = "Model: " + modLabel + " · " + bonusLabel;
    $("hdrModelBonus").className = "pill " + (cum.bonus_status === "FORFEITED" ? "pill-amber" : "pill-header");

    // Error & Fallback banners
    if (d.last_error) {
      $("modelErrorBanner").style.display = "flex";
      $("modelErrorDetail").textContent = d.last_error;
    } else {
      $("modelErrorBanner").style.display = "none";
    }

    if (cum.used_fallback) {
      var fbCalls = traceList.filter(function (c) { return c.tier !== "T1" || c.attempt_type !== "primary"; });
      $("fallbackBanner").style.display = "flex";
      $("fallbackDetail").textContent = fbCalls.map(function (c) {
        return "Call #" + c.call_num + " used " + c.tier + " " + c.model + " (" + c.locality + ", " + c.attempt_type + ")";
      }).join("; ");
    } else {
      $("fallbackBanner").style.display = "none";
    }

    $("toggleLandingBtn").textContent = state.viewMode === "landing" ? "Open Plan View" : "Landing";
  }

  function renderFiveChecks() {
    var d = state.data || {};
    var checks = d.checks || [];
    $("fiveChecksPanel").innerHTML = checks.map(function (c) {
      return '<div class="check-item ' + (c.ok ? "pass" : "fail") + '">' +
        '<div style="display:flex;justify-content:space-between;align-items:center">' +
        '<strong>' + esc(c.id) + " · " + esc(c.name.split("(")[0].trim()) + "</strong>" +
        '<span class="pill ' + (c.ok ? "pill-green" : "pill-red") + '">' + (c.ok ? "PASS" : "FAIL") + "</span></div>" +
        '<div style="font-size:12px;color:var(--muted)">' + esc(c.summary) + "</div>" +
        '<div>' + whyBtn(c.id + " — " + c.name, [], c.id === "C2" ? "R-POOL-RESTRICT, R-POOL-TRANCHE" : c.id === "C3" ? "R-SHELTER-CAP, R-SHELTER-WC" : c.id === "C4" ? "R-TRANS-WEIGHT, R-TRANS-ACCESS, R-TRANS-COLD" : "R-SHIFT-CAP", c.summary) + "</div></div>";
    }).join("");
  }

  function renderOverview(d) {
    var p = d.plan, S = p.shelter, F = p.food, T = p.transport, M = p.medical, SH = p.shifts, B = p.budget;
    var doc = (SH.clinician_schedule && SH.clinician_schedule[0]) ? (SH.clinician_schedule[0].clinician + " " + SH.clinician_schedule[0].daily_window) : "None stated";
    var kpis = [
      ["Displaced Families", S.families_planned, S.sheltered_people + " people · " + S.women_children_total + " women & children (" + Math.round(S.women_children_share * 100) + "%)", S.sources, S.rule],
      ["Ration Demand", F.daily_kg + " kg/day", F.total_kg_needed + " kg over " + p.days + " days @ " + rs(F.effective_unit_price) + "/kg", F.sources, "R-STALE-PRICE, P2"],
      ["Trucks Needed", T.trucks_needed + " trucks", T.total_trips + " fleet trips · " + rs(T.total_cost), [7, 8], "R-TRANS-WEIGHT, R-TRANS-ACCESS"],
      ["Restricted Pools Spent", rs(B.total_spent), "of " + rs(B.total_committed) + " (" + rs(B.total_remaining_restricted) + " restricted left)", [], "R-POOL-RESTRICT"],
      ["Volunteers vs Slots", SH.daily_volunteer_capacity + " / " + SH.daily_slots_needed, SH.volunteers_available + " volunteers · " + SH.daily_hour_cap + "h/day cap", [], "R-SHIFT-CAP"],
      ["Doctor Coverage", doc, M.medicine_packs.qty + " medicine packs (" + rs(M.total_cost) + ")", M.medicine_packs.sources, "P1, R-SHIFT-CAP"]
    ];

    var html = '<div class="kpi-grid">' + kpis.map(function (k) {
      return '<div class="kpi-card"><div class="kpi-label"><span>' + esc(k[0]) + "</span>" + whyBtn(k[0], k[3], k[4], k[2]) + "</div>" +
        '<div class="kpi-val">' + esc(k[1]) + '</div><div class="kpi-sub">' + esc(k[2]) + "</div></div>";
    }).join("") + "</div>";

    // Population candidates conflict box
    if ((p.family_candidates || []).length > 1) {
      html += '<div class="card"><h3>Population Count Resolution (' + esc(p.conflict_policy.toUpperCase()) + ' Policy)</h3><div style="display:flex;gap:10px;flex-wrap:wrap">';
      p.family_candidates.forEach(function (fc) {
        html += '<span class="pill ' + (fc.chosen ? "pill-green" : "pill-blue") + '">' +
          (fc.chosen ? "✓ Selected: " : "Candidate: ") + fc.families + " families (" + esc(fc.sender) + ", Msg #" + fc.msg_id + ")</span>";
      });
      html += "</div></div>";
    }

    // Open Issues panel
    if ((d.open_issues || []).length) {
      html += '<div class="card" style="border-left:4px solid var(--amber)"><h3>Open Issues &amp; Coordinator Escalations (' + d.open_issues.length + ')</h3>';
      d.open_issues.forEach(function (oi) {
        html += '<div class="banner banner-warn" style="margin:8px 0"><div style="width:100%">' +
          '<div style="display:flex;justify-content:space-between;align-items:center"><strong>[' + esc(oi.area.toUpperCase()) + "] " + esc(oi.title) + "</strong>" +
          (oi.escalate_to_coordinator ? '<span class="pill pill-red">ESCALATE TO COORDINATOR</span>' : "") + "</div>" +
          '<div style="font-size:13px;margin-top:4px">' + esc(oi.detail) + "</div>" +
          '<div style="font-size:13px;margin-top:4px"><strong>Proposed Mitigation:</strong> ' + esc(oi.mitigation) + "</div></div></div>";
      });
      html += "</div>";
    }
    return html;
  }

  function renderShelter(d) {
    var S = d.plan.shelter;
    var rows = S.camps.map(function (c) {
      return "<tr><td><strong>" + esc(titleCase(c.camp)) + "</strong></td>" +
        "<td>" + c.capacity + "</td><td>" + c.families + "</td><td>" + c.people + "</td>" +
        '<td><span class="pill pill-teal" style="background:var(--teal-soft);color:var(--primary)">' + c.women_children_section + " ppl (separate)</span></td>" +
        "<td>" + c.general_section + " ppl</td>" +
        '<td style="min-width:140px">' + c.utilization_pct + '%<div class="bar-track"><div class="bar-fill green" style="width:' + Math.min(100, c.utilization_pct) + '%"></div></div></td>' +
        "<td>" + whyBtn("Camp " + titleCase(c.camp), c.sources, "R-SHELTER-CAP, R-SHELTER-WC", c.families + " whole families allocated proportionally.") + "</td></tr>";
    }).join("");
    return '<div class="kpi-grid">' +
      '<div class="kpi-card"><div class="kpi-label">Families Sheltered</div><div class="kpi-val">' + S.sheltered_families + " / " + S.families_planned + '</div><div class="kpi-sub">' + S.sheltered_people + " people (" + S.persons_per_family + "/family)</div></div>" +
      '<div class="kpi-card"><div class="kpi-label">Women &amp; Children</div><div class="kpi-val">' + S.women_children_total + '</div><div class="kpi-sub">' + Math.round(S.women_children_share * 100) + "% in dedicated camp sections</div></div>" +
      '<div class="kpi-card"><div class="kpi-label">Bedding Kits</div><div class="kpi-val">' + rs(S.bedding_kits.cost) + '</div><div class="kpi-sub">' + S.bedding_kits.qty + " × " + rs(S.bedding_kits.unit_price) + "</div></div>" +
      '</div><div class="card"><h3>Camp Capacity &amp; Section Allocation</h3><div class="table-wrap"><table><thead><tr>' +
      "<th>Camp</th><th>Capacity</th><th>Families</th><th>Occupants</th><th>Women &amp; Children Section</th><th>General Section</th><th>Utilization</th><th>Provenance</th></tr></thead><tbody>" +
      rows + "</tbody></table></div></div>";
  }

  function renderFood(d) {
    var F = d.plan.food;
    var campRows = F.per_camp_daily.map(function (c) {
      return "<tr><td><strong>" + esc(titleCase(c.camp)) + "</strong></td><td>" + c.families + "</td><td>" + c.kg_per_day + " kg</td><td>" + c.total_kg + " kg</td></tr>";
    }).join("");
    var tlRows = F.price_timeline.map(function (e) {
      var stPill = e.status === "stale" ? '<span class="pill pill-amber">STALE (replaced)</span>' : '<span class="pill pill-green">ACTIVE</span>';
      return '<tr class="' + (e.status === "stale" ? "row-stale" : "") + '"><td>Msg #' + e.msg_id + "</td><td>" + esc(e.effective_from || "initial") + "</td><td>" + rs(e.price) + " / kg</td><td>" + stPill + "</td></tr>";
    }).join("");
    var batchRows = F.batches.map(function (b) {
      return "<tr><td>Batch #" + b.batch_id + "</td><td>" + esc(b.purchase_date) + "</td><td>" + esc(b.covers_dates.join(", ")) + "</td><td>" + b.kg + " kg</td><td>" + rs(b.unit_price) + "</td><td><strong>" + rs(b.cost) + "</strong></td><td>" + rs(b.released_available_before) + "</td><td>" + whyBtn("Food Batch #" + b.batch_id, b.sources, "R-POOL-TRANCHE, P2", "Cumulative food spend strictly within released donor tranches.") + "</td></tr>";
    }).join("");
    return '<div class="kpi-grid">' +
      '<div class="kpi-card"><div class="kpi-label">Daily Ration</div><div class="kpi-val">' + F.daily_kg + ' kg/day</div><div class="kpi-sub">' + F.ration_kg_per_family_day + " kg/family/day</div></div>" +
      '<div class="kpi-card"><div class="kpi-label">5-Day Total Ration</div><div class="kpi-val">' + F.total_kg_needed + ' kg</div><div class="kpi-sub">Funded: ' + F.total_kg_funded + " kg</div></div>" +
      '<div class="kpi-card"><div class="kpi-label">Total Food Spend</div><div class="kpi-val">' + rs(F.total_cost) + '</div><div class="kpi-sub">Effective rate: ' + rs(F.effective_unit_price) + "/kg · Delivery: " + rs(F.delivery_fee_per_batch) + "</div></div>" +
      '</div><div class="card"><h3>Daily Ration Demand by Camp</h3><div class="table-wrap"><table><thead><tr><th>Camp</th><th>Families</th><th>Daily Ration</th><th>Total Horizon Ration</th></tr></thead><tbody>' + campRows + "</tbody></table></div></div>" +
      '<div class="card"><h3>Supplier Effective-Dated Price Timeline</h3><div class="table-wrap"><table><thead><tr><th>Source</th><th>Effective Date</th><th>Rate</th><th>Status</th></tr></thead><tbody>' + tlRows + "</tbody></table></div></div>" +
      '<div class="card"><h3>Purchase Schedule vs. Donor Tranche Releases</h3><div class="table-wrap"><table><thead><tr><th>Batch</th><th>Purchase Date</th><th>Dates Covered</th><th>Quantity</th><th>Unit Price</th><th>Batch Spend</th><th>Tranche Available</th><th>Provenance</th></tr></thead><tbody>' + batchRows + "</tbody></table></div></div>";
  }

  function renderTransport(d) {
    var T = d.plan.transport;
    var fleetRows = Object.keys(T.trips_by_vehicle).map(function (vt) {
      var v = T.trips_by_vehicle[vt];
      return "<tr><td><strong>" + esc(titleCase(vt)) + "</strong></td><td>" + v.fleet_count + "</td><td>" + v.capacity_kg + " kg</td><td>" + rs(v.cost_per_trip) + "</td><td>" + esc((v.attributes || []).join(", ") || "standard") + "</td><td>" + v.trips_scheduled + "</td><td>" + v.total_load_kg + " kg</td><td><strong>" + rs(v.total_cost) + "</strong></td></tr>";
    }).join("");
    var tripRows = T.dispatch_schedule.map(function (tr) {
      var pct = tr.capacity_kg ? Math.round((tr.load_kg / tr.capacity_kg) * 100) : 0;
      return "<tr><td>#" + tr.trip_id + "</td><td>" + esc(tr.date) + "</td><td><strong>" + esc(titleCase(tr.vehicle)) + "</strong></td><td>" + esc(tr.destinations.map(titleCase).join(", ")) + "</td><td>" + esc(tr.cargo) + "</td>" +
        '<td style="min-width:140px">' + tr.load_kg + " / " + tr.capacity_kg + ' kg<div class="bar-track"><div class="bar-fill" style="width:' + Math.min(100, pct) + '%"></div></div></td>' +
        "<td>" + rs(tr.cost) + "</td><td>" + whyBtn("Trip #" + tr.trip_id, [], tr.rule, tr.cargo) + "</td></tr>";
    }).join("");
    var roadNote = (T.closed_roads || []).map(function (r) { return titleCase(r.road) + " (CLOSED, Msg #" + r.msg_id + ")"; }).join("; ") || "None";
    return '<div class="kpi-grid">' +
      '<div class="kpi-card"><div class="kpi-label">Trucks Needed</div><div class="kpi-val">' + T.trucks_needed + '</div><div class="kpi-sub">Truck-eligible load: ' + T.truck_eligible_kg + " kg</div></div>" +
      '<div class="kpi-card"><div class="kpi-label">Total Scheduled Trips</div><div class="kpi-val">' + T.total_trips + '</div><div class="kpi-sub">Closed roads: ' + esc(roadNote) + "</div></div>" +
      '<div class="kpi-card"><div class="kpi-label">Total Transport Cost</div><div class="kpi-val">' + rs(T.total_cost) + '</div><div class="kpi-sub">Paid from ' + esc(T.pool_name) + "</div></div>" +
      '</div><div class="card" style="background:var(--surface-alt)"><strong>Trucks-Needed Formula:</strong> <code>' + esc(T.trucks_needed_formula) + "</code></div>" +
      '<div class="card"><h3>Fleet Summary</h3><div class="table-wrap"><table><thead><tr><th>Vehicle</th><th>Units</th><th>Rated Cap</th><th>Cost / Trip</th><th>Attributes</th><th>Trips</th><th>Total Load</th><th>Total Cost</th></tr></thead><tbody>' + fleetRows + "</tbody></table></div></div>" +
      '<div class="card"><h3>Dispatch Schedule (Weight, Access &amp; Cold-Chain Verified)</h3><div class="table-wrap"><table><thead><tr><th>Trip</th><th>Date</th><th>Vehicle</th><th>Destinations</th><th>Cargo</th><th>Load vs Capacity</th><th>Cost</th><th>Rule</th></tr></thead><tbody>' + tripRows + "</tbody></table></div></div>";
  }

  function renderMedical(d) {
    var M = d.plan.medical, SH = d.plan.shifts;
    var ccRows = M.cold_chain_deliveries.map(function (c) {
      var badge = c.status === "SCHEDULED"
        ? '<span class="pill pill-green">SCHEDULED (' + esc(c.vehicle) + ")</span>"
        : '<span class="pill pill-amber">OPEN ISSUE · ESCALATE</span>';
      return "<tr><td><strong>" + esc(titleCase(c.item)) + "</strong></td><td>" + esc(titleCase(c.camp)) + "</td><td>" + esc((c.required_attrs || []).join(", ")) + "</td><td>" + badge + "</td><td>" + esc(c.reason || "Delivered in powered cold-box vehicle") + "</td><td>" + whyBtn("Cold-chain " + titleCase(c.camp), c.sources, "R-TRANS-COLD, R-TRANS-ACCESS", c.reason || "") + "</td></tr>";
    }).join("");
    var docRows = (SH.clinician_schedule || []).map(function (cs) {
      var rds = cs.camp_rounds.map(function (r) { return titleCase(r.camp) + " (" + r.window + ")"; }).join(" → ");
      return "<tr><td>" + esc(cs.date) + "</td><td><strong>" + esc(cs.clinician) + "</strong></td><td>" + esc(cs.daily_window) + " (" + cs.total_hours + "h)</td><td>" + esc(cs.avail_limit) + "</td><td>" + esc(rds) + "</td></tr>";
    }).join("");
    return '<div class="kpi-grid">' +
      '<div class="kpi-card"><div class="kpi-label">Medicine Packs</div><div class="kpi-val">' + M.medicine_packs.qty + '</div><div class="kpi-sub">@ ' + rs(M.medicine_packs.unit_price) + "/person</div></div>" +
      '<div class="kpi-card"><div class="kpi-label">Medical Pool Spend</div><div class="kpi-val">' + rs(M.total_cost) + '</div><div class="kpi-sub">Pool: ' + esc(M.pool_name) + "</div></div>" +
      '<div class="kpi-card"><div class="kpi-label">Cold-Chain Routes</div><div class="kpi-val">' + M.cold_chain_deliveries.filter(function (x) { return x.status === "SCHEDULED"; }).length + " / " + M.cold_chain_deliveries.length + '</div><div class="kpi-sub">Unreachable routes escalated safely</div></div>' +
      '</div><div class="card"><h3>Cold-Chain Cargo &amp; Generator Verification</h3><div class="table-wrap"><table><thead><tr><th>Item</th><th>Destination Camp</th><th>Required Vehicle Attrs</th><th>Status</th><th>Notes / Escalation</th><th>Provenance</th></tr></thead><tbody>' + ccRows + "</tbody></table></div></div>" +
      '<div class="card"><h3>Clinical Doctor Daily Rotation</h3><div class="table-wrap"><table><thead><tr><th>Date</th><th>Clinician</th><th>Scheduled Hours</th><th>Stated Availability</th><th>Camp Rounds</th></tr></thead><tbody>' + docRows + "</tbody></table></div></div>";
  }

  function renderShifts(d) {
    var SH = d.plan.shifts;
    var rows = SH.shift_grid.map(function (g) {
      return "<tr><td>" + esc(g.date) + "</td><td><strong>" + esc(titleCase(g.camp)) + "</strong></td><td>" + esc(g.shift) + "</td>" +
        "<td>" + g.assigned_volunteers + " / " + g.required_volunteers + " (<code>" + esc(g.volunteer_ids.join(", ")) + "</code>)</td>" +
        '<td><span class="pill pill-blue">' + esc(g.doctor_hours) + "</span></td></tr>";
    }).join("");
    return '<div class="kpi-grid">' +
      '<div class="kpi-card"><div class="kpi-label">Operating Window</div><div class="kpi-val">' + esc(SH.operating_hours) + '</div><div class="kpi-sub">' + SH.shifts_per_day + " × " + SH.hours_per_shift + "h shifts</div></div>" +
      '<div class="kpi-card"><div class="kpi-label">Volunteer Pool</div><div class="kpi-val">' + SH.volunteers_available + '</div><div class="kpi-sub">Max ' + SH.daily_hour_cap + "h/day → " + SH.max_shifts_per_volunteer_day + " shift/day</div></div>" +
      '<div class="kpi-card"><div class="kpi-label">Daily Shift Slots</div><div class="kpi-val">' + SH.daily_volunteer_capacity + " / " + SH.daily_slots_needed + '</div><div class="kpi-sub">Unfilled over 5d: ' + SH.unfilled_slots_total + "</div></div>" +
      '</div><div class="card"><h3>5-Day Volunteer &amp; Doctor Shift Roster</h3><div class="table-wrap"><table><thead><tr><th>Date</th><th>Camp</th><th>Shift</th><th>Volunteers Assigned</th><th>Doctor Clinical Hours</th></tr></thead><tbody>' + rows + "</tbody></table></div></div>";
  }

  function renderBudget(d) {
    var B = d.plan.budget;
    var cards = Object.keys(B.pools).map(function (pk) {
      var p = B.pools[pk];
      var pct = p.total_committed ? Math.round((p.total_spent / p.total_committed) * 100) : 0;
      var trStr = p.tranches.map(function (t) { return rs(t.amount) + " on " + t.date; }).join(" · ");
      var lines = p.spend_lines.map(function (sl) {
        return "<tr><td>" + esc(sl.date) + '</td><td><span class="pill pill-blue">' + esc(sl.category) + "</span></td><td>" + esc(sl.item) + "</td><td><strong>" + rs(sl.amount) + "</strong></td><td>" + whyBtn(sl.item, sl.sources, sl.rule, "") + "</td></tr>";
      }).join("") || '<tr><td colspan="5" style="color:var(--muted)">No charges to this pool.</td></tr>';
      return '<div class="card">' +
        '<div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:8px">' +
        '<div><h3 style="margin:0">' + esc(titleCase(pk)) + '</h3><div style="font-size:12.5px;color:var(--muted)">Tranches: ' + esc(trStr) + (p.expires_on ? " · Expires: " + esc(p.expires_on) : "") + "</div></div>" +
        '<div style="display:flex;gap:6px;align-items:center"><span class="pill pill-amber">RESTRICTED: ' + esc(p.allowed_categories.join(", ")) + " only</span>" + whyBtn("Pool " + pk, p.sources, "R-POOL-RESTRICT, R-POOL-TRANCHE", "") + "</div></div>" +
        '<div style="display:flex;justify-content:space-between;font-size:13.5px;font-weight:600;margin-top:6px"><span>Spent: ' + rs(p.total_spent) + " / " + rs(p.total_committed) + "</span><span>Remaining (restricted): " + rs(p.remaining) + "</span></div>" +
        '<div class="bar-track" style="margin-bottom:12px"><div class="bar-fill ' + (p.remaining < 0 ? "red" : "green") + '" style="width:' + Math.min(100, pct) + '%"></div></div>' +
        '<div class="table-wrap"><table><thead><tr><th>Date</th><th>Category</th><th>Spend Line</th><th>Amount</th><th>Provenance</th></tr></thead><tbody>' + lines + "</tbody></table></div></div>";
    }).join("");
    return '<div class="kpi-grid">' +
      '<div class="kpi-card"><div class="kpi-label">Total Committed</div><div class="kpi-val">' + rs(B.total_committed) + '</div><div class="kpi-sub">Across ' + Object.keys(B.pools).length + " isolated donor pools</div></div>" +
      '<div class="kpi-card"><div class="kpi-label">Total Planned Spend</div><div class="kpi-val">' + rs(B.total_spent) + '</div><div class="kpi-sub">Zero cross-pool borrowing</div></div>" +
      '<div class="kpi-card"><div class="kpi-label">Unspent Restricted Balance</div><div class="kpi-val">' + rs(B.total_remaining_restricted) + '</div><div class="kpi-sub">Retained inside earmarked pools</div></div>' +
      "</div>" + cards;
  }

  function renderMessages(d) {
    var msgs = d.messages || [];
    var filters = ["ALL", "USED", "CONFLICT_RESOLVED", "STALE", "REJECTED", "IGNORED"];
    var fBar = '<div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:12px">' + filters.map(function (f) {
      var cnt = f === "ALL" ? msgs.length : msgs.filter(function (m) { return m.status === f; }).length;
      return '<button type="button" class="tab-btn ' + (state.msgFilter === f ? "active" : "") + '" onclick="window.__setMsgFilter(\'' + f + '\')">' + f + " (" + cnt + ")</button>";
    }).join("") + "</div>";

    var badgeMap = {
      USED: "pill-green",
      PARTIAL_ACCEPTED: "pill-amber",
      STALE: "pill-amber",
      CONFLICT_RESOLVED: "pill-blue",
      REJECTED: "pill-red",
      IGNORED: "pill-grey"
    };

    var filtered = msgs.filter(function (m) { return state.msgFilter === "ALL" || m.status === state.msgFilter; });
    var rows = filtered.map(function (m) {
      var cls = m.status === "REJECTED" ? "row-rejected" : m.status === "STALE" ? "row-stale" : "";
      return '<tr class="' + cls + '"><td><strong>#' + m.id + "</strong></td><td>" + esc(m.sender) + '<br><small style="color:var(--muted)">' + esc(m.role) + " · " + esc(m.date || "no date") + "</small></td>" +
        '<td><span class="pill ' + (badgeMap[m.status] || "pill-grey") + '">' + esc(m.status) + "</span></td>" +
        "<td>" + esc(m.raw_text) + (m.reason ? '<div style="margin-top:5px;font-weight:600;color:' + (m.status === "REJECTED" ? "var(--red-ink)" : "var(--muted)") + '">→ ' + esc(m.reason) + "</div>" : "") + "</td>" +
        "<td><code>" + esc(m.rule_id || "—") + "</code></td></tr>";
    }).join("") || '<tr><td colspan="5" style="color:var(--muted);text-align:center">No messages matching filter.</td></tr>';

    return '<div class="card"><h3>Processed Field Messages &amp; Conflict/Rejection Reasons</h3>' + fBar +
      '<div class="table-wrap"><table><thead><tr><th>#</th><th>Sender &amp; Role</th><th>Status</th><th>Message &amp; Resolution Reason</th><th>Rule</th></tr></thead><tbody>' + rows + "</tbody></table></div></div>";
  }

  window.__setMsgFilter = function (f) { state.msgFilter = f; renderAll(); };
  window.__setTraceSub = function (s) { state.traceSubTab = s; renderAll(); };

  function renderTrace(d) {
    var calls = d.trace || [];
    var runs = d.runs || [];
    var sums = d.run_summaries || [];
    var cum = d.cumulative || {};

    var subBar = '<div style="display:flex;gap:8px;margin-bottom:14px">' +
      '<button type="button" class="tab-btn ' + (state.traceSubTab === "calls" ? "active" : "") + '" onclick="window.__setTraceSub(\'calls\')">1. Numbered Model Calls (' + calls.length + ")</button>" +
      '<button type="button" class="tab-btn ' + (state.traceSubTab === "decisions" ? "active" : "") + '" onclick="window.__setTraceSub(\'decisions\')">2. Code Decision Log (0 model calls)</button>' +
      '<button type="button" class="tab-btn ' + (state.traceSubTab === "rules" ? "active" : "") + '" onclick="window.__setTraceSub(\'rules\')">3. Priority Rules &amp; Assumptions</button></div>';

    var body = "";
    if (state.traceSubTab === "calls") {
      body = calls.map(function (c) {
        var locBadge = c.locality === "local" ? '<span class="pill pill-green">LOCAL</span>' : '<span class="pill pill-blue">CLOUD</span>';
        var fbBadge = (c.tier !== "T1" || c.attempt_type !== "primary") ? '<span class="pill pill-amber">FALLBACK (' + esc(c.attempt_type) + ")</span>" : "";
        var inT = c.input_tokens != null ? c.input_tokens : "not reported";
        var outT = c.output_tokens != null ? c.output_tokens : "not reported";
        var totT = c.total_tokens != null ? c.total_tokens : "not reported";
        return '<details class="card" style="margin-bottom:10px"><summary style="cursor:pointer;font-weight:600;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px">' +
          '<span>Call #' + c.call_num + " · <code>" + esc(c.model) + "</code> · Area: <span class=\"pill pill-blue\">" + esc(c.area) + "</span> · Tier " + esc(c.tier) + " " + locBadge + " " + fbBadge + "</span>" +
          '<span>Tokens: in=<strong>' + inT + "</strong> · out=<strong>" + outT + "</strong> · total=<strong>" + totT + "</strong> · " + c.wall_s + "s</span></summary>" +
          (c.error ? '<div class="banner banner-err" style="margin-top:10px">' + esc(c.error) + "</div>" : "") +
          '<h4 style="margin-top:12px">Full Input</h4><pre class="code-box">' + esc(c.input) + '</pre><h4>Full Output</h4><pre class="code-box">' + esc(c.output) + "</pre></details>";
      }).join("") || '<div class="card">No model calls made yet.</div>';
    } else if (state.traceSubTab === "decisions") {
      body = runs.map(function (r) {
        var items = (r.decisions || []).map(function (dc) {
          return "<li><strong>[code, no model call] " + esc(dc.decision) + ":</strong> " + esc(dc.value) +
            " · <code>sources=" + JSON.stringify(dc.sources) + "</code> · <code>rule=" + esc(dc.rule) + "</code> — " + esc(dc.detail || "") + "</li>";
        }).join("");
        return '<div class="card"><h3>Run #' + r.run_id + " (" + esc(r.mode.toUpperCase()) + " · " + esc(r.file) + " · " + r.wall_s + "s)</h3>" +
          '<p style="font-size:13px;color:var(--primary)"><strong>Areas recomputed (code):</strong> [' + esc((r.recomputed_areas || []).join(", ")) +
          "] · <strong>Areas that made model calls:</strong> [" + esc((r.model_call_areas || []).join(", ")) + "]</p><ul>" + items + "</ul></div>";
      }).join("");
    } else {
      var prHtml = (d.priority_rules || []).map(function (pr) { return "<li><strong>" + esc(pr.id) + ":</strong> " + esc(pr.text) + "</li>"; }).join("");
      var asHtml = (d.assumptions || []).map(function (a) { return "<li><strong>" + esc(a.id) + ":</strong> " + esc(a.text) + "</li>"; }).join("");
      body = '<div class="card"><h3>Deterministic Shortage Priority Rules (P1–P5)</h3><ul>' + prHtml + "</ul></div>" +
        '<div class="card"><h3>Explicit Logged Assumptions</h3><ul>' + (asHtml || "<li>None required.</li>") + "</ul></div>";
    }

    var totRows = sums.map(function (s) {
      return "<tr><td><strong>" + esc(s.label) + "</strong> (" + esc(s.file) + ")</td><td>" + s.call_count + "</td><td>" + s.input_tokens + "</td><td>" + s.output_tokens + "</td><td><strong>" + s.total_tokens + "</strong></td>" +
        "<td>[" + esc((s.recomputed_areas || []).join(", ")) + ']</td><td><span class="pill ' + (s.bonus_status === "ELIGIBLE" ? "pill-green" : "pill-amber") + '">' + esc(s.bonus_status) + "</span></td></tr>";
    }).join("");

    var footer = '<div class="card" style="border-top:3px solid var(--primary)"><h3>Token Accounting Totals (Exact Provider Usage — Never Estimated)</h3>' +
      '<div class="table-wrap"><table><thead><tr><th>Run / Update</th><th>Calls</th><th>Input Tokens</th><th>Output Tokens</th><th>Total Tokens</th><th>Code Areas Recomputed</th><th>Bonus Status</th></tr></thead><tbody>' +
      totRows +
      '<tr style="background:var(--surface-alt);font-weight:700"><td>CUMULATIVE TOTAL</td><td>' + (cum.call_count || 0) + "</td><td>" + (cum.input_tokens || 0) + "</td><td>" + (cum.output_tokens || 0) + "</td><td>" + (cum.total_tokens || 0) + "</td><td>—</td><td>" + esc(cum.bonus_status || "ELIGIBLE") + " (" + esc(cum.bonus_detail || "") + ")</td></tr>" +
      "</tbody></table></div></div>";

    return subBar + body + footer;
  }

  function renderAll() {
    renderLandingTiles();
    renderModelHealth();
    renderHeader();

    var d = state.data || {};
    var hasPlan = Boolean(d.plan);

    if (state.viewMode === "landing" || !hasPlan) {
      $("landingSection").style.display = "block";
      $("displaySection").style.display = "none";
      return;
    }

    $("landingSection").style.display = "none";
    $("displaySection").style.display = "block";
    renderFiveChecks();

    $("tabMsgCount").textContent = (d.messages || []).length;
    $("tabTraceCount").textContent = (d.trace || []).length;

    document.querySelectorAll(".tabs-bar .tab-btn").forEach(function (b) {
      b.classList.toggle("active", b.dataset.tab === state.tab);
    });

    var views = {
      overview: renderOverview,
      shelter: renderShelter,
      food: renderFood,
      transport: renderTransport,
      medical: renderMedical,
      shifts: renderShifts,
      budget: renderBudget,
      messages: renderMessages,
      trace: renderTrace
    };
    $("tabContent").innerHTML = (views[state.tab] || renderOverview)(d);
  }

  async function fetchState() {
    if (!location.protocol.startsWith("http")) return;
    try {
      var hr = await fetch("/api/health");
      if (hr.ok) state.health = await hr.json();
      var sr = await fetch("/api/state");
      if (sr.ok) {
        state.data = await sr.json();
        if (state.data && state.data.plan) state.viewMode = "display";
      }
      renderAll();
    } catch (e) {}
  }

  function showUpdateSummary(prevData, newData) {
    var sums = (newData && newData.run_summaries) || [];
    var latest = sums[sums.length - 1];
    var msgs = (newData && newData.messages) || [];
    var lastMsg = msgs[msgs.length - 1];
    if (!latest) return;

    var isRej = lastMsg && lastMsg.status === "REJECTED";
    var diffHtml = (latest.diff || []).map(function (df) {
      return '<span class="pill pill-blue">' + esc(df.field) + ": " + esc(df.before) + " → " + esc(df.after) + "</span>";
    }).join(" ");

    $("updateResultBox").innerHTML =
      '<div class="banner ' + (isRej ? "banner-err" : "banner-ok") + '"><div style="width:100%">' +
      "<div><strong>" + (lastMsg ? ("Msg #" + lastMsg.id + " · " + esc(lastMsg.status)) : esc(latest.label)) + "</strong></div>" +
      (lastMsg && lastMsg.reason ? '<div style="font-size:13px;margin-top:4px">' + esc(lastMsg.reason) + "</div>" : "") +
      '<div style="font-size:12.5px;margin-top:6px">' +
      "<strong>Areas recomputed (code):</strong> [" + esc((latest.recomputed_areas || []).join(", ")) + "] · " +
      "<strong>Model call areas:</strong> [" + esc((latest.model_call_areas || []).join(", ")) + "] · " +
      "<strong>This update tokens:</strong> " + latest.total_tokens + " (" + latest.call_count + " call, " + latest.wall_s + "s)</div>" +
      (diffHtml ? '<div style="margin-top:8px;display:flex;gap:6px;flex-wrap:wrap">' + diffHtml + "</div>" : "") +
      "</div></div>";
  }

  async function submitText(txt) {
    if (!txt.trim()) return;
    if (!location.protocol.startsWith("http")) {
      alert("Live message submission requires running `python server.py` (or use `python main.py <file>` in terminal).");
      return;
    }
    var btn = $("submitUpdateBtn");
    btn.disabled = true;
    btn.textContent = "Reading & validating…";
    try {
      var prev = state.data;
      var r = await fetch("/api/run", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: txt })
      });
      if (r.ok) {
        state.data = await r.json();
        state.viewMode = "display";
        showUpdateSummary(prev, state.data);
        renderAll();
      }
    } finally {
      btn.disabled = false;
      btn.textContent = "Update plan";
    }
  }

  async function uploadFile(file) {
    if (!file) return;
    if (!location.protocol.startsWith("http")) {
      alert("File upload requires running `python server.py` (or run `python main.py " + file.name + "` in terminal).");
      return;
    }
    var fr = new FileReader();
    fr.onload = async function () {
      var b64 = String(fr.result || "").split(",")[1] || "";
      $("openDrawerBtn").textContent = "Loading…";
      try {
        var prev = state.data;
        var r = await fetch("/api/upload", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ filename: file.name, data_b64: b64 })
        });
        if (r.ok) {
          state.data = await r.json();
          state.viewMode = "display";
          showUpdateSummary(prev, state.data);
          renderAll();
        }
      } finally {
        $("openDrawerBtn").textContent = "+ Add new message";
      }
    };
    fr.readAsDataURL(file);
  }

  // Event Listeners
  document.querySelectorAll(".tabs-bar .tab-btn").forEach(function (b) {
    b.addEventListener("click", function () { state.tab = b.dataset.tab; renderAll(); });
  });
  $("toggleLandingBtn").addEventListener("click", function () {
    state.viewMode = state.viewMode === "landing" ? "display" : "landing";
    renderAll();
  });
  $("brandHomeBtn").addEventListener("click", function () {
    state.viewMode = state.viewMode === "landing" && state.data && state.data.plan ? "display" : "landing";
    renderAll();
  });
  $("goToPlanBtn").addEventListener("click", function () { state.viewMode = "display"; renderAll(); });
  $("openDrawerBtn").addEventListener("click", function () { $("updateDrawer").classList.add("open"); });
  $("closeDrawerBtn").addEventListener("click", function () { $("updateDrawer").classList.remove("open"); });
  $("closeWhyBtn").addEventListener("click", function () { $("whyModal").classList.remove("open"); });
  $("whyModal").addEventListener("click", function (e) { if (e.target === $("whyModal")) $("whyModal").classList.remove("open"); });

  $("landingUploadBtn").addEventListener("click", function () {
    if (location.protocol.startsWith("http")) $("landingFileInput").click();
    else $("updateDrawer").classList.add("open");
  });
  $("landingFileInput").addEventListener("change", function () { uploadFile($("landingFileInput").files[0]); });
  $("drawerUploadBtn").addEventListener("click", function () { $("drawerFileInput").click(); });
  $("drawerFileInput").addEventListener("change", function () { uploadFile($("drawerFileInput").files[0]); });

  $("useSamplePackBtn").addEventListener("click", async function () {
    if (!location.protocol.startsWith("http")) {
      if (state.data && state.data.plan) { state.viewMode = "display"; renderAll(); }
      return;
    }
    $("useSamplePackBtn").disabled = true;
    $("useSamplePackBtn").textContent = "Running sample pack…";
    try {
      var r = await fetch("/api/use-sample", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
      if (r.ok) {
        state.data = await r.json();
        state.viewMode = "display";
        renderAll();
      }
    } finally {
      $("useSamplePackBtn").disabled = false;
      $("useSamplePackBtn").textContent = "Use sample pack";
    }
  });

  $("submitUpdateBtn").addEventListener("click", function () {
    var v = $("drawerMsgInput").value;
    $("drawerMsgInput").value = "";
    submitText(v);
  });

  $("resetEmptyBtn").addEventListener("click", async function () {
    if (location.protocol.startsWith("http")) {
      await fetch("/api/reset", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
      state.data = null;
      state.viewMode = "landing";
      $("updateResultBox").innerHTML = "";
      renderAll();
    }
  });

  document.querySelectorAll(".sample-chip").forEach(function (c) {
    c.addEventListener("click", function () { $("drawerMsgInput").value = c.dataset.msg; });
  });

  $("downloadBtn").addEventListener("click", function () {
    if (location.protocol.startsWith("http")) {
      window.location.href = "/api/download";
      return;
    }
    var blob = new Blob([JSON.stringify(state.data || {}, null, 2)], { type: "application/json" });
    var a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "final_plan_and_trace.json";
    a.click();
  });

  if (state.data && state.data.plan) state.viewMode = "display";
  renderAll();
  fetchState();
})();
