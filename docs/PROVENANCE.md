# Provenance

This repository was adapted from our team's earlier project in a non-destructive copy:

- **Source repository:** `https://github.com/Ahad-Khan25/MTM-TekKnights-AgenticPlanner`
- **Source local path (untouched, read-only):** `C:\Users\khana\OneDrive\Desktop\MTM-TekKnights`
- **Copied commit hash:** `08c1da207a137466774ffcfcf851560ad442af3d`
- **Initial base commit in this repo:** `08cbb83` (`Base: copied from event planner @08c1da207a137466774ffcfcf851560ad442af3d`)

## Adaptation Summary
1. Kept the architectural pattern: **1-call small-model language reader (`reading` tag) + deterministic Python fact resolver, dependency-driven pure-code area planners, independent multi-check validator, shadow-copy atomic rollback on invalid updates, exact provider-reported token trace, and zero-CDN static/HTTP UI + Docker/Render deployment**.
2. Extracted domain-agnostic infrastructure into `src/core/` (`llm.py`, `trace.py`, `state.py`, `extract_io.py`, `grounding.py`, `orchestrator.py`).
3. Replaced the entire domain layer with `src/relief/` (`schema.py`, `rules.py`, `reader.py`, `resolver.py`, `planner.py`, `validator.py`, `report.py`) for **5-day flood relief camp and supply distribution** across six areas (`shelter`, `food`, `transport`, `medical`, `budget`, `shifts`).
4. Replaced all UI templates in `web/` with a calm, self-contained Relief Operations Planner interface (zero external fonts/CDNs, inline SVG icons, provenance popovers).
5. Removed all legacy domain files and fixtures; verified via `tool/no_facts_check.py`.
