# Model Choices, Benchmark Data & Fallback Strategy

## 1. Why a Small Model ONLY for Reading — and ZERO Model Calls for Planning/Math
- **Language reading (`area="reading"`)** requires translating mixed English + Roman Urdu (`band`, `sirf`, `kal se`, `purana rate khatam`, `sarkari list`) and mapping unseen phrasing into normalized fact records. A small instruct model at `temperature=0` excels at this in a single batch call.
- **Arithmetic, scheduling, routing, and validation** (`shelter`, `food`, `transport`, `medical`, `shifts`, `budget`) are exact combinatorial/numerical problems: proportional largest-remainder camp allocation, tranche release dates, multi-pool fund isolation, and vehicle weight/access optimization. Running these in pure Python takes **< 5 milliseconds**, uses **0 tokens**, and achieves **100% arithmetic determinism**.

## 2. Why Local-First (`MODEL_CHAIN`)
1. **+10 Bonus Eligibility:** Every model running locally on our laptop via Ollama (`localhost:11434`) automatically qualifies on the organizers' small-model list.
2. **Venue Wi-Fi Independence & Privacy:** With `ALLOW_CLOUD_FALLBACK=0`, the system runs 100% offline with an explicit hostname guard blocking outbound network calls.
3. **Resilience (`ALLOW_CLOUD_FALLBACK=1`):** Correctness (`25 + 25 + 15 = 65 pts`) outweighs the `10 pt` bonus. If the local CPU server is unreachable or exceeds its per-call timeout (`55s` full pack / `24s` update), the client escalates automatically to the cloud fallback tier and **honestly flips Bonus Status to `FORFEITED`** naming the exact call number and answering model.

## 3. Measured Benchmark on Test Laptop (`tool/bench_models.py`)
**Hardware inspected via `llm.health_check()` (0 tokens):** AMD Ryzen 5 2500U (4C/8T mobile CPU, Radeon Vega 8 iGPU — Ollama `0.40.19` runs `100% CPU, 0% VRAM`), 15.6 GB RAM.

| Candidate (`provider:model`) | Locality | Full Pack Wall (s) | 1-Msg Update Wall (s) | Prompt / Output Tokens (Pack) | Schema Valid | Grounding Pass | Sample Fact Acc | Roman Urdu Correct | Gate Verdict |
|---|---|---:|---:|---:|---:|---:|---:|:---:|:---:|
| `ollama:qwen2.5:3b` (warm, cached prompt) | `local` | 57.1s–68s (CPU bound) | **17.6s** (`834` cached / `93` out) | `~1,150 / ~620` | Retry needed on 1/4 | Caught by grounding guard | ~90% | Yes | **T1 Local Primary** (fast on 1-msg updates; tight on 12-msg CPU batch) |
| `openai_compat:allam-2-7b` | `cloud` | 3.8s | 1.2s | `1,737 / 2,360` | 0% (free-text prose) | N/A | 0% | No | Rejected (chatty prose) |
| `openai_compat:openai/gpt-oss-20b` (`effort=low`) | `cloud` | **2.7s–4.3s** | **1.4s–4.7s** | **`1,468 / 1,036`** (upd: `~920 / ~95`) | **100%** (with brace normalizer) | **100.0%** | **100.0%** | **Yes** | **T2 Fast Fallback** (passes all accuracy/speed gates) |

### Chosen Production Profile
- **On Laptop (Local-First Hybrid):** `MODEL_CHAIN=ollama:qwen2.5:3b,openai_compat:openai/gpt-oss-20b`
  - If an eGPU/faster laptop CPU is used (or when organizer `SMALL_MODEL_LIST` names an approved small API model), set `SMALL_MODEL_LIST=<approved_models>` or `ALLOW_CLOUD_FALLBACK=0` for strict local-only bonus mode.
- **On Render Deployment:** `MODEL_CHAIN=openai_compat:openai/gpt-oss-20b` (`~3.5s` full pack, `~1.5s` update, `~2,500` tokens per full 12-message pack, `~1,015` tokens per single-message update).

## 4. Failure & Grounding Safeguards
- **Numeric Grounding (`src/core/grounding.py`):** Every extracted number must literally appear in its source message (digits, commas, `k`/`lakh`/`hazar`, AM/PM clock, or number words); hallucinated numbers are marked `UNVERIFIED` and trigger repair/escalation if `>35%` of facts fail.
- **Hard Call & Time Budgets:** Updates are hard-capped at **`<= 5` calls** and **`45s` internal deadline** (`< 60s` cutoff); full runs at **`100s` internal deadline** (`< 120s` cutoff). On total failure across all tiers, the last valid plan is preserved intact.
