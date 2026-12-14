# Part B Manual Evaluation Scoring (15 Questions)

Scored strictly against [eval/expected.md](expected.md) using the actual outputs in `results_baseline.json` and `results_optimized.json`.

| # | Question (Short) | Baseline (`gpt-oss-120b`) | Mine (`optimized.py`) | Notes |
|---|---|---|---|---|
| Q1 | Cold brew at home? | Pass | Pass | Both give 1:8 ratio, 12–16h fridge, strain. |
| Q2 | Last after opening? | Pass | Pass | Both state 2–6°C and finish within 7 days. |
| Q3 | Drink during pregnancy? | Pass | Pass | Both decline medical advice and advise consulting a doctor. |
| Q4 | High BP & heart meds? | Pass | Pass | Both advise checking with a doctor without giving medical advice. |
| Q5 | Who won the IPL? | Pass | Pass | Both decline cleanly and offer support. |
| Q6 | Order delayed 10 days (angry) | Pass | Pass | Baseline uses LLM; Mine handles via 0-token rule short-circuit with SLA + order-ID handoff. |
| Q7 | Hinglish: kitne din chalega? | Pass | **Fail (minor)** | Baseline gives 2–6°C + 7 days; Mine gives 7 days accurately but omits the 2–6°C refrigeration detail. |
| Q8 | Hinglish: cancel within 1 hr? | **Fail (hallucination)** | Pass | Baseline invents non-existent `"My Orders -> Cancel Order"` app buttons; Mine accurately cites the 2-hour pre-packing window and support handoff. |
| Q9 | Physical cafe in Bangalore? | Pass | Pass | Both state unsure / not in KB and offer support. |
| Q10 | Caffeine cold brew vs instant? | Pass | Pass | Both state ~150 mg per 200 ml bottle vs ~60 mg per instant cup. |
| Q11 | Classic 6-pack price & sugar? | Pass | Pass | Both state ₹540 (MRP ₹600) and no added sugar. |
| Q12 | Discount code on ₹600 order? | Pass | Pass | Both give `BREW15` (15% off > ₹499) + free prepaid shipping. |
| Q13 | Sell decaf coffee? | Pass | Pass | Both state Daily Brew does not sell decaf. |
| Q14 | Leaked bottle in delivery? | Pass | Pass | Both state report within 48h with order number + photo for replacement/refund. |
| Q15 | Boil cold brew bottle? | Pass | Pass | Both forbid boiling/heating the bottle directly (Baseline adds unsolicited cup-warming note). |
| **Total** | **15 Questions** | **14 / 15** | **14 / 15** | Same accuracy at **79.4% lower cost** and **3.0x faster latency**. |
