"""optimized.py: Cheaper and faster Brew Buddy without sacrificing answer quality.

Optimizations combined:
1. Deterministic short-circuit (0 LLM tokens) for pure order-status / "where is my order" queries.
2. Top-K TF-IDF retrieval with lightweight Hinglish query expansion (sends top 3 KB entries instead of all 18).
3. Model routing: uses FAST_MODEL by default; escalates to SMART_MODEL only if retrieval confidence is very low.
4. Persistent JSON response cache for repeated or normalized near-identical questions.
"""

import glob
import json
import os
import re
import time
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from llm_client import call_provider, get_model

CACHE_PATH = "brew_buddy_cache.json"

# Exclude brand/generic words so high-signal terms like "pregnancy" or "leaked" aren't drowned out.
KB_STOP_WORDS = list(ENGLISH_STOP_WORDS | {"daily", "brew", "coffee", "id", "topic", "text"})

# Lightweight Hinglish -> English expansion terms so retrieval works on Romanized Hindi queries.
HINGLISH_SYNONYMS = {
    "kitne": "how many",
    "din": "days",
    "chalega": "last shelf life expiry",
    "karne": "after",
    "baad": "after",
    "bhai": "",
    "karna": "do",
    "abhi": "now recently",
    "ghante": "hours",
    "pehle": "ago before",
    "kiya": "placed",
    "kaise": "how",
    "karu": "do",
    "kahan": "where",
    "kab": "when",
    "aayega": "arrive delivery",
    "paise": "price cost",
    "rupay": "price rupees",
    "sasta": "discount offer",
    "garam": "hot boil",
    "ubal": "boil",
}

ORDER_STATUS_PATTERNS = [
    r"\bwhere is my order\b",
    r"\border hasn'?t arrived\b",
    r"\border not arrived\b",
    r"\border status\b",
    r"\btrack(ing)? (my )?order\b",
    r"\bmyl? order.*(late|delayed|stuck|pending|not delivered)\b",
    r"\bmera order\b",
]

# Avoid triggering order-status shortcut if the customer is actually asking about cancellation or damage.
ORDER_EXCEPTION_KEYWORDS = ("cancel", "refund", "damaged", "leaked", "leak", "wrong item", "address")

SYSTEM_PROMPT = """You are Brew Buddy for Daily Brew coffee.
Answer concisely using ONLY the retrieved KB entries below.
If the KB doesn't contain the answer, say you aren't sure and offer to connect to support.
Never give medical advice; advise consulting a doctor for pregnancy, heart conditions, or medication.

RETRIEVED KB:
{kb}
"""


def load_kb_entries():
    entries = []
    for path in sorted(glob.glob("kb/*.txt")):
        with open(path, encoding="utf-8") as f:
            raw = f.read().strip()
        entries.append({"path": path, "raw": raw})
    return entries


def expand_query(question: str) -> str:
    tokens = re.findall(r"[a-z0-9]+", question.lower())
    extra = [HINGLISH_SYNONYMS[t] for t in tokens if t in HINGLISH_SYNONYMS and HINGLISH_SYNONYMS[t]]
    return question + (" " + " ".join(extra) if extra else "")


class KBRetriever:
    def __init__(self, entries):
        self.entries = entries
        corpus = [e["raw"] for e in entries]
        self.vectorizer = TfidfVectorizer(ngram_range=(1, 2), stop_words=KB_STOP_WORDS)
        self.matrix = self.vectorizer.fit_transform(corpus)

    def retrieve(self, question: str, top_k: int = 3):
        expanded = expand_query(question)
        q_vec = self.vectorizer.transform([expanded])
        sims = cosine_similarity(q_vec, self.matrix).flatten()
        ranked_idx = list(sims.argsort()[::-1][:top_k])
        best_score = float(sims[ranked_idx[0]]) if ranked_idx else 0.0
        if best_score == 0.0:
            return "(No matching knowledge base entries found.)", 0.0
        selected = [self.entries[i]["raw"] for i in ranked_idx]
        return "\n".join(selected), best_score


def is_order_status_query(question: str) -> bool:
    q = question.lower()
    if any(exc in q for exc in ORDER_EXCEPTION_KEYWORDS):
        return False
    return any(re.search(pat, q) for pat in ORDER_STATUS_PATTERNS)


def normalize_cache_key(question: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", question.lower()).strip()


def load_cache() -> dict:
    if os.path.exists(CACHE_PATH):
        with open(CACHE_PATH, encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_cache(cache: dict) -> None:
    with open(CACHE_PATH, "w", encoding="utf-8") as f:
        json.dump(cache, f, indent=2, ensure_ascii=False)


def answer(question: str, retriever: KBRetriever, cache: dict | None = None, use_cache: bool = True):
    start = time.time()

    if is_order_status_query(question):
        fixed_reply = (
            "I'm sorry for the delay! Daily Brew orders ship in 1–2 business days and delivery "
            "usually takes 3–7 business days depending on your pin code. Please share your order "
            "number so I can connect you to our support team right away."
        )
        return {
            "question": question,
            "answer": fixed_reply,
            "input_tokens": 0,
            "output_tokens": 0,
            "model": "rule-skip-llm",
            "route": "order-status-rule",
            "latency_s": round(time.time() - start, 4),
        }

    key = normalize_cache_key(question)
    if use_cache and cache is not None and key in cache:
        cached = cache[key]
        return {
            "question": question,
            "answer": cached["answer"],
            "input_tokens": 0,
            "output_tokens": 0,
            "model": f"cache({cached['model']})",
            "route": "cache-hit",
            "latency_s": round(time.time() - start, 4),
        }

    kb_slice, best_score = retriever.retrieve(question, top_k=3)
    # Route to small fast model for clear matches and zero-match off-topic/unanswerable queries;
    # escalate to smart model only for low-confidence ambiguous matches.
    tier = "smart" if (0.0 < best_score < 0.08) else "fast"
    text, tok_in, tok_out, model_used = call_provider(
        SYSTEM_PROMPT.format(kb=kb_slice), question, tier=tier
    )

    if use_cache and cache is not None:
        cache[key] = {"answer": text, "model": model_used}

    return {
        "question": question,
        "answer": text,
        "input_tokens": tok_in,
        "output_tokens": tok_out,
        "model": model_used,
        "route": f"retrieval-{tier} (sim={best_score:.2f})",
        "latency_s": round(time.time() - start, 2),
    }


if __name__ == "__main__":
    entries = load_kb_entries()
    retriever = KBRetriever(entries)
    cache = load_cache()
    questions = [q.strip() for q in open("eval/questions.txt", encoding="utf-8") if q.strip()]
    results = [answer(q, retriever, cache=cache, use_cache=False) for q in questions]
    save_cache(cache)
    with open("results_optimized.json", "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    print("done:", len(results), "questions (cold-cache benchmark)")
