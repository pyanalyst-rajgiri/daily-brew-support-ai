# AI Session Log (Sanitized)

> Note: API keys and secrets have been redacted (`***REDACTED***`) per repository security guidelines.

## Session 1 (11 Dec 2026) — Setup, Part B Benchmark & Part C Core

1. **Initial Setup & Assignment Breakdown**
   - **Prompt:** Created project directory `V:\Gutbasket_Assignment`, reviewed the 7-page Daily Brew assignment PDF, and established an incremental plan covering Part B (mandatory) + Part C ("Where is my order?" support tool).
   - **Directives given (`AGENTS.md`):** Keep Python 3.11+ dependencies minimal, preserve exact sample rows, never commit `.env` or API keys, keep `baseline.py` naive for honest comparison, and never fabricate metrics.

2. **Part B Knowledge Base, Eval Set & Retrieval Verification**
   - **Action:** Created `kb/kb-001.txt`..`kb-018.txt` (5 given + 13 realistic Daily Brew entries) and `eval/questions.txt` + `eval/expected.md` (15 test cases including medical, off-topic IPL, angry customer, 2 Hinglish, and unanswerable).
   - **Verification & Bug Catch #1:** Ran offline retrieval test across all 15 questions before calling any LLM API. Caught that default TF-IDF stop words caused `"Daily Brew cold brew"` to outscore `"pregnancy"` in Q3, pushing `kb-003` (health-safety) out of top-3. Fixed by adding generic brand terms to `KB_STOP_WORDS`.
   - **Human Override:** Changed router so `best_score == 0.0` (zero KB overlap) uses `FAST_MODEL` instead of escalating to `SMART_MODEL`.

3. **Part C Data Generation, SQLite Backend & Initial Web UI**
   - **Action:** Built `part_c/generate_data.py` (1,000 orders + tickets preserving sample rows), `part_c/db.py` (SQLite + B-tree indexes), `part_c/app.py` (Flask), `part_c/templates/index.html`, and `part_c/test_app.py`.
   - **Verification & Bug Catch #2:** Checked `EXPLAIN QUERY PLAN` for 1-lakh order scaling; caught that `UPPER(order_id)` / `UPPER(awb)` defeated SQLite B-tree indexes. Rewrote query predicates to normalize in Python and query `order_id = ?` and `awb = ?` directly, confirming `SEARCH orders USING INDEX ...`.

4. **Part B Live Benchmarking (Groq)**
   - **Setup:** Configured `.env` with `LLM_PROVIDER=groq` and `GROQ_API_KEY=***REDACTED***`.
   - **Bug Catch #3:** First benchmark failed with `HTTP 404` on deprecated Llama model IDs, `baseline.py` starter code lacked `encoding="utf-8"` for Windows `₹` output, and `baseline.py` hit Groq's `8,000 TPM` rate limit (`HTTP 429`) due to sending the full KB every call.
   - **Fix & Final Run:** Verified active models via `/openai/v1/models` (`openai/gpt-oss-120b`, `openai/gpt-oss-20b`), increased `max_tokens` to `800`, added 429 backoff in `llm_client.py`, and paced `baseline.py` outside `answer()` so `latency_s` stays accurate.
   - **Measured Results:**
     - Baseline (`openai/gpt-oss-120b`): `1161.0` avg in, `171.1` avg out, `₹23.53` / 1k, `2.36s` avg latency, `14/15` good.
     - Mine (`optimized.py`): `279.6` avg in, `120.1` avg out, `₹4.84` / 1k, `0.79s` avg latency, `14/15` good.

## Session 2 (14 Dec 2026) — Part C UI Polish, Timeframe Tabs & AI Reply Composer

5. **Dashboard Redesign & Jinja `dict.items` Fix**
   - **Prompt:** Redesign `part_c/templates/index.html` into a production-grade 2-column internal support workspace and fix `order.items` rendering `<built-in method items ...>`.
   - **Fix:** Replaced `o.items` / `t.latest_order.items` with `o['items']` / `t.latest_order['items']`, redesigned layout (`#F8F7F4` canvas, espresso accents, compact clickable KPIs, formatted dates/INR, copyable Order IDs/AWBs).

6. **Synthetic Data & Enriched "Needs Attention" Sidebar**
   - **Prompt:** Update `part_c/generate_data.py` so 2–3 customers have 2 open tickets each while preserving the 4 sample orders and 2 sample tickets verbatim; enrich sidebar rows with customer name, ticket IDs, and formatted raised timestamps.
   - **Fix:** Updated `generate_data.py` (3 customers with 2 open tickets each; `37` total tickets) and enriched `get_flagged_summary()` in `part_c/db.py` using indexed lookups (`idx_tickets_status_phone`, `idx_orders_phone_created`, `idx_orders_status_created`).

7. **Recent Orders Timeframe Tabs & `idx_orders_created_at`**
   - **Prompt:** Add a "Recent Orders" section with 5 tabs (`Latest 10`, `Today`, `Yesterday`, `Last 10 Days`, `Last Month`), indexed ISO range queries, and `/api/orders`.
   - **Fix:** Added `idx_orders_created_at ON orders(created_at DESC)`, `get_orders_by_timeframe()` in `part_c/db.py`, `/api/orders` in `part_c/app.py`, and anchored `generate_data.py` to current local time so Today/Yesterday tabs are populated. Verified `EXPLAIN QUERY PLAN` uses `idx_orders_created_at` (including covering index for counts).

8. **Problem-Aware Auto-Drafts & One-Click AI Rewrite**
   - **Prompt:** Upgrade `build_suggested_reply` to inspect ticket issue type (`leaked/damaged`, `wrong/missing`, `cancel/refund`, `delayed`) + order status with 0 LLM calls, and add `POST /api/tickets/<ticket_id>/rewrite` reusing `call_provider(..., tier="fast")` with graceful fallback.
   - **Verification:** Added tests in `part_c/test_app.py`; all 7 unit/integration tests passed (`Ran 7 tests in 0.415s OK`).
