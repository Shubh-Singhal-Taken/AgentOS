"""Multi-model failover: when the chosen AI model cannot answer, the next backup does, so planning, writing steps and
recovery keep going; a model that just failed is skipped for a while; a local model never fails over to the cloud;
the endpoint key never reaches a new host; every switch is audited without keys. Fake models and an in-memory
database; no provider is called."""
from typing import Any

import pytest
from test_api_settings import App

from agentos.audit import AuditLog
from agentos.db import Database
from agentos.llm import providers
from agentos.llm.failover import Cooldowns, Switch, run_with_failover
from agentos.llm.providers import LlmSettings, model_chain, planner_factory
from agentos.orchestration.plan import PlanDraft
from agentos.orchestration.planner import DraftInvalid, LlmUnavailable
from agentos.services import _audit_switch
from agentos.settings_store import active_model_status, save_fallbacks, save_llm

OLLAMA_URL = "http://127.0.0.1:11434"
GEMINI = LlmSettings("gemini", "gemini-3.8-flash", OLLAMA_URL)
GROQ = LlmSettings("groq", "openai/gpt-oss-120b", OLLAMA_URL)
LOCAL = LlmSettings("ollama", "qwen3:4b", OLLAMA_URL)


@pytest.fixture()
def app() -> App:
    return App()


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def answering(down: set[str], calls: list[str]):
    """build/call pair: models whose provider is in `down` raise LlmUnavailable, the rest answer with their provider."""
    def call(settings: LlmSettings) -> str:
        calls.append(settings.provider)
        if settings.provider in down:
            raise LlmUnavailable(f"{settings.label} ({settings.model}) could not produce a plan (429 rate limited).")
        return settings.provider
    return (lambda settings: settings), call


def test_the_next_model_answers_when_the_first_cannot_and_the_switch_is_reported() -> None:
    calls: list[str] = []
    switches: list[Switch] = []
    build, call = answering({"gemini"}, calls)

    used = run_with_failover((GEMINI, GROQ), "planner", build, call, cooldowns=Cooldowns(clock=Clock()),
                             on_switch=switches.append)

    assert used == "groq" and calls == ["gemini", "groq"]
    assert switches == [Switch("planner", ("Gemini (gemini-3.8-flash)",),
                               ("Gemini (gemini-3.8-flash) could not produce a plan (429 rate limited).",),
                               "Groq (openai/gpt-oss-120b)")]


def test_a_model_that_just_failed_is_skipped_until_its_cooldown_ends() -> None:
    clock, calls = Clock(), []
    cooldowns = Cooldowns(seconds=60, clock=clock)
    build, call = answering({"gemini"}, calls)
    run_with_failover((GEMINI, GROQ), "planner", build, call, cooldowns=cooldowns)

    calls.clear()
    run_with_failover((GEMINI, GROQ), "reasoner", build, call, cooldowns=cooldowns)
    assert calls == ["groq"]  # Gemini is cooling down: not asked again on every call

    clock.now = 61
    calls.clear()
    run_with_failover((GEMINI, GROQ), "reasoner", build, call, cooldowns=cooldowns)
    assert calls == ["gemini", "groq"]  # after the cooldown it gets another chance first


def test_when_every_model_is_down_the_error_names_each_one() -> None:
    build, call = answering({"gemini", "groq"}, [])

    with pytest.raises(LlmUnavailable) as raised:
        run_with_failover((GEMINI, GROQ), "planner", build, call, cooldowns=Cooldowns(clock=Clock()))

    assert "No AI model could answer" in str(raised.value)
    assert "Gemini" in str(raised.value) and "Groq" in str(raised.value)


def test_an_answer_that_does_not_fit_the_plan_is_not_a_reason_to_switch() -> None:
    calls: list[str] = []

    def call(settings: LlmSettings) -> str:
        calls.append(settings.provider)
        raise DraftInvalid(("steps: missing",))

    with pytest.raises(DraftInvalid):
        run_with_failover((GEMINI, GROQ), "planner", lambda s: s, call, cooldowns=Cooldowns(clock=Clock()))
    assert calls == ["gemini"]  # the planner repairs this itself


def test_a_missing_key_on_the_chosen_model_moves_to_a_backup() -> None:
    def build(settings: LlmSettings) -> LlmSettings:
        if settings.provider == "gemini":
            raise LlmUnavailable("Gemini is selected but GEMINI_API_KEY is not set.")
        return settings

    used = run_with_failover((GEMINI, GROQ), "planner", build, lambda s: s.provider,
                             cooldowns=Cooldowns(clock=Clock()))

    assert used == "groq"


def test_a_local_model_never_fails_over_to_the_cloud() -> None:
    other_local = LlmSettings("ollama", "llama3.2:3b", OLLAMA_URL)

    chain, problem = model_chain(lambda: LOCAL, lambda: (GROQ, other_local))

    assert chain == (LOCAL, other_local) and problem is None


def test_backups_still_work_when_the_chosen_model_cannot_be_chosen() -> None:
    def unplugged() -> LlmSettings:
        raise LlmUnavailable("Model drive unplugged.")

    chain, problem = model_chain(unplugged, lambda: (GROQ,))

    assert chain == (GROQ,) and problem == "Model drive unplugged."


class FakeGenerator:
    def __init__(self, model: Any, label: str, mask: tuple[str, ...], **kwargs: Any) -> None:
        self.label = label

    def generate(self, request: Any) -> PlanDraft:
        if self.label.startswith("Gemini"):
            raise LlmUnavailable(f"{self.label} could not produce a plan (503).")
        return PlanDraft(summary=self.label, steps=[])


def test_the_planner_factory_tries_backups_and_otherwise_behaves_as_before(monkeypatch) -> None:
    import agentos.llm.generator as generator

    monkeypatch.setattr(generator, "LangChainPlanGenerator", FakeGenerator)
    monkeypatch.setattr(providers, "build_chat_model", lambda settings, read_secret, **patience: (object(), ()))
    monkeypatch.setattr("agentos.llm.failover.COOLDOWNS", Cooldowns(clock=Clock()))
    switches: list[Switch] = []

    alone = planner_factory(lambda: GEMINI, lambda name: "k")()
    backed = planner_factory(lambda: GEMINI, lambda name: "k", read_fallbacks=lambda: (GROQ,),
                             on_switch=switches.append)()

    assert isinstance(alone, FakeGenerator)  # no backups: the chosen model's own planner, as before
    assert backed.generate(object()).summary == "Groq (openai/gpt-oss-120b)"
    assert [s.used for s in switches] == ["Groq (openai/gpt-oss-120b)"]


def test_each_switch_is_audited_without_keys() -> None:
    db = Database.in_memory()
    key = "sk-" + "a" * 30
    record = _audit_switch(AuditLog(db))

    record(Switch("reasoner", ("Gemini (gemini-3.8-flash)",), (f"Gemini failed: key {key} rejected",),
                  "Groq (openai/gpt-oss-120b)"))

    row = db.query_one("SELECT payload_json FROM audit_events WHERE event_type = 'llm.failover'")
    assert row is not None and "Groq (openai/gpt-oss-120b)" in row["payload_json"]
    assert key not in row["payload_json"]


# ---- Settings: the backup list --------------------------------------------------------------------------------------

def backups(app: App, *models: dict[str, str], profile_id: str | None = None):
    return app.post("/api/settings/llm/fallbacks", {"models": list(models)}, profile_id)


def test_an_admin_saves_up_to_three_backups_in_order(app: App) -> None:
    app.post("/api/settings/llm", {"provider": "gemini", "model": "gemini-3.8-flash"})
    member = app.profile("Maya", "member")

    refused = backups(app, {"provider": "groq"}, profile_id=member)
    saved = backups(app, {"provider": "groq", "model": "openai/gpt-oss-120b"},
                    {"provider": "gemini", "model": "gemini-3.5-flash-lite"})
    too_many = backups(app, *({"provider": "groq", "model": f"m{i}"} for i in range(4)))

    assert refused.status_code == 403
    assert saved.status_code == 200, saved.text
    assert [b["model"] for b in saved.json()["data"]["settings"]["llm"]["saved_fallbacks"]] == [
        "openai/gpt-oss-120b", "gemini-3.5-flash-lite"]
    assert too_many.status_code == 422
    assert "settings.llm_fallbacks_changed" in app.audit_text()


def test_a_backup_list_is_refused_when_it_repeats_a_model_or_leaves_this_computer(app: App) -> None:
    app.post("/api/settings/llm", {"provider": "gemini", "model": "gemini-3.8-flash"})
    repeat = backups(app, {"provider": "gemini", "model": "gemini-3.8-flash"})

    app.post("/api/settings/llm", {"provider": "ollama", "model": "qwen3:4b"})
    cloud = backups(app, {"provider": "groq"})
    local = backups(app, {"provider": "ollama", "model": "llama3.2:3b"})

    assert repeat.status_code == 422 and "listed twice" in repeat.json()["error"]["message"]
    assert cloud.status_code == 422 and "never sends your goals to the cloud" in cloud.json()["error"]["message"]
    assert local.status_code == 200


def test_saved_cloud_backups_are_not_used_after_switching_to_a_local_model(app: App) -> None:
    app.post("/api/settings/llm", {"provider": "gemini", "model": "gemini-3.8-flash"})
    backups(app, {"provider": "groq"})

    switched = app.post("/api/settings/llm", {"provider": "ollama", "model": "qwen3:4b"})

    assert "goals stay on this device" in switched.json()["data"]["note"]
    status = active_model_status(app.db, app.vault.read)
    assert status["fallbacks"] == [] and status["fallbacks_skipped"] == 1


def test_only_one_endpoint_can_hold_the_endpoint_key(app: App) -> None:
    app.post("/api/settings/llm", {"provider": "openai_compatible", "model": "m",
                                   "base_url": "https://a.example.com/v1"})

    other = backups(app, {"provider": "openai_compatible", "model": "n", "base_url": "https://b.example.com/v1"})
    same = backups(app, {"provider": "openai_compatible", "model": "n", "base_url": "https://a.example.com/v1"})
    clash = app.post("/api/settings/llm", {"provider": "openai_compatible", "model": "m",
                                           "base_url": "https://c.example.com/v1"})

    assert other.status_code == 422 and "one endpoint key" in other.json()["error"]["message"]
    assert same.status_code == 200
    assert clash.status_code == 422  # the main model cannot move away from the backup's endpoint either


def test_a_backup_on_a_new_endpoint_never_receives_the_old_endpoints_key(app: App) -> None:
    app.post("/api/settings/llm", {"provider": "openai_compatible", "model": "m",
                                   "base_url": "https://a.example.com/v1"})
    app.post("/api/settings/keys/AGENTOS_LLM_API_KEY", {"value": "sk-synthetic-endpoint-key"})
    app.post("/api/settings/llm", {"provider": "gemini", "model": "gemini-3.8-flash"})

    moved = backups(app, {"provider": "openai_compatible", "model": "n", "base_url": "https://b.example.com/v1"})

    assert moved.status_code == 200, moved.text
    assert "AGENTOS_LLM_API_KEY" not in app.vault.values
    assert "Paste that endpoint's key" in moved.json()["data"]["note"]


def test_planning_counts_as_ready_when_only_a_backup_is(app: App) -> None:
    save_llm(app.db, {"provider": "gemini", "model": "gemini-3.8-flash", "base_url": ""})
    save_fallbacks(app.db, [{"provider": "groq", "model": "openai/gpt-oss-120b", "base_url": ""}])
    app.vault.values["GROQ_API_KEY"] = "gsk-synthetic"

    status = active_model_status(app.db, app.vault.read)

    assert status["configured"] is True and status["primary_ready"] is False
    assert "GEMINI_API_KEY" in status["problem"]
    assert [(b["provider"], b["configured"]) for b in status["fallbacks"]] == [("groq", True)]


def test_only_the_last_model_waits_long_so_a_busy_provider_cannot_stall_the_app(monkeypatch) -> None:
    import agentos.llm.generator as generator

    patience: dict[str, dict[str, Any]] = {}

    def build(settings: LlmSettings, read_secret: Any, **kwargs: Any) -> tuple[object, tuple[str, ...]]:
        patience[settings.provider] = kwargs
        return object(), ()

    monkeypatch.setattr(generator, "LangChainPlanGenerator", FakeGenerator)
    monkeypatch.setattr(providers, "build_chat_model", build)
    monkeypatch.setattr("agentos.llm.failover.COOLDOWNS", Cooldowns(clock=Clock()))

    planner_factory(lambda: GEMINI, lambda name: "k", read_fallbacks=lambda: (GROQ,))().generate(object())
    assert patience["gemini"] == {"timeout": providers.FAILOVER_TIMEOUT_S, "retries": providers.FAILOVER_RETRIES}
    assert patience["groq"] == {}  # the last model keeps the full timeout and retries

    patience.clear()
    planner_factory(lambda: GEMINI, lambda name: "k")()
    assert patience["gemini"] == {}  # no backups: unchanged


def test_groq_is_asked_once_more_when_it_rejects_a_made_up_tool_call(monkeypatch) -> None:
    from langchain_groq import ChatGroq

    calls: list[int] = []

    def flaky(self: Any, *args: Any, **kwargs: Any) -> str:
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("Error code: 400 - Tool call validation failed: attempted to call tool 'json' which was "
                               "not in request.tools")
        return "answer"

    monkeypatch.setattr(ChatGroq, "_generate", flaky)
    model, _ = providers.build_chat_model(GROQ, lambda name: "gsk-synthetic")

    assert model._generate([]) == "answer" and len(calls) == 2


def test_other_groq_errors_are_not_retried_here(monkeypatch) -> None:
    from langchain_groq import ChatGroq

    calls: list[int] = []

    def down(self: Any, *args: Any, **kwargs: Any) -> str:
        calls.append(1)
        raise RuntimeError("Error code: 503 - service unavailable")

    monkeypatch.setattr(ChatGroq, "_generate", down)
    model, _ = providers.build_chat_model(GROQ, lambda name: "gsk-synthetic")

    with pytest.raises(RuntimeError):
        model._generate([])
    assert len(calls) == 1  # outages go straight to the next model instead
