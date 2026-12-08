"""Credentials: Windows Credential Manager first (installed app), then environment variables or backend/.env
(development only). Values are never logged or returned by the API."""
from __future__ import annotations

import os
from pathlib import Path

import keyring
from dotenv import load_dotenv
from keyring.errors import KeyringError

SERVICE = "AgentOS"
DEV_ENV_FILE = Path(__file__).resolve().parents[1] / ".env"


def load_dev_env(path: Path = DEV_ENV_FILE) -> bool:
    """Load backend/.env if present. Real environment variables always win."""
    return path.is_file() and load_dotenv(path, override=False)


def get_secret(name: str) -> str | None:
    try:
        stored = keyring.get_password(SERVICE, name)
    except KeyringError:
        stored = None
    value = stored or os.environ.get(name, "")
    return value.strip() or None


def secret_source(name: str) -> str | None:
    """Where a secret comes from: "stored" (Credential Manager), "env" (environment or backend/.env) or None. Never
    the value itself."""
    try:
        stored = keyring.get_password(SERVICE, name)
    except KeyringError:
        stored = None
    if stored and stored.strip():
        return "stored"
    return "env" if os.environ.get(name, "").strip() else None


def set_secret(name: str, value: str) -> None:
    keyring.set_password(SERVICE, name, value)


def delete_secret(name: str) -> None:
    try:
        keyring.delete_password(SERVICE, name)
    except KeyringError:
        pass  # nothing stored under this name: deleting is already done
