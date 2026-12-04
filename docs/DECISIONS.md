# Operational Decisions, Priority Rules & Assumptions

## 1. Shortage Priority Rules (`P1`–`P5`)
Applied deterministically in `src/relief/planner.py` whenever supplies, funds, fleet capacity, or volunteers fall short, and printed in Section 4 of every trace:

1. **`P1` — Clinical & Cold-Chain Integrity First:** Life-critical cold-chain items (`vaccines`, `insulin`, etc.) travel **only** in vehicles possessing all required attributes (`cold_box`, `generator`) and **only** to camps reachable by those vehicles. If a camp lies behind a closed road reachable only by a non-generator 4x4 pickup (e.g., `bhu_grounds`), we **never** violate cold-chain or road-closure rules; we schedule reachable camps and raise a high-severity **Open Issue** with a concrete bridgehead relay mitigation and `escalate_to_coordinator=True`.
2. **`P2` — Chronological Food Funding:** Rations are funded strictly in date order (`Day 1 -> Day N`) within cumulative released donor tranches (`R-POOL-TRANCHE`), never skipping a middle day, and naming the exact date the next tranche releases.
3. **`P3` — Vulnerable-First Shelter Allocation:** Families are allocated proportionally across camps by largest-remainder (`R-SHELTER-CAP`), with a dedicated separate section in every camp sized `>= ceil(women_children_share * camp_occupants)` (`R-SHELTER-WC`). If total displaced people exceed total camp capacity, women, children, and named vulnerable groups are sheltered first and the unsheltered remainder is logged as an Open Issue.
4. **`P4` — Fleet Dispatch Cargo Order:** Cold-chain medical > standard medical > food rations > shelter bedding kits.
5. **`P5` — Occupancy-Weighted Shift Staffing:** Volunteer slots fill highest-occupancy / highest women-and-children camps and clinical-doctor shifts first while strictly enforcing the daily hour cap (`R-SHIFT-CAP`).

## 2. Population Conflict Policy
- Controlled by `policy:conflict_count` from messages (`higher` -> `R-CONFLICT-HIGHER`, `lower` -> `R-CONFLICT-LOWER`, `official` -> `R-CONFLICT-OFFICIAL`).
- If no message specifies a policy, code defaults conservatively to `higher` and logs assumption `A-CONFLICT`.

## 3. Explicit Logged Assumptions (`A1`, `A2`...)
- **Relative Dates:** `"kal se"` / `"tomorrow"` is resolved in code relative to the message's header date; when an update message carries no explicit date, code anchors it to the latest known message date in `.state` and prints the assumption.
- **Unstated Item Weights:** Items priced per person/family with no stated kg weight in messages (`medicine_pack`, `bedding_kit`, `cold_chain`) count as `0 kg` payload weight with a visible note (`A-WEIGHTS`).
- **Free Supplier Delivery:** `"Delivery free hai"` means `Rs 0` supplier charge to the relief dispatch hub; distribution from the hub to individual camps still uses the relief vehicle fleet (`A-DELIVERY`).
- **Corridor Co-Dispatch:** One trip may serve co-reachable camps along an open corridor on the same dispatch date (`A-DISPATCH`).
