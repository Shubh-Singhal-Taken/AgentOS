"""LLM provider selection. One interface for Gemini, Groq, Ollama (local) and any OpenAI-compatible endpoint (for
example TokenRouter).

Settings come from environment variables for now (Settings screen on Day 4):
  AGENTOS_LLM_PROVIDER   = gemini | groq | ollama | openai_compatible     (default gemini)
  AGENTOS_LLM_MODEL      = model name (default per provider; required for openai_compatible)
  AGENTOS_LLM_BASE_URL   = https://.../v1     (openai_compatible only; https, or http to this computer)
  AGENTOS_LLM_API_KEY    = key for that endpoint (Windows Credential Manager or backend/.env)
  AGENTOS_LLM_STRUCTURED = function_calling | json_schema | json_mode  (optional override for plan output)
  OLLAMA_BASE_URL        = http://127.0.0.1:11434      (local model server)
"""
from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import urlparse

from langchain_core.language_models.chat_models import BaseChatModel

from agentos.orchestration.goal import GoalInterpreter, InterpreterFactory
from agentos.orchestration.planner import GeneratorFactory, LlmUnavailable, PlanGenerator
from agentos.orchestration.replanning import Replanner, ReplannerFactory
from agentos.orchestration.resources import UsageRecorder
from agentos.orchestration.reasoning import Reasoner, ReasonerFactory

Provider = Literal["gemini", "groq", "ollama", "openai_compatible"]
PROVIDERS: tuple[Provider, ...] = ("gemini", "groq", "ollama", "openai_compatible")
DEFAULT_MODELS: dict[Provider, str] = {"gemini": "gemini-3.8-flash", "groq": "openai/gpt-oss-20b", "ollama": "qwen3:4b",
                                       "openai_compatible": ""}
KEY_NAMES: dict[Provider, str] = {"gemini": "GEMINI_API_KEY", "groq": "GROQ_API_KEY",
                                  "openai_compatible": "AGENTOS_LLM_API_KEY"}
LABELS: dict[Provider, str] = {"gemini": "Gemini", "groq": "Groq", "ollama": "Local model (Ollama)",
                               "openai_compatible": "OpenAI-compatible endpoint"}
STRUCTURED_METHODS = ("function_calling", "json_schema", "json_mode")
LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"
REQUEST_TIMEOUT_S = 60
MAX_RETRIES = 2
CLOUD_PRIVACY_NOTE = ("Goals and tool results are sent to the selected cloud provider. On free tiers the provider may "
                      "use them to improve its products, so use test accounts and synthetic data.")
LLM_CHECK_HINT = "run `uv run python -m agentos --llm-check` in backend/ to list the models your key can use"

SecretReader = Callable[[str], str | None]


@dataclass(frozen=True)
class LlmSettings:
    provider: Provider
    model: str
    ollama_base_url: str
    base_url: str = ""
    structured_override: str = ""

    @classmethod
    def from_env(cls) -> LlmSettings:
        raw = os.environ.get("AGENTOS_LLM_PROVIDER", "gemini").strip().lower()
        provider: Provider = raw if raw in PROVIDERS else "gemini"  # type: ignore[assignment]
        model = os.environ.get("AGENTOS_LLM_MODEL", "").strip() or DEFAULT_MODELS[provider]
        return cls(provider, model, os.environ.get("OLLAMA_BASE_URL", DEFAULT_OLLAMA_URL).strip(),
                   os.environ.get("AGENTOS_LLM_BASE_URL", "").strip().rstrip("/"),
                   os.environ.get("AGENTOS_LLM_STRUCTURED", "").strip().lower())

    @property
    def label(self) -> str:
        """What the app shows: the endpoint's host for OpenAI-compatible endpoints, otherwise the provider name."""
        if self.provider == "openai_compatible":
            return urlparse(self.base_url).hostname or LABELS[self.provider]
        return LABELS[self.provider]

    @property
    def structured_method(self) -> str | None:
        """How plans are requested as structured output. OpenAI-compatible routers reliably support tool calls,
        not always strict JSON schemas, so they use function calling unless overridden."""
        if self.structured_override in STRUCTURED_METHODS:
            return self.structured_override
        return "function_calling" if self.provider == "openai_compatible" else None

    @property
    def is_local(self) -> bool:
        if self.provider == "ollama":
            return True
        return self.provider == "openai_compatible" and urlparse(self.base_url).hostname in LOCAL_HOSTS

    def endpoint_problem(self) -> str | None:
        if self.provider != "openai_compatible":
            return None
        parsed = urlparse(self.base_url)
        if parsed.scheme == "https" and parsed.hostname:
            return None
        if parsed.scheme == "http" and parsed.hostname in LOCAL_HOSTS:
            return None
        return ("AGENTOS_LLM_BASE_URL must be an https:// address such as https://api.tokenrouter.com/v1 "
                "(plain http is allowed only for a model server on this computer).")

    def problem(self, read_secret: SecretReader) -> str | None:
        """Why this provider cannot be used yet, or None when it is ready. Never includes a secret."""
        endpoint = self.endpoint_problem()
        if endpoint:
            return endpoint
        key_name = KEY_NAMES.get(self.provider)
        if key_name and not read_secret(key_name):
            return f"{self.label} is selected but {key_name} is not set. Add it to backend/.env (development) or in Settings."
        if not self.model:
            return f"Set AGENTOS_LLM_MODEL in backend/.env: {LLM_CHECK_HINT}."
        return None

    def privacy_note(self) -> str | None:
        if self.is_local:
            return None
        if self.provider == "openai_compatible":
            return (f"Goals and tool results are sent to {self.label}, which passes them to the model's provider. "
                    "Use test accounts and synthetic data.")
        return CLOUD_PRIVACY_NOTE

    def status(self, read_secret: SecretReader) -> dict[str, Any]:
        problem = self.problem(read_secret)
        return {"provider": self.provider, "label": self.label, "model": self.model, "configured": problem is None,
                "problem": problem, "key_name": KEY_NAMES.get(self.provider), "is_cloud": not self.is_local,
                "privacy_note": self.privacy_note()}


def _require_key(settings: LlmSettings, read_secret: SecretReader) -> str:
    name = KEY_NAMES[settings.provider]
    key = read_secret(name)
    if not key:
        raise LlmUnavailable(f"{settings.label} is selected but {name} is not set. "
                             "Add it to backend/.env (development) or in Settings.")
    return key


def _openai_compatible(settings: LlmSettings, read_secret: SecretReader) -> tuple[BaseChatModel, tuple[str, ...]]:
    endpoint = settings.endpoint_problem()
    if endpoint:
        raise LlmUnavailable(endpoint)
    key = _require_key(settings, read_secret)
    if not settings.model:
        raise LlmUnavailable(f"No model is set. Set AGENTOS_LLM_MODEL in backend/.env: {LLM_CHECK_HINT}.")
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(model=settings.model, api_key=key, base_url=settings.base_url, temperature=0,
                      timeout=REQUEST_TIMEOUT_S, max_retries=MAX_RETRIES), (key,)


def build_chat_model(settings: LlmSettings, read_secret: SecretReader) -> tuple[BaseChatModel, tuple[str, ...]]:
    """Return the chat model and the secrets to mask in error messages."""
    if settings.provider == "openai_compatible":
        return _openai_compatible(settings, read_secret)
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


def reasoner_factory(read_settings: Callable[[], LlmSettings], read_secret: SecretReader,
                  usage: UsageRecorder | None = None) -> ReasonerFactory:
    """The model that writes reasoning steps (agendas, summaries). Same provider and key as planning."""
    from agentos.llm.reasoner import LangChainReasoner

    def make() -> Reasoner:
        settings = read_settings()
        model, mask = build_chat_model(settings, read_secret)
        return LangChainReasoner(model, f"{settings.label} ({settings.model})", mask, usage=usage)

    return make


def interpreter_factory(read_settings: Callable[[], LlmSettings], read_secret: SecretReader,
                  usage: UsageRecorder | None = None) -> InterpreterFactory:
    """The production source-grounded goal interpreter, using the same provider settings as planning."""
    from agentos.llm.interpreter import LangChainGoalInterpreter

    def make() -> GoalInterpreter:
        settings = read_settings()
        model, mask = build_chat_model(settings, read_secret)
        return LangChainGoalInterpreter(model, f"{settings.label} ({settings.model})", mask,
                                        structured_method=settings.structured_method, usage=usage)

    return make


def replanner_factory(read_settings: Callable[[], LlmSettings], read_secret: SecretReader,
                  usage: UsageRecorder | None = None) -> ReplannerFactory:
    """The bounded recovery planner, using the same selected provider and structured-output settings."""
    from agentos.llm.replanner import LangChainReplanner

    def make() -> Replanner:
        settings = read_settings()
        model, mask = build_chat_model(settings, read_secret)
        return LangChainReplanner(model, f"{settings.label} ({settings.model})", mask,
                                  structured_method=settings.structured_method, usage=usage)

    return make


def planner_factory(read_settings: Callable[[], LlmSettings], read_secret: SecretReader,
                  usage: UsageRecorder | None = None) -> GeneratorFactory:
    """Settings and keys are read on every planning request, so a newly added key works without a restart."""
    from agentos.llm.generator import LangChainPlanGenerator

    def make() -> PlanGenerator:
        settings = read_settings()
        model, mask = build_chat_model(settings, read_secret)
        return LangChainPlanGenerator(model, f"{settings.label} ({settings.model})", mask,
                                      structured_method=settings.structured_method, usage=usage)

    return make
