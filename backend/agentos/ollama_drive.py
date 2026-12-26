"""Resolve a Windows model volume and serve its models with an installed Ollama executable.

Model drives need pywin32 (volume identity and a kill-on-close job object), so they work on Windows only. Elsewhere
this module still imports: no volume is ever found, choosing a models folder is refused with a clear message, and the
regular Ollama endpoint (a local server or a URL in Settings) is used as before.
"""
from __future__ import annotations

import os
import socket
import subprocess
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from shutil import which
from typing import Any

import httpx

from agentos.llm.providers import LlmSettings
from agentos.orchestration.planner import LlmUnavailable

try:
    import pywintypes
    import win32api
    import win32file
    import win32job
except ImportError:  # not Windows (pywin32 is installed only there)
    pywintypes = win32api = win32file = win32job = None  # type: ignore[assignment]

DRIVES_SUPPORTED = win32api is not None
UNSUPPORTED = "Separate Ollama model drives work only on Windows. Leave the models folder empty to use Ollama's own."

Volume = tuple[str, str, int]


def volumes() -> list[Volume]:
    if not DRIVES_SUPPORTED:
        return []
    result = []
    for root in win32api.GetLogicalDriveStrings().strip("\0").split("\0"):
        if win32file.GetDriveType(root) not in (2, 3):
            continue
        try:
            label, serial, *_ = win32api.GetVolumeInformation(root)
        except pywintypes.error:
            continue
        result.append((root, label, serial))
    return result


def describe(folder: str) -> dict[str, Any]:
    if not DRIVES_SUPPORTED:
        raise ValueError(UNSUPPORTED)
    path = Path(folder)
    if not path.drive or len(path.drive) != 2 or not path.is_absolute() or not path.is_dir():
        raise ValueError("Choose an existing local Ollama models folder on a drive.")
    path = path.resolve()
    for root, label, serial in volumes():
        if root.casefold() == path.anchor.casefold():
            return dict(root=root, label=label, serial=serial, relative=str(path.relative_to(root)), path=str(path))
    raise ValueError("The model drive could not be identified.")


def locate(saved: dict[str, Any], available: list[Volume] | None = None,
           exists: Callable[[Path], bool] = Path.is_dir) -> Path | None:
    for root, label, serial in volumes() if available is None else available:
        if label == saved["label"] and serial == saved["serial"]:
            path = Path(root) / saved["relative"]
            return path if exists(path) else None
    return None


class OllamaServer:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.process: subprocess.Popen | None = None
        self.job = None
        self.folder: Path | None = None
        self.url = ""

    def stop(self) -> None:
        with self.lock:
            if self.job:
                self.job.Close()  # kill-on-close also covers an unexpected backend exit
                self.job = None
            if self.process and self.process.poll() is None:
                self.process.terminate()
            self.process = None

    def serve(self, folder: Path) -> str:
        if not DRIVES_SUPPORTED:
            raise LlmUnavailable(UNSUPPORTED)
        with self.lock:
            if self.process and self.process.poll() is None and self.folder == folder:
                return self.url
            self.stop()
            executable = which("ollama.exe")
            if not executable:
                raise LlmUnavailable("The model drive is connected. Install Ollama to use its models.")
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            self.folder, self.url = folder, f"http://127.0.0.1:{port}"
            env = {**os.environ, "OLLAMA_HOST": self.url, "OLLAMA_MODELS": str(folder)}
            try:
                self.job = win32job.CreateJobObject(None, None)
                info = win32job.QueryInformationJobObject(self.job, win32job.JobObjectExtendedLimitInformation)
                info["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
                win32job.SetInformationJobObject(self.job, win32job.JobObjectExtendedLimitInformation, info)
                self.process = subprocess.Popen([executable, "serve"], env=env, stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
                win32job.AssignProcessToJobObject(self.job, self.process._handle)
                with httpx.Client(trust_env=False, timeout=0.4) as client:
                    for _ in range(30):
                        if self.process.poll() is not None:
                            break
                        try:
                            if client.get(self.url + "/api/version").is_success:
                                return self.url
                        except httpx.TransportError:
                            pass
                        time.sleep(0.1)
            except (OSError, pywintypes.error) as exc:
                self.stop()
                raise LlmUnavailable("Ollama could not start for the selected models folder.") from exc
            self.stop()
            raise LlmUnavailable("Ollama did not become ready for the selected models folder.")


SERVER = OllamaServer()


def select_model(local: LlmSettings, drive: dict[str, Any] | None, cloud: LlmSettings | None, *,
                 resolve: Callable = locate, serve: Callable | None = None) -> tuple[LlmSettings, str | None]:
    if local.provider != "ollama" or not drive:
        return local, None
    path = resolve(drive)
    if path:
        return (replace(local, ollama_base_url=serve(path)) if serve else local), None
    if cloud and not cloud.is_local:
        return cloud, f"Model drive unplugged. Using {cloud.label} ({cloud.model}) for goals and tool results."
    raise LlmUnavailable("Model drive unplugged. Reconnect it or choose a cloud model in Settings.")
