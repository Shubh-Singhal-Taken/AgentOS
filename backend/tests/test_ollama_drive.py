import sys
from pathlib import Path

import httpx
import pytest
from types import SimpleNamespace
from agentos import ollama_drive as drive
from agentos.db import Database
from agentos.llm.providers import LlmSettings
from agentos.ollama_drive import locate, select_model

# Model drives use drive letters, volume serials and job objects (pywin32); on Linux they are reported unavailable,
# which test_linux_port.py covers.
windows_only = pytest.mark.skipif(sys.platform != "win32", reason="model drives need Windows volumes and pywin32")


@windows_only
def test_changed_letter_resolves_by_volume_identity_and_an_unplugged_drive_falls_back():
    saved = {"root": "G:\\", "label": "MODELS", "serial": 17, "relative": "ollama/models"}
    assert locate(saved, [("H:\\", "MODELS", 17)], exists=lambda _: True) == Path("H:/ollama/models")
    assert locate(saved, [("G:\\", "OTHER", 19)], exists=lambda _: True) is None
    cloud = LlmSettings("gemini", "cloud", "")
    local = LlmSettings("ollama", "tiny", "http://127.0.0.1:11434")
    selected, note = select_model(local, saved, cloud, resolve=lambda _: None)
    assert selected == cloud and "unplugged" in note
    assert select_model(local, None, cloud) == (local, None)


def test_a_connected_drive_is_passed_to_the_local_server():
    local = LlmSettings("ollama", "tiny", "http://127.0.0.1:11434")
    calls = []
    def serve(path):
        calls.append(path)
        return "http://127.0.0.1:45123"
    selected, note = select_model(local, {"label": "Atlas"}, None, resolve=lambda _: Path("H:/models"), serve=serve)
    assert calls == [Path("H:/models")] and selected.ollama_base_url.endswith(":45123") and note is None


def test_saving_a_drive_preserves_the_previous_cloud_endpoint(monkeypatch):
    from agentos.settings_store import active_model_status, forget_llm, model_drive, save_llm
    db = Database.in_memory()
    save_llm(db, {"provider": "openai_compatible", "model": "demo", "base_url": "https://atlas.example.com/v1"})
    monkeypatch.setattr("agentos.settings_store.describe", lambda path: {
        "root": "G:\\", "label": "Atlas", "relative": "models", "serial": 1, "path": path})
    save_llm(db, {"provider": "ollama", "model": "tiny", "base_url": ""}, "G:/models")
    monkeypatch.setattr(drive, "volumes", lambda: [])
    status = active_model_status(db, lambda _: "test")
    assert status["provider"] == "openai_compatible" and "unplugged" in status["drive_notice"]
    forget_llm(db)
    assert model_drive(db) is None


@windows_only
def test_volume_probe_skips_unavailable_disks_and_rejects_missing_folders(monkeypatch):
    monkeypatch.setattr(drive.win32api, "GetLogicalDriveStrings", lambda: "F:\\\0G:\\\0")
    monkeypatch.setattr(drive.win32file, "GetDriveType", lambda path: 3 if path.startswith("G") else 4)
    monkeypatch.setattr(drive.win32api, "GetVolumeInformation", lambda _: ("Atlas", 5, 0, 0, "NTFS"))
    assert drive.volumes() == [("G:\\", "Atlas", 5)]
    with pytest.raises(ValueError):
        drive.describe("missing-folder")
    root = Path.cwd().anchor
    monkeypatch.setattr(drive, "volumes", lambda: [(root, "workspace", 8)])
    assert drive.describe(str(Path.cwd()))["serial"] == 8


def test_missing_drive_without_a_cloud_choice_is_reported():
    local = LlmSettings("ollama", "tiny", "")
    with pytest.raises(drive.LlmUnavailable, match="unplugged"):
        select_model(local, {"label": "Atlas"}, None, resolve=lambda _: None)


@windows_only
def test_server_uses_selected_folder_reuses_its_process_and_stops_it(monkeypatch):
    server = drive.OllamaServer()
    folder = Path("G:/models")
    monkeypatch.setattr(drive, "which", lambda _: None)
    with pytest.raises(drive.LlmUnavailable, match="Install Ollama"):
        server.serve(folder)
    monkeypatch.setattr(drive, "which", lambda _: "ollama.exe")
    starts, closed = [], []
    def popen(command, **kwargs):
        starts.append((command, kwargs["env"]["OLLAMA_MODELS"]))
        return SimpleNamespace(poll=lambda: None, terminate=lambda: closed.append("process"), _handle=123)
    monkeypatch.setattr(drive.subprocess, "Popen", popen)
    monkeypatch.setattr(drive.win32job, "CreateJobObject", lambda *_: SimpleNamespace(Close=lambda: closed.append("job")))
    monkeypatch.setattr(drive.win32job, "QueryInformationJobObject", lambda *_: {"BasicLimitInformation":{"LimitFlags": 0}})
    monkeypatch.setattr(drive.win32job, "SetInformationJobObject", lambda *_: None)
    monkeypatch.setattr(drive.win32job, "AssignProcessToJobObject", lambda *_: None)
    client = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200)))
    monkeypatch.setattr(drive.httpx, "Client", lambda **_: client)
    assert server.serve(folder) == server.serve(folder)
    assert starts == [(["ollama.exe", "serve"], str(folder))]
    server.stop()
    assert closed == ["job", "process"]
