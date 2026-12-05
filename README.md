# Kiryana & Wholesale Shop Agent — HackSphere Round 2 (Team TekKnights)

Agentic multi-input WhatsApp order-taking, live stock & pricing, customer credit memory, risk guardrails, and owner control system for South Asian kiryana and wholesale stores.

---

## Quick Start (Zero Hardcoded Data)

```bash
pip install -r requirements.txt
python server.py
# Open http://localhost:8000
```

- **Run Disqualification No-Hardcode Audit:** `python tool/no_hardcode_check.py`
- **Run Timed Full Judge Evaluation Sequence:** `python tests/test_round2_judge_sequence.py`
- **Supabase Cloud Mirror Setup (Optional):** Paste `sql/supabase_schema.sql` into your Supabase SQL Editor and set `SUPABASE_URL` & `SUPABASE_KEY` in `.env` (gitignored).

---

## System Architecture (2-Minute Team Q&A Guide)

```
[Strict Stage-0 WhatsApp Gate: E.164 PK Carrier Check + Active WhatsApp Account Check (customer/operator/owner/provider/donor)]
                                                                             │
                                                                             ▼
[Voice Note .wav/.webm] ──► faster-whisper (local int8) / whisper-v3-turbo ─┐
[Handwritten Photo .png] ─► Local RapidOCR ONNX (<0.3GB VRAM) / Ollama VLM ─┼─► Pure-Code Lang Detect (ur / roman_ur / en / mixed)
[Text / CSV / PDF / DOCX] ► extract_io.py ──────────────────────────────────┘
                                                                             │
                                                                             ▼
                       Code-First Extractor + Ollama qwen2.5:3b Fallback (JSON ONLY: {item, quantity, unit, brand, confidence})
                                                                             │
                                                                             ▼
                       100% DETERMINISTIC PYTHON ENGINE (0 LLM CALLS FOR MONEY/STOCK/RULES)
  ┌──────────────────────────┬─────────────────────────────┬─────────────────────────────────┐
  │ units.py + matcher.py    │ pricing.py + orders.py      │ guardrails.py (Tie-Breaker #1)  │
  │ • dedh=1.5, paao=250g    │ • Live stock & Rs diff sub  │ • 500kg -> 5kg? household cap   │
  │ • darjan=12, sawa, dhai  │ • Bulk tiers (10+,12+,25+)  │ • Bare '2 anday' unit conflict  │
  │ • rapidfuzz + history    │ • Daily price & sub-units   │ • <120s SHA-256 duplicate guard │
  │ • Owner correction boost │ • Surgical v2 diff & stock  │ • New-number credit -> Owner Q  │
  │ • 'Same as last time'    │ • 'packed' silent-edit lock │ • Strict 1-question-at-a-time   │
  └──────────────────────────┴─────────────────────────────┴─────────────────────────────────┘
                                                                             │
                                                                             ▼
                       HYBRID MEMORY: Local SQLite WAL (.state/shop.db, <0.5ms ACID) ──► Async Supabase PostgREST Mirror
```

### Key Technical Talking Points for Judges
1. **Why Hybrid Code + Model Separation?**
   - Models (`faster-whisper`, `RapidOCR`, `qwen2.5:3b`) **only** transcribe speech/handwriting or parse messy text into `{item, quantity, unit, brand, confidence}`.
   - **100% of money-affecting math** (unit conversion, `rapidfuzz` SKU matching, substitute price differences, bulk tiers, credit limits, stock reservation, and `v2` invoice diffs) runs in pure deterministic Python (`0` LLM calls, `0` hallucinated totals).
2. **How Fits 6GB VRAM (GTX 1660 Super)?**
   - `faster-whisper small` (`int8_float16`): **~1.1 GB VRAM** (~0.8s latency)
   - `RapidOCR ONNX`: **~0.3 GB VRAM** (~0.2s latency)
   - `Ollama qwen2.5:3b` (`Q4_K_M`): **~2.1 GB VRAM** (called only when rule parser needs fallback)
   - **Total Peak VRAM:** **~3.5 GB / 6.0 GB** (leaves 2.5 GB safety headroom; degrades cleanly to CPU + cloud Whisper fallback if no GPU).
3. **Why Hybrid SQLite + Supabase Memory?**
   - **SQLite (`WAL` mode)** gives `0.2 ms` ACID transactions for stock locks + credit ledger with **0% failure risk if venue Wi-Fi drops**.
   - **`supabase_sync.py`** mirrors upserts asynchronously on a daemon thread (`2.5s` timeout) to Supabase Postgres whenever internet is up.
4. **How Owner Corrections Change Future Matching (`matcher.py` + `memory.py`):**
   - Candidate score: `total_score = fuzzy_WRatio + 35*(brand_hit) + 45*(owner_boost) + 14*min(customer_order_count, 5)`.
   - Ambiguous generic terms (`"chawal"`) ask the customer **only** when there is no history/owner preference AND candidate prices differ (`Rs 320` vs `Rs 270`). One owner correction increments `owner_boost += 3` and updates aliases so future orders resolve automatically.
5. **Edge-Case Rules (`guardrails.py` & `orders.py`):**
   - **One Question at a Time:** Multiple Simultaneous issues are sorted by money/safety priority (`duplicate -> sanity -> unit_conflict -> out_of_stock_substitute -> price_ambiguity -> history_confirm`); #1 is asked and remaining checks wait in `pending_context_json`.
   - **Post-Confirm `v2` vs `packed` Lock:** Before `packed`, edits update **only** affected lines, restore/deduct exact stock deltas, and highlight `[UPDATED]` / `[REMOVED]`. Once `status == 'packed'`, edits are **blocked** and pushed to the Owner Decision Queue.

---

## 3-Minute Live Demo Script (No Slides)
1. **0:00 – 0:45 (Multi-Input + Memory + Substitute):** Enter a real WhatsApp customer number, upload `data/fixtures/sample_handwritten_list.png` (or record live voice), and send `"2 kg chawal, dedh dozen anday, aur wohi doodh jo pichli baar liya tha"`. Show `chawal -> RICE-01` from history, `dedh dozen -> 1.5`, and out-of-stock milk -> `Rs 20 cheaper` substitute prompt. Click **Accept**.
2. **0:45 – 1:30 (Surgical `v2` Edit + `packed` Lock):** Send `"Make the rice 5 kg and remove the eggs"` -> show `v2` badge, eggs restored to `15 dozen` stock, `Tarang` untouched. Click **Mark Packed**, then send `"Deliver tomorrow instead"` -> show **Blocked + Owner Alert**.
3. **1:30 – 2:15 (Risk Guardrails + Bot Learning):** Fire `500 kg cheeni` (`did you mean 5 kg?`), new-number `Rs 18,000` credit (`Decision Queue` -> 1-tap Approve), `"Kal wale anday kharab niklay thay"` (routed to owner), and save a SKU correction in **Decision Queue**.
4. **2:15 – 3:00 (4 Exports + Trace):** Click **Invoice PDF (EN/UR)**, **WhatsApp**, **Stock CSV**, **Ledger CSV**, and open **Trace & Tokens** to show step timings, extracted JSON, risk flags, and real token counts.
