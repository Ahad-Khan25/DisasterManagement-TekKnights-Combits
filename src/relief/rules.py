"""Standing rules, role remit matrix, shortage priority rules, and generic Roman Urdu vocabulary.
Contains ONLY generic domain policies and language vocabulary — ZERO pack facts."""

ROLE_CATEGORIES = {
    "district_office",
    "ngo_director",
    "donor",
    "finance",
    "supplier",
    "transport_coordinator",
    "driver",
    "medical",
    "volunteer_coordinator",
    "village_contact",
    "media",
    "unknown",
}

# Which fact kinds each sender role category has authority to set or modify
ROLE_REMIT = {
    "district_office": {"camp", "pop", "rate", "horizon", "policy", "constraint", "pool", "tranche"},
    "ngo_director": {"camp", "pop", "rate", "horizon", "policy", "constraint", "pool", "tranche", "shifts", "staff"},
    "donor": {"pool", "tranche", "policy", "constraint"},
    "finance": {"pool", "tranche", "price", "policy", "constraint"},
    "supplier": {"price", "constraint"},
    "transport_coordinator": {"vehicle", "constraint"},
    "driver": {"constraint"},  # road closures & own vehicle access ONLY; cannot change fleet capacity, horizon, or ration dispatches
    "medical": {"clinician", "constraint", "price"},
    "volunteer_coordinator": {"staff", "shifts", "constraint"},
    "village_contact": {"pop"},  # informal count only -> enters population conflict resolver
    "media": set(),
    "unknown": {"camp", "pop", "rate", "horizon", "policy", "constraint", "pool", "tranche", "price", "vehicle", "staff", "shifts", "clinician"},
}

# Explicit Rule Registry (referenced in Decision Log and Rejections)
RULES = {
    "R-CONFLICT-HIGHER": "Population conflict policy: when multiple displaced family counts exist, plan on the higher count unless overridden by an official policy.",
    "R-CONFLICT-LOWER": "Population conflict policy: plan on the lower count as instructed by policy.",
    "R-CONFLICT-OFFICIAL": "Population conflict policy: plan strictly on the official count.",
    "R-POOL-RESTRICT": "Restricted donor funds: each budget pool may pay ONLY for its allowed categories; cross-pool transfers are forbidden.",
    "R-POOL-TRANCHE": "Tranche cash-flow rule: cumulative spend in any pool on date D must not exceed total tranches released on or before D (and before pool expiry).",
    "R-SHELTER-CAP": "Camp capacity & allocation: allocate whole families proportionally (largest-remainder) without exceeding any camp's people capacity.",
    "R-SHELTER-WC": "Separate women-and-children section: every active camp must reserve a separate section >= ceil(women_children_share * camp_occupants).",
    "R-TRANS-WEIGHT": "Vehicle weight limit: cargo loaded onto a single vehicle trip must never exceed that vehicle's rated kg capacity.",
    "R-TRANS-ACCESS": "Road closure & camp access: closed roads block disallowed vehicles; camps behind restricted crossings may only be served by permitted vehicle types.",
    "R-TRANS-COLD": "Cold-chain integrity: items requiring cold_box/generator may travel ONLY in vehicles possessing all required attributes and ONLY to camps reachable by those vehicles.",
    "R-SHIFT-CAP": "Volunteer hour cap & minimum staffing: no volunteer or clinician works more than the daily hour cap, and clinicians work strictly inside their availability window.",
    "R-REMIT": "Sender authority remit: a sender may only alter facts within their operational role remit.",
    "R-STALE-PRICE": "Effective-dated price timeline: for same item, the latest effective rate on or before purchase date applies; superseded older rates are marked stale.",
    "R-NON-BINDING": "Non-binding requests & out-of-scope notices are logged as IGNORED and never modify the plan.",
}

# Deterministic Shortage Priority Rules (printed in trace & UI and applied whenever supplies/funds/staff fall short)
PRIORITY_RULES = [
    ("P1", "Life-critical cold-chain medicine and doctor clinical coverage first; flag unreachable cold-chain destinations as Open Issues for coordinator escalation (never violate cold-chain or closed-road rules)."),
    ("P2", "Food rations funded in strict chronological date order (Day 1 -> Day N), never skipping a middle day, and flagging the exact date the next donor tranche releases."),
    ("P3", "Shelter allocated to women, children, and named vulnerable groups first when total displaced people exceed total camp capacity; unsheltered remainder listed as an Open Issue."),
    ("P4", "Transport dispatch priority when fleet/trips/fuel are constrained: cold-chain medical > standard medical > food rations > shelter bedding kits."),
    ("P5", "Volunteer shift assignment weighted by camp occupancy and women-and-children count, prioritizing shifts with clinical doctor coverage while never exceeding the daily hour cap."),
]

# Generic Roman Urdu glossary (language words only — zero pack facts)
ROMAN_URDU_GLOSSARY = (
    "band=closed, sirf=only, kal=tomorrow, kal se=from tomorrow, aaj=today, purana=old, naya=new, "
    "khatam=void/ended, ginti=count, sarkari=official, gaon=village, pohanch=reach, mein=in, "
    "hain=are, pani=water/flooding, sarak=road, paar=across, alag=separate, khud=personally, ab=now"
)
