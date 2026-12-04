# Judge Q&A — 20 Likely Technical Questions & Concise Honest Answers

1. **Why do you make only ONE model call per run instead of one agent per area?**
   Only free-form English/Roman Urdu reading needs an LLM; arithmetic, routing, shift rotation, and pool accounting are exact math. Multi-agent chatter wastes tokens and introduces hallucination risk with zero accuracy benefit.

2. **Which areas make model calls when a follow-up message arrives?**
   Always **`[reading]`** only (`1` call target, hard cap `<= 5` including retries/fallbacks). The six planning areas (`shelter`, `food`, `transport`, `medical`, `shifts`, `budget`) are pure Python (`0` calls).

3. **How do you catch a plausible-but-wrong message like sending a month of rations in one truck?**
   `orchestrator.py` applies every update on a deep shadow copy, runs the planner, and runs `validator.py`. Sending 30 days of rations (`30 × 336 = 10,080 kg`) in `1` truck fails `C4.1` (`R-TRANS-WEIGHT`: `10,080 kg > 1,000 kg` limit by `9,080 kg`), `R-REMIT` (driver cannot alter horizon/quantities), and `C2.2` (`R-POOL-TRANCHE`: exceeds food fund). We roll back to the previous plan and log all three broken rules with exact numbers.

4. **What happens if the model returns garbage JSON, times out, or hallucinates a number?**
   `reader.py` validates against schema and runs `grounding.verify_fact_grounding()` checking that every extracted number literally appears in the source message. On failure it runs at most 1 repair retry, escalates up `MODEL_CHAIN` within the hard time/call budget, and if all tiers fail, keeps the last valid plan intact with an error banner.

5. **How are restricted donor funds enforced?**
   `plan_budget()` and check `C2` isolate each pool (`food`, `medical`, `shelter,transport`). Every spend line carries a category checked against `pool.allowed_categories`, cumulative spend on each date is checked against tranches released on or before that date, and any `pool_transfer` triggers an immediate `R-POOL-RESTRICT` violation.

6. **How do you resolve conflicting displaced family counts (e.g., 96 official vs. 112 village contact)?**
   `resolver.py` collects all verified family counts, reads the stated conflict policy (`"plan on the higher one"` -> `R-CONFLICT-HIGHER`), selects `112`, marks `96` as `CONFLICT_RESOLVED`, and cites messages `[1, 2, 11]`.

7. **How did you handle vaccines/insulin needing a generator/cold-box while BHU grounds only admits a 4x4 pickup?**
   Only the `van` has `generator + cold_box`, while `bhu_grounds` (past closed Dhok Bridge) only admits the `4x4 pickup`. Instead of silently breaking either rule, `plan_medical()` schedules the `van` for `Govt Girls School` and `Community Hall` and flags `BHU grounds` as an **Open Issue (`ESCALATE TO COORDINATOR`)** with a bridgehead relay mitigation.

8. **What is the difference between an Open Issue and a Violation?**
   A **Violation** breaks a hard invariant (overloading a truck, overspending a pool, crossing donor funds) and causes `validator.py` to reject an update. An **Open Issue** is a real-world supply/access shortfall inside the base scenario that our plan handles safely using `P1`–`P5` priority rules without breaking any invariant.

9. **How does the effective-dated price timeline work?**
   `resolver.py` sorts supplier quotes by `effective_from` (`10 Nov` Rs 220 vs `16 Nov` Rs 260, or `"kal se"` resolved in code from message date). For each operation day (`20–24 Nov`), the latest price effective on or before that date applies; superseded older quotes are marked `STALE: replaced by msg N`.

10. **How are relative dates like `"kal se"` or `"tomorrow"` resolved?**
    In pure Python (`grounding.resolve_relative_date`), adding `+1 day` to the message date—or to the latest known message date in `.state` when undated, printing assumption `A1` in the trace.

11. **How do you guarantee zero pack facts are hardcoded in `src/` or `web/`?**
    `tool/no_facts_check.py` extracts distinctive numbers and proper nouns from `data/sample_pack.txt` at runtime and scans every `.py`, `.js`, `.html`, and `.css` file in `src/` and `web/`.

12. **How are token counts measured? What if a provider doesn't report them?**
    Copied verbatim from `prompt_eval_count`/`eval_count` (Ollama) or `usage.prompt_tokens`/`completion_tokens`/`total_tokens` (OpenAI-compat). If omitted, we print `"not reported"` and exclude that call from numeric sums with a note—never estimated.

13. **How is the +10 small-model Bonus Status computed?**
    `trace.py` checks every call: `LOCAL` calls (`localhost`) and models listed in `SMALL_MODEL_LIST` are `ELIGIBLE`. If any fallback call uses a non-listed cloud model, cumulative status flips to `FORFEITED` naming the exact call number and model.

14. **Why did you choose local-first `MODEL_CHAIN`?**
    Local Ollama needs no venue Wi-Fi, costs zero, and earns the +10 bonus; optional cloud fallback protects the 65-point plan correctness score if local CPU inference times out.

15. **How do you prevent stale `.state/` from a previous test contaminating a new pack?**
    `state.classify_invocation()` hashes every segmented message; if `>= 4` unseen messages arrive with zero overlap, it archives `.state/state.json` to `.state/archive/` and runs a clean build.

16. **How does dependency-limited recomputation work on updates?**
    `planner.py` maps each changed fact kind to its minimal starting area (`price:ration` -> `['food', 'budget']`; `staff` -> `['shifts']`; `pop` -> all downstream areas). Unchanged areas are reused without recomputation.

17. **How are volunteer shifts and Dr Sana's hours scheduled?**
    `24` volunteers with an `8h` daily cap working `6h` shifts can each take `floor(8/6) = 1` shift/day = `24` slots/day (`3 camps × 2 shifts × 4 = 24`), rotating IDs across days. `Dr Sana` is scheduled `08:00–16:00` (`8h <= 8h` cap, strictly inside her `until 18:00` window), rotating across camps weighted by occupancy.

18. **How is `"trucks needed"` calculated?**
    `ceil(truck_eligible_kg / truck_capacity_kg)`, excluding restricted camps (`BHU grounds`, `420 kg` carried by `4x4 pickup`) and displaying the formula explicitly in stdout and the Transport UI.

19. **What breaks if you remove `resolver.py`?**
    Out-of-date prices (`Rs 220`), media requests, and unauthorized sender edits would enter the plan directly, and conflicting family counts (`96` vs `112`) would overwrite each other arbitrarily by arrival order instead of policy.

20. **Does the Web UI work completely offline without internet?**
    Yes—zero external fonts, CDNs, or scripts; all CSS, JS, and SVG icons are bundled inline.
