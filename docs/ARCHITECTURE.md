# Architecture — What Each Part Is For & What Breaks Without It

```
file (.txt/.csv/.docx/.pdf)
  ──► extract_io.segment_messages (format-tolerant splitter + SHA-256 dedupe)
  ──► state.classify_invocation (>=4 unseen -> NEW PACK + archive; 1-3 -> UPDATE)
  ──► relief.reader (ONLY LLM component, tag="reading", MODEL_CHAIN T1..T4, grounding + relative-date check)
  ──► relief.resolver (role remit gate, population conflict policy, effective-dated price timeline)
  ──► relief.planner (6 pure-code area functions + dependency DAG + P1..P5 shortage rules)
  ──► relief.validator (5 independent rubric checks C1..C5 recomputed from raw facts)
  ──► commit OR rollback (shadow-copy guard logs exact broken rule + numbers)
  ──► relief.report / server.py (stdout, out/full_trace.txt, out/final_plan.json, zero-CDN Web UI)
```

| Component | What It Is For | What Would Break Without It |
|---|---|---|
| `main.py` | Single flag-free CLI entry point (`python main.py <file>`) for packs and updates. | Separate scripts/flags for updates would violate Hard Requirement #2. |
| `src/core/extract_io.py` | Reads `.txt/.csv/.docx/.pdf` and splits numbered, header, or blank-line message blocks + SHA-256 hashes. | Unseen file layouts would fail to split, or re-running a file would double-count messages. |
| `src/core/state.py` | Persists `.state/state.json`; archives state when a new pack (`>=4` unseen messages) arrives. | Stale facts from an earlier pack would contaminate the unseen judging pack, or follow-up updates would forget the plan. |
| `src/core/llm.py` | Local-first `MODEL_CHAIN` (`ollama` + `openai_compat`), honest provider token accounting, bonus tracker, hard time/call budgets, 0-token health check. | Token counts would be guessed (disqualification), venue Wi-Fi drops or local timeouts would crash the run, or cloud calls would occur when `ALLOW_CLOUD_FALLBACK=0`. |
| `src/core/grounding.py` | Verifies every extracted number literally appears in its source message; resolves relative dates (`kal se`, `tomorrow`) in code. | Hallucinated model numbers (`UNVERIFIED`) or miscalculated relative dates would corrupt food/budget math. |
| `src/relief/reader.py` | Prompt + schema validation + 1 repair retry + chunking fallback + dynamic entity glossary on updates. | Free-form English and Roman Urdu messages could not be turned into structured facts, or `"the school camp"` wouldn't match `govt_girls_school`. |
| `src/relief/resolver.py` | Enforces sender role remit (`R-REMIT`), population conflict policy (`R-CONFLICT-*`), and effective-dated price timelines (`R-STALE-PRICE`). | A driver or village contact could overwrite donor budgets, stale supplier rates (`Rs 220`) would be used instead of `Rs 260`, or media filming requests would alter the plan. |
| `src/relief/planner.py` | Six deterministic pure-code planners (`shelter`, `food`, `medical`, `transport`, `shifts`, `budget`), dependency DAG, and `P1`–`P5` shortage priorities. | LLMs would do arithmetic (hallucinations + high token cost), updates would recompute unaffected areas, or unreachable cold-chain camps (`BHU`) would silently violate closed-road/generator rules. |
| `src/relief/validator.py` | Independently recomputes `C1` figures, `C2` restricted funds/tranches, `C3` shelter/women-and-children, `C4` transport weights/roads/generator, `C5` 6-area & doctor coverage. | Plausible-but-wrong messages (e.g. `"whole month of rations in one truck"`, `10,080 kg > 1,000 kg`) would corrupt the plan instead of being caught with exact numbers. |
| `src/core/orchestrator.py` | Applies updates on a deep copy, supports partial-message fact-level filtering, rolls back on any broken check, computes before/after diffs. | A rejected message or mid-run model failure would leave `.state/state.json` half-mutated or crash. |
| `src/relief/report.py` & `web/app/*` | Produces the 5-section honest trace, per-run/per-update/cumulative token totals, and calm zero-CDN 9-tab UI with `"Why?"` provenance chips. | Judges could not audit token honesty, rule provenance, open issues, or rejected messages at a glance. |
