"""`agentos-backend.exe --self-check`: confirms a packaged build contains everything it needs at run time.

PyInstaller builds can start fine and then fail only when a lazily imported module is first used (for example the
Gemini client). This imports each such module, opens an in-memory database and prints one line per check.
Exit code 0 means every check passed. Nothing is sent over the network and no secret is read.
"""
from __future__ import annotations

import importlib
import sys
from collections.abc import Callable

from agentos.db import Database

MODULES = (
    "uvicorn", "fastapi", "pydantic", "httpx",
    "langchain_google_genai", "langchain_groq", "langchain_ollama", "langchain_openai",
    "agentos.tools.slack", "agentos.tools.github", "agentos.api_settings", "agentos.api_memory", "agentos.api_activity",
    "agentos.settings_store", "agentos.memory_store", "agentos.adaptation", "fastembed", "sqlite_vec",
    "win32com.client", "pythoncom", "send2trash", "pypdf", "docx", "keyring",
)


def _import(name: str) -> Callable[[], str]:
    def check() -> str:
        module = importlib.import_module(name)
        return getattr(module, "__version__", "") or "ok"
    return check


def _database() -> str:
    db = Database.in_memory()
    version = db.schema_version()
    db.close()
    return f"schema v{version}"


def _keyring_backend() -> str:
    import keyring

    return type(keyring.get_keyring()).__name__


def run() -> int:
    checks: list[tuple[str, Callable[[], str]]] = [(name, _import(name)) for name in MODULES]
    checks += [("database", _database), ("keyring backend", _keyring_backend)]
    failed = 0
    for label, check in checks:
        try:
            detail = check()
            sys.stdout.write(f"OK    {label}: {detail}\n")
        except Exception as exc:  # report every failure, then exit non-zero
            failed += 1
            sys.stdout.write(f"FAIL  {label}: {type(exc).__name__}: {exc}\n")
    sys.stdout.write("SELF-CHECK PASS\n" if failed == 0 else f"SELF-CHECK FAIL ({failed} problem(s))\n")
    return 0 if failed == 0 else 1
