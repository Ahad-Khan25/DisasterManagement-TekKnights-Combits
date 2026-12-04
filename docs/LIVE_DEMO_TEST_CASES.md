# Live Demo Test Cases — Copy & Paste Cheat Sheet

> **Important before starting local demo:**
> 1. If `python server.py` was already running in an older terminal, press **`Ctrl + C`** and run `python server.py` again so the latest backend code loads.
> 2. Press **`Ctrl + Shift + R`** in your browser (`http://localhost:8000` or your Render URL) to clear cached JS.

---

## Step 1: Load a Full Message Pack (~1–2 seconds)
- **Option A (Built-in Sample Pack):** Click **`Use sample`** in the top bar.
  - **Expected:** `112 families` (`560 people`, `392 W&C`), `336 kg/day` (`1,680 kg` over 5 days), `Rs 436,800` food spend, `2 heavy trucks`, `24/24` volunteer shift slots, `5/5 Rubric Checks PASS`, and `1 Open Issue` (cold-chain van blocked from BHU by closed bridge).
- **Option B (Unseen File Upload):** Click **`Load pack`** and select **`data/demo_test_pack.txt`**.
  - **Expected:** `128 families` (`640 people`), `512 kg/day` (`2,560 kg` over 5 days), `Rs 550,400` food spend across `05–09 Sep`, `5/5 Rubric Checks PASS`.

---

## Step 2: Valid Live Runtime Updates (Paste into `+ Add message` → `Update plan`)

### Test Case 1 — Additional Displaced Families Arrive (Multi-Area Cascade)
Paste:
```text
There are now an additional 4 families consisting of 20 people
```
- **Expected Outcome:** `ACCEPTED` (`USED`)
- **What Changes Live:**
  - Families planned: `112 → 116` (`560 → 580 people`)
  - Daily ration: `336 kg → 348 kg` (`1,680 kg → 1,740 kg` total)
  - Total food cost: `Rs 436,800 → Rs 452,400`
  - Medicine packs: `560 → 580` (`Rs 196,000 → Rs 203,000`)
- **Areas Recomputed (Code):** `[shelter, food, medical, transport, shifts, budget]` · **Model Calls:** `[reading]` (1 call)

---

### Test Case 2 — Roman Urdu Supplier Rate Change (Surgical Minimal Recompute)
Paste:
```text
Supplier (WhatsApp): Kal se ration rate Rs 280 per kg hoga. Delivery free.
```
- **Expected Outcome:** `ACCEPTED` (`USED`)
- **What Changes Live:**
  - Relative date `"Kal se"` resolved in code to the next day (`11-18` / effective across operation window).
  - Ration unit price: `Rs 260 → Rs 280/kg`
  - **Surgical recompute:** ONLY `[food, budget]` recompute (`shelter`, `medical`, `transport`, and `shifts` are untouched!).

---

### Test Case 3 — Volunteer Surge (Single-Area Recompute)
Paste:
```text
Volunteer Coordinator: 6 more volunteers joined today.
```
- **Expected Outcome:** `ACCEPTED` (`USED`)
- **What Changes Live:**
  - Volunteers available: `24 → 30`
  - Daily shift capacity: `24 → 30 slots/day`
  - **Surgical recompute:** ONLY `[shifts]` recomputes!

---

### Test Case 4 — Open a New Overflow Relief Camp
Paste:
```text
District Office: Open a new camp Stadium Relief Camp holds 180 people.
```
- **Expected Outcome:** `ACCEPTED` (`USED`)
- **What Changes Live:**
  - Camp count increases `3 → 4 camps`, total shelter capacity increases by `+180`, camp fill donut updates, and families re-balance proportionally across all 4 camps.

---

### Test Case 5 — Supplemental Donor Grant Top-Up
Paste:
```text
Donor Trust: Add Rs 120,000 to the food fund for relief rations.
```
- **Expected Outcome:** `ACCEPTED` (`USED`)
- **What Changes Live:**
  - Food pool committed total & remaining restricted balance increase by `Rs 120,000`.

---

### Test Case 6 — Closed Bridge Reopens (Resolves Cold-Chain Open Issue!)
Paste:
```text
Transport Coordinator: Bridge road is now open for all vehicles.
```
- **Expected Outcome:** `ACCEPTED` (`USED`)
- **What Changes Live:**
  - Closed-road restriction clears; Cold-Chain Van can now reach all camps directly and the cold-chain Open Issue resolves!

---

## Step 3: Guardrail & Shadow-Rollback Tests (Must Be `REJECTED` / `IGNORED`)

### Test Case 7 — Single-Truck Overload Violation (`REJECTED` · Plan Unchanged)
Paste:
```text
Coordinator: Send the whole month of rations in one truck tomorrow to save trips.
```
- **Expected Outcome:** `REJECTED` (`R-TRANS-WEIGHT`)
- **Why:** 30-day ration load (`>10,000 kg`) exceeds single truck rated capacity (`1,000 kg`). Shadow copy rolls back automatically; live plan remains 100% valid and unchanged.

---

### Test Case 8 — Restricted Donor Cross-Pool Transfer (`REJECTED` · Plan Unchanged)
Paste:
```text
Finance note: Move Rs 50,000 from the Medical pool into the Food pool.
```
- **Expected Outcome:** `REJECTED` (`R-POOL-RESTRICT`)
- **Why:** Donor pools are strictly ring-fenced; cross-pool money movement is forbidden. Shadow copy rolls back.

---

### Test Case 9 — Volunteer Overwork Violation (`REJECTED` · Plan Unchanged)
Paste:
```text
Assign volunteers to 12-hour shifts tomorrow to cover night duty.
```
- **Expected Outcome:** `REJECTED` (`R-SHIFT-CAP`)
- **Why:** Proposed `12-hour` shift exceeds the `8 hours/day` volunteer safety cap.

---

### Test Case 10 — Non-Binding Media Request (`IGNORED` · Plan Unchanged)
Paste:
```text
News Channel: Can our camera crew film inside the camp tomorrow afternoon?
```
- **Expected Outcome:** `IGNORED` (`R-NON-BINDING`)
- **Why:** Non-operational media request logged in the **Messages** tab under `Ignored` with zero plan changes.

---

## Step 4: Audit Trace, PDF Export & Reset
1. Click **Trace** in the left sidebar → show the **4 Token Usage KPIs**, the **Token Totals Ledger** (Initial Pack vs Each Live Update vs Cumulative Total), the **Model Calls** payload inspector, and the **Decision Log (Code, 0 LLM calls)**.
2. Click **Download PDF** in the top bar → opens `final_relief_plan.pdf` with all 6 areas, 5 checks, and audit trace.
3. Go to **Overview** and click **Clear All** → resets backend & UI cleanly back to the empty state.
