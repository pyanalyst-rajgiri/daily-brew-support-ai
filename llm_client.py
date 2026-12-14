"""Shared LLM provider client and pricing helpers for Part B.

Supports Gemini, Groq, and OpenAI via direct HTTPS requests so there are no
heavy SDK dependencies and token usage is read straight from provider responses.
"""

import os
import time
import requests
from dotenv import load_dotenv

load_dotenv()

DEFAULT_MODELS = {
    "gemini": {
        "baseline": "gemini-2.5-pro",
        "smart": "gemini-2.5-pro",
        "fast": "gemini-2.5-flash",
    },
    "groq": {
        "baseline": "openai/gpt-oss-120b",
        "smart": "openai/gpt-oss-120b",
        "fast": "openai/gpt-oss-20b",
    },
    "openai": {
        "baseline": "gpt-4o",
        "smart": "gpt-4o",
        "fast": "gpt-4o-mini",
    },
}

# Approximate public list prices in USD per 1M tokens (converted at 1 USD = 85 INR).
# Used for transparent cost-per-1,000-questions estimation in README.md.
USD_TO_INR = 85.0
PRICING_USD_PER_1M = {
    "gemini-2.5-pro": {"input": 1.25, "output": 10.00},
    "gemini-2.5-flash": {"input": 0.15, "output": 0.60},
    "gemini-2.0-flash": {"input": 0.10, "output": 0.40},
    "llama-3.3-70b-versatile": {"input": 0.59, "output": 0.79},
    "llama-3.1-8b-instant": {"input": 0.05, "output": 0.08},
    "openai/gpt-oss-120b": {"input": 0.15, "output": 0.60},
    "openai/gpt-oss-20b": {"input": 0.075, "output": 0.30},
    "gpt-4o": {"input": 2.50, "output": 10.00},
    "gpt-4o-mini": {"input": 0.15, "output": 0.60},
}


def get_provider() -> str:
    provider = os.getenv("LLM_PROVIDER", "gemini").strip().lower()
    if provider not in DEFAULT_MODELS:
        raise ValueError(f"Unsupported LLM_PROVIDER: {provider}. Use gemini, groq, or openai.")
    return provider


def get_model(tier: str = "baseline") -> str:
    """Resolve model name from env override or provider defaults ('baseline', 'fast', 'smart')."""
    provider = get_provider()
    env_map = {
        "baseline": "BASELINE_MODEL",
        "fast": "FAST_MODEL",
        "smart": "SMART_MODEL",
    }
    override = os.getenv(env_map.get(tier, ""), "").strip()
    return override or DEFAULT_MODELS[provider][tier]


def estimate_cost_inr(model: str, input_tokens: int, output_tokens: int) -> float:
    """Return estimated INR cost for a single call given token counts."""
    rates = PRICING_USD_PER_1M.get(model, {"input": 0.15, "output": 0.60})
    usd = (input_tokens * rates["input"] + output_tokens * rates["output"]) / 1_000_000.0
    return usd * USD_TO_INR


def call_provider(system: str, user: str, tier: str = "baseline", model_override: str | None = None):
    """Call configured LLM provider and return (answer_text, input_tokens, output_tokens, model_used)."""
    provider = get_provider()
    model = model_override or get_model(tier)

    if provider == "gemini":
        return _call_gemini(system, user, model)
    if provider == "groq":
        return _call_openai_compatible(
            url="https://api.groq.com/openai/v1/chat/completions",
            api_key=os.getenv("GROQ_API_KEY", ""),
            key_name="GROQ_API_KEY",
            system=system,
            user=user,
            model=model,
        )
    return _call_openai_compatible(
        url="https://api.openai.com/v1/chat/completions",
        api_key=os.getenv("OPENAI_API_KEY", ""),
        key_name="OPENAI_API_KEY",
        system=system,
        user=user,
        model=model,
    )


def _call_gemini(system: str, user: str, model: str):
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or api_key.startswith("your_"):
        raise RuntimeError("Missing GEMINI_API_KEY in .env")

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload = {
        "system_instruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": user}]}],
        "generationConfig": {"temperature": 0.2, "maxOutputTokens": 300},
    }
    resp = requests.post(url, params={"key": api_key}, json=payload, timeout=45)
    resp.raise_for_status()
    data = resp.json()

    candidates = data.get("candidates", [])
    text = ""
    if candidates:
        parts = candidates[0].get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts).strip()

    usage = data.get("usageMetadata", {})
    tok_in = int(usage.get("promptTokenCount", 0))
    # Include thoughtsTokenCount if Gemini 2.5 bills reasoning tokens as output.
    tok_out = int(usage.get("candidatesTokenCount", 0)) + int(usage.get("thoughtsTokenCount", 0))
    return text, tok_in, tok_out, model


def _call_openai_compatible(url: str, api_key: str, key_name: str, system: str, user: str, model: str):
    api_key = api_key.strip()
    if not api_key or api_key.startswith("your_"):
        raise RuntimeError(f"Missing {key_name} in .env")

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "temperature": 0.2,
        "max_tokens": 800,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    }
    for attempt in range(4):
        resp = requests.post(url, headers=headers, json=payload, timeout=45)
        if resp.status_code == 429 and attempt < 3:
            raw_retry = (resp.headers.get("retry-after") or "").rstrip("sS ")
            try:
                wait_s = float(raw_retry) if raw_retry else (5.0 * (attempt + 1))
            except ValueError:
                wait_s = 5.0 * (attempt + 1)
            time.sleep(min(wait_s, 20.0))
            continue
        break
    if not resp.ok:
        raise RuntimeError(f"LLM API error {resp.status_code} ({model}): {resp.text[:300]}")
    data = resp.json()

    text = (data["choices"][0]["message"].get("content") or "").strip()
    usage = data.get("usage", {})
    tok_in = int(usage.get("prompt_tokens", 0))
    tok_out = int(usage.get("completion_tokens", 0))
    return text, tok_in, tok_out, model
