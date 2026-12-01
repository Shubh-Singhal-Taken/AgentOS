"""Session-token guard and health endpoint of the local backend."""
import pytest
from fastapi.testclient import TestClient

from agentos.app import TOKEN_HEADER, Settings, create_app
from agentos.db import Database
from agentos.services import AppServices

TOKEN = "t" * 64


def no_generator() -> None:
    raise AssertionError("planning is not used by these tests")


@pytest.fixture()
def client() -> TestClient:
    services = AppServices.create(Database.in_memory(), generator_factory=no_generator, llm_status=dict)
    return TestClient(create_app(Settings(token=TOKEN, port=0), services))


def test_health_with_valid_token_returns_ok_envelope(client: TestClient) -> None:
    response = client.get("/health", headers={TOKEN_HEADER: TOKEN})

    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["data"]["status"] == "ok"
    assert body["data"]["version"]


def test_request_without_token_is_rejected(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 401
    assert response.json() == {
        "ok": False,
        "error": {"class": "auth", "message": "Missing or invalid session token."},
    }


def test_request_with_wrong_token_is_rejected(client: TestClient) -> None:
    response = client.get("/health", headers={TOKEN_HEADER: "x" * 64})

    assert response.status_code == 401


def test_unknown_route_still_requires_token(client: TestClient) -> None:
    response = client.get("/does-not-exist")

    assert response.status_code == 401


def test_settings_reject_missing_or_short_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENTOS_TOKEN", "short")

    with pytest.raises(RuntimeError, match="AGENTOS_TOKEN"):
        Settings.from_env()


def test_settings_read_token_and_port_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENTOS_TOKEN", TOKEN)
    monkeypatch.setenv("AGENTOS_PORT", "51234")

    settings = Settings.from_env()

    assert settings.token == TOKEN
    assert settings.port == 51234
    assert settings.host == "127.0.0.1"
