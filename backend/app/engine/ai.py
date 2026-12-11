"""AI provider wrapper that always returns parsed JSON (or None).

Claude (ANTHROPIC_API_KEY) is used when set, otherwise OpenRouter (OPENROUTER_API_KEY),
whose free models need no payment. Without either key the rule-based fallback runs.
"""
import base64
import json
import logging
import re

import httpx

from ..config import (ANTHROPIC_API_KEY, CLAUDE_MODEL, GROQ_API_KEY, GROQ_MODELS, OPENROUTER_API_KEY,
                      OPENROUTER_MODELS)

log = logging.getLogger("ai")
_client = None
last_error = ""


def enabled() -> bool:
    return bool(ANTHROPIC_API_KEY or OPENROUTER_API_KEY or GROQ_API_KEY)


def provider() -> str:
    if ANTHROPIC_API_KEY:
        return f"Claude ({CLAUDE_MODEL})"
    names = [n for n, k in (("OpenRouter", OPENROUTER_API_KEY), ("Groq", GROQ_API_KEY)) if k]
    if names:
        return " + ".join(names) + f" ({(OPENROUTER_MODELS if OPENROUTER_API_KEY else GROQ_MODELS)[0]})"
    return "Built-in rules"


# provider -> time until which it is skipped (daily free limit hit)
_cooldown: dict[str, float] = {}


def extract_json(text: str):
    """Pull the first JSON object out of a model reply (handles ```json fences and <think> blocks)."""
    if not text:
        return None
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    if m:
        try:
            return json.loads(m.group(1))
        except (json.JSONDecodeError, ValueError):
            pass
    start = text.find("{")
    while start != -1:   # try each "{" until one parses (reasoning text may contain braces)
        depth = 0
        for i in range(start, len(text)):
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(text[start:i + 1])
                    except (json.JSONDecodeError, ValueError):
                        break
        start = text.find("{", start + 1)
    return None


def image_block(jpeg_bytes: bytes) -> dict:
    return {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                        "data": base64.b64encode(jpeg_bytes).decode()}}


def _anthropic(system: str, content: list, max_tokens: int):
    global _client
    if _client is None:
        import anthropic
        _client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY, max_retries=2, timeout=60)
    msg = _client.messages.create(model=CLAUDE_MODEL, max_tokens=max_tokens, system=system,
                                  messages=[{"role": "user", "content": content}])
    return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")


def _openai_compatible(name: str, url: str, key: str, models: list[str], system: str, content: list,
                       max_tokens: int, vision: bool):
    """Call an OpenAI-compatible chat API, trying each model. Returns (text, out_of_quota)."""
    global last_error
    parts = []
    for b in content:
        if b["type"] == "text":
            parts.append({"type": "text", "text": b["text"]})
        elif b["type"] == "image":
            parts.append({"type": "image_url", "image_url": {
                "url": f"data:{b['source']['media_type']};base64,{b['source']['data']}"}})
    if not vision:
        parts = [p for p in parts if p["type"] == "text"]
    has_image = any(p["type"] == "image_url" for p in parts)
    quota_hits = 0
    for model in models:
        body = {"model": model, "max_tokens": max_tokens, "temperature": 0,
                "messages": [{"role": "system", "content": system},
                             {"role": "user", "content": parts if has_image else
                              "\n\n".join(p["text"] for p in parts)}]}
        try:
            r = httpx.post(url, json=body, timeout=55,
                           headers={"Authorization": f"Bearer {key}",
                                    "HTTP-Referer": "https://github.com/ahmedaley07/AI-Test-Runner",
                                    "X-Title": "AI Test Runner"})
        except httpx.HTTPError as e:
            last_error = f"{model}: {e}"
            continue
        if r.status_code != 200:
            last_error = f"{name} {model}: HTTP {r.status_code} {r.text[:200]}"
            log.warning("%s", last_error)
            if r.status_code in (401, 402, 403):   # bad key / no credit: other models won't help
                return None, True
            if r.status_code == 429:
                quota_hits += 1
                if name == "OpenRouter" and ("per-day" in r.text or "free-models-per-day" in r.text):
                    return None, True   # the daily free limit is account-wide
            continue
        msg = (r.json().get("choices") or [{}])[0].get("message", {})
        text = msg.get("content") or ""
        if isinstance(text, list):
            text = "".join(p.get("text", "") for p in text if isinstance(p, dict))
        if extract_json(text) is not None:
            return text, False
        last_error = f"{name} {model}: reply was not JSON"
    return None, quota_hits == len(models)


def ask_json(system: str, content, max_tokens: int = 1500):
    """Send one message and return the parsed JSON reply, or None on any failure."""
    if not enabled():
        return None
    if isinstance(content, str):
        content = [{"type": "text", "text": content}]
    try:
        if ANTHROPIC_API_KEY:
            text = _anthropic(system, content, max_tokens)
        else:
            import time
            text = None
            chain = [("OpenRouter", "https://openrouter.ai/api/v1/chat/completions", OPENROUTER_API_KEY,
                      OPENROUTER_MODELS, True),
                     ("Groq", "https://api.groq.com/openai/v1/chat/completions", GROQ_API_KEY, GROQ_MODELS, False)]
            for name, url, key, models, vision in chain:
                if not key or _cooldown.get(name, 0) > time.time():
                    continue
                text, out_of_quota = _openai_compatible(name, url, key, models, system, content, max_tokens, vision)
                if text:
                    break
                if out_of_quota:   # skip this provider for 30 minutes, use the next one
                    _cooldown[name] = time.time() + 1800
        data = extract_json(text or "")
        if data is None and text:
            log.warning("AI reply was not JSON: %s", text[:300])
        return data
    except Exception as e:  # network, auth, rate limit, ...
        log.warning("AI call failed: %s", e)
        return None


def check_keys() -> dict:
    """Check each configured AI key without spending chat requests."""
    out = {}
    if OPENROUTER_API_KEY:
        try:
            r = httpx.get("https://openrouter.ai/api/v1/key", timeout=15,
                          headers={"Authorization": f"Bearer {OPENROUTER_API_KEY}"})
            data = (r.json() or {}).get("data", {}) if r.status_code == 200 else {}
            out["openrouter"] = {"ok": r.status_code == 200, "status": r.status_code,
                                 **{k: v for k, v in data.items() if k != "label"}}
        except httpx.HTTPError as e:
            out["openrouter"] = {"ok": False, "error": str(e)[:200]}
    if GROQ_API_KEY:
        try:
            r = httpx.get("https://api.groq.com/openai/v1/models", timeout=15,
                          headers={"Authorization": f"Bearer {GROQ_API_KEY}"})
            ids = [m.get("id") for m in (r.json() or {}).get("data", [])] if r.status_code == 200 else []
            out["groq"] = {"ok": r.status_code == 200, "status": r.status_code,
                           "models_available": [m for m in GROQ_MODELS if m in ids]}
        except httpx.HTTPError as e:
            out["groq"] = {"ok": False, "error": str(e)[:200]}
    if ANTHROPIC_API_KEY:
        out["anthropic"] = {"ok": True, "note": "not checked"}
    return out


CLAUDE_MODEL = CLAUDE_MODEL  # re-exported for the worker banner
