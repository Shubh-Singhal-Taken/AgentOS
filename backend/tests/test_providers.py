"""LLM provider settings, including OpenAI-compatible endpoints such as TokenRouter. No network calls are made."""
import httpx
import pytest

from agentos.llm.providers import LlmSettings, build_chat_model
from agentos.llmcheck import list_models
from agentos.orchestration.planner import LlmUnavailable

TOKENROUTER = "https://api.tokenrouter.com/v1"
FAKE_KEY = "sk-synthetic-test-key-000"


def settings(monkeypatch: pytest.MonkeyPatch, **env: str) -> LlmSettings:
    for name in ("AGENTOS_LLM_PROVIDER", "AGENTOS_LLM_MODEL", "AGENTOS_LLM_BASE_URL", "AGENTOS_LLM_STRUCTURED"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    return LlmSettings.from_env()


def compatible(monkeypatch: pytest.MonkeyPatch, base_url: str = TOKENROUTER, model: str = "deepseek-chat") -> LlmSettings:
    return settings(monkeypatch, AGENTOS_LLM_PROVIDER="openai_compatible", AGENTOS_LLM_BASE_URL=base_url,
                    AGENTOS_LLM_MODEL=model)


def test_nvidia_uses_its_own_key_and_fixed_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    nvidia = settings(monkeypatch, AGENTOS_LLM_PROVIDER="nvidia")
    model, mask = build_chat_model(nvidia, lambda name: FAKE_KEY if name == "NVIDIA_API_KEY" else None)

    assert model.openai_api_base == "https://integrate.api.nvidia.com/v1"
    assert model.model_name == nvidia.model and nvidia.model
    assert mask == (FAKE_KEY,)
    assert nvidia.label == "NVIDIA" and nvidia.structured_method == "function_calling" and not nvidia.is_local


def test_nvidia_without_its_key_is_reported_plainly(monkeypatch: pytest.MonkeyPatch) -> None:
    status = settings(monkeypatch, AGENTOS_LLM_PROVIDER="nvidia").status(
        lambda name: FAKE_KEY if name == "AGENTOS_LLM_API_KEY" else None)

    assert status["configured"] is False and "NVIDIA_API_KEY" in status["problem"]


def test_openai_compatible_endpoint_is_configured_with_key_and_model(monkeypatch: pytest.MonkeyPatch) -> None:
    status = compatible(monkeypatch).status(lambda name: FAKE_KEY if name == "AGENTOS_LLM_API_KEY" else None)

    assert status["configured"] is True and status["problem"] is None
    assert status["label"] == "api.tokenrouter.com" and status["model"] == "deepseek-chat"
    assert FAKE_KEY not in str(status)


def test_missing_key_or_model_is_reported_plainly(monkeypatch: pytest.MonkeyPatch) -> None:
    no_key = compatible(monkeypatch).status(lambda name: None)
    no_model = compatible(monkeypatch, model="").status(lambda name: FAKE_KEY)

    assert no_key["configured"] is False and "AGENTOS_LLM_API_KEY" in no_key["problem"]
    assert no_model["configured"] is False and "AGENTOS_LLM_MODEL" in no_model["problem"]


@pytest.mark.parametrize("base_url", ["http://api.tokenrouter.com/v1", "ftp://example.com", "not a url", ""])
def test_keys_are_only_sent_over_https(monkeypatch: pytest.MonkeyPatch, base_url: str) -> None:
    status = compatible(monkeypatch, base_url=base_url).status(lambda name: FAKE_KEY)

    assert status["configured"] is False and "AGENTOS_LLM_BASE_URL" in status["problem"]
    with pytest.raises(LlmUnavailable):
        build_chat_model(compatible(monkeypatch, base_url=base_url), lambda name: FAKE_KEY)


def test_plain_http_is_allowed_only_for_this_computer(monkeypatch: pytest.MonkeyPatch) -> None:
    status = compatible(monkeypatch, base_url="http://127.0.0.1:1234/v1").status(lambda name: FAKE_KEY)

    assert status["configured"] is True and status["is_cloud"] is False


def test_chat_model_points_at_the_endpoint_and_masks_the_key(monkeypatch: pytest.MonkeyPatch) -> None:
    model, mask = build_chat_model(compatible(monkeypatch), lambda name: FAKE_KEY)

    assert model.openai_api_base == TOKENROUTER
    assert model.model_name == "deepseek-chat"
    assert mask == (FAKE_KEY,)


def test_model_list_reads_an_openai_style_response_and_sends_the_key_as_bearer() -> None:
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"object": "list", "data": [{"id": "model-b"}, {"id": "model-a"}, {}]})

    models = list_models(TOKENROUTER, FAKE_KEY, transport=httpx.MockTransport(answer))

    assert models == ["model-a", "model-b"]
    assert str(seen[0].url) == f"{TOKENROUTER}/models"
    assert seen[0].headers["authorization"] == f"Bearer {FAKE_KEY}"


def test_structured_output_uses_function_calling_unless_overridden(monkeypatch: pytest.MonkeyPatch) -> None:
    assert compatible(monkeypatch).structured_method == "function_calling"
    monkeypatch.setenv("AGENTOS_LLM_STRUCTURED", "json_schema")
    assert LlmSettings.from_env().structured_method == "json_schema"
    assert settings(monkeypatch, AGENTOS_LLM_PROVIDER="gemini").structured_method is None
