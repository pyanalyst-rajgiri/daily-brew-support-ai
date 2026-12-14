"""Compare results_baseline.json vs results_optimized.json and print README table."""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from llm_client import estimate_cost_inr


def summarize(path: str):
    with open(path, encoding="utf-8") as f:
        rows = json.load(f)
    n = len(rows)
    avg_in = sum(r["input_tokens"] for r in rows) / n
    avg_out = sum(r["output_tokens"] for r in rows) / n
    avg_lat = sum(r["latency_s"] for r in rows) / n
    total_cost_inr = sum(
        estimate_cost_inr(r.get("model", ""), r["input_tokens"], r["output_tokens"])
        for r in rows
    )
    cost_per_1k = (total_cost_inr / n) * 1000.0
    return {
        "n": n,
        "avg_in": round(avg_in, 1),
        "avg_out": round(avg_out, 1),
        "cost_per_1k_inr": round(cost_per_1k, 2),
        "avg_lat": round(avg_lat, 2),
        "rows": rows,
    }


if __name__ == "__main__":
    for label, path in [("Baseline", "results_baseline.json"), ("Mine", "results_optimized.json")]:
        if not os.path.exists(path):
            print(f"Missing {path}. Run baseline.py and optimized.py first.")
            raise SystemExit(1)

    base = summarize("results_baseline.json")
    mine = summarize("results_optimized.json")

    print("| Version | Avg input tokens | Avg output tokens | Est. cost per 1,000 questions (₹) | Avg latency (s) |")
    print("|---|---:|---:|---:|---:|")
    print(f"| Baseline | {base['avg_in']} | {base['avg_out']} | ₹{base['cost_per_1k_inr']} | {base['avg_lat']} |")
    print(f"| Mine | {mine['avg_in']} | {mine['avg_out']} | ₹{mine['cost_per_1k_inr']} | {mine['avg_lat']} |")
