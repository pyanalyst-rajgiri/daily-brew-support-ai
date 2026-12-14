# AGENTS.md — Project Instructions for AI Coding Tools

## Project Overview
This repository is a take-home assignment for **Daily Brew** (fictional D2C coffee brand):
- **Part B (`/part_b` or root KB/evals + scripts):** Optimize the "Brew Buddy" AI customer assistant to lower cost without losing answer quality, measured against `baseline.py`.
- **Part C (`/part_c`):** Internal "Where is my order?" support tool backed by ~1,000 synthetic orders (`orders.csv`), `tickets.csv`, SQLite indexes, and a Flask web UI.

## Repository Structure
- `AGENTS.md` — Instructions & constraints for AI assistants.
- `AI_NOTES.md` — Documented AI mistakes caught/fixed + human design overrides.
- `README.md` — < 5 min setup guide, Part B benchmark table, Part C scaling explanation, and next-week roadmap.
- `/ai-logs` — Raw exported AI session transcripts.
- `/kb` — Daily Brew knowledge base files (one topic/entry or structured `.txt`/`.yaml`-style entries loaded by `baseline.py`).
- `/eval` — `questions.txt` (15 test questions) and `expected.md` (1-line acceptance criteria per question).
- `baseline.py` — Starter naive implementation (DO NOT modify its core naive behavior; only implement `call_llm`).
- `optimized.py` — Improved Brew Buddy implementation (retrieval + deterministic order/off-topic routing + caching).
- `/part_c` — Support team tool (`generate_data.py`, `db.py`, `app.py`, `templates/index.html`, `data/orders.csv`, `data/tickets.csv`, `test_app.py`).

## Coding Conventions
- Language: **Python 3.11+**.
- Keep dependencies minimal (`requests`, `python-dotenv`, `Flask`, `scikit-learn` or pure Python).
- Never hardcode secrets or API keys. Read all secrets from `.env` via `python-dotenv`.
- Keep functions small, readable, and well-commented on *why* decisions are made (the author must explain and extend all code live).
- Preserve all sample data rows from the assignment specification exactly as given.

## How to Run
- Part B baseline: `python baseline.py`
- Part B optimized: `python optimized.py`
- Part C generate data + init DB + run web app:
  ```bash
  python part_c/generate_data.py
  python part_c/app.py
  ```

## What NOT to Do
- **DO NOT** commit `.env`, API keys, or real credentials.
- **DO NOT** fabricate benchmark token counts, latencies, or accuracy scores—all metrics must come from actual script runs.
- **DO NOT** overwrite or alter `baseline.py`'s naive full-KB prompt strategy when optimizing; compare `optimized.py` fairly against `baseline.py`.
- **DO NOT** invent medical claims in Brew Buddy answers; always direct medical/pregnancy/heart/medication queries to a doctor.
