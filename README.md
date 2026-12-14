# Daily Brew — Tech Intern Take-Home Assignment (Part B + Part C)

This repository implements:
- **Part B (Mandatory):** Cost and latency optimization of Daily Brew's **Brew Buddy** AI assistant, benchmarked honestly against the starter `baseline.py`.
- **Part C:** Internal **"Where is my order?"** support dashboard backed by ~1,000 synthetic orders (`orders.csv`), `tickets.csv`, SQLite indexes, and a Flask web UI.

---

## Run Everything in Under 5 Minutes

### 1. Install Dependencies
Requires **Python 3.11+**:
```powershell
pip install -r requirements.txt
```

### 2. Run Part C ("Where is my order?" Support Tool)
```powershell
# Data is pre-generated in part_c/data/, or regenerate anytime:
python part_c/generate_data.py

# Start the web dashboard (auto-creates indexed SQLite DB part_c/support.db):
python -m part_c.app
```
Open **http://127.0.0.1:5000** in your browser.

Run automated Part C tests:
```powershell
python -m unittest part_c/test_app.py -v
```

### 3. Run Part B ("Brew Buddy" Benchmark)
1. Copy `.env.example` to `.env` and add your API key (`groq`, `gemini`, or `openai`):
   ```env
   LLM_PROVIDER=groq
   GROQ_API_KEY=your_key_here
   ```
2. Run both versions and print the comparison table:
   ```powershell
   python baseline.py
   python optimized.py
   python eval/compare.py
   ```

---

## Part B: Results & Cost Comparison

Measured live on all **15 questions** in `eval/questions.txt` using **Groq** (`openai/gpt-oss-120b` for Baseline; `openai/gpt-oss-20b` + retrieval + deterministic rule short-circuit for Mine, cold-cache benchmark):

| Version | Avg input tokens | Avg output tokens | Est. cost per 1,000 questions (₹) | Avg latency (s) | Good answers (out of 15) |
|---|---:|---:|---:|---:|---:|
| Baseline (`openai/gpt-oss-120b`, full KB) | 1161.0 | 171.1 | ₹23.53 | 2.36 | 14 / 15 |
| Mine (`optimized.py`: rule-skip + top-3 TF-IDF + `gpt-oss-20b`) | 279.6 | 120.1 | ₹4.84 | 0.79 | 14 / 15 |

> **Result:** **79.4% cost reduction** (nearly 5× cheaper), **75.9% fewer input tokens**, **3.0× faster latency**, and equal answer quality (`14/15` vs `14/15`—see [eval/scoring.md](eval/scoring.md) for the exact per-question breakdown, including Baseline's hallucinated app UI on Q8 and Mine's omitted temperature detail on Q7).

### Cost Formula Used
Using Groq public list prices (converted at `1 USD = ₹85`):
- `openai/gpt-oss-120b`: `$0.15 / 1M` input tokens, `$0.60 / 1M` output tokens
- `openai/gpt-oss-20b`: `$0.075 / 1M` input tokens, `$0.30 / 1M` output tokens

```text
cost_per_call_inr = ((input_tokens * input_usd_per_1M + output_tokens * output_usd_per_1M) / 1,000,000) * 85
est_cost_per_1000_inr = mean(cost_per_call_inr across 15 questions) * 1000
```

### Why These Optimizations Were Chosen
1. **Deterministic Order-Status Rule (`0` tokens, `0.00s`):** Pure *"where is my order"* queries (without cancellation/damage keywords) return the policy SLA + support handoff immediately without calling an LLM.
2. **Top-3 TF-IDF Retrieval + Hinglish Expansion:** Instead of sending all 18 KB entries (~1,161 tokens) on every call, `KBRetriever` expands common Hinglish terms (`kitne din`, `abhi`, `ghante`, `ubal`) and sends only the top 3 KB entries (~315 tokens).
3. **Model Routing:** Clear matches and zero-match off-topic queries (`score == 0.0`) use `openai/gpt-oss-20b` (`FAST_MODEL`), reserving the `120B` model only for low-confidence partial matches.
4. **Normalized Response Cache:** `brew_buddy_cache.json` caches repeated/near-identical questions at `0` tokens (disabled during benchmark with `use_cache=False` so numbers reflect cold-cache performance).

### Part B Bonus: Supporting a Second Country (Dubai / UAE) Without Copy-Pasting
Instead of duplicating scripts or prompts for Dubai, country-specific rules live in [`config/countries.json`](config/countries.json):
- Keep shared core KB entries (brewing, safety, caffeine) in `/kb/shared/`.
- Store country overrides (AED pricing, same-day/1–3 day UAE delivery SLAs, Arabic/English support channels) in `/kb/regions/<country_code>/`.
- At runtime, pass `country_code` (`IN` or `AE`): the loader merges `shared + regions[country_code]`, injects `currency_symbol`, `shipping_sla`, and allowed `languages` into a single parameterized `SYSTEM_PROMPT`, and enables Arabic query normalization/retrieval alongside English.

---

## Part C: "Where Is My Order?" Support Tool

- **Data:** `part_c/generate_data.py` preserves the 4 sample orders and 2 sample tickets verbatim and expands `part_c/data/orders.csv` to **1,000 rows** (and `tickets.csv` to **37 tickets**).
- **Features:**
  1. **Search:** Look up by `customer_phone`, `order_id`, or `awb` — resolves the customer and displays **all** of their orders, newest first.
  2. **Recent Orders Tabs:** Switch between `Latest 10`, `Today`, `Yesterday`, `Last 10 Days`, and `Last Month` backed by `idx_orders_created_at` and `/api/orders`.
  3. **Problem-Aware Suggested Reply + AI Rewrite:** Auto-drafts zero-LLM replies based on both issue intent (`leaked/damaged`, `wrong/missing`, `cancel/refund`, `delayed`) and order status (`packed`, `shipped`, `delivered`, `returned`), with one-click tone rewriting via `POST /api/tickets/<id>/rewrite`. Sending closes the ticket in SQLite.
  4. **Flags & Needs Attention:** Highlights orders `shipped > 7 days ago and still not delivered` (with linked open ticket info) and customers with `> 1 open ticket`.

### Scaling Question: What If We Had 1 Lakh (100,000) Orders?
Yes, our search would **still be fast (< 1–2 ms per lookup)** because `part_c/db.py` stores orders in **SQLite** with **B-tree indexes** instead of scanning CSV files linearly in Python:
- `order_id` (`PRIMARY KEY` auto-index): $O(\log N)$ lookup (~17 comparisons for 100,000 rows).
- `idx_orders_awb ON orders(awb)`: $O(\log N)$ lookup by AWB.
- `idx_orders_phone_created ON orders(customer_phone, created_at DESC)`: composite covering index that finds all orders for a customer and returns them pre-sorted newest-first without an extra sort step.
- Verified with `EXPLAIN QUERY PLAN`: all three queries report `SEARCH orders USING INDEX ...` (no `SCAN orders`), and avoiding `UPPER(column)` in SQL keeps the indexes active.

---

## What I'd Do Next With Another Week
1. **Live Courier & Order API Integration:** Replace static CSV snapshots with webhook updates from Delhivery/BlueDart and let Brew Buddy look up real-time order status by order ID before escalating to human support.
2. **Semantic + Hybrid Retrieval:** Upgrade TF-IDF + Hinglish dictionary to hybrid BM25 + lightweight multilingual embeddings (handling deeper Hindi/Hinglish/Arabic phrasing and typos).
3. **LLM-as-Judge CI Check & Prompt Versioning:** Run an automated regression check in CI whenever `/kb` entries or prompts change so cost reductions never silently break medical or refund guardrails.
4. **Support Auth & Audit Trail:** Add agent authentication, internal ticket notes, and bulk SLA-escalation exports in Part C.
