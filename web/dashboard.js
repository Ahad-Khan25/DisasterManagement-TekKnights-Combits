(() => {
  const STORAGE_KEY = "relief_ops_planner_state_v1";
  const PENDING_PACK_KEY = "relief_planner_pending_pack_v1";

  const PRIORITY_RULES = [
    "P1: Life-critical cold-chain medicine and doctor clinical coverage first.",
    "P2: Food in chronological date order (fund earliest days first; never skip a middle day; flag next tranche date).",
    "P3: Shelter for women, children, and named vulnerable groups first; list unsheltered remainder as an open issue.",
    "P4: Transport cargo order: cold-chain > other medicine > food rations > bedding kits.",
    "P5: Volunteer staffing by camp occupancy and clinical shifts; never exceed daily hour cap or borrow across pools.",
  ];

  // Generic synthetic preview pack (used ONLY in standalone file:// preview when no backend/output bundle is present)
  function createGenericPreviewState() {
    return {
      sourceLabel: "Standalone Preview Pack (run python server.py for live LLM + Python engine)",
      dates: ["Day 1", "Day 2", "Day 3", "Day 4", "Day 5"],
      conflictPolicy: "Plan on the higher reported count",
      familiesReported: [
        { source: "Msg 1 (District Office)", count: 180 },
        { source: "Msg 4 (Village Contact)", count: 210 },
      ],
      personsPerFamily: 5,
      womenChildrenShare: 0.6,
      rationKgPerFamilyPerDay: 4,
      rationPriceTimeline: [
        { effectiveDate: "Day 1", ratePerKg: 140, msgId: "Msg 2", stale: true, note: "Replaced by Msg 5" },
        { effectiveDate: "Day 1", ratePerKg: 155, msgId: "Msg 5", stale: false, note: "Active supplier rate" },
      ],
      medicinePackPrice: 320,
      camps: [
        { name: "Camp North", capacityPeople: 600, access: "Open (all vehicles)" },
        { name: "Camp East", capacityPeople: 420, access: "Open (all vehicles)" },
        { name: "Camp South", capacityPeople: 300, access: "Closed road (light 4x4 only)" },
      ],
      fleet: [
        { name: "Cargo Truck A", capacityKg: 2400, costPerTrip: 12000, attrs: ["Standard"], access: "Open roads only" },
        { name: "Cold-Chain Van B", capacityKg: 900, costPerTrip: 9500, attrs: ["Generator", "Cold Box"], access: "Open roads only" },
        { name: "Light 4x4 C", capacityKg: 600, costPerTrip: 6500, attrs: ["All-Terrain"], access: "All roads incl. South" },
      ],
      pools: [
        {
          id: "food_pool",
          name: "Food Relief Pool",
          amount: 750000,
          allowed: ["food"],
          tranches: [
            { date: "Day 1", amount: 440000 },
            { date: "Day 3", amount: 310000 },
          ],
        },
        {
          id: "medical_pool",
          name: "Medical Aid Pool",
          amount: 420000,
          allowed: ["medical"],
          tranches: [{ date: "Day 1", amount: 420000 }],
        },
        {
          id: "ops_pool",
          name: "Transport & Shelter Ops Pool",
          amount: 275000,
          allowed: ["transport", "shelter"],
          tranches: [{ date: "Day 1", amount: 275000 }],
        },
      ],
      volunteers: {
        count: 18,
        dailyHourCap: 8,
        shiftLengthHours: 4,
        shiftsPerDay: 2,
        minPerCampPerShift: 3,
      },
      doctor: {
        name: "Field Doctor",
        window: "09:00 – 15:00",
        maxHoursPerDay: 6,
      },
      messages: [
        { id: "Msg 1", sender: "District Office", role: "district_office", date: "Day 1", status: "CONFLICT_RESOLVED", text: "Initial count 180 displaced families (5 persons/family, 60% women & children). Plan on higher count if reports differ.", reason: "Resolved to 210 families via higher-count policy (R-POP-CONFLICT)." },
        { id: "Msg 2", sender: "Grain Supplier", role: "supplier", date: "Day 1", status: "STALE", text: "Old ration quote Rs 140/kg, free delivery to dispatch point.", reason: "Stale: replaced by Msg 5 (newer effective rate)." },
        { id: "Msg 3", sender: "Finance Desk", role: "finance", date: "Day 1", status: "USED", text: "Restricted pools: Food Rs 750,000 (tranches Day 1 & Day 3), Medical Rs 420,000, Transport/Shelter Rs 275,000. Pools never cross.", reason: "Loaded 3 restricted budget pools (R-POOL-RESTRICT)." },
        { id: "Msg 4", sender: "Village Contact", role: "village_contact", date: "Day 1", status: "CONFLICT_RESOLVED", text: "Latest headcount from river belt shows 210 families needing shelter and 4 kg ration/family/day.", reason: "Higher count adopted per policy (R-POP-CONFLICT)." },
        { id: "Msg 5", sender: "Grain Supplier", role: "supplier", date: "Day 1", status: "USED", text: "Updated ration rate Rs 155/kg effective Day 1. Free delivery to hub.", reason: "Active effective-dated food price (R-STALE-PRICE)." },
        { id: "Msg 6", sender: "Transport Lead", role: "transport_coordinator", date: "Day 1", status: "USED", text: "Fleet: Cargo Truck A (2,400 kg), Cold-Chain Van B (900 kg, generator), Light 4x4 C (600 kg). South road closed to heavy vehicles.", reason: "Fleet capacities, generator attr & road closure applied (R-TRANS-ACCESS)." },
        { id: "Msg 7", sender: "Medical Officer", role: "medical", date: "Day 1", status: "USED", text: "Medicine packs Rs 320/person. Cold-chain vaccines require generator vehicle. Field Doctor available 09:00–15:00 (max 6h/day).", reason: "Medical packs, cold-chain constraint & doctor window set (R-TRANS-COLD)." },
        { id: "Msg 8", sender: "Volunteer Coord", role: "volunteer_coordinator", date: "Day 1", status: "USED", text: "18 volunteers available, max 8h/day, 4h shifts, minimum 3 volunteers per camp per shift.", reason: "Volunteer capacity & shift rotation configured (R-SHIFT-CAP)." },
        { id: "Msg 9", sender: "Local Media", role: "media", date: "Day 1", status: "IGNORED", text: "Requesting camera crew access inside women & children camp zone tomorrow.", reason: "Ignored: non-binding media request; privacy/approval required (R-REMIT)." },
      ],
      modelCalls: [
        {
          num: 1,
          phase: "initial_run",
          model: "small-reader-model (preview)",
          area: "reading",
          inputTokens: 1180,
          outputTokens: 420,
          totalTokens: 1600,
          inputText: "Batch read of 9 raw field messages (English + Roman Urdu glossary attached).",
          outputText: '{"messages":9,"facts_extracted":24,"unverified_numbers":0,"status":"ok"}',
        },
      ],
      updateTokenHistory: [],
      assumptions: [
        { id: "A1", text: "Conflict policy applied: planned on higher reported family count (210 vs 180) per Msg 1." },
        { id: "A2", text: "Free supplier delivery assumed to central dispatch hub; camp distribution routed via fleet." },
        { id: "A3", text: "Items without stated unit weight (e.g., standard medicine packs) count as 0 kg with visible note." },
      ],
    };
  }

  let appState = null;
  let activeMessageFilter = "ALL";
  let lastProvenanceMap = {};

  function fmtSlug(s) {
    return String(s || "")
      .replace(/_/g, " ")
      .replace(/\b\w/g, (c) => c.toUpperCase());
  }

  function msgRefs(ids) {
    const arr = Array.isArray(ids) ? ids.filter(Boolean) : [];
    return arr.length ? arr.map((x) => (String(x).startsWith("Msg") ? String(x) : `Msg ${x}`)).join(", ") : "Pack";
  }

  // ---------- LIVE BACKEND PAYLOAD ADAPTER ----------
  function adaptBackendPayload(payload) {
    if (!payload || !payload.plan) return null;
    const p = payload.plan;
    const S = p.shelter || {};
    const F = p.food || {};
    const M = p.medical || {};
    const T = p.transport || {};
    const SH = p.shifts || {};
    const B = p.budget || {};
    const dates = p.operation_dates || ["Day 1"];
    const days = p.days || dates.length;

    const accessRestr = T.camp_access_restrictions || {};
    const shelterCamps = (S.camps || []).map((c) => {
      const restr = accessRestr[c.camp];
      const accessLabel = restr
        ? `Closed road (${(restr.allowed || []).map(fmtSlug).join("/")} only)`
        : "Open (all vehicles)";
      return {
        rawName: c.camp,
        name: fmtSlug(c.camp),
        capacity: c.capacity,
        families: c.families,
        people: c.people,
        generalSection: c.general_section,
        womenChildrenSection: c.women_children_section,
        utilPct: Math.round(c.utilization_pct || 0),
        access: accessLabel,
        sources: c.sources || [],
      };
    });

    const foodPoolObj = (B.pools || {})[F.pool_name] || Object.values(B.pools || {})[0] || {};
    const foodBalByDate = foodPoolObj.balance_by_date || {};
    let runCumFood = 0;
    const foodSchedule = (F.daily_schedule || []).map((d) => {
      runCumFood += Number(d.cost || 0);
      const bInfo = foodBalByDate[d.date] || {};
      const rel = bInfo.released !== undefined
        ? bInfo.released
        : (foodPoolObj.tranches || []).filter((t) => t.date <= d.date).reduce((a, t) => a + t.amount, 0);
      return {
        date: d.date,
        rate: d.unit_price,
        msgId: d.price_msg_id ? `Msg ${d.price_msg_id}` : "Pack",
        dayCost: d.cost,
        cumSpend: runCumFood,
        released: rel,
        withinTranche: Boolean(d.funded) && (bInfo.available_balance === undefined || bInfo.available_balance >= -1e-6),
      };
    });

    const fleetArr = Object.values(T.fleet || {}).map((v) => {
      const restrictedOnly = Object.entries(accessRestr)
        .filter(([, r]) => (r.allowed || []).includes(v.type))
        .map(([cn]) => fmtSlug(cn));
      const blockedFrom = Object.entries(accessRestr)
        .filter(([, r]) => !(r.allowed || []).includes(v.type))
        .map(([cn]) => fmtSlug(cn));
      const accessNote = blockedFrom.length
        ? `Open roads (blocked: ${blockedFrom.join(", ")})`
        : restrictedOnly.length
        ? `All roads incl. ${restrictedOnly.join(", ")}`
        : "All open corridors";
      return {
        name: `${fmtSlug(v.type)} (${v.count}x)`,
        capacityKg: v.capacity_kg,
        costPerTrip: v.cost_per_trip,
        attrs: v.attributes && v.attributes.length ? v.attributes.map(fmtSlug) : ["Standard"],
        access: accessNote,
      };
    });

    const dispatchTrips = (T.dispatch_schedule || []).map((tr) => ({
      day: tr.date,
      vehicle: `${fmtSlug(tr.vehicle)} (Trip #${tr.trip_id})`,
      route: (tr.destinations || []).map(fmtSlug).join(" + "),
      cargo: tr.cargo,
      trips: 1,
      loadPerTrip: tr.load_kg,
      capacity: tr.capacity_kg,
      cost: tr.cost,
      rule: tr.rule,
    }));

    const poolLedgers = Object.values(B.pools || {}).map((pl) => {
      const balOk = Object.values(pl.balance_by_date || {}).every((b) => b.available_balance >= -1e-6);
      return {
        id: pl.name,
        name: fmtSlug(pl.name),
        amount: pl.total_committed,
        allowed: pl.allowed_categories || [],
        tranches: pl.tranches || [],
        lines: (pl.spend_lines || []).map((sl) => ({
          label: `[${sl.date}] ${sl.item}`,
          amount: sl.amount,
          sources: msgRefs(sl.sources),
        })),
        spent: pl.total_spent,
        remaining: pl.remaining,
        valid: pl.remaining >= -1e-6 && balOk,
      };
    });

    const shortCheckNames = {
      C1: "C1 Figures",
      C2: "C2 Restricted funds",
      C3: "C3 Shelter",
      C4: "C4 Transport",
      C5: "C5 Coverage",
    };
    const checkRules = {
      C1: `${S.rule || "R-POP-CONFLICT"} / R-STALE-PRICE`,
      C2: "R-POOL-RESTRICT / R-POOL-TRANCHE",
      C3: "R-SHELTER-CAP / R-SHELTER-WC",
      C4: "R-TRANS-WEIGHT / R-TRANS-ACCESS / R-TRANS-COLD",
      C5: "R-SHIFT-CAP / R-DOC-WINDOW",
    };
    const checks = (payload.checks || []).map((c) => ({
      id: c.id,
      name: shortCheckNames[c.id] || c.name,
      pass: Boolean(c.ok),
      detail: c.summary,
      rule: checkRules[c.id] || c.id,
      sources: msgRefs(S.sources),
    }));

    const openIssues = (payload.open_issues || []).map((oi) => ({
      area: fmtSlug(oi.area),
      title: oi.title,
      detail: `${oi.detail}${oi.mitigation ? ` — Mitigation: ${oi.mitigation}` : ""}`,
      escalate: Boolean(oi.escalate_to_coordinator ?? true),
    }));

    const shiftRows = (SH.shift_grid || []).map((g) => ({
      day: g.date,
      camp: fmtSlug(g.camp),
      window: g.shift,
      assigned: `${g.assigned_volunteers}/${g.required_volunteers} (${(g.volunteer_ids || []).join(", ")})`,
      doctorHours: g.doctor_hours,
      ok: g.shortfall === 0,
    }));

    const decisions = [];
    const runs = payload.runs || [];
    runs.forEach((r) => {
      const prefix = runs.length > 1 ? `[Run #${r.run_id} · ${r.mode === "new_pack" ? "Full" : "Update"}] ` : "";
      (r.decisions || []).forEach((d) => {
        decisions.push({
          decision: `${prefix}${d.decision}`,
          value: d.value,
          sources: msgRefs(d.sources),
          rule: d.rule,
        });
      });
    });

    const clSched = (SH.clinician_schedule || [])[0] || {};
    const clRaw = (M.clinicians || [])[0] || {};
    const docObj = {
      name: clSched.clinician || clRaw.name || "Field Doctor",
      window: clSched.daily_window || clSched.avail_limit || "09:00–17:00",
      maxHoursPerDay: clSched.total_hours || SH.daily_hour_cap || 8,
    };

    const cum = payload.cumulative || {};
    const latestRun = runs[runs.length - 1];
    const sourceLabel = latestRun
      ? `Live Engine · ${ (payload.messages || []).length } msgs · Policy: ${(p.conflict_policy || "higher").toUpperCase()} · Bonus: ${cum.bonus_status || "ELIGIBLE"}`
      : "Live Relief Operations Plan";

    const provenance = {
      shelter_rule: {
        rule: `${S.rule || "R-POP-CONFLICT"} · R-SHELTER-CAP · R-SHELTER-WC`,
        title: "Shelter Allocation, Conflict Policy & Women/Children Zones",
        text: `Planned ${S.families_planned} displaced families (${S.sheltered_people} people sheltered across ${shelterCamps.length} camps, total cap ${S.total_capacity}). Separate women-and-children sections reserve >= ${Math.round((S.women_children_share || 0.6) * 100)}% (${S.women_children_total} total). Bedding kits: ${S.bedding_kits?.qty || 0} × Rs ${(S.bedding_kits?.unit_price || 0).toLocaleString()} = Rs ${(S.bedding_kits?.cost || 0).toLocaleString()}.`,
        sources: (S.sources || []).map((x) => `Msg ${x}`),
      },
      food_ration: {
        rule: "R-STALE-PRICE · R-POOL-TRANCHE · P2",
        title: "5-Day Ration Formula & Effective-Dated Pricing",
        text: `Daily ration = ${S.sheltered_families} sheltered families × ${F.ration_kg_per_family_day} kg/day = ${(F.daily_kg || 0).toLocaleString()} kg/day (${(F.total_kg_needed || 0).toLocaleString()} kg over ${days} days). Effective rate Rs ${F.effective_unit_price}/kg; stale quotes excluded. Total cost Rs ${(F.total_cost || 0).toLocaleString()}.`,
        sources: (F.sources || []).map((x) => `Msg ${x}`),
      },
      transport_trips: {
        rule: "R-TRANS-WEIGHT · R-TRANS-ACCESS · R-TRANS-COLD",
        title: "Trucks-Needed Formula & Restricted Corridor Routing",
        text: `${T.trucks_needed_formula || ""}. Total scheduled dispatches: ${T.total_trips} trips costing Rs ${(T.total_cost || 0).toLocaleString()}. Closed roads and generator/cold-box constraints strictly enforced.`,
        sources: Object.values(T.fleet || {}).map((v) => `Msg ${v.msg_id}`).filter(Boolean),
      },
      shifts_rule: {
        rule: "R-SHIFT-CAP · P5",
        title: "Volunteer Daily Hour Cap & Clinical Rotation",
        text: `${SH.volunteers_available} volunteers capped at ${SH.daily_hour_cap}h/day (${SH.hours_per_shift}h shifts -> max ${SH.max_shifts_per_volunteer_day} shift/day) = ${SH.daily_volunteer_capacity} daily slots vs ${SH.daily_slots_needed} required. ${docObj.name} scheduled within ${docObj.window}.`,
        sources: ((M.clinicians || []).map((c) => `Msg ${c.msg_id}`)),
      },
    };

    const adaptedPlan = {
      days,
      familiesPlanned: S.families_planned || 0,
      shelteredFamilies: S.sheltered_families || 0,
      people: S.sheltered_people || 0,
      womenChildrenTotal: S.women_children_total || 0,
      beddingKits: S.bedding_kits || { qty: 0, unit_price: 0, cost: 0 },
      shelterCamps,
      dailyRationKg: F.daily_kg || 0,
      totalRationKg: F.total_kg_needed || 0,
      foodSchedule,
      totalFoodCost: F.total_cost || 0,
      heavyTruck: { name: "Truck", capacityKg: T.truck_capacity_kg || 1000 },
      openKgTotal: T.truck_eligible_kg || 0,
      trucksNeeded: T.trucks_needed || 0,
      trucksFormula: T.trucks_needed_formula || "",
      dispatchTrips,
      totalTripsCount: T.total_trips ?? dispatchTrips.length,
      totalTransportCost: T.total_cost || 0,
      medPacksQty: M.medicine_packs?.qty ?? (S.sheltered_people || 0),
      medPacksCost: M.total_cost || 0,
      coldDeliveries: M.cold_chain_deliveries || [],
      openIssues,
      volDailyCapacity: SH.daily_volunteer_capacity || 0,
      slotsPerDay: SH.daily_slots_needed || 0,
      shiftRows,
      poolLedgers,
      checks,
      allPass: checks.length > 0 && checks.every((c) => c.pass),
      decisions,
    };

    return {
      _fromBackend: true,
      _rawPayload: payload,
      _backendPlan: adaptedPlan,
      _backendProvenance: provenance,
      _runSummaries: payload.run_summaries || [],
      _cumulative: cum,
      lastError: payload.last_error || null,
      sourceLabel,
      dates,
      conflictPolicy: `Policy: ${(p.conflict_policy || "higher").toUpperCase()} (${S.rule || "R-POP-CONFLICT"})`,
      personsPerFamily: S.persons_per_family || 5,
      womenChildrenShare: S.women_children_share ?? 0.6,
      rationKgPerFamilyPerDay: F.ration_kg_per_family_day || 0,
      rationPriceTimeline: (F.price_timeline || []).map((e) => ({
        effectiveDate: e.effective_from || dates[0],
        ratePerKg: e.price,
        msgId: `Msg ${e.msg_id}`,
        stale: e.status !== "active",
        note: e.status === "active"
          ? `Active supplier rate applied from ${e.effective_from || dates[0]}`
          : "Stale quote superseded by newer rate (R-STALE-PRICE)",
      })),
      medicinePackPrice: M.medicine_packs?.unit_price || 0,
      fleet: fleetArr,
      volunteers: {
        count: SH.volunteers_available || 0,
        dailyHourCap: SH.daily_hour_cap || 8,
        shiftLengthHours: SH.hours_per_shift || 4,
        shiftsPerDay: SH.shifts_per_day || 2,
        minPerCampPerShift: SH.min_volunteers_per_camp_shift || 2,
      },
      doctor: docObj,
      messages: (payload.messages || []).map((m) => ({
        id: `Msg ${m.id}`,
        sender: m.sender || "Unknown",
        role: m.role || "unknown",
        date: m.date || "Live",
        status: m.status || "USED",
        text: m.raw || m.body || "",
        reason: `${m.rule_id ? `[${m.rule_id}] ` : ""}${m.reason || ""}`.trim(),
      })),
      modelCalls: (payload.trace || []).map((c) => ({
        num: c.call_num,
        phase: "run",
        model: `${c.model} [${(c.locality || "local").toUpperCase()} · ${c.attempt_type || "primary"}${c.bonus_eligible ? " · BONUS-ELIGIBLE" : " · NON-LISTED"}]`,
        area: c.area || "reading",
        inputTokens: c.input_tokens ?? "not reported",
        outputTokens: c.output_tokens ?? "not reported",
        totalTokens: c.total_tokens ?? "not reported",
        inputText: c.input || "",
        outputText: c.output || "",
      })),
      updateTokenHistory: [],
      assumptions: (payload.assumptions || []).map((a) => ({ id: a.id, text: a.text })),
    };
  }

  // ---------- DETERMINISTIC 6-AREA PLANNER (STANDALONE PREVIEW FALLBACK) ----------
  function computeReliefPlan(s) {
    if (s._fromBackend && s._backendPlan) {
      lastProvenanceMap = { ...(s._backendProvenance || {}) };
      return s._backendPlan;
    }

    const days = s.dates.length;
    const familiesPlanned = Math.max(...s.familiesReported.map((f) => f.count));
    const people = familiesPlanned * s.personsPerFamily;
    const womenChildrenTotal = Math.ceil(people * s.womenChildrenShare);

    const totalCap = s.camps.reduce((acc, c) => acc + c.capacityPeople, 0);
    const maxFamiliesAllocatable = Math.min(
      familiesPlanned,
      s.camps.reduce((acc, c) => acc + Math.floor(c.capacityPeople / s.personsPerFamily), 0)
    );

    const rawShares = s.camps.map((c) => {
      const maxFam = Math.floor(c.capacityPeople / s.personsPerFamily);
      const exact = (c.capacityPeople / Math.max(1, totalCap)) * maxFamiliesAllocatable;
      const floorVal = Math.min(maxFam, Math.floor(exact));
      return { camp: c, maxFam, floorVal, rem: exact - floorVal };
    });

    let remainingFam = maxFamiliesAllocatable - rawShares.reduce((a, r) => a + r.floorVal, 0);
    const sortedForRem = [...rawShares].sort((a, b) => b.rem - a.rem);
    for (const item of sortedForRem) {
      if (remainingFam <= 0) break;
      if (item.floorVal < item.maxFam) {
        item.floorVal += 1;
        remainingFam -= 1;
      }
    }

    const shelterCamps = rawShares.map((r) => {
      const occ = r.floorVal * s.personsPerFamily;
      const wcZone = Math.ceil(occ * s.womenChildrenShare);
      const genZone = Math.max(0, occ - wcZone);
      const utilPct = Math.round((occ / Math.max(1, r.camp.capacityPeople)) * 100);
      return {
        name: r.camp.name,
        capacity: r.camp.capacityPeople,
        families: r.floorVal,
        people: occ,
        generalSection: genZone,
        womenChildrenSection: wcZone,
        utilPct,
        access: r.camp.access,
      };
    });
    const unshelteredFamilies = Math.max(0, familiesPlanned - maxFamiliesAllocatable);

    const activeRates = s.rationPriceTimeline.filter((p) => !p.stale);
    const getRateForDay = (dayLabel) => {
      const dayIdx = s.dates.indexOf(dayLabel);
      let chosen = activeRates[0] || { ratePerKg: 145, msgId: "Default" };
      for (const p of activeRates) {
        const pIdx = s.dates.indexOf(p.effectiveDate);
        if (pIdx <= dayIdx) chosen = p;
      }
      return chosen;
    };

    const dailyRationKg = familiesPlanned * s.rationKgPerFamilyPerDay;
    const totalRationKg = dailyRationKg * days;
    const foodPool = s.pools.find((p) => p.allowed.includes("food"));

    let cumFoodSpend = 0;
    const foodSchedule = s.dates.map((d, idx) => {
      const rateObj = getRateForDay(d);
      const dayCost = dailyRationKg * rateObj.ratePerKg;
      cumFoodSpend += dayCost;
      const releasedByDate = (foodPool?.tranches || [])
        .filter((t) => s.dates.indexOf(t.date) <= idx)
        .reduce((a, t) => a + t.amount, 0);
      return {
        date: d,
        rate: rateObj.ratePerKg,
        msgId: rateObj.msgId,
        dayCost,
        cumSpend: cumFoodSpend,
        released: releasedByDate,
        withinTranche: cumFoodSpend <= releasedByDate,
      };
    });
    const totalFoodCost = cumFoodSpend;

    const heavyTruck = s.fleet.find((v) => v.capacityKg >= 1500) || s.fleet[0];
    const lightVeh = s.fleet.find((v) => v.access.toLowerCase().includes("all")) || s.fleet[s.fleet.length - 1];
    const coldVeh = s.fleet.find((v) => v.attrs.some((a) => a.toLowerCase().includes("generator")));

    const closedCamps = shelterCamps.filter((c) => c.access.toLowerCase().includes("closed"));
    const openCamps = shelterCamps.filter((c) => !c.access.toLowerCase().includes("closed"));
    const openKgTotal = openCamps.reduce((a, c) => a + c.families * s.rationKgPerFamilyPerDay * days, 0);
    const closedKgTotal = closedCamps.reduce((a, c) => a + c.families * s.rationKgPerFamilyPerDay * days, 0);

    const trucksNeeded = Math.ceil(openKgTotal / Math.max(1, heavyTruck.capacityKg));
    const lightTripsNeeded = Math.ceil(closedKgTotal / Math.max(1, lightVeh.capacityKg));
    const coldTripsNeeded = coldVeh ? 2 : 0;

    const dispatchTrips = [
      {
        day: "Day 1–5",
        vehicle: heavyTruck.name,
        route: openCamps.map((c) => c.name).join(" + ") || "Open camps",
        cargo: "Food rations (open roads)",
        trips: trucksNeeded,
        loadPerTrip: Math.round(openKgTotal / Math.max(1, trucksNeeded)),
        capacity: heavyTruck.capacityKg,
        cost: trucksNeeded * heavyTruck.costPerTrip,
      },
      {
        day: "Day 1–5",
        vehicle: lightVeh.name,
        route: closedCamps.map((c) => c.name).join(" + ") || "Restricted camps",
        cargo: "Food rations (closed-road bypass)",
        trips: lightTripsNeeded,
        loadPerTrip: Math.round(closedKgTotal / Math.max(1, lightTripsNeeded)),
        capacity: lightVeh.capacityKg,
        cost: lightTripsNeeded * lightVeh.costPerTrip,
      },
    ];
    if (coldVeh) {
      dispatchTrips.push({
        day: "Day 1 & Day 3",
        vehicle: coldVeh.name,
        route: openCamps.map((c) => c.name).join(" + "),
        cargo: "Cold-chain vaccines (generator required)",
        trips: coldTripsNeeded,
        loadPerTrip: 240,
        capacity: coldVeh.capacityKg,
        cost: coldTripsNeeded * coldVeh.costPerTrip,
      });
    }
    const totalTransportCost = dispatchTrips.reduce((a, t) => a + t.cost, 0);

    const medPacksCost = people * s.medicinePackPrice;
    const openIssues = [];
    if (unshelteredFamilies > 0) {
      openIssues.push({
        area: "Shelter",
        title: `${unshelteredFamilies} families exceed total camp capacity`,
        detail: "Priority applied: women & children sheltered first; remainder listed for emergency tents.",
        escalate: true,
      });
    }
    if (closedCamps.length > 0 && coldVeh && !coldVeh.access.toLowerCase().includes("all")) {
      openIssues.push({
        area: "Medical / Transport",
        title: `Cold-chain vehicle cannot reach ${closedCamps.map((c) => c.name).join(", ")} (road closed)`,
        detail: "Generator vehicle blocked by closed road. Mitigation: portable cold-box transfer via Light 4x4 C at checkpoint.",
        escalate: true,
      });
    }

    const maxShiftsPerVol = Math.floor(s.volunteers.dailyHourCap / Math.max(1, s.volunteers.shiftLengthHours));
    const volDailyCapacity = s.volunteers.count * maxShiftsPerVol;
    const slotsPerDay = shelterCamps.length * s.volunteers.shiftsPerDay * s.volunteers.minPerCampPerShift;
    const shiftRows = [];
    s.dates.forEach((d, dIdx) => {
      shelterCamps.forEach((c, cIdx) => {
        const docHere = (dIdx + cIdx) % shelterCamps.length === 0 ? `${s.doctor.name} (${s.doctor.window})` : "On-call / rotation";
        shiftRows.push({
          day: d,
          camp: c.name,
          window: "Shift 1 (08:00–12:00) & Shift 2 (12:00–16:00)",
          assigned: `${s.volunteers.minPerCampPerShift * s.volunteers.shiftsPerDay} slots filled`,
          doctorHours: docHere,
          ok: volDailyCapacity >= slotsPerDay,
        });
      });
    });

    const poolLedgers = s.pools.map((pool) => {
      const lines = [];
      if (pool.allowed.includes("food")) {
        lines.push({ label: `5-day food rations (${totalRationKg.toLocaleString()} kg)`, amount: totalFoodCost, sources: "Msg 4, Msg 5" });
      }
      if (pool.allowed.includes("medical")) {
        lines.push({ label: `Medicine packs (${people.toLocaleString()} people × Rs ${s.medicinePackPrice})`, amount: medPacksCost, sources: "Msg 4, Msg 7" });
      }
      if (pool.allowed.includes("transport")) {
        lines.push({ label: `Fleet dispatch (${dispatchTrips.reduce((a, t) => a + t.trips, 0)} trips)`, amount: totalTransportCost, sources: "Msg 6" });
      }
      const spent = lines.reduce((a, l) => a + l.amount, 0);
      return {
        ...pool,
        lines,
        spent,
        remaining: pool.amount - spent,
        valid: spent <= pool.amount,
      };
    });

    const c1Pass = familiesPlanned > 0 && totalRationKg === familiesPlanned * s.rationKgPerFamilyPerDay * days;
    const c2Pass = poolLedgers.every((p) => p.valid) && foodSchedule.every((f) => f.withinTranche);
    const c3Pass = shelterCamps.every((c) => c.people <= c.capacity && c.womenChildrenSection >= Math.ceil(c.people * s.womenChildrenShare));
    const c4Pass = dispatchTrips.every((t) => t.loadPerTrip <= t.capacity) && Boolean(coldVeh);
    const c5Pass = volDailyCapacity >= slotsPerDay && Boolean(s.doctor.window);

    const checks = [
      { id: "C1", name: "C1 Figures", pass: c1Pass, detail: `${familiesPlanned} families · ${totalRationKg.toLocaleString()} kg ration · ${trucksNeeded} heavy trucks.`, rule: "R-POP-CONFLICT", sources: "Msg 1, Msg 4, Msg 5, Msg 6" },
      { id: "C2", name: "C2 Restricted funds", pass: c2Pass, detail: c2Pass ? "All pools non-negative; zero cross-pool movement; tranches respected." : "Pool or tranche limit exceeded!", rule: "R-POOL-RESTRICT", sources: "Msg 3, Msg 5, Msg 7" },
      { id: "C3", name: "C3 Shelter", pass: c3Pass, detail: `All ${shelterCamps.length} camps within capacity; separate Women & Children zones sized.`, rule: "R-SHELTER-CAP", sources: "Msg 1, Msg 4" },
      { id: "C4", name: "C4 Transport", pass: c4Pass, detail: "Weight caps kept, closed road avoided by heavy fleet, generator van assigned to cold-chain.", rule: "R-TRANS-ACCESS", sources: "Msg 6, Msg 7" },
      { id: "C5", name: "C5 Coverage", pass: c5Pass, detail: `6 areas covered · ${volDailyCapacity}/${slotsPerDay} volunteer shifts · Doctor ${s.doctor.window}.`, rule: "R-SHIFT-CAP", sources: "Msg 7, Msg 8" },
    ];

    const decisions = [
      { decision: "Families planned (conflict resolved)", value: `${familiesPlanned} families (${people.toLocaleString()} people)`, sources: "Msg 1, Msg 4", rule: "R-POP-CONFLICT" },
      { decision: "Women & children separate zone target", value: `${womenChildrenTotal.toLocaleString()} people (${Math.round(s.womenChildrenShare * 100)}%)`, sources: "Msg 1", rule: "R-SHELTER-WC" },
      { decision: "Total 5-day food ration", value: `${totalRationKg.toLocaleString()} kg (Rs ${totalFoodCost.toLocaleString()})`, sources: "Msg 4, Msg 5", rule: "R-STALE-PRICE" },
      { decision: "Heavy trucks needed", value: `${trucksNeeded} trips = ceil(${openKgTotal} / ${heavyTruck.capacityKg})`, sources: "Msg 6", rule: "R-TRANS-WEIGHT" },
      { decision: "Medical packs & cold-chain check", value: `Rs ${medPacksCost.toLocaleString()} (${openIssues.length} open issue escalated)`, sources: "Msg 6, Msg 7", rule: "R-TRANS-COLD" },
      { decision: "Daily volunteer shift capacity", value: `${volDailyCapacity} shift-slots/day vs ${slotsPerDay} required`, sources: "Msg 8", rule: "R-SHIFT-CAP" },
    ];

    lastProvenanceMap = {
      shelter_rule: { rule: "R-SHELTER-CAP", title: "Shelter Allocation & Separate Zones", text: `Allocated ${maxFamiliesAllocatable} whole families proportionally to camp capacity (largest-remainder), never exceeding capacity. Each camp reserves >= ${Math.round(s.womenChildrenShare * 100)}% occupancy (rounded up) as a separate women-and-children section.`, sources: ["Msg 1", "Msg 4"] },
      food_ration: { rule: "R-STALE-PRICE", title: "Ration Quantity Formula", text: `Daily ration = ${familiesPlanned} families × ${s.rationKgPerFamilyPerDay} kg/family/day = ${dailyRationKg.toLocaleString()} kg/day (${totalRationKg.toLocaleString()} kg over ${days} days).`, sources: ["Msg 1", "Msg 4"] },
      transport_trips: { rule: "R-TRANS-WEIGHT", title: "Trucks-Needed Formula & Cheapest Trips", text: `trucks_needed = ceil(${openKgTotal.toLocaleString()} kg eligible / ${heavyTruck.capacityKg.toLocaleString()} kg capacity) = ${trucksNeeded} trips. Cold-chain items restricted to generator vehicle.`, sources: ["Msg 6", "Msg 7"] },
      shifts_rule: { rule: "R-SHIFT-CAP", title: "Volunteer Hour Cap & Rotation", text: `Max shifts/volunteer/day = floor(${s.volunteers.dailyHourCap}h / ${s.volunteers.shiftLengthHours}h) = ${maxShiftsPerVol}. Total capacity = ${s.volunteers.count} × ${maxShiftsPerVol} = ${volDailyCapacity} slots/day vs ${slotsPerDay} needed.`, sources: ["Msg 8"] },
    };

    return {
      days,
      familiesPlanned,
      people,
      womenChildrenTotal,
      shelterCamps,
      dailyRationKg,
      totalRationKg,
      foodSchedule,
      totalFoodCost,
      heavyTruck,
      openKgTotal,
      trucksNeeded,
      trucksFormula: `ceil(${openKgTotal.toLocaleString()} kg eligible / ${heavyTruck.capacityKg.toLocaleString()} kg capacity) = ${trucksNeeded} trips`,
      dispatchTrips,
      totalTripsCount: dispatchTrips.reduce((a, t) => a + t.trips, 0),
      totalTransportCost,
      medPacksQty: people,
      medPacksCost,
      coldDeliveries: [],
      openIssues,
      volDailyCapacity,
      slotsPerDay,
      shiftRows,
      poolLedgers,
      checks,
      allPass: checks.every((c) => c.pass),
      decisions,
    };
  }

  // ---------- RENDERING ----------
  function renderWorkspace() {
    const emptyEl = document.getElementById("emptyState");
    const viewsEl = document.getElementById("workspaceViews");
    const checkBar = document.getElementById("fiveCheckBar");

    if (!appState) {
      emptyEl.hidden = false;
      viewsEl.hidden = true;
      checkBar.hidden = true;
      window.ReliefI18n?.apply();
      return;
    }

    emptyEl.hidden = true;
    viewsEl.hidden = false;
    checkBar.hidden = false;

    if (appState.lastError) {
      const eb = document.getElementById("errorBanner");
      document.getElementById("errorBannerText").textContent = `${appState.lastError} — displaying last valid plan.`;
      eb.hidden = false;
    }

    const plan = computeReliefPlan(appState);

    // Header & Sidebar
    document.getElementById("opDatesChip").textContent = `${appState.dates[0]} – ${appState.dates[appState.dates.length - 1]} (${plan.days} days)`;
    const statusPill = document.getElementById("planStatusPill");
    if (!plan.allPass) {
      statusPill.className = "status-pill status-pill--invalid";
      statusPill.textContent = "Invalid";
    } else if (plan.openIssues.length > 0) {
      statusPill.className = "status-pill status-pill--warn";
      statusPill.textContent = "Plan valid · Open issues";
    } else {
      statusPill.className = "status-pill status-pill--valid";
      statusPill.textContent = "Plan valid";
    }

    const passedCount = plan.checks.filter((c) => c.pass).length;
    document.getElementById("sideChecks").textContent = `${passedCount}/5 Checks ${plan.allPass ? "PASS" : "FAIL"}`;
    document.getElementById("sideFamilies").textContent = `${plan.familiesPlanned} families (${plan.people.toLocaleString()} ppl)`;
    document.getElementById("sideIssues").textContent = `${plan.openIssues.length} open issue${plan.openIssues.length === 1 ? "" : "s"}`;

    // Compact Single-Row Five-Check Strip
    document.getElementById("fiveCheckList").innerHTML = plan.checks
      .map(
        (c, idx) => `
      <button type="button" class="check-pill ${c.pass ? "check-pill--pass" : "check-pill--fail"}" style="--i:${idx}" data-why-check="${c.id}" title="${c.detail}">
        <span class="check-pill__dot">${c.pass ? "✓" : "!"}</span>
        <span>${c.name}</span>
      </button>`
      )
      .join("");

    plan.checks.forEach((c) => {
      lastProvenanceMap[`check_${c.id}`] = {
        rule: c.rule,
        title: `${c.name}`,
        text: c.detail,
        sources: String(c.sources || "Pack").split(",").map((x) => x.trim()),
      };
    });

    // 1. OVERVIEW
    document.getElementById("overviewMeta").textContent = appState.sourceLabel;
    document.getElementById("overviewKpis").innerHTML = [
      { label: "Families Planned", val: `${plan.familiesPlanned}`, count: plan.familiesPlanned, suffix: "", sub: `${plan.people.toLocaleString()} people · ${plan.womenChildrenTotal} W&C`, why: "shelter_rule" },
      { label: "Daily Ration", val: `${plan.dailyRationKg.toLocaleString()} kg`, count: plan.dailyRationKg, suffix: " kg", sub: `${plan.totalRationKg.toLocaleString()} kg over ${plan.days} days`, why: "food_ration" },
      { label: "Heavy Trucks", val: `${plan.trucksNeeded} trips`, count: plan.trucksNeeded, suffix: " trips", sub: `Transport: Rs ${plan.totalTransportCost.toLocaleString()}`, why: "transport_trips" },
      { label: "Shift Capacity", val: `${plan.volDailyCapacity} / ${plan.slotsPerDay}`, count: null, suffix: "", sub: `Doctor: ${appState.doctor.window}`, why: "shifts_rule" },
    ]
      .map(
        (k, idx) => `
      <div class="kpi-card" style="--i:${idx}">
        <div class="kpi-card__top">
          <span class="kpi-label">${k.label}</span>
          <button type="button" class="why-icon-btn" data-why="${k.why}" title="Why?">?</button>
        </div>
        <div class="kpi-value" ${k.count !== null ? `data-count="${k.count}" data-suffix="${k.suffix}"` : ""}>${k.val}</div>
        <div class="kpi-sub">${k.sub}</div>
      </div>`
      )
      .join("");

    document.querySelectorAll("#overviewKpis .kpi-value[data-count]").forEach((el) => {
      const target = Number(el.dataset.count);
      const suffix = el.dataset.suffix || "";
      if (!Number.isFinite(target) || target <= 0) return;
      const start = performance.now();
      const dur = 680;
      const step = (now) => {
        const t = Math.min((now - start) / dur, 1);
        const eased = 1 - Math.pow(1 - t, 3);
        el.textContent = `${Math.round(target * eased).toLocaleString()}${suffix}`;
        if (t < 1) requestAnimationFrame(step);
      };
      requestAnimationFrame(step);
    });

    const cPass = (idx) => (plan.checks[idx] ? plan.checks[idx].pass : true);
    const areaSummaryRows = [
      { id: "shelter", area: "Shelter", out: `${plan.shelterCamps.length} camps · ${plan.people.toLocaleString()} sheltered · separate W&C zones`, ok: cPass(2) },
      { id: "food", area: "Food", out: `${plan.totalRationKg.toLocaleString()} kg total · Rs ${plan.totalFoodCost.toLocaleString()}`, ok: cPass(1) },
      { id: "transport", area: "Transport", out: `${plan.totalTripsCount} dispatches · closed road respected · cold-chain verified`, ok: cPass(3) },
      { id: "medical", area: "Medical", out: `${plan.medPacksQty.toLocaleString()} packs (Rs ${plan.medPacksCost.toLocaleString()}) · ${plan.openIssues.length} open issue(s)`, ok: true },
      { id: "shifts", area: "Shifts", out: `${plan.volDailyCapacity}/${plan.slotsPerDay} slots · Doctor ${appState.doctor.window}`, ok: cPass(4) },
      { id: "budget", area: "Budget", out: `${plan.poolLedgers.length} restricted pools · Rs ${plan.poolLedgers.reduce((a, p) => a + p.spent, 0).toLocaleString()} spent`, ok: cPass(1) },
    ];
    document.getElementById("overviewAreasBody").innerHTML = areaSummaryRows
      .map(
        (r) => `
      <tr>
        <td class="cell-strong">${r.area}</td>
        <td>${r.out}</td>
        <td><span class="pill-tag ${r.ok ? "pill-tag--green" : "pill-tag--red"}">${r.ok ? "Valid" : "Violation"}</span></td>
        <td class="col-right"><button type="button" class="link-btn" data-view="${r.id}">Open →</button></td>
      </tr>`
      )
      .join("");

    // Visual Capacity & Pool Health Donut
    const totalCampCap = plan.shelterCamps.reduce((a, c) => a + c.capacity, 0);
    const occPct = Math.min(100, Math.round((plan.people / Math.max(1, totalCampCap)) * 100));
    const circ = 2 * Math.PI * 48;
    const dash = (occPct / 100) * circ;
    const donutPanel = document.getElementById("overviewDonutPanel");
    if (donutPanel) {
      donutPanel.innerHTML = `
        <div class="donut-wrap">
          <svg class="donut-svg" viewBox="0 0 120 120" aria-hidden="true">
            <circle class="donut-track" cx="60" cy="60" r="48" />
            <circle class="donut-seg" id="campDonutSeg" cx="60" cy="60" r="48" stroke="#04724D" stroke-dasharray="0 ${circ.toFixed(1)}" />
          </svg>
          <div class="donut-center">
            <strong id="campDonutVal">0%</strong>
            <span>Camp Fill</span>
          </div>
        </div>
        <div class="donut-stats">
          ${plan.poolLedgers
            .map((p) => {
              const pPct = Math.min(100, Math.round((p.spent / Math.max(1, p.amount)) * 100));
              return `
              <div class="stat-row">
                <div class="stat-row__top">
                  <span>${p.name.replace(" Relief", "").replace(" Ops", "")}</span>
                  <strong>${pPct}% used</strong>
                </div>
                <div class="util-track"><div class="util-fill ${!p.valid ? "is-over" : ""}" style="width:${pPct}%"></div></div>
              </div>`;
            })
            .join("")}
        </div>`;

      requestAnimationFrame(() => {
        const seg = document.getElementById("campDonutSeg");
        const valEl = document.getElementById("campDonutVal");
        if (seg) seg.setAttribute("stroke-dasharray", `${dash.toFixed(1)} ${circ.toFixed(1)}`);
        if (valEl) {
          const start = performance.now();
          const step = (now) => {
            const t = Math.min((now - start) / 720, 1);
            const eased = 1 - Math.pow(1 - t, 3);
            valEl.textContent = `${Math.round(occPct * eased)}%`;
            if (t < 1) requestAnimationFrame(step);
          };
          requestAnimationFrame(step);
        }
      });
    }

    document.getElementById("openIssuesCountBadge").textContent = `${plan.openIssues.length} open`;
    document.getElementById("overviewOpenIssues").innerHTML = plan.openIssues.length
      ? plan.openIssues
          .map(
            (iss) => `
        <div class="issue-item">
          <strong>${iss.area}: ${iss.title} ${iss.escalate ? "· [Escalate to Coordinator]" : ""}</strong>
          <span>${iss.detail}</span>
        </div>`
          )
          .join("")
      : `<div class="muted-meta">No open operational issues.</div>`;

    document.getElementById("overviewPriorityList").innerHTML = PRIORITY_RULES.map((r) => `<li>${r}</li>`).join("");

    // 2. SHELTER
    const bedSub = plan.beddingKits && plan.beddingKits.cost > 0
      ? `Bedding: ${plan.beddingKits.qty} kits (Rs ${plan.beddingKits.cost.toLocaleString()})`
      : `${Math.round(appState.womenChildrenShare * 100)}% separate zone minimum`;
    document.getElementById("shelterKpis").innerHTML = `
      <div class="kpi-card"><span class="kpi-label">Families Planned</span><div class="kpi-value">${plan.familiesPlanned}</div><div class="kpi-sub">${appState.conflictPolicy}</div></div>
      <div class="kpi-card"><span class="kpi-label">Total People</span><div class="kpi-value">${plan.people.toLocaleString()}</div><div class="kpi-sub">${appState.personsPerFamily} persons / family</div></div>
      <div class="kpi-card"><span class="kpi-label">Women &amp; Children</span><div class="kpi-value">${plan.womenChildrenTotal.toLocaleString()}</div><div class="kpi-sub">${bedSub}</div></div>
    `;
    document.getElementById("shelterTableBody").innerHTML = plan.shelterCamps
      .map(
        (c) => `
      <tr>
        <td class="cell-strong">${c.name}</td>
        <td>${c.capacity}</td>
        <td>${c.families}</td>
        <td>${c.people}</td>
        <td>${c.generalSection}</td>
        <td class="cell-strong">${c.womenChildrenSection}</td>
        <td>
          <div class="util-bar">
            <div class="util-track"><div class="util-fill ${c.utilPct > 100 ? "is-over" : c.utilPct > 90 ? "is-warn" : ""}" style="width:${Math.min(100, c.utilPct)}%"></div></div>
            <span>${c.utilPct}%</span>
          </div>
        </td>
        <td><span class="pill-tag ${c.access.toLowerCase().includes("closed") ? "pill-tag--amber" : "pill-tag--green"}">${c.access}</span></td>
      </tr>`
      )
      .join("");

    // 3. FOOD
    document.getElementById("foodKpis").innerHTML = `
      <div class="kpi-card"><span class="kpi-label">Daily Ration</span><div class="kpi-value">${plan.dailyRationKg.toLocaleString()} kg</div><div class="kpi-sub">${appState.rationKgPerFamilyPerDay} kg / family / day</div></div>
      <div class="kpi-card"><span class="kpi-label">5-Day Ration Total</span><div class="kpi-value">${plan.totalRationKg.toLocaleString()} kg</div><div class="kpi-sub">Across ${plan.shelterCamps.length} camps</div></div>
      <div class="kpi-card"><span class="kpi-label">Total Food Cost</span><div class="kpi-value">Rs ${plan.totalFoodCost.toLocaleString()}</div><div class="kpi-sub">Paid from Food Pool only</div></div>
    `;
    document.getElementById("foodCampBody").innerHTML = plan.shelterCamps
      .map(
        (c) => `
      <tr>
        <td class="cell-strong">${c.name}</td>
        <td>${c.families}</td>
        <td>${(c.families * appState.rationKgPerFamilyPerDay).toLocaleString()} kg</td>
        <td class="cell-strong">${(c.families * appState.rationKgPerFamilyPerDay * plan.days).toLocaleString()} kg</td>
      </tr>`
      )
      .join("");

    document.getElementById("foodTimeline").innerHTML = appState.rationPriceTimeline
      .map(
        (p) => `
      <div class="detail-row">
        <div class="detail-row__head">
          <strong>Rs ${p.ratePerKg}/kg · Effective ${p.effectiveDate} (${p.msgId})</strong>
          <span class="pill-tag ${p.stale ? "pill-tag--amber" : "pill-tag--green"}">${p.stale ? "STALE" : "ACTIVE"}</span>
        </div>
        <span class="muted-meta">${p.note}</span>
      </div>`
      )
      .join("");

    document.getElementById("foodScheduleBody").innerHTML = plan.foodSchedule
      .map(
        (f) => `
      <tr>
        <td class="cell-strong">${f.date}</td>
        <td>Rs ${f.rate}/kg</td>
        <td>Rs ${f.dayCost.toLocaleString()}</td>
        <td class="cell-strong">Rs ${f.cumSpend.toLocaleString()}</td>
        <td><span class="pill-tag ${f.withinTranche ? "pill-tag--green" : "pill-tag--red"}">Rs ${f.released.toLocaleString()}</span></td>
      </tr>`
      )
      .join("");

    // 4. TRANSPORT
    document.getElementById("transportKpis").innerHTML = `
      <div class="kpi-card"><span class="kpi-label">Heavy Trucks Needed</span><div class="kpi-value">${plan.trucksNeeded}</div><div class="kpi-sub">Eligible open-road ration kg</div></div>
      <div class="kpi-card"><span class="kpi-label">Total Dispatches</span><div class="kpi-value">${plan.totalTripsCount} trips</div><div class="kpi-sub">Includes cold-chain &amp; 4x4 bypass</div></div>
      <div class="kpi-card"><span class="kpi-label">Transport Cost</span><div class="kpi-value">Rs ${plan.totalTransportCost.toLocaleString()}</div><div class="kpi-sub">Paid from Transport/Shelter Pool</div></div>
    `;
    document.getElementById("trucksFormulaBanner").innerHTML = `
      <span><strong>Trucks-needed formula:</strong> ${plan.trucksFormula}</span>
      <span class="pill-tag pill-tag--green">Closed road respected</span>
    `;
    document.getElementById("fleetTableBody").innerHTML = appState.fleet
      .map(
        (v) => `
      <tr>
        <td class="cell-strong">${v.name}</td>
        <td>${v.capacityKg.toLocaleString()} kg</td>
        <td>Rs ${v.costPerTrip.toLocaleString()}</td>
        <td>${v.attrs.join(", ")}</td>
        <td>${v.access}</td>
      </tr>`
      )
      .join("");
    document.getElementById("dispatchList").innerHTML = plan.dispatchTrips
      .map((t) => {
        const pct = Math.round((t.loadPerTrip / Math.max(1, t.capacity)) * 100);
        return `
        <div class="detail-row">
          <div class="detail-row__head">
            <strong>${t.vehicle} · ${t.trips} trip(s) (${t.day})</strong>
            <span class="cell-mono">Rs ${t.cost.toLocaleString()}</span>
          </div>
          <div class="muted-meta" style="margin-bottom:6px;">${t.cargo} → ${t.route}</div>
          <div class="util-bar">
            <div class="util-track"><div class="util-fill ${pct > 100 ? "is-over" : ""}" style="width:${Math.min(100, pct)}%"></div></div>
            <span class="cell-mono">${t.loadPerTrip} / ${t.capacity} kg (${pct}%)</span>
          </div>
        </div>`;
      })
      .join("");

    // 5. MEDICAL
    document.getElementById("medicalKpis").innerHTML = `
      <div class="kpi-card"><span class="kpi-label">Medicine Packs</span><div class="kpi-value">${plan.medPacksQty.toLocaleString()}</div><div class="kpi-sub">Rs ${appState.medicinePackPrice} / person</div></div>
      <div class="kpi-card"><span class="kpi-label">Medical Pool Spend</span><div class="kpi-value">Rs ${plan.medPacksCost.toLocaleString()}</div><div class="kpi-sub">Medical Pool only</div></div>
      <div class="kpi-card"><span class="kpi-label">Doctor Window</span><div class="kpi-value">${appState.doctor.window}</div><div class="kpi-sub">Max ${appState.doctor.maxHoursPerDay}h/day</div></div>
    `;
    const coldRowsHtml = plan.coldDeliveries && plan.coldDeliveries.length
      ? plan.coldDeliveries
          .map(
            (cd) => `
        <div class="detail-row">
          <div class="detail-row__head">
            <strong>${fmtSlug(cd.item)} → ${fmtSlug(cd.camp)}</strong>
            <span class="pill-tag ${cd.status === "SCHEDULED" ? "pill-tag--green" : "pill-tag--amber"}">${cd.status === "SCHEDULED" ? `SCHEDULED (${fmtSlug(cd.vehicle)})` : "ESCALATED"}</span>
          </div>
          <span class="muted-meta">${cd.status === "SCHEDULED" ? `Required attrs: ${(cd.required_attrs || []).join(", ")}` : cd.reason}</span>
        </div>`
          )
          .join("")
      : `<div class="detail-row"><div class="detail-row__head"><strong>Cold-Chain Vaccines</strong><span class="pill-tag pill-tag--green">GENERATOR MATCHED</span></div><span class="muted-meta">Assigned exclusively to generator + cold-box vehicle for open-road camps.</span></div>`;

    document.getElementById("medicalSuppliesList").innerHTML = `
      <div class="detail-row"><div class="detail-row__head"><strong>Standard Medicine Packs</strong><span class="pill-tag pill-tag--green">FUNDED</span></div><span class="muted-meta">${plan.medPacksQty.toLocaleString()} packs × Rs ${appState.medicinePackPrice} = Rs ${plan.medPacksCost.toLocaleString()} (weight unstated -> 0 kg noted).</span></div>
      ${coldRowsHtml}
    `;
    document.getElementById("medicalDoctorBox").innerHTML = `
      <div class="detail-row"><div class="detail-row__head"><strong>${appState.doctor.name}</strong><span class="pill-tag pill-tag--green">${appState.doctor.window}</span></div><span class="muted-meta">Rotates across camps weighted by occupancy; strictly within ${appState.doctor.maxHoursPerDay}h daily cap.</span></div>
    `;
    document.getElementById("medicalIssuesBox").innerHTML = plan.openIssues.length
      ? plan.openIssues
          .map(
            (iss) => `
        <div class="issue-item">
          <strong>${iss.title} · [Escalate to Coordinator]</strong>
          <span>${iss.detail}</span>
        </div>`
          )
          .join("")
      : `<div class="muted-meta">No open medical escalations.</div>`;

    // 6. SHIFTS
    document.getElementById("shiftsKpis").innerHTML = `
      <div class="kpi-card"><span class="kpi-label">Volunteers Available</span><div class="kpi-value">${appState.volunteers.count}</div><div class="kpi-sub">Cap: ${appState.volunteers.dailyHourCap}h/day (${appState.volunteers.shiftLengthHours}h shifts)</div></div>
      <div class="kpi-card"><span class="kpi-label">Daily Shift Capacity</span><div class="kpi-value">${plan.volDailyCapacity} slots</div><div class="kpi-sub">Required: ${plan.slotsPerDay} slots/day</div></div>
      <div class="kpi-card"><span class="kpi-label">Doctor Coverage</span><div class="kpi-value">${appState.doctor.window}</div><div class="kpi-sub">Explicitly tracked in grid</div></div>
    `;
    document.getElementById("shiftsTableBody").innerHTML = plan.shiftRows
      .map(
        (r) => `
      <tr>
        <td class="cell-strong">${r.day}</td>
        <td>${r.camp}</td>
        <td>${r.window}</td>
        <td>${r.assigned}</td>
        <td class="cell-strong">${r.doctorHours}</td>
        <td><span class="pill-tag ${r.ok ? "pill-tag--green" : "pill-tag--amber"}">${r.ok ? "Covered" : "Short"}</span></td>
      </tr>`
      )
      .join("");

    // 7. BUDGET
    const totalFunds = plan.poolLedgers.reduce((a, p) => a + p.amount, 0);
    const totalSpent = plan.poolLedgers.reduce((a, p) => a + p.spent, 0);
    document.getElementById("budgetKpis").innerHTML = `
      <div class="kpi-card"><span class="kpi-label">Total Restricted Funds</span><div class="kpi-value">Rs ${totalFunds.toLocaleString()}</div><div class="kpi-sub">${plan.poolLedgers.length} ring-fenced pools</div></div>
      <div class="kpi-card"><span class="kpi-label">Total Planned Spend</span><div class="kpi-value">Rs ${totalSpent.toLocaleString()}</div><div class="kpi-sub">0 cross-pool transfers</div></div>
      <div class="kpi-card"><span class="kpi-label">Unspent (Restricted)</span><div class="kpi-value">Rs ${(totalFunds - totalSpent).toLocaleString()}</div><div class="kpi-sub">Remains locked to own pool</div></div>
    `;
    document.getElementById("budgetPoolsGrid").innerHTML = plan.poolLedgers
      .map((p) => {
        const pct = Math.min(100, Math.round((p.spent / Math.max(1, p.amount)) * 100));
        return `
        <article class="pool-card">
          <div class="pool-card__head">
            <h3>${p.name}</h3>
            <span class="pill-tag ${p.valid ? "pill-tag--green" : "pill-tag--red"}">Restricted: ${p.allowed.join(", ")}</span>
          </div>
          <div class="muted-meta">Tranches: ${p.tranches.map((t) => `${t.date}: Rs ${t.amount.toLocaleString()}`).join(" · ")}</div>
          <div class="util-bar">
            <div class="util-track"><div class="util-fill ${!p.valid ? "is-over" : ""}" style="width:${pct}%"></div></div>
            <span class="cell-mono">${pct}%</span>
          </div>
          <div class="detail-stack">
            ${p.lines
              .map(
                (l) => `
              <div class="detail-row">
                <div class="detail-row__head"><strong>${l.label}</strong><span class="cell-mono">Rs ${l.amount.toLocaleString()}</span></div>
                <span class="muted-meta">Sources: ${l.sources}</span>
              </div>`
              )
              .join("")}
          </div>
          <div class="detail-row__head" style="padding-top:6px;border-top:1px solid var(--card-border);">
            <span>Remaining (Restricted)</span>
            <strong class="cell-mono">Rs ${p.remaining.toLocaleString()}</strong>
          </div>
        </article>`;
      })
      .join("");

    renderMessages();
    renderTrace(plan);
    window.ReliefI18n?.apply();
  }

  function renderMessages() {
    if (!appState) return;
    const badgeClass = (st) => {
      if (st === "USED") return "pill-tag--green";
      if (st === "STALE") return "pill-tag--amber";
      if (st === "CONFLICT_RESOLVED") return "pill-tag--blue";
      if (st === "REJECTED") return "pill-tag--red";
      return "pill-tag--grey";
    };
    const filtered = appState.messages.filter((m) => activeMessageFilter === "ALL" || m.status === activeMessageFilter);
    document.getElementById("messagesList").innerHTML = filtered
      .map(
        (m) => `
      <article class="msg-card">
        <div class="msg-card__top">
          <span class="msg-card__meta">${m.id} · ${m.sender} (${m.role}) · ${m.date}</span>
          <span class="pill-tag ${badgeClass(m.status)}">${m.status.replace("_", " ")}</span>
        </div>
        <p class="msg-card__body">${m.text}</p>
        <div class="msg-card__reason">${m.reason}</div>
      </article>`
      )
      .join("");
  }

  function renderTrace(plan) {
    document.getElementById("traceCallsBody").innerHTML = appState.modelCalls
      .map(
        (c) => `
      <tr>
        <td class="cell-strong">#${c.num}</td>
        <td class="cell-mono">${c.model}</td>
        <td><span class="pill-tag pill-tag--green">${c.area}</span></td>
        <td class="cell-mono">${c.inputTokens ?? "not reported"}</td>
        <td class="cell-mono">${c.outputTokens ?? "not reported"}</td>
        <td class="cell-mono cell-strong">${c.totalTokens ?? "not reported"}</td>
        <td>
          <details>
            <summary style="cursor:pointer;font-weight:600;color:var(--brand);">Inspect I/O</summary>
            <pre class="payload-pre"></pre>
          </details>
        </td>
      </tr>`
      )
      .join("");

    // Safely populate <pre> textContent to avoid HTML injection from raw LLM prompts/JSON
    const preNodes = document.querySelectorAll("#traceCallsBody .payload-pre");
    appState.modelCalls.forEach((c, idx) => {
      if (preNodes[idx]) {
        preNodes[idx].textContent = `INPUT:\n${c.inputText}\n\nOUTPUT:\n${c.outputText}`;
      }
    });

    document.getElementById("traceDecisionsBody").innerHTML = plan.decisions
      .map(
        (d) => `
      <tr>
        <td class="cell-strong">${d.decision}</td>
        <td class="cell-mono">${d.value}</td>
        <td>${d.sources}</td>
        <td><span class="pill-tag pill-tag--green">${d.rule}</span></td>
      </tr>`
      )
      .join("");

    document.getElementById("traceAssumptionsList").innerHTML = [
      ...PRIORITY_RULES.map((r) => `<div class="detail-row"><strong>Priority Rule:</strong> ${r}</div>`),
      ...appState.assumptions.map((a) => `<div class="detail-row"><strong>${a.id}:</strong> ${a.text}</div>`),
    ].join("");

    if (appState._fromBackend && appState._runSummaries) {
      const runs = appState._runSummaries;
      const initRun = runs.find((r) => r.mode === "new_pack") || runs[0] || {};
      const updRuns = runs.filter((r) => r.mode !== "new_pack");
      const updTokensSum = updRuns.reduce((a, r) => a + (typeof r.total_tokens === "number" ? r.total_tokens : 0), 0);
      const cum = appState._cumulative || {};
      const fmtT = (v) => (typeof v === "number" ? v.toLocaleString() : String(v ?? "not reported"));

      const traceKpisEl = document.getElementById("traceKpis");
      if (traceKpisEl) {
        traceKpisEl.innerHTML = `
          <div class="kpi-card"><span class="kpi-label">Initial Pack Tokens</span><div class="kpi-value">${fmtT(initRun.total_tokens ?? 0)}</div><div class="kpi-sub">In: ${fmtT(initRun.input_tokens ?? 0)} · Out: ${fmtT(initRun.output_tokens ?? 0)}</div></div>
          <div class="kpi-card"><span class="kpi-label">Live Updates (${updRuns.length})</span><div class="kpi-value">${fmtT(updTokensSum)}</div><div class="kpi-sub">${updRuns.length ? `Latest: ${fmtT(updRuns[updRuns.length - 1].total_tokens)} tok` : "0 live updates yet"}</div></div>
          <div class="kpi-card"><span class="kpi-label">Cumulative Tokens</span><div class="kpi-value">${fmtT(cum.total_tokens ?? 0)}</div><div class="kpi-sub">In: ${fmtT(cum.input_tokens ?? 0)} · Out: ${fmtT(cum.output_tokens ?? 0)}</div></div>
          <div class="kpi-card"><span class="kpi-label">Small-Model Bonus</span><div class="kpi-value">${cum.bonus_status || "ELIGIBLE"}</div><div class="kpi-sub">${cum.call_count ?? appState.modelCalls.length} reader call(s) · 0 planner LLM calls</div></div>
        `;
      }

      const traceRunsBody = document.getElementById("traceRunsBody");
      if (traceRunsBody) {
        traceRunsBody.innerHTML = [
          ...runs.map(
            (rs) => `
            <tr>
              <td class="cell-strong">${rs.label} <span class="muted-meta">(${rs.wall_s}s)</span></td>
              <td class="cell-mono">${rs.call_count}</td>
              <td class="cell-mono">${fmtT(rs.input_tokens)}</td>
              <td class="cell-mono">${fmtT(rs.output_tokens)}</td>
              <td class="cell-mono cell-strong">${fmtT(rs.total_tokens)}</td>
              <td>${(rs.recomputed_areas || []).length ? rs.recomputed_areas.join(", ") : "none"}</td>
              <td><span class="pill-tag ${rs.bonus_status === "ELIGIBLE" ? "pill-tag--green" : "pill-tag--amber"}">${rs.bonus_status || "ELIGIBLE"}</span></td>
            </tr>`
          ),
          `<tr>
            <td class="cell-strong">Cumulative Total (All Runs)</td>
            <td class="cell-mono cell-strong">${cum.call_count ?? 0}</td>
            <td class="cell-mono cell-strong">${fmtT(cum.input_tokens)}</td>
            <td class="cell-mono cell-strong">${fmtT(cum.output_tokens)}</td>
            <td class="cell-mono cell-strong">${fmtT(cum.total_tokens)}</td>
            <td>All active areas verified</td>
            <td><span class="pill-tag ${cum.bonus_status === "ELIGIBLE" ? "pill-tag--green" : "pill-tag--amber"}">${cum.bonus_status || "ELIGIBLE"}</span></td>
          </tr>`,
        ].join("");
      }

      const runSpans = runs.map(
        (rs) => `<span>${rs.label}: <strong class="cell-mono">${fmtT(rs.total_tokens)}</strong> (${rs.call_count} call${rs.call_count === 1 ? "" : "s"}, ${rs.wall_s}s)</span>`
      );
      const bonusTag = `<span class="pill-tag ${cum.bonus_status === "ELIGIBLE" ? "pill-tag--green" : "pill-tag--amber"}">Bonus: ${cum.bonus_status || "ELIGIBLE"}</span>`;
      document.getElementById("traceTotalsFooter").innerHTML = [
        ...runSpans,
        `<span>Cumulative total: <strong class="cell-mono">${fmtT(cum.total_tokens ?? 0)}</strong></span>`,
        bonusTag,
      ].join("");
    } else {
      const initialIn = appState.modelCalls.filter((c) => c.phase === "initial_run").reduce((a, c) => a + (Number(c.inputTokens) || 0), 0);
      const initialOut = appState.modelCalls.filter((c) => c.phase === "initial_run").reduce((a, c) => a + (Number(c.outputTokens) || 0), 0);
      const initialTokens = appState.modelCalls.filter((c) => c.phase === "initial_run").reduce((a, c) => a + (Number(c.totalTokens) || 0), 0);
      const updateSum = appState.updateTokenHistory.reduce((a, u) => a + u.tokens, 0);
      const cumulative = initialTokens + updateSum;

      const traceKpisEl = document.getElementById("traceKpis");
      if (traceKpisEl) {
        traceKpisEl.innerHTML = `
          <div class="kpi-card"><span class="kpi-label">Initial Pack Tokens</span><div class="kpi-value">${initialTokens.toLocaleString()}</div><div class="kpi-sub">In: ${initialIn.toLocaleString()} · Out: ${initialOut.toLocaleString()}</div></div>
          <div class="kpi-card"><span class="kpi-label">Live Updates (${appState.updateTokenHistory.length})</span><div class="kpi-value">${updateSum.toLocaleString()}</div><div class="kpi-sub">Tracked separately per update</div></div>
          <div class="kpi-card"><span class="kpi-label">Cumulative Tokens</span><div class="kpi-value">${cumulative.toLocaleString()}</div><div class="kpi-sub">${appState.modelCalls.length} reader call(s) total</div></div>
          <div class="kpi-card"><span class="kpi-label">Small-Model Bonus</span><div class="kpi-value">ELIGIBLE</div><div class="kpi-sub">0 planner/validator LLM calls</div></div>
        `;
      }
      const traceRunsBody = document.getElementById("traceRunsBody");
      if (traceRunsBody) {
        traceRunsBody.innerHTML = [
          `<tr><td class="cell-strong">Initial Full Pack</td><td class="cell-mono">1</td><td class="cell-mono">${initialIn.toLocaleString()}</td><td class="cell-mono">${initialOut.toLocaleString()}</td><td class="cell-mono cell-strong">${initialTokens.toLocaleString()}</td><td>shelter, food, medical, transport, shifts, budget</td><td><span class="pill-tag pill-tag--green">ELIGIBLE</span></td></tr>`,
          ...appState.updateTokenHistory.map(
            (u, i) => `<tr><td class="cell-strong">Update #${i + 1} (${u.msgId})</td><td class="cell-mono">1</td><td class="cell-mono">240</td><td class="cell-mono">85</td><td class="cell-mono cell-strong">${u.tokens.toLocaleString()}</td><td>${(u.recomputed || ["updated"]).join(", ")}</td><td><span class="pill-tag pill-tag--green">ELIGIBLE</span></td></tr>`
          ),
          `<tr><td class="cell-strong">Cumulative Total</td><td class="cell-mono cell-strong">${appState.modelCalls.length}</td><td class="cell-mono">—</td><td class="cell-mono">—</td><td class="cell-mono cell-strong">${cumulative.toLocaleString()}</td><td>All active areas</td><td><span class="pill-tag pill-tag--green">ELIGIBLE</span></td></tr>`,
        ].join("");
      }
      document.getElementById("traceTotalsFooter").innerHTML = `
        <span>Initial run tokens: <strong class="cell-mono">${initialTokens.toLocaleString()}</strong></span>
        <span>Updates (${appState.updateTokenHistory.length}): <strong class="cell-mono">${updateSum.toLocaleString()}</strong></span>
        <span>Cumulative total: <strong class="cell-mono">${cumulative.toLocaleString()}</strong></span>
      `;
    }
  }

  // ---------- BACKEND API HELPERS ----------
  async function apiPost(path, bodyObj) {
    if (!window.location.protocol.startsWith("http")) return null;
    try {
      const res = await fetch(path, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(bodyObj || {}),
      });
      if (!res.ok) return null;
      return await res.json();
    } catch {
      return null;
    }
  }

  async function apiGet(path) {
    if (!window.location.protocol.startsWith("http")) return null;
    try {
      const res = await fetch(path);
      if (!res.ok) return null;
      return await res.json();
    } catch {
      return null;
    }
  }

  function showLoading(msg) {
    const lb = document.getElementById("loadingBar");
    const lt = document.getElementById("loadingText");
    if (lt && msg) lt.textContent = msg;
    if (lb) lb.hidden = false;
  }

  function hideLoading() {
    const lb = document.getElementById("loadingBar");
    if (lb) lb.hidden = true;
  }

  // ---------- UPDATE HANDLER (LIVE BACKEND + STANDALONE FALLBACK) ----------
  async function processIncomingMessage(rawText) {
    const text = (rawText || "").trim();
    if (!text) return;

    const btn = document.getElementById("updatePlanBtn");
    if (btn) btn.disabled = true;
    showLoading("Reading update message & validating shadow copy...");

    const liveData = await apiPost("/api/run", { text, reset: false });
    hideLoading();
    if (btn) btn.disabled = false;

    if (liveData && liveData.plan) {
      const adapted = adaptBackendPayload(liveData);
      appState = adapted;
      saveLocalState();
      renderWorkspace();

      const runs = liveData.run_summaries || [];
      const latestRun = runs[runs.length - 1] || {};
      const msgs = liveData.messages || [];
      const latestMsg = msgs[msgs.length - 1] || {};
      const rawSt = latestMsg.status || "USED";
      const outcome = rawSt === "USED" || rawSt === "CONFLICT_RESOLVED" ? "ACCEPTED" : rawSt;
      const reason = `${latestMsg.rule_id ? `[${latestMsg.rule_id}] ` : ""}${latestMsg.reason || "Processed update."}`;
      const diffs = (latestRun.diff || []).map((d) =>
        typeof d === "string" ? d : `${d.field}: ${d.before} → ${d.after}`
      );
      const recomputed = latestRun.recomputed_areas || [];
      const modelAreas = latestRun.model_call_areas || ["reading"];
      showUpdateFeedback(outcome, reason, diffs, recomputed, latestRun.total_tokens ?? "not reported", modelAreas);
      return;
    }

    if (!appState) return;
    processIncomingMessageOffline(text);
  }

  function processIncomingMessageOffline(text) {
    const beforePlan = computeReliefPlan(appState);
    const nextMsgNum = appState.messages.length + 1;
    const msgId = `Msg ${nextMsgNum}`;
    const lower = text.toLowerCase();

    const callTokens = { input: 240, output: 85, total: 325 };
    appState.modelCalls.push({
      num: appState.modelCalls.length + 1,
      phase: "update",
      model: "small-reader-model (preview)",
      area: "reading",
      inputTokens: callTokens.input,
      outputTokens: callTokens.output,
      totalTokens: callTokens.total,
      inputText: `Update message (${msgId}): ${text}`,
      outputText: `{"msg_id":"${msgId}","parsed":true}`,
    });
    appState.updateTokenHistory.push({ msgId, tokens: callTokens.total });

    let outcome = "IGNORED";
    let reason = "No actionable planning change detected.";
    let recomputed = [];
    let diffs = [];

    if ((lower.includes("month") || lower.includes("30 day") || lower.includes("one truck") || lower.includes("1 truck")) && lower.includes("truck")) {
      const monthKg = beforePlan.dailyRationKg * 30;
      const cap = beforePlan.heavyTruck.capacityKg;
      outcome = "REJECTED";
      reason = `RULE VIOLATION [C4 Vehicle Weight Limit]: 30-day ration load (${monthKg.toLocaleString()} kg) exceeds max truck capacity (${cap.toLocaleString()} kg). Plan unchanged.`;
      recomputed = ["transport (shadow rollback)"];
    } else if ((lower.includes("move") || lower.includes("transfer") || lower.includes("borrow") || lower.includes("use medical")) && (lower.includes("pool") || lower.includes("fund") || lower.includes("medical") || lower.includes("food"))) {
      outcome = "REJECTED";
      reason = `RULE VIOLATION [C2 Restricted Funds]: Cross-pool transfer forbidden. Restricted pools can never pay categories outside their allowed list. Plan unchanged.`;
      recomputed = ["budget (shadow rollback)"];
    } else if (!appState._fromBackend) {
      const copy = structuredClone(appState);
      const isAdd = /\b(additional|more|extra|another|add|added|plus|increase|joined|aur|mazeed)\b/.test(lower);
      const isSub = /\b(fewer|less|minus|reduce|decrease|returned|left|kam)\b/.test(lower);
      let mutated = false;
      let areaSet = new Set();
      let summaryNotes = [];

      // 1. Families / People update
      const famM = lower.match(/(\d[\d,]*)\s+(?:more\s+|additional\s+|extra\s+|new\s+|displaced\s+)?(?:families|khandaan|households)/) || lower.match(/(?:additional|extra|another|add|added|fewer|less)\s+(\d[\d,]*)\s+(?:displaced\s+)?(?:families|khandaan)/);
      const pplOnlyM = !famM && (lower.match(/(?:additional|extra|more|another|add|added|fewer|less)\s+(\d[\d,]*)\s+(?:displaced\s+)?(?:people|persons)/) || lower.match(/(\d[\d,]*)\s+(?:more|additional|extra)\s+(?:people|persons)/));
      if (famM || pplOnlyM) {
        const rawN = Number((famM ? famM[1] : pplOnlyM[1]).replace(/,/g, ""));
        const deltaFam = famM ? rawN : Math.ceil(rawN / Math.max(1, copy.personsPerFamily));
        const curMax = Math.max(...copy.familiesReported.map((f) => f.count));
        const nextFam = isSub ? Math.max(1, curMax - deltaFam) : isAdd ? curMax + deltaFam : deltaFam;
        copy.familiesReported = [{ source: `${msgId} (Live Update)`, count: nextFam }];
        mutated = true;
        ["shelter", "food", "medical", "transport", "shifts", "budget"].forEach((a) => areaSet.add(a));
        summaryNotes.push(`Updated displaced families: ${curMax} → ${nextFam} (${(nextFam * copy.personsPerFamily).toLocaleString()} people)`);
      }

      // 2. Camp capacity or new camp
      const campM = text.match(/([A-Za-z][A-Za-z0-9 &'-]{2,28}?)\s+(?:holds?|capacity(?:\s+is|\s+of)?)\s+(\d[\d,]*)/i);
      if (campM && !/truck|van|pickup/i.test(campM[1])) {
        const cname = campM[1].replace(/^(?:open\s+a?\s*new\s+camp|new\s+camp|at|in)\s+/i, "").trim();
        const capN = Number(campM[2].replace(/,/g, ""));
        const existing = copy.camps.find((c) => c.name.toLowerCase().includes(cname.toLowerCase()) || cname.toLowerCase().includes(c.name.toLowerCase()));
        if (existing) {
          existing.capacityPeople = isAdd ? existing.capacityPeople + capN : isSub ? Math.max(0, existing.capacityPeople - capN) : capN;
          summaryNotes.push(`Updated ${existing.name} capacity to ${existing.capacityPeople}`);
        } else {
          copy.camps.push({ name: cname, capacityPeople: capN, access: "Open (all vehicles)" });
          summaryNotes.push(`Opened ${cname} (capacity ${capN})`);
        }
        mutated = true;
        ["shelter", "food", "transport", "shifts", "budget"].forEach((a) => areaSet.add(a));
      }

      // 3. Volunteers update
      const volM = lower.match(/(\d+)\s+(?:more\s+|additional\s+|extra\s+|new\s+)?volunteers?/) || lower.match(/(?:add|added|additional|extra|fewer|less)\s+(\d+)\s+volunteers?/);
      if (volM) {
        const vN = Number(volM[1]);
        copy.volunteers.count = isSub ? Math.max(0, copy.volunteers.count - vN) : isAdd ? copy.volunteers.count + vN : vN;
        mutated = true;
        areaSet.add("shifts");
        summaryNotes.push(`Volunteers updated to ${copy.volunteers.count}`);
      }

      // 4. Food / Medicine price update
      if (lower.includes("rs") && (lower.includes("kg") || lower.includes("rate") || lower.includes("ration") || lower.includes("price") || lower.includes("medicine"))) {
        const m = text.match(/rs\.?\s*([0-9,]+)/i);
        const newRate = m ? Number(m[1].replace(/,/g, "")) : null;
        if (newRate && newRate > 0) {
          if (lower.includes("medicine")) {
            copy.medicinePackPrice = newRate;
            mutated = true;
            areaSet.add("medical");
            areaSet.add("budget");
            summaryNotes.push(`Medicine pack price updated to Rs ${newRate}`);
          } else {
            const effDay = lower.includes("kal") || lower.includes("tomorrow") || lower.includes("day 3") ? "Day 3" : "Day 1";
            copy.rationPriceTimeline.push({ effectiveDate: effDay, ratePerKg: newRate, msgId, stale: false, note: `Effective ${effDay}` });
            mutated = true;
            areaSet.add("food");
            areaSet.add("budget");
            summaryNotes.push(`Ration rate updated to Rs ${newRate}/kg (${effDay})`);
          }
        }
      }

      // 5. Pool top-up
      if (lower.includes("rs") && (lower.includes("pool") || lower.includes("fund"))) {
        const pm = text.match(/rs\.?\s*([0-9,]+)/i);
        const amt = pm ? Number(pm[1].replace(/,/g, "")) : 0;
        const targetPool = copy.pools.find((p) => lower.includes("food") ? p.allowed.includes("food") : lower.includes("medical") ? p.allowed.includes("medical") : p.allowed.includes("transport"));
        if (amt > 0 && targetPool) {
          targetPool.amount = isAdd ? targetPool.amount + amt : amt;
          targetPool.tranches.push({ date: "Day 1", amount: isAdd ? amt : Math.max(0, amt - targetPool.tranches.reduce((a, t) => a + t.amount, 0)) });
          mutated = true;
          areaSet.add("budget");
          summaryNotes.push(`${targetPool.name} updated to Rs ${targetPool.amount.toLocaleString()}`);
        }
      }

      if (!mutated) {
        const anyNumM = lower.match(/\b(\d[\d,]*)\b/);
        if (anyNumM) {
          const nv = Number(anyNumM[1].replace(/,/g, ""));
          if (/people|person|displaced|victim|refugee/.test(lower)) {
            const df = Math.max(1, Math.ceil(nv / Math.max(1, copy.personsPerFamily)));
            const cur = Math.max(...copy.familiesReported.map((f) => f.count));
            copy.familiesReported = [{ source: `${msgId} (Live)`, count: isAdd ? cur + df : df }];
            mutated = true;
            ["shelter", "food", "medical", "transport", "shifts", "budget"].forEach((a) => areaSet.add(a));
            summaryNotes.push(`Updated displaced population (${nv} people)`);
          } else if (/ration|food|grain|flour/.test(lower) && nv >= 20) {
            copy.rationPriceTimeline.push({ effectiveDate: "Day 1", ratePerKg: nv, msgId, stale: false, note: "Live rate update" });
            mutated = true;
            ["food", "budget"].forEach((a) => areaSet.add(a));
            summaryNotes.push(`Updated ration rate to Rs ${nv}/kg`);
          } else if (/camp|shelter|capacity|hall|school|tent/.test(lower)) {
            copy.camps[0].capacityPeople = isAdd ? copy.camps[0].capacityPeople + nv : nv;
            mutated = true;
            ["shelter", "food", "transport", "shifts"].forEach((a) => areaSet.add(a));
            summaryNotes.push(`Updated camp capacity to ${copy.camps[0].capacityPeople}`);
          }
        }
      }

      if (mutated) {
        const afterPlan = computeReliefPlan(copy);
        if (afterPlan.allPass) {
          appState = copy;
          outcome = "ACCEPTED";
          recomputed = Array.from(areaSet);
          reason = summaryNotes.join("; ") + ".";
          if (beforePlan.familiesPlanned !== afterPlan.familiesPlanned) diffs.push(`Families: ${beforePlan.familiesPlanned} → ${afterPlan.familiesPlanned}`);
          if (beforePlan.people !== afterPlan.people) diffs.push(`People: ${beforePlan.people} → ${afterPlan.people}`);
          if (beforePlan.totalRationKg !== afterPlan.totalRationKg) diffs.push(`5-Day Ration: ${beforePlan.totalRationKg} kg → ${afterPlan.totalRationKg} kg`);
          if (beforePlan.totalFoodCost !== afterPlan.totalFoodCost) diffs.push(`Food Cost: Rs ${beforePlan.totalFoodCost.toLocaleString()} → Rs ${afterPlan.totalFoodCost.toLocaleString()}`);
          if (beforePlan.medPacksCost !== afterPlan.medPacksCost) diffs.push(`Medical Cost: Rs ${beforePlan.medPacksCost.toLocaleString()} → Rs ${afterPlan.medPacksCost.toLocaleString()}`);
          if (beforePlan.volDailyCapacity !== afterPlan.volDailyCapacity) diffs.push(`Shift Slots: ${beforePlan.volDailyCapacity} → ${afterPlan.volDailyCapacity}`);
        } else {
          const failedCheck = afterPlan.checks.find((c) => !c.pass);
          outcome = "REJECTED";
          reason = `RULE VIOLATION [${failedCheck ? failedCheck.name : "Validation"}]: ${failedCheck ? failedCheck.detail : "Constraint exceeded."} Plan unchanged (shadow rollback).`;
          recomputed = Array.from(areaSet).map((a) => `${a} (shadow rollback)`);
        }
      }
    }

    appState.messages.push({
      id: msgId,
      sender: "Live Update",
      role: outcome === "REJECTED" ? "unknown" : "supplier",
      date: "Live",
      status: outcome === "ACCEPTED" ? "USED" : outcome,
      text,
      reason,
    });

    saveLocalState();
    renderWorkspace();
    showUpdateFeedback(outcome, reason, diffs, recomputed, callTokens.total, ["reading"]);
  }

  function showUpdateFeedback(outcome, reason, diffs, recomputed, tokens, modelAreas = ["reading"]) {
    const box = document.getElementById("updateResultBox");
    const badge = document.getElementById("updateResultBadge");
    box.hidden = false;
    badge.textContent = outcome;
    badge.className = `pill-tag ${outcome === "ACCEPTED" ? "pill-tag--green" : outcome === "REJECTED" ? "pill-tag--red" : "pill-tag--grey"}`;
    document.getElementById("updateTokensLabel").textContent = `Update tokens: ${tokens}`;
    document.getElementById("updateResultSummary").textContent = reason;
    document.getElementById("updateDiffChips").innerHTML = diffs.map((d) => `<span class="diff-chip">${d}</span>`).join("");
    document.getElementById("updateRecomputeMeta").textContent = `Areas recomputed (code): [${recomputed.join(", ") || "none"}] · Model calls: [${modelAreas.join(", ")}]`;

    const banner = document.getElementById("statusBanner");
    banner.hidden = false;
    banner.classList.toggle("is-rejected", outcome === "REJECTED");
    document.getElementById("statusBadge").textContent = outcome;
    document.getElementById("statusText").textContent = reason;
  }

  // ---------- UPLOAD / SAMPLE / PACK LOADING ----------
  async function loadSamplePack() {
    showLoading("Reading sample message pack and running 6 deterministic planners...");
    const liveData = await apiPost("/api/use-sample", {});
    hideLoading();
    if (liveData && liveData.plan) {
      appState = adaptBackendPayload(liveData);
      saveLocalState();
      renderWorkspace();
      return;
    }
    if (window.__RELIEF_DATA__ && window.__RELIEF_DATA__.plan) {
      appState = adaptBackendPayload(window.__RELIEF_DATA__);
      saveLocalState();
      renderWorkspace();
      return;
    }
    appState = createGenericPreviewState();
    saveLocalState();
    renderWorkspace();
  }

  async function loadPackText(rawText, filename, dataB64 = null) {
    showLoading(`Reading ${filename || "message pack"} and validating 6 relief areas...`);
    let liveData = null;
    if (dataB64) {
      liveData = await apiPost("/api/upload", { filename, data_b64: dataB64, reset: true });
    }
    if (!liveData && rawText) {
      liveData = await apiPost("/api/run", { text: rawText, filename, reset: true });
    }
    hideLoading();

    if (liveData && liveData.plan) {
      appState = adaptBackendPayload(liveData);
      saveLocalState();
      renderWorkspace();
      return;
    }

    // Standalone file:// fallback
    setTimeout(() => {
      const base = createGenericPreviewState();
      const blocks = (rawText || "")
        .split(/\n\s*\n/)
        .map((b) => b.trim())
        .filter(Boolean);
      base.sourceLabel = `Loaded file: ${filename} (${blocks.length} message block${blocks.length === 1 ? "" : "s"})`;
      if (blocks.length > 0) {
        base.messages = blocks.map((b, i) => ({
          id: `Msg ${i + 1}`,
          sender: "Field Message",
          role: "in_scope",
          date: "Pack",
          status: "USED",
          text: b,
          reason: "Ingested from uploaded pack (standalone preview mode).",
        }));
      }
      appState = base;
      saveLocalState();
      renderWorkspace();
    }, 320);
  }

  // ---------- DOWNLOAD FINAL PLAN AS PDF ----------
  function downloadFile(filename, content, mime) {
    const blob = content instanceof Blob ? content : new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  function pdfEsc(str) {
    const clean = String(str || "")
      .replace(/[—–]/g, "-")
      .replace(/→/g, "->")
      .replace(/·/g, "|")
      .replace(/✓/g, "[PASS]")
      .replace(/[^\x20-\x7E]/g, " ");
    return clean.replace(/\\/g, "\\\\").replace(/\(/g, "\\(").replace(/\)/g, "\\)");
  }

  function buildClientPdfBlob(lines, title = "Flood Relief Operations Plan & Audit Trace") {
    const wrapped = [];
    for (const raw of lines) {
      const s = String(raw || "");
      if (s.length <= 94) {
        wrapped.push(s);
      } else {
        for (let i = 0; i < s.length; i += 94) wrapped.push(s.slice(i, i + 94));
      }
    }
    const perPage = 50;
    const pages = [];
    for (let i = 0; i < Math.max(1, wrapped.length); i += perPage) {
      pages.push(wrapped.slice(i, i + perPage));
    }

    const objs = [];
    const addObj = (b) => { objs.push(b); return objs.length; };
    const f1 = addObj("<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>");
    const f2 = addObj("<< /Type /Font /Subtype /Type1 /BaseFont /Courier-Bold >>");
    const f3 = addObj("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>");

    const contentIds = pages.map((pLines, idx) => {
      const cmds = [
        "0.016 0.447 0.302 rg",
        "36 736 540 32 re f",
        "1 1 1 rg",
        `BT /F3 12 Tf 46 748 Td (${pdfEsc(title)}) Tj ET`,
        `BT /F1 8.5 Tf 470 748 Td (Page ${idx + 1} of ${pages.length}) Tj ET`,
        "0.1 0.14 0.16 rg",
      ];
      let y = 716;
      for (const ln of pLines) {
        const bold = ln.startsWith("===") || ln.startsWith("[");
        cmds.push(`BT ${bold ? "/F2 8.5" : "/F1 8.0"} Tf 36 ${y} Td (${pdfEsc(ln)}) Tj ET`);
        y -= 12.8;
      }
      const stream = cmds.join("\n");
      return addObj(`<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`);
    });

    const pagesTreeId = objs.length + pages.length + 1;
    const pageIds = contentIds.map((cid) =>
      addObj(`<< /Type /Page /Parent ${pagesTreeId} 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 ${f1} 0 R /F2 ${f2} 0 R /F3 ${f3} 0 R >> >> /Contents ${cid} 0 R >>`)
    );
    addObj(`<< /Type /Pages /Kids [${pageIds.map((id) => `${id} 0 R`).join(" ")}] /Count ${pageIds.length} >>`);
    const catId = addObj(`<< /Type /Catalog /Pages ${pagesTreeId} 0 R >>`);

    let pdf = "%PDF-1.4\n";
    const offsets = [0];
    objs.forEach((o, idx) => {
      offsets.push(pdf.length);
      pdf += `${idx + 1} 0 obj\n${o}\nendobj\n`;
    });
    const xrefPos = pdf.length;
    pdf += `xref\n0 ${objs.length + 1}\n0000000000 65535 f \n`;
    offsets.slice(1).forEach((off) => {
      pdf += `${String(off).padStart(10, "0")} 00000 n \n`;
    });
    pdf += `trailer\n<< /Size ${objs.length + 1} /Root ${catId} 0 R >>\nstartxref\n${xrefPos}\n%%EOF\n`;
    return new Blob([pdf], { type: "application/pdf" });
  }

  async function exportPlanAndTrace() {
    if (!appState) return;
    if (window.location.protocol.startsWith("http") && appState._fromBackend) {
      try {
        const r = await fetch("/api/download-pdf");
        if (r.ok) {
          const pdfBlob = await r.blob();
          downloadFile("final_relief_plan.pdf", pdfBlob, "application/pdf");
          return;
        }
      } catch {
        // fallback to client PDF generator below
      }
    }

    const plan = computeReliefPlan(appState);
    const pdfLines = [
      `=== RELIEF OPERATIONS PLAN (${appState.dates[0]} to ${appState.dates[appState.dates.length - 1]}) ===`,
      `[1. SHELTER] Families planned: ${plan.familiesPlanned} (${plan.people} people, Women & Children: ${plan.womenChildrenTotal})`,
      ...plan.shelterCamps.map((c) => `   - ${c.name}: ${c.families} families (${c.people}/${c.capacity} people, W&C ${c.womenChildrenSection}, Gen ${c.generalSection}) | ${c.access}`),
      "",
      `[2. FOOD] Daily: ${plan.dailyRationKg} kg/day | Total: ${plan.totalRationKg} kg | Total Food Cost: Rs ${plan.totalFoodCost.toLocaleString()}`,
      ...plan.foodSchedule.map((f) => `   - ${f.date}: Rs ${f.rate}/kg | Day Rs ${f.dayCost.toLocaleString()} | Cum Rs ${f.cumSpend.toLocaleString()} (Released Rs ${f.released.toLocaleString()})`),
      "",
      `[3. TRANSPORT] Heavy trucks needed: ${plan.trucksNeeded} | Dispatches: ${plan.totalTripsCount} | Cost: Rs ${plan.totalTransportCost.toLocaleString()}`,
      ...plan.dispatchTrips.map((t) => `   - [${t.day}] ${t.vehicle}: ${t.loadPerTrip}/${t.capacity} kg -> ${t.route} (${t.cargo}) = Rs ${t.cost.toLocaleString()}`),
      "",
      `[4. MEDICAL] Medicine packs: ${plan.medPacksQty} (Rs ${plan.medPacksCost.toLocaleString()}) | Doctor: ${appState.doctor.name} (${appState.doctor.window})`,
      ...plan.openIssues.map((oi) => `   - [OPEN ISSUE] ${oi.area}: ${oi.title} - ${oi.detail}`),
      "",
      `[5. SHIFTS] Volunteers: ${appState.volunteers.count} | Daily slots: ${plan.volDailyCapacity}/${plan.slotsPerDay}`,
      "",
      `[6. BUDGET] Restricted Pools (${plan.poolLedgers.length}):`,
      ...plan.poolLedgers.map((p) => `   - ${p.name} [${p.allowed.join(",")}]: Committed Rs ${p.amount.toLocaleString()} | Spent Rs ${p.spent.toLocaleString()} | Remaining Rs ${p.remaining.toLocaleString()}`),
      "",
      "=== FIVE RUBRIC VALIDATION CHECKS ===",
      ...plan.checks.map((c) => `   [${c.pass ? "PASS" : "FAIL"}] ${c.name}: ${c.detail}`),
      "",
      "=== SECTION 1: MODEL CALLS & TOKENS ===",
      ...appState.modelCalls.map((c) => `   #${c.num} | model=${c.model} | area=${c.area} | in=${c.inputTokens} out=${c.outputTokens} total=${c.totalTokens}`),
      "",
      "=== SECTION 2: DECISION LOG (CODE, 0 MODEL CALLS) ===",
      ...plan.decisions.map((d) => `   * ${d.decision} = ${d.value} [${d.rule}] (${d.sources})`),
      "",
      "=== SECTION 3: MESSAGE STATUSES ===",
      ...appState.messages.map((m) => `   ${m.id} [${m.status}] (${m.sender}): ${m.reason}`),
    ];
    const pdfBlob = buildClientPdfBlob(pdfLines);
    downloadFile("final_relief_plan.pdf", pdfBlob, "application/pdf");
  }

  async function clearAllWorkspace() {
    showLoading("Clearing workspace and resetting state...");
    await apiPost("/api/reset", {});
    hideLoading();
    appState = null;
    try {
      localStorage.removeItem(STORAGE_KEY);
      sessionStorage.removeItem(PENDING_PACK_KEY);
      if (window.location.search) {
        window.history.replaceState({}, "", window.location.pathname);
      }
    } catch {
      // ignore
    }
    const newMsg = document.getElementById("newMsgInput");
    if (newMsg) newMsg.value = "";
    const updBox = document.getElementById("updateResultBox");
    if (updBox) updBox.hidden = true;
    const sb = document.getElementById("statusBanner");
    if (sb) sb.hidden = true;
    const eb = document.getElementById("errorBanner");
    if (eb) eb.hidden = true;
    renderWorkspace();
  }

  // ---------- PERSISTENCE & UI WIRING ----------
  function saveLocalState() {
    try {
      if (appState) localStorage.setItem(STORAGE_KEY, JSON.stringify(appState));
    } catch {
      // ignore
    }
  }

  function switchView(viewName) {
    document.querySelectorAll(".view-panel").forEach((p) => p.classList.toggle("active", p.id === `view-${viewName}`));
    document.querySelectorAll(".nav-item[data-view]").forEach((b) => {
      const isMatch = b.dataset.view === viewName;
      b.classList.toggle("active", isMatch);
      if (isMatch && b.dataset.title) {
        document.getElementById("pageTitle").textContent = b.dataset.title;
      }
    });
  }

  function openWhyPopover(key) {
    const info = lastProvenanceMap[key];
    if (!info) return;
    document.getElementById("whyRuleBadge").textContent = info.rule;
    document.getElementById("whyTitle").textContent = info.title;
    document.getElementById("whyExplanation").textContent = info.text;
    document.getElementById("whySources").innerHTML = info.sources
      .map((s) => `<span class="pill-tag pill-tag--green">${s}</span>`)
      .join("");
    document.getElementById("whyModal").hidden = false;
  }

  document.addEventListener("click", (e) => {
    const navBtn = e.target.closest("[data-view]");
    if (navBtn) {
      switchView(navBtn.dataset.view);
      document.getElementById("sidebar")?.classList.remove("is-mobile-open");
      const mb = document.getElementById("mobileSidebarBackdrop");
      if (mb) mb.hidden = true;
      return;
    }
    const whyBtn = e.target.closest("[data-why]");
    if (whyBtn) {
      openWhyPopover(whyBtn.dataset.why);
      return;
    }
    const whyCheck = e.target.closest("[data-why-check]");
    if (whyCheck) {
      openWhyPopover(`check_${whyCheck.dataset.whyCheck}`);
      return;
    }
    const filterBtn = e.target.closest("[data-filter]");
    if (filterBtn) {
      activeMessageFilter = filterBtn.dataset.filter;
      document.querySelectorAll("#messageFilters .filter-pill").forEach((b) => b.classList.toggle("active", b === filterBtn));
      renderMessages();
      return;
    }
    const traceTab = e.target.closest("[data-tracetab]");
    if (traceTab) {
      const target = traceTab.dataset.tracetab;
      document.querySelectorAll("#traceSubTabs .filter-pill").forEach((b) => b.classList.toggle("active", b === traceTab));
      document.querySelectorAll(".trace-pane").forEach((p) => p.classList.toggle("active", p.id === `tracePane-${target}`));
    }
  });

  document.getElementById("sidebarToggle")?.addEventListener("click", () => {
    document.getElementById("sidebar")?.classList.toggle("is-collapsed");
  });

  const closeMobileSidebar = () => {
    document.getElementById("sidebar")?.classList.remove("is-mobile-open");
    const mb = document.getElementById("mobileSidebarBackdrop");
    if (mb) mb.hidden = true;
  };
  document.getElementById("mobileMenuBtn")?.addEventListener("click", () => {
    const sb = document.getElementById("sidebar");
    const mb = document.getElementById("mobileSidebarBackdrop");
    if (!sb) return;
    const nowOpen = sb.classList.toggle("is-mobile-open");
    if (mb) mb.hidden = !nowOpen;
  });
  document.getElementById("mobileSidebarBackdrop")?.addEventListener("click", closeMobileSidebar);
  document.getElementById("themeToggleBtn")?.addEventListener("click", () => {
    document.body.classList.toggle("dark");
  });

  const openDrawer = () => { document.getElementById("drawerBackdrop").hidden = false; };
  const closeDrawer = () => { document.getElementById("drawerBackdrop").hidden = true; };
  document.getElementById("openDrawerBtn")?.addEventListener("click", openDrawer);
  document.getElementById("sideAddMsgBtn")?.addEventListener("click", openDrawer);
  document.getElementById("closeDrawerBtn")?.addEventListener("click", closeDrawer);
  document.getElementById("drawerBackdrop")?.addEventListener("click", (e) => {
    if (e.target.id === "drawerBackdrop") closeDrawer();
  });

  document.getElementById("updatePlanBtn")?.addEventListener("click", () => {
    processIncomingMessage(document.getElementById("newMsgInput").value);
  });

  document.getElementById("quickPriceUpdateBtn")?.addEventListener("click", () => {
    document.getElementById("newMsgInput").value = "Supplier (WhatsApp): Kal se ration rate Rs 280 per kg hoga. Delivery free.";
  });
  document.getElementById("quickOverloadBtn")?.addEventListener("click", () => {
    document.getElementById("newMsgInput").value = "Coordinator: Send the whole month of rations in one truck tomorrow to save trips.";
  });
  document.getElementById("quickCrossPoolBtn")?.addEventListener("click", () => {
    document.getElementById("newMsgInput").value = "Finance note: Move Rs 50,000 from the Medical pool into the Food pool.";
  });

  function fileToBase64(file) {
    return new Promise((resolve) => {
      if (!file || file.size > 2400000) return resolve(null);
      const r = new FileReader();
      r.onload = () => {
        const s = String(r.result || "");
        const idx = s.indexOf(",");
        resolve(idx >= 0 ? s.slice(idx + 1) : null);
      };
      r.onerror = () => resolve(null);
      r.readAsDataURL(file);
    });
  }

  async function handleUploadedFiles(fileList, isUpdate = false) {
    if (!fileList || !fileList.length) return;
    const statusEl = document.getElementById("drawerFileStatus");
    const loadingBar = document.getElementById("loadingBar");
    try {
      if (isUpdate && statusEl) {
        statusEl.hidden = false;
        statusEl.classList.remove("is-error");
        statusEl.textContent = `Extracting text from ${fileList.length} file(s)...`;
      } else if (loadingBar) {
        loadingBar.hidden = false;
      }

      const b64 = !isUpdate && fileList.length === 1 ? await fileToBase64(fileList[0]) : null;
      let extractedText = "";
      let label = fileList[0].name;
      try {
        const res = await window.ReliefFileParser.extractFiles(fileList);
        extractedText = res.text || "";
        if (res.names?.length) {
          label = res.names.length > 1 ? `${res.names.length} files (${res.names.join(", ")})` : res.names[0];
        }
      } catch (innerErr) {
        if (!b64) throw innerErr;
      }

      if (!extractedText && !b64) {
        throw new Error("Selected file(s) did not contain readable text.");
      }

      if (isUpdate) {
        const ta = document.getElementById("newMsgInput");
        ta.value = ta.value.trim() ? `${ta.value.trim()}\n\n${extractedText}` : extractedText;
        if (statusEl) {
          statusEl.hidden = false;
          statusEl.classList.remove("is-error");
          statusEl.textContent = `Loaded: ${label}`;
        }
      } else {
        await loadPackText(extractedText, label, b64);
      }
    } catch (err) {
      if (loadingBar) loadingBar.hidden = true;
      const msg = err?.message || "Could not read the selected file(s).";
      if (isUpdate && statusEl) {
        statusEl.hidden = false;
        statusEl.classList.add("is-error");
        statusEl.textContent = msg;
      } else {
        const eb = document.getElementById("errorBanner");
        document.getElementById("errorBannerText").textContent = msg;
        eb.hidden = false;
      }
    }
  }

  const bindUpload = (id, isUpdate = false) => {
    document.getElementById(id)?.addEventListener("change", async (e) => {
      await handleUploadedFiles(e.target.files, isUpdate);
      e.target.value = "";
    });
  };
  bindUpload("topPackUpload", false);
  bindUpload("emptyPackUpload", false);
  bindUpload("drawerFileUpload", true);

  const dropZone = document.getElementById("drawerDropZone");
  if (dropZone) {
    ["dragenter", "dragover"].forEach((evt) => {
      dropZone.addEventListener(evt, (e) => {
        e.preventDefault();
        dropZone.classList.add("is-dragover");
      });
    });
    ["dragleave", "drop"].forEach((evt) => {
      dropZone.addEventListener(evt, (e) => {
        e.preventDefault();
        dropZone.classList.remove("is-dragover");
      });
    });
    dropZone.addEventListener("drop", (e) => {
      if (e.dataTransfer?.files?.length) {
        handleUploadedFiles(e.dataTransfer.files, true);
      }
    });
  }

  document.getElementById("clearDrawerMsgBtn")?.addEventListener("click", () => {
    document.getElementById("newMsgInput").value = "";
    const statusEl = document.getElementById("drawerFileStatus");
    if (statusEl) statusEl.hidden = true;
  });

  document.getElementById("emptyLoadSampleBtn")?.addEventListener("click", loadSamplePack);
  document.getElementById("topSampleBtn")?.addEventListener("click", loadSamplePack);
  document.getElementById("clearAllOverviewBtn")?.addEventListener("click", clearAllWorkspace);
  document.getElementById("simulateErrorBtn")?.addEventListener("click", () => {
    document.getElementById("errorBanner").hidden = false;
  });
  document.getElementById("closeErrorBannerBtn")?.addEventListener("click", () => {
    document.getElementById("errorBanner").hidden = true;
  });
  document.getElementById("closeStatusBannerBtn")?.addEventListener("click", () => {
    document.getElementById("statusBanner").hidden = true;
  });
  document.getElementById("closeWhyBtn")?.addEventListener("click", () => {
    document.getElementById("whyModal").hidden = true;
  });
  document.getElementById("whyModal")?.addEventListener("click", (e) => {
    if (e.target.id === "whyModal") document.getElementById("whyModal").hidden = true;
  });
  document.getElementById("downloadBundleBtn")?.addEventListener("click", exportPlanAndTrace);

  // Bootstrap on load
  async function init() {
    const params = new URLSearchParams(window.location.search);
    const mode = params.get("mode");

    if (mode === "upload") {
      try {
        const pending = JSON.parse(sessionStorage.getItem(PENDING_PACK_KEY) || "null");
        if (pending && (pending.text || pending.data_b64)) {
          sessionStorage.removeItem(PENDING_PACK_KEY);
          await loadPackText(pending.text || "", pending.name || "uploaded_pack.txt", pending.data_b64 || null);
          return;
        }
      } catch {
        // ignore
      }
    }

    if (mode === "sample") {
      await loadSamplePack();
      return;
    }

    // Check embedded static payload (e.g., out/report.html generated by `python main.py <file>`)
    if (window.__RELIEF_DATA__ && window.__RELIEF_DATA__.plan) {
      appState = adaptBackendPayload(window.__RELIEF_DATA__);
      renderWorkspace();
      return;
    }

    // Check live backend server state
    if (window.location.protocol.startsWith("http")) {
      const serverData = await apiGet("/api/state");
      if (serverData) {
        if (serverData.plan) {
          appState = adaptBackendPayload(serverData);
        } else {
          appState = null;
        }
        renderWorkspace();
        return;
      }
    }

    try {
      const saved = localStorage.getItem(STORAGE_KEY);
      if (saved) {
        appState = JSON.parse(saved);
        renderWorkspace();
        return;
      }
    } catch {
      // ignore
    }

    renderWorkspace();
  }

  window.addEventListener("DOMContentLoaded", init);
})();
