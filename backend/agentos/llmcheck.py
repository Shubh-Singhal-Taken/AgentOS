"""`python -m agentos --llm-check`: checks the configured AI model end to end and prints what it finds.

For an OpenAI-compatible endpoint (such as TokenRouter) it first lists the model IDs the key can use, so the right
AGENTOS_LLM_MODEL can be chosen. Then it sends one tiny prompt and one structured-output request, because planning
depends on structured output. The key is never printed: only whether it is set.
"""
from __future__ import annotations

import sys
import time
from typing import Any

import httpx
from pydantic import BaseModel

from agentos.credentials import get_secret, load_dev_env
from agentos.llm.generator import short_error
from agentos.llm.providers import KEY_NAMES, LlmSettings, build_chat_model
from agentos.llm.reasoner import message_text

LIST_TIMEOUT_S = 30
MAX_LISTED = 80


class Probe(BaseModel):
    ok: bool
    word: str


def list_models(base_url: str, key: str, transport: httpx.BaseTransport | None = None) -> list[str]:
    """Model IDs from an OpenAI-compatible GET /models."""
    with httpx.Client(transport=transport, timeout=LIST_TIMEOUT_S) as client:
        response = client.get(f"{base_url}/models", headers={"Authorization": f"Bearer {key}"})
    response.raise_for_status()
    data = response.json().get("data")
    entries: list[Any] = data if isinstance(data, list) else []  # some endpoints answer {"data": null} for no models
    return sorted(str(entry["id"]) for entry in entries if isinstance(entry, dict) and entry.get("id"))


def _print_models(settings: LlmSettings, key: str) -> None:
    out = sys.stdout.write
    try:
        models = list_models(settings.base_url, key)
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        hint = " (the endpoint rejected the key)" if status in (401, 403) else ""
        out(f"FAIL  listing models: HTTP {status}{hint}\n")
        return
    except (httpx.HTTPError, ValueError) as exc:
        out(f"FAIL  listing models: {type(exc).__name__}\n")
        return
    out(f"OK    {len(models)} model(s) available to this key:\n")
    for model_id in models[:MAX_LISTED]:
        marker = "  <- selected" if model_id == settings.model else ""
        out(f"        {model_id}{marker}\n")
    if settings.model and settings.model not in models:
        out(f"WARN  AGENTOS_LLM_MODEL={settings.model} is not in that list.\n")


def _probe(settings: LlmSettings) -> int:
    out = sys.stdout.write
    model, mask = build_chat_model(settings, get_secret)
    try:
        started = time.perf_counter()
        reply = message_text(model.invoke("Reply with exactly the word OK.")).strip()
        out(f"OK    chat reply in {(time.perf_counter() - started) * 1000:.0f} ms: {reply[:60]!r}\n")
        method = settings.structured_method
        structured = (model.with_structured_output(Probe, method=method) if method
                      else model.with_structured_output(Probe))
        started = time.perf_counter()
        result = structured.invoke("Return ok=true and word='ready'.")
        if not isinstance(result, Probe):
            out("FAIL  structured output: the model returned no usable object\n")
            return 1
        out(f"OK    structured output ({method or 'default'}) in {(time.perf_counter() - started) * 1000:.0f} ms\n")
    except Exception as exc:  # provider boundary: report, never crash, never print the key
        out(f"FAIL  {short_error(exc, mask)}\n")
        return 1
    out("LLM CHECK PASS\n")
    return 0


def run() -> int:
    load_dev_env()
    settings = LlmSettings.from_env()
    out = sys.stdout.write
    out(f"Provider: {settings.provider} ({settings.label})\nModel:    {settings.model or '(not set)'}\n")
    key_name = KEY_NAMES.get(settings.provider)
    key = get_secret(key_name) if key_name else None
    if key_name:
        out(f"Key:      {key_name} is {'set' if key else 'NOT set'}\n")
    if settings.provider == "openai_compatible" and key and not settings.endpoint_problem():
        _print_models(settings, key)
    problem = settings.problem(get_secret)
    if problem:
        out(f"FAIL  {problem}\n")
        return 1
    return _probe(settings)
