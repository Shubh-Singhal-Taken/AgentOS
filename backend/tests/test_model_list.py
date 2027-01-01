"""Settings: one ordered list of AI models. They are tried in order by availability; nothing is labelled main or backup.

Saving the list stores the first model as the one tried first and the rest after it, so the failover that plans goals
is unchanged.
"""
from __future__ import annotations

import pytest
from test_api_settings import App

from agentos.settings_store import active_model_status, load_fallbacks, load_llm_settings

NVIDIA = {"provider": "nvidia", "model": "nvidia/nemotron-3-ultra-550b-a55b", "base_url": ""}
GROQ = {"provider": "groq", "model": "openai/gpt-oss-120b", "base_url": ""}
GEMINI = {"provider": "gemini", "model": "gemini-3.8-flash", "base_url": ""}


@pytest.fixture()
def app() -> App:
    return App()


def save(app: App, *models: dict[str, str], profile_id: str | None = None, **extra: str):
    return app.post("/api/settings/llm/models", {"models": list(models), **extra}, profile_id)


def test_an_admin_saves_the_models_in_the_order_they_are_tried(app: App) -> None:
    saved = save(app, NVIDIA, GROQ, GEMINI)

    assert saved.status_code == 200, saved.text
    llm = saved.json()["data"]["settings"]["llm"]
    assert [m["model"] for m in llm["saved_models"]] == [NVIDIA["model"], GROQ["model"], GEMINI["model"]]
    assert load_llm_settings(app.db).provider == "nvidia"
    assert [f.provider for f in load_fallbacks(app.db)] == ["groq", "gemini"]
    assert "settings.llm_models_changed" in app.audit_text()


def test_reordering_moves_a_model_to_the_front_without_other_changes(app: App) -> None:
    save(app, NVIDIA, GROQ)

    reordered = save(app, GROQ, NVIDIA)

    assert [m["provider"] for m in reordered.json()["data"]["settings"]["llm"]["saved_models"]] == ["groq", "nvidia"]
    assert load_llm_settings(app.db).provider == "groq"


def test_only_an_admin_can_change_the_list(app: App) -> None:
    member = app.profile("Maya", "member")

    assert save(app, GROQ, profile_id=member).status_code == 403


def test_the_list_needs_one_to_four_different_models(app: App) -> None:
    empty = save(app)
    too_many = save(app, *({"provider": "groq", "model": f"m{i}", "base_url": ""} for i in range(5)))
    repeated = save(app, GROQ, GROQ)

    assert empty.status_code == 422
    assert too_many.status_code == 422
    assert repeated.status_code == 422 and "listed twice" in repeated.json()["error"]["message"]


def test_a_refused_list_changes_nothing(app: App) -> None:
    save(app, NVIDIA, GROQ)

    bad = save(app, GEMINI, {"provider": "openai_compatible", "model": "", "base_url": "https://a.example.com/v1"})

    assert bad.status_code == 422
    assert load_llm_settings(app.db).provider == "nvidia"
    assert [f.provider for f in load_fallbacks(app.db)] == ["groq"]


def test_goals_never_go_to_the_cloud_on_their_own_after_a_model_on_this_computer(app: App) -> None:
    local = {"provider": "ollama", "model": "qwen3:4b", "base_url": ""}

    mixed = save(app, local, GROQ)
    cloud_first = save(app, GROQ, local)

    assert mixed.status_code == 422 and "never sends your goals to the cloud" in mixed.json()["error"]["message"]
    assert cloud_first.status_code == 200


def test_one_endpoint_key_means_one_endpoint_address(app: App) -> None:
    a = {"provider": "openai_compatible", "model": "m", "base_url": "https://a.example.com/v1"}
    b = {"provider": "openai_compatible", "model": "n", "base_url": "https://b.example.com/v1"}

    clash = save(app, a, b)

    assert clash.status_code == 422 and "one endpoint key" in clash.json()["error"]["message"]


def test_each_model_reports_its_own_status_in_list_order(app: App) -> None:
    save(app, NVIDIA, GROQ, GEMINI)
    app.vault.values["GROQ_API_KEY"] = "gsk-synthetic"

    status = active_model_status(app.db, app.vault.read)

    assert [(m["provider"], m["configured"]) for m in status["models"]] == [
        ("nvidia", False), ("groq", True), ("gemini", False)]
    assert status["configured"] is True  # one ready model is enough to plan
    assert "NVIDIA_API_KEY" in status["models"][0]["problem"]
