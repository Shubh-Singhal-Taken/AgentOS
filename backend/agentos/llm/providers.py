"""LLM provider selection. One interface for Gemini (free tier, main), Groq (free tier, backup) and Ollama (local).

Settings come from environment variables for now (Settings screen on Day 4):
  AGENTOS_LLM_PROVIDER = gemini | groq | ollama      (default gemini)
  AGENTOS_LLM_MODEL    = model name                  (default per provider below)
  OLLAMA_BASE_URL      = http://127.0.0.1:11434      (local model server)
"""
from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from langchain_core.language_models.chat_models import BaseChatModel

from agentos.orchestration.planner import GeneratorFactory, LlmUnavailable, PlanGenerator

Provider = Literal["gemini", "groq", "ollama"]
PROVIDERS: tuple[Provider, ...] = ("gemini", "groq", "ollama")
DEFAULT_MODELS: dict[Provider, str] = {"gemini": "gemini-3.8-flash", "groq": "openai/gpt-oss-20b", "ollama": "qwen3:4b"}
KEY_NAMES: dict[Provider, str] = {"gemini": "GEMINI_API_KEY", "groq": "GROQ_API_KEY"}
LABELS: dict[Provider, str] = {"gemini": "Gemini", "groq": "Groq", "ollama": "Local model (Ollama)"}
DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"
REQUEST_TIMEOUT_S = 60
MAX_RETRIES = 2
CLOUD_PRIVACY_NOTE = ("Goals and tool results are sent to the selected cloud provider. On free tiers the provider may "
                      "use them to improve its products, so use test accounts and synthetic data.")

SecretReader = Callable[[str], str | None]


@dataclass(frozen=True)
class LlmSettings:
    provider: Provider
    model: str
    ollama_base_url: str

    @classmethod
    def from_env(cls) -> LlmSettings:
        raw = os.environ.get("AGENTOS_LLM_PROVIDER", "gemini").strip().lower()
        provider: Provider = raw if raw in PROVIDERS else "gemini"  # type: ignore[assignment]
        model = os.environ.get("AGENTOS_LLM_MODEL", "").strip() or DEFAULT_MODELS[provider]
        return cls(provider, model, os.environ.get("OLLAMA_BASE_URL", DEFAULT_OLLAMA_URL).strip())

    def status(self, read_secret: SecretReader) -> dict[str, Any]:
        key_name = KEY_NAMES.get(self.provider)
        configured = key_name is None or bool(read_secret(key_name))
        return {"provider": self.provider, "label": LABELS[self.provider], "model": self.model,
                "configured": configured, "key_name": key_name, "is_cloud": self.provider != "ollama",
                "privacy_note": CLOUD_PRIVACY_NOTE if self.provider != "ollama" else None}


def _require_key(settings: LlmSettings, read_secret: SecretReader) -> str:
    name = KEY_NAMES[settings.provider]
    key = read_secret(name)
    if not key:
        raise LlmUnavailable(f"{LABELS[settings.provider]} is selected but {name} is not set. "
                             "Add it to backend/.env (development) or in Settings.")
    return key


def build_chat_model(settings: LlmSettings, read_secret: SecretReader) -> tuple[BaseChatModel, tuple[str, ...]]:
    """Return the chat model and the secrets to mask in error messages."""
    if settings.provider == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI

        key = _require_key(settings, read_secret)
        return ChatGoogleGenerativeAI(model=settings.model, api_key=key, temperature=0,
                                      request_timeout=REQUEST_TIMEOUT_S, retries=MAX_RETRIES), (key,)
    if settings.provider == "groq":
        from langchain_groq import ChatGroq

        key = _require_key(settings, read_secret)
        return ChatGroq(model=settings.model, api_key=key, temperature=0, timeout=REQUEST_TIMEOUT_S,
                        max_retries=MAX_RETRIES), (key,)
    from langchain_ollama import ChatOllama

    return ChatOllama(model=settings.model, base_url=settings.ollama_base_url, temperature=0), ()


def planner_factory(read_settings: Callable[[], LlmSettings], read_secret: SecretReader) -> GeneratorFactory:
    """Settings and keys are read on every planning request, so a newly added key works without a restart."""
    from agentos.llm.generator import LangChainPlanGenerator

    def make() -> PlanGenerator:
        settings = read_settings()
        model, mask = build_chat_model(settings, read_secret)
        return LangChainPlanGenerator(model, f"{LABELS[settings.provider]} ({settings.model})", mask)

    return make
