"""AI provider wrapper that always returns parsed JSON (or None).

Claude (ANTHROPIC_API_KEY) is used when set, otherwise OpenRouter (OPENROUTER_API_KEY),
whose free models need no payment. Without either key the rule-based fallback runs.
"""
import base64
import json
import logging
import re

import httpx

from ..config import ANTHROPIC_API_KEY, CLAUDE_MODEL, OPENROUTER_API_KEY, OPENROUTER_MODELS

log = logging.getLogger("ai")
_client = None
last_error = ""


def enabled() -> bool:
    return bool(ANTHROPIC_API_KEY or OPENROUTER_API_KEY)


def provider() -> str:
    if ANTHROPIC_API_KEY:
        return f"Claude ({CLAUDE_MODEL})"
    if OPENROUTER_API_KEY:
        return f"OpenRouter ({OPENROUTER_MODELS[0]})"
    return "Built-in rules"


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


def _openrouter(system: str, content: list, max_tokens: int):
    global last_error
    parts = []
    for b in content:
        if b["type"] == "text":
            parts.append({"type": "text", "text": b["text"]})
        elif b["type"] == "image":
            parts.append({"type": "image_url", "image_url": {
                "url": f"data:{b['source']['media_type']};base64,{b['source']['data']}"}})
    has_image = any(p["type"] == "image_url" for p in parts)
    for model in OPENROUTER_MODELS:
        body = {"model": model, "max_tokens": max_tokens, "temperature": 0,
                "messages": [{"role": "system", "content": system},
                             {"role": "user", "content": parts if has_image else
                              "\n\n".join(p["text"] for p in parts)}]}
        try:
            r = httpx.post("https://openrouter.ai/api/v1/chat/completions", json=body, timeout=55,
                           headers={"Authorization": f"Bearer {OPENROUTER_API_KEY}",
                                    "HTTP-Referer": "https://github.com/ahmedaley07/AI-Test-Runner",
                                    "X-Title": "AI Test Runner"})
        except httpx.HTTPError as e:
            last_error = f"{model}: {e}"
            continue
        if r.status_code != 200:
            last_error = f"{model}: HTTP {r.status_code} {r.text[:200]}"
            log.warning("OpenRouter %s", last_error)
            if r.status_code in (401, 402):   # bad key / no credit: other models won't help
                return None
            continue
        msg = (r.json().get("choices") or [{}])[0].get("message", {})
        text = msg.get("content") or ""
        if isinstance(text, list):
            text = "".join(p.get("text", "") for p in text if isinstance(p, dict))
        if extract_json(text) is not None:
            return text
        last_error = f"{model}: reply was not JSON"
    return None


def ask_json(system: str, content, max_tokens: int = 1500):
    """Send one message and return the parsed JSON reply, or None on any failure."""
    if not enabled():
        return None
    if isinstance(content, str):
        content = [{"type": "text", "text": content}]
    try:
        text = _anthropic(system, content, max_tokens) if ANTHROPIC_API_KEY else \
            _openrouter(system, content, max_tokens)
        data = extract_json(text or "")
        if data is None and text:
            log.warning("AI reply was not JSON: %s", text[:300])
        return data
    except Exception as e:  # network, auth, rate limit, ...
        log.warning("AI call failed: %s", e)
        return None


CLAUDE_MODEL = CLAUDE_MODEL  # re-exported for the worker banner
