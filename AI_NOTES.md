# AI_NOTES.md — Mistakes Caught & Human Decisions

## 3 Places Where the AI Got Something Wrong or Sub-Optimal (and How I Caught & Fixed It)

### 1. TF-IDF Retrieval Missed the Health-Safety Entry (`kb-003`) on a Pregnancy Question
- **What went wrong:** In the first version of `KBRetriever` (`optimized.py`), using default English stop words caused generic brand/product words (`"Daily"`, `"Brew"`, `"cold"`, `"brew"`) to outweigh `"pregnancy"` in Q3 (*"Is it okay to drink Daily Brew cold brew during pregnancy?"*). As a result, `kb-006`, `kb-009`, and `kb-011` ranked top-3 and **`kb-003` (the health-safety / pregnancy rule) was completely left out** of the prompt!
- **How I caught it:** Before calling the paid LLM API, I ran a dry-run retrieval check printing the `(score, top_k_ids)` for all 15 questions in `eval/questions.txt` and saw `kb-003` missing from Q3.
- **How I fixed it:** Added domain-generic words (`"daily"`, `"brew"`, `"coffee"`, `"id"`, `"topic"`, `"text"`) to `KB_STOP_WORDS` in `optimized.py`. Re-running the retrieval check moved `kb-003` into top-2 for Q3 and #1 for Q4 (heart medication).

### 2. SQLite `UPPER(column)` Queries Bypassed B-Tree Indexes
- **What went wrong:** In `part_c/db.py`, the initial search query wrote:
  `WHERE UPPER(order_id) = ? OR UPPER(awb) = ?`
  Wrapping an indexed column inside a SQL function (`UPPER(...)`) prevents SQLite from using its B-tree index (`orders(order_id)` and `idx_orders_awb`), forcing a full table scan (`SCAN orders`)—which breaks performance at 1 lakh+ rows.
- **How I caught it:** While validating the Part C scaling question for 1 lakh orders, I inspected the query structure and checked SQLite's `EXPLAIN QUERY PLAN`.
- **How I fixed it:** Normalized the search input in Python (`q.upper()`) and split the lookup into direct indexed equality predicates (`WHERE order_id = ?` then `WHERE awb = ?`). Verified with `EXPLAIN QUERY PLAN` that all three lookups (`order_id`, `awb`, `customer_phone`) output `SEARCH orders USING INDEX ...`.

### 3. Outdated Groq Model IDs, Windows UTF-8 File Crash, and Free-Tier 8k TPM Rate-Limit Pollution
- **What went wrong:**
  1. `llm_client.py` initially defaulted to retired Groq model IDs (`llama-3.3-70b-versatile`, `llama-3.1-8b-instant`), causing `HTTP 404` on the first benchmark run.
  2. The assignment starter `baseline.py` used `open("results_baseline.json", "w")` without `encoding="utf-8"`, which fails on Windows (`cp1252`) when writing `₹` and `–`.
  3. On Groq's free tier (8,000 TPM limit), `baseline.py` hit `HTTP 429` after ~6 questions because sending the whole KB consumed ~1,363 tokens/query—and putting `time.sleep` retry logic inside `answer()` would have artificially inflated `latency_s`.
- **How I caught it:** Observed the 404/429 errors during live runs and queried `GET https://api.groq.com/openai/v1/models` to list active models.
- **How I fixed it:** Switched defaults to active models (`openai/gpt-oss-120b` baseline, `openai/gpt-oss-20b` fast) with verified Groq pricing, added `encoding="utf-8"` on JSON output, raised `max_tokens` to `800` so reasoning tokens don't truncate answers, and placed a 9-second inter-request pause in `baseline.py`'s `__main__` loop (outside `answer()`) so per-question `latency_s` remains an honest measurement of API response time.

---

## 1 Decision I Made Against the AI's Suggestion (and Why)

### Routing Zero-Match (`score == 0.0`) Queries to `FAST_MODEL` Instead of `SMART_MODEL`
- **What the AI suggested:** Initially, `optimized.py` routed any query with `best_score < 0.08` to `SMART_MODEL` (`openai/gpt-oss-120b`), assuming low retrieval similarity always meant a "hard" question.
- **Why I overruled it:** When `best_score == 0.0` (e.g., *"Who won the IPL?"* or *"Do you have a physical cafe in Bangalore?"*), there is zero keyword overlap with the entire knowledge base. Sending 3 irrelevant KB chunks to the most expensive `120B` model wastes tokens and money just to say *"I'm not sure."*
- **What I changed:** When `best_score == 0.0`, `KBRetriever.retrieve()` returns `(No matching knowledge base entries found.)` and `optimized.py` routes it to `FAST_MODEL` (`openai/gpt-oss-20b`), reserving `SMART_MODEL` strictly for ambiguous partial matches (`0.0 < best_score < 0.08`). This cut input tokens on off-topic/unanswerable questions from ~320 to ~155 tokens with 100% accurate refusals.
