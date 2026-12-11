"""Thin wrapper around the Claude API that always returns parsed JSON (or None)."""
import base64
import json
import logging
import re

from ..config import ANTHROPIC_API_KEY, CLAUDE_MODEL

log = logging.getLogger("ai")
_client = None


def enabled() -> bool:
    return bool(ANTHROPIC_API_KEY)


def _get_client():
    global _client
    if _client is None:
        import anthropic
        _client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY, max_retries=2, timeout=60)
    return _client


def extract_json(text: str):
    """Pull the first JSON object out of a model reply (handles ```json fences)."""
    if not text:
        return None
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    candidate = m.group(1) if m else text[text.find("{"): text.rfind("}") + 1]
    try:
        return json.loads(candidate)
    except (json.JSONDecodeError, ValueError):
        return None


def image_block(jpeg_bytes: bytes) -> dict:
    return {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                        "data": base64.b64encode(jpeg_bytes).decode()}}


def ask_json(system: str, content, max_tokens: int = 1500):
    """Send one message to Claude and return the parsed JSON reply, or None on any failure."""
    if not enabled():
        return None
    if isinstance(content, str):
        content = [{"type": "text", "text": content}]
    try:
        msg = _get_client().messages.create(
            model=CLAUDE_MODEL, max_tokens=max_tokens, system=system,
            messages=[{"role": "user", "content": content}])
        text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
        data = extract_json(text)
        if data is None:
            log.warning("Claude reply was not JSON: %s", text[:300])
        return data
    except Exception as e:  # network, auth, rate limit, ...
        log.warning("Claude API call failed: %s", e)
        return None
