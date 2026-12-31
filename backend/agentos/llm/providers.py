"""LLM provider selection. One interface for Gemini, Groq, NVIDIA (build.nvidia.com), Ollama (local) and any
OpenAI-compatible endpoint (for example TokenRouter).

Settings come from environment variables for now (Settings screen on Day 4):
  AGENTOS_LLM_PROVIDER   = gemini | groq | nvidia | ollama | openai_compatible     (default gemini)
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
from functools import lru_cache
from typing import Any, Literal
from urllib.parse import urlparse

from langchain_core.language_models.chat_models import BaseChatModel

from agentos.llm.failover import SwitchHook, model_label, run_with_failover
from agentos.orchestration.goal import GoalInterpretation, GoalInterpreter, InterpretationRequest, InterpreterFactory
from agentos.orchestration.plan import PlanDraft
from agentos.orchestration.planner import GeneratorFactory, LlmUnavailable, PlanGenerator, PlanRequest
from agentos.orchestration.replanning import Replanner, ReplannerFactory, ReplanRequest
from agentos.orchestration.resources import UsageRecorder
from agentos.orchestration.reasoning import Reasoner, ReasonerFactory, ReasoningRequest

Provider = Literal["gemini", "groq", "nvidia", "ollama", "openai_compatible"]
PROVIDERS: tuple[Provider, ...] = ("gemini", "groq", "nvidia", "ollama", "openai_compatible")
DEFAULT_MODELS: dict[Provider, str] = {"gemini": "gemini-3.8-flash", "groq": "openai/gpt-oss-20b",
                                       "nvidia": "nvidia/nemotron-3-ultra-550b-a55b", "ollama": "qwen3:4b",
                                       "openai_compatible": ""}
KEY_NAMES: dict[Provider, str] = {"gemini": "GEMINI_API_KEY", "groq": "GROQ_API_KEY", "nvidia": "NVIDIA_API_KEY",
                                  "openai_compatible": "AGENTOS_LLM_API_KEY"}
LABELS: dict[Provider, str] = {"gemini": "Gemini", "groq": "Groq", "nvidia": "NVIDIA",
                               "ollama": "Local model (Ollama)", "openai_compatible": "OpenAI-compatible endpoint"}
# NVIDIA's hosted models (build.nvidia.com) speak the OpenAI API at one fixed address, with their own key.
NVIDIA_BASE_URL = "https://integrate.api.nvidia.com/v1"
TOOL_CALLING_PROVIDERS = frozenset({"nvidia", "openai_compatible"})
STRUCTURED_METHODS = ("function_calling", "json_schema", "json_mode")
LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"
REQUEST_TIMEOUT_S = 60
MAX_RETRIES = 2
# With a backup model to fall back on, a model gets one quick try: the app waits 30 s for a plan, so a busy provider
# must not spend it on its own retries. The last model in the chain keeps the full timeout and retries.
FAILOVER_TIMEOUT_S = 15
FAILOVER_RETRIES = 0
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
        return "function_calling" if self.provider in TOOL_CALLING_PROVIDERS else None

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


def _openai_compatible(settings: LlmSettings, read_secret: SecretReader, timeout: float,
                       retries: int) -> tuple[BaseChatModel, tuple[str, ...]]:
    endpoint = settings.endpoint_problem()
    if endpoint:
        raise LlmUnavailable(endpoint)
    key = _require_key(settings, read_secret)
    if not settings.model:
        raise LlmUnavailable(f"No model is set. Set AGENTOS_LLM_MODEL in backend/.env: {LLM_CHECK_HINT}.")
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(model=settings.model, api_key=key, base_url=settings.base_url, temperature=0,
                      timeout=timeout, max_retries=retries), (key,)


TOOL_VALIDATION = "tool call validation failed"


def is_tool_validation_error(exc: BaseException) -> bool:
    """Groq refused the answer because the model called a tool that was not offered (gpt-oss models sometimes call a
    made-up tool named "json" instead of the plan tool). The model is fine; asking again usually works."""
    return TOOL_VALIDATION in str(exc).lower()


@lru_cache(maxsize=1)
def _groq_chat_model() -> type[BaseChatModel]:
    """ChatGroq that asks once more when Groq rejects a made-up tool call, so one bad pick does not fail a plan or
    move to a backup model. Any other error is raised as before."""
    from langchain_groq import ChatGroq

    class RetryingChatGroq(ChatGroq):
        def _generate(self, *args: Any, **kwargs: Any) -> Any:
            try:
                return super()._generate(*args, **kwargs)
            except Exception as exc:
                if not is_tool_validation_error(exc):
                    raise
                return super()._generate(*args, **kwargs)

    return RetryingChatGroq


def build_chat_model(settings: LlmSettings, read_secret: SecretReader, *, timeout: float = REQUEST_TIMEOUT_S,
                     retries: int = MAX_RETRIES) -> tuple[BaseChatModel, tuple[str, ...]]:
    """Return the chat model and the secrets to mask in error messages."""
    if settings.provider == "openai_compatible":
        return _openai_compatible(settings, read_secret, timeout, retries)
    if settings.provider == "nvidia":
        from langchain_openai import ChatOpenAI

        key = _require_key(settings, read_secret)
        return ChatOpenAI(model=settings.model, api_key=key, base_url=NVIDIA_BASE_URL, temperature=0,
                          timeout=timeout, max_retries=retries), (key,)
    if settings.provider == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI

        key = _require_key(settings, read_secret)
        return ChatGoogleGenerativeAI(model=settings.model, api_key=key, temperature=0,
                                      request_timeout=timeout, retries=retries), (key,)
    if settings.provider == "groq":
        key = _require_key(settings, read_secret)
        return _groq_chat_model()(model=settings.model, api_key=key, temperature=0, timeout=timeout,
                                  max_retries=retries), (key,)
    from langchain_ollama import ChatOllama

    return ChatOllama(model=settings.model, base_url=settings.ollama_base_url, temperature=0), ()


ChainReader = Callable[[], tuple["LlmSettings", ...]]


def _no_backups() -> tuple[LlmSettings, ...]:
    return ()


def model_chain(read_settings: Callable[[], LlmSettings], read_fallbacks: ChainReader = _no_backups
                ) -> tuple[tuple[LlmSettings, ...], str | None]:
    """The models to try in order (the chosen one, then the backups) and why the chosen one is missing, if it is.
    While the chosen model runs on this computer, cloud backups are dropped: goals never leave the device on their own
    because a local model failed."""
    try:
        primary: LlmSettings | None = read_settings()
        problem = None
    except LlmUnavailable as exc:
        primary, problem = None, str(exc)
    backups = read_fallbacks()
    if primary is not None and primary.is_local:
        backups = tuple(b for b in backups if b.is_local)
    chain = tuple(dict.fromkeys(((primary,) if primary is not None else ()) + tuple(backups)))
    return chain, problem


def _patience(quick: bool) -> dict[str, Any]:
    """How long one model may take: a quick single try when another model can answer instead, else the full wait."""
    return {"timeout": FAILOVER_TIMEOUT_S, "retries": FAILOVER_RETRIES} if quick else {}


class _Failover:
    """A component (planner, interpreter, reasoner or replanner) backed by every model in the chain, built only when
    it is needed and asked in order until one answers."""

    def __init__(self, component: str, read_settings: Callable[[], LlmSettings], read_fallbacks: ChainReader,
                 build: Callable[[LlmSettings, bool], Any], on_switch: SwitchHook | None, *,
                 chain: tuple[tuple[LlmSettings, ...], str | None] | None = None) -> None:
        self._component, self._build, self._on_switch = component, build, on_switch
        self._chain, self._problem = chain or model_chain(read_settings, read_fallbacks)
        self._built: dict[LlmSettings, Any] = {}

    def _get(self, settings: LlmSettings) -> Any:
        if settings not in self._built:
            self._built[settings] = self._build(settings, settings != self._chain[-1])  # quick unless last
        return self._built[settings]

    def _ask(self, call: Callable[[Any], Any]) -> Any:
        return run_with_failover(self._chain, self._component, self._get, call, on_switch=self._on_switch,
                                 first_problem=self._problem)


def _component(wrapper: type[_Failover], component: str, read_settings: Callable[[], LlmSettings],
               read_fallbacks: ChainReader, build: Callable[[LlmSettings, bool], Any],
               on_switch: SwitchHook | None) -> Any:
    """The component for one request. With no backups it is the chosen model's own component, exactly as before
    failover existed (and a missing model or key is reported right away); with backups it tries each in order."""
    chain, problem = model_chain(read_settings, read_fallbacks)
    if problem is not None and not chain:
        raise LlmUnavailable(problem)
    if problem is None and len(chain) == 1:
        return build(chain[0], False)
    return wrapper(component, read_settings, read_fallbacks, build, on_switch, chain=(chain, problem))


class FailoverPlanner(_Failover):
    def generate(self, request: PlanRequest) -> PlanDraft:
        return self._ask(lambda planner: planner.generate(request))


class FailoverInterpreter(_Failover):
    def interpret(self, request: InterpretationRequest) -> GoalInterpretation:
        return self._ask(lambda interpreter: interpreter.interpret(request))


class FailoverReasoner(_Failover):
    def run(self, request: ReasoningRequest) -> str:
        return self._ask(lambda reasoner: reasoner.run(request))


class FailoverReplanner(_Failover):
    def replan(self, request: ReplanRequest) -> PlanDraft:
        return self._ask(lambda replanner: replanner.replan(request))


def reasoner_factory(read_settings: Callable[[], LlmSettings], read_secret: SecretReader,
                     usage: UsageRecorder | None = None, *, read_fallbacks: ChainReader = _no_backups,
                     on_switch: SwitchHook | None = None) -> ReasonerFactory:
    """The model that writes reasoning steps (agendas, summaries). Same models, keys and backups as planning."""
    from agentos.llm.reasoner import LangChainReasoner

    def build(settings: LlmSettings, quick: bool = False) -> Reasoner:
        model, mask = build_chat_model(settings, read_secret, **_patience(quick))
        return LangChainReasoner(model, model_label(settings), mask, usage=usage)

    return lambda: _component(FailoverReasoner, "reasoner", read_settings, read_fallbacks, build, on_switch)


def interpreter_factory(read_settings: Callable[[], LlmSettings], read_secret: SecretReader,
                        usage: UsageRecorder | None = None, *, read_fallbacks: ChainReader = _no_backups,
                        on_switch: SwitchHook | None = None) -> InterpreterFactory:
    """The production source-grounded goal interpreter, using the same models and backups as planning."""
    from agentos.llm.interpreter import LangChainGoalInterpreter

    def build(settings: LlmSettings, quick: bool = False) -> GoalInterpreter:
        model, mask = build_chat_model(settings, read_secret, **_patience(quick))
        return LangChainGoalInterpreter(model, model_label(settings), mask,
                                        structured_method=settings.structured_method, usage=usage)

    return lambda: _component(FailoverInterpreter, "interpreter", read_settings, read_fallbacks, build, on_switch)


def replanner_factory(read_settings: Callable[[], LlmSettings], read_secret: SecretReader,
                      usage: UsageRecorder | None = None, *, read_fallbacks: ChainReader = _no_backups,
                      on_switch: SwitchHook | None = None) -> ReplannerFactory:
    """The bounded recovery planner, using the same models, backups and structured-output settings."""
    from agentos.llm.replanner import LangChainReplanner

    def build(settings: LlmSettings, quick: bool = False) -> Replanner:
        model, mask = build_chat_model(settings, read_secret, **_patience(quick))
        return LangChainReplanner(model, model_label(settings), mask,
                                  structured_method=settings.structured_method, usage=usage)

    return lambda: _component(FailoverReplanner, "replanner", read_settings, read_fallbacks, build, on_switch)


def planner_factory(read_settings: Callable[[], LlmSettings], read_secret: SecretReader,
                    usage: UsageRecorder | None = None, *, read_fallbacks: ChainReader = _no_backups,
                    on_switch: SwitchHook | None = None) -> GeneratorFactory:
    """Settings, keys and backups are read on every planning request, so a newly added key or backup model works
    without a restart."""
    from agentos.llm.generator import LangChainPlanGenerator

    def build(settings: LlmSettings, quick: bool = False) -> PlanGenerator:
        model, mask = build_chat_model(settings, read_secret, **_patience(quick))
        return LangChainPlanGenerator(model, model_label(settings), mask,
                                      structured_method=settings.structured_method, usage=usage)

    return lambda: _component(FailoverPlanner, "planner", read_settings, read_fallbacks, build, on_switch)
