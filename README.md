# ReliefOps — Bilingual Emergency Logistics & Deterministic Constraint Engine

> High-reliability operations planner that parses unstructured English, Urdu, and Roman Urdu field dispatches in **one small-model call** and computes a verified **5-day, 6-sector relief plan** in **100% deterministic Python** behind a shadow-copy conflict guard.

---

## Problem & Core Design Principle

During emergency supply-chain operations, field updates arrive as noisy bilingual messages (WhatsApp notices, emails, district bulletins) containing contradictory numbers, over-allocated budgets, or impossible transport schedules. Asking an LLM to directly compute schedules and budgets leads to silent arithmetic hallucinations.

**ReliefOps** enforces a strict architectural split:
1. **1 Small LLM Call (`llm.py`) — Language Reading Only:** Normalizes unstructured English / Roman Urdu / Urdu text into typed candidate state deltas (`<2s` cloud small-model path with `250ms` local Ollama socket probe).
2. **0 LLM Calls — Deterministic Solver & Shadow-Copy Guard:** Every update is applied to an isolated **shadow copy** of operational state and checked against **five deterministic domain invariants (`C1`–`C5`)** across `shelter`, `food`, `transport`, `medical`, `budget`, and `volunteer shifts`. Any rule violation rejects the mutation cleanly and reports the exact constraint and numbers broken.

---

## Architecture

```mermaid
flowchart LR
    Stream(["Bilingual Field Dispatches<br/>EN · Roman Urdu · Urdu"]) --> Reader["Single Small-Model Pass<br/>(Ollama / Cloud API < 2s)"]
    Reader --> Shadow["Shadow-Copy State<br/>Sandbox"]
    Shadow --> Guard{"Deterministic C1–C5<br/>Invariant Verifier"}
    Guard -->|"Violation"| Reject(["Rejected Update + Exact<br/>Rule & Numeric Diff"])
    Guard -->|"All 5 Pass"| Solver["Zero-LLM 6-Sector<br/>5-Day Solver"]
    Solver --> Out(["Trilingual Workspace UI<br/>+ Verified PDF Plan"])
```

---

## Key Engineering Highlights

- **Zero-Hallucination Arithmetic:** 100% of pool accounting, vehicle routing, volunteer shift balancing, and budget reconciliation runs in pure Python.
- **Sub-2-Second Responsiveness:** Fast 250 ms local Ollama socket detection with automatic cloud small-model fallback keeps end-to-end extraction + solving under 2 seconds.
- **Trilingual UI & Verified PDF Export:** Responsive workspace supporting English, Urdu, and Roman Urdu toggles plus deterministic PDF operational plan export.

---

## Quickstart

```bash
git clone https://github.com/Ahad-Khan25/DisasterManagement-TekKnights-Combits.git
cd DisasterManagement-TekKnights-Combits
python -m venv .venv
# Windows: .venv\Scripts\activate   |   Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env

python main.py
```

### Run Automated Tests

```bash
pytest -q
```

## License

Released under the [MIT License](./LICENSE).
