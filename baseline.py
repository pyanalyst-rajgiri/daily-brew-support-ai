# baseline.py: the naive version. Sends the WHOLE knowledge base every time.
import glob, time, json
from llm_client import call_provider, get_model


def load_kb():
    text = ""
    for path in sorted(glob.glob("kb/*")):
        text += open(path, encoding="utf-8").read() + "\n"
    return text


SYSTEM_PROMPT = """You are Brew Buddy, the friendly assistant for Daily Brew coffee.
Answer ONLY using the knowledge base below. If the answer is not in it, say you are not sure and offer to connect the customer to the support team.
Never give medical advice.

KNOWLEDGE BASE:
{kb}
"""


def call_llm(system, user):
    """Plug in your provider here (Claude, OpenAI, Gemini, Groq...).
    Must return: (answer_text, input_tokens, output_tokens).
    Most provider responses include token usage; use those numbers."""
    text, tok_in, tok_out, _ = call_provider(system, user, tier="baseline")
    return text, tok_in, tok_out


def answer(question):
    kb = load_kb()
    start = time.time()
    text, tok_in, tok_out = call_llm(SYSTEM_PROMPT.format(kb=kb), question)
    return {
        "question": question,
        "answer": text,
        "input_tokens": tok_in,
        "output_tokens": tok_out,
        "model": get_model("baseline"),
        "latency_s": round(time.time() - start, 2),
    }


if __name__ == "__main__":
    questions = [q.strip() for q in open("eval/questions.txt", encoding="utf-8") if q.strip()]
    results = []
    for idx, q in enumerate(questions):
        results.append(answer(q))
        # Pace requests outside answer() so Groq free-tier 8k TPM isn't exceeded
        # and per-question latency_s remains an honest unthrottled measurement.
        if idx < len(questions) - 1:
            time.sleep(9)
    with open("results_baseline.json", "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    print("done:", len(results), "questions")
