# HackShpere: Relief Operations Planner (TekKnights)

**Flood Relief Camp and Supply Distribution** — reads messy English and Roman Urdu field messages (emails, WhatsApp, district notices) and computes a verified **5-day flood-relief plan** across **six areas**: `shelter`, `food`, `transport`, `medical`, `budget`, and `volunteer shifts`.

- **One small model call (`reading`)** extracts & normalizes language; **100% of arithmetic, scheduling, routing, pool accounting, and validation runs in deterministic Python (`0` model calls).**
- **Shadow-copy conflict guard:** every update is verified against five rubric checks (`C1`–`C5`) before committing; plausible-but-wrong messages are rejected with the **exact rule and numbers broken**.

---

## 1. Local Setup & Installation

### Prerequisites
- **Python 3.11+** (tested on Python 3.12 / 3.13)
- **Ollama** (recommended for local-first offline execution and +10 small-model bonus): https://ollama.com

### Step-by-Step Local Setup
```powershell
# 1. Clone and enter repository
git clone https://github.com/Ahad-Khan25/DisasterManagement-TekKnights-Combits.git
cd Disaster-Management-Organizer-TekKnights-HackSphere

# 2. Create and activate virtual environment
python -m venv venv
.\venv\Scripts\Activate.ps1     # Windows PowerShell
# source venv/bin/activate      # macOS / Linux

# 3. Install optional PDF reader dependency (core runs on Python stdlib alone)
pip install -r requirements.txt

# 4. Copy environment template
Copy-Item .env.example .env
```

### Pre-Flight Local Model Hygiene Checklist (Before Test Run)
1. Plug in laptop power and set Windows Power Mode to **Best Performance**; disable sleep.
2. Close heavy background apps (browsers with many tabs, Docker Desktop if running natively).
3. Pull and pre-warm your local model **outside** the graded CLI (so zero untraced calls happen):
   ```powershell
   ollama pull qwen2.5:3b
   Invoke-RestMethod -Uri "http://localhost:11434/api/chat" -Method Post -ContentType "application/json" -Body '{"model":"qwen2.5:3b","messages":[],"keep_alive":"45m"}'
   ```
4. Verify local server health (generates **0 tokens**):
   ```powershell
   python llm.py
   ```

---

## 2. The One Command (CLI — Official Judging Flow)

> **Housekeeping before an official test run:** delete `.state/` and `out/` (`Remove-Item -Recurse -Force .state, out -ErrorAction SilentlyContinue`) and confirm `git status` is clean.

```powershell
# Initial message pack (auto-detected as NEW PACK; archives any prior state)
python main.py data/sample_pack.txt

# Follow-up messages (same command, no flags — auto-detected as UPDATE)
python main.py tests/fixtures/practice_change.txt
python main.py tests/fixtures/practice_wrong.txt
```
- **Prediction slip ("Which areas will make model calls?"):** Always **`reading`** (`1` call). All six planning areas (`shelter`, `food`, `transport`, `medical`, `budget`, `shifts`) are pure Python (`0` model calls).
- **Saved outputs:** `out/final_plan.json`, `out/full_trace.txt`, and `out/report.html`.

---

## 3. Local Web UI & Render Deployment

### Run Web UI Locally
```powershell
python server.py
```
Open **http://localhost:8000** — includes the Landing Page (0-token model status check, *Load message pack*, *Use sample pack*), 9-tab Operations Display (*Overview, Shelter, Food, Transport, Medical, Shifts, Budget, Messages, Trace*), *"Why?"* provenance popovers, *Add new message* drawer with diff chips, and *Download plan and trace*.

### Deploy on Render (Docker)
1. Push repository to GitHub; in Render click **New + → Blueprint** (uses `render.yaml`) or **Web Service** (`Docker` runtime).
2. Add environment variable `LLM_API_KEY` (or `GROQ_API_KEY`) in Render Dashboard.
3. Render checks `/api/health` and serves the full interactive planner on port `8000`.

---

## 4. Model Chain & Environment Configuration (`.env`)
| Variable | Default | Purpose |
|---|---|---|
| `MODEL_CHAIN` | `ollama:qwen2.5:3b,openai_compat:openai/gpt-oss-20b` | Ordered `T1 -> T4` fallback tiers (`ollama` local first, OpenAI-compatible fallback) |
| `ALLOW_CLOUD_FALLBACK` | `1` | Set `0` for strict offline / bonus-safe local-only mode (blocks all non-local URLs) |
| `SMALL_MODEL_LIST` | *(empty)* | Comma-separated organizer-approved small API models (`ollama` local is always bonus-eligible) |
| `OLLAMA_HOST` | `http://localhost:11434` | Local Ollama endpoint |
| `LOCAL_NUM_CTX` | `2560` | Explicit context size (truncation auto-detected) |
| `LOCAL_KEEP_ALIVE` | `30m` | Keeps local model warm in RAM between updates |

See `docs/ARCHITECTURE.md`, `docs/MODEL_CHOICES.md`, `docs/DECISIONS.md`, `docs/JUDGE_QA.md`, and `docs/DEMO_SCRIPT.md`.
