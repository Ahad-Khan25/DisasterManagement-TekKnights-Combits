# 3-Minute Table Demo Script

## 0:00 – 0:30 | Problem & Architecture
- "In flood relief, an NGO coordinator receives conflicting WhatsApp messages, emails, and Roman Urdu updates every hour—changing prices, closed bridges, donor tranches, and family counts."
- "Our architecture follows one strict rule: **one small-model call (`reading`) extracts language; 100% of math, routing, pool restrictions, and validation run in deterministic Python.** Every number in our UI has a **'Why?'** chip linking to its source message and rule."

## 0:30 – 1:25 | Live Run of the Pack (`python main.py data/sample_pack.txt`)
- Run `python main.py data/sample_pack.txt` and show the 5 green rubric checks (`C1`–`C5` PASS):
  - **Conflict resolved:** `96` official vs `112` village count -> **112 families (560 people, 392 women & children)** per `R-CONFLICT-HIGHER`.
  - **Shelter:** `47 / 37 / 28` families across the 3 camps within capacity, each with a separate 70% women-and-children section.
  - **Food & Pools:** `336 kg/day` (`1,680 kg` over 5 days) @ `Rs 260/kg` (`Rs 220` marked `STALE`) = `Rs 436,800` inside Tranche 1 (`Rs 500,000` on `20 Nov`); food, medical, and shelter/transport pools never cross.
  - **Transport & Medical Open Issue:** `BHU grounds` behind flooded Dhok Bridge gets `420 kg` via `4x4 pickup`; `School` + `Community Hall` (`1,260 kg`, `trucks needed = ceil(1260/1000) = 2`) get bulk trucks + cold-chain `van` (`generator + cold_box`), while BHU cold-chain is safely escalated as an **Open Issue** rather than violating either rule.
  - **Shifts:** `24/24` daily volunteer slots (`1` 6h shift/day <= `8h` cap) + `Dr Sana` `08:00–16:00` (`<= 18:00`).

## 1:25 – 2:10 | Live Update (`practice_change.txt`)
- Run `python main.py tests/fixtures/practice_change.txt` (`"rate ab Rs 280 per kg ho gaya hai, kal se"`).
- Point out: `"kal se"` resolved in code to `18 Nov`; food spend updates `Rs 436,800 -> Rs 470,400`; **`Areas recomputed (code): ['food', 'budget']`**; **`1` model call (`reading`)**.

## 2:10 – 2:45 | Catching the Plausible-but-Wrong Message (`practice_wrong.txt`)
- Run `python main.py tests/fixtures/practice_wrong.txt` (`"Driver: I will send the whole month of rations in one truck tomorrow"`).
- Point out the red `REJECTED` status in stdout & UI: cites **`R-TRANS-WEIGHT` (`10,080 kg` 30-day load > `1,000 kg` truck limit by `9,080 kg`)**, **`R-REMIT`**, and **`R-POOL-TRANCHE`**, leaving the valid plan untouched.

## 2:45 – 3:00 | Honest Trace, Token Ledger & Bonus Status
- Open the **Trace** tab: show numbered calls, `LOCAL`/`CLOUD` badges, exact provider-reported tokens (initial run, per-update, cumulative), separate code Decision Log, and **Download plan and trace**.
