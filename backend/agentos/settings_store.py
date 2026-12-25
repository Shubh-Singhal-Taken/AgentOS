"""Settings an Admin changes in Settings & Governance, kept in the settings table: the risk policy and the AI model.

Keys never go here (they live in Windows Credential Manager); the file scope is stored by tools/setup.py. Values saved
here replace the defaults from environment variables or backend/.env.
"""
from __future__ import annotations

import ipaddress
import json
import re
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlparse

from agentos.catalog import Catalog
from agentos.db import Database, utc_now
from agentos.governance import DEFAULT_APPROVAL_EXPIRY_MINUTES, TIER_RANK, Policy, RiskTier
from agentos.llm.providers import DEFAULT_MODELS, PROVIDERS, LlmSettings
from agentos.ollama_drive import SERVER, describe, select_model
from agentos.orchestration.planner import LlmUnavailable
from agentos.orchestration.resources import BudgetSettings

POLICY_KEY = "governance.policy"
LLM_KEY = "llm.settings"
MIN_EXPIRY_MINUTES = 5
MAX_EXPIRY_MINUTES = 60
MODEL_PATTERN = re.compile(r"^[A-Za-z0-9._:/@+-]{1,200}$")


def _read(db: Database, key: str) -> dict[str, Any] | None:
    row = db.query_one("SELECT value_json FROM settings WHERE key = ?", (key,))
    if row is None:
        return None
    value = json.loads(row["value_json"])
    return value if isinstance(value, dict) else None


def _write(db: Database, key: str, value: Mapping[str, Any]) -> None:
    db.execute(
        "INSERT INTO settings (key, value_json, updated_at) VALUES (?, ?, ?)"
        " ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at",
        (key, json.dumps(dict(value)), utc_now()),
    )


def _clamp_expiry(minutes: Any) -> int:
    try:
        value = int(minutes)
    except (TypeError, ValueError):
        return DEFAULT_APPROVAL_EXPIRY_MINUTES
    return min(MAX_EXPIRY_MINUTES, max(MIN_EXPIRY_MINUTES, value))


def load_policy(db: Database) -> Policy:
    """The saved policy, or the default one. Unknown tiers in the stored row are ignored."""
    value = _read(db, POLICY_KEY) or {}
    tiers = {tier.value for tier in RiskTier}
    overrides = tuple(sorted((str(tool), RiskTier(tier)) for tool, tier in (value.get("overrides") or {}).items()
                             if tier in tiers))
    return Policy(overrides=overrides,
                  approval_expiry_minutes=_clamp_expiry(value.get("approval_expiry_minutes",
                                                                  DEFAULT_APPROVAL_EXPIRY_MINUTES)))


def validated_policy(catalog: Catalog, overrides: Mapping[str, str], expiry_minutes: int) -> Policy:
    """A policy built from the Settings form. A tool's tier can only be raised above its default, never lowered."""
    if not MIN_EXPIRY_MINUTES <= expiry_minutes <= MAX_EXPIRY_MINUTES:
        raise ValueError(f"Approvals must expire after {MIN_EXPIRY_MINUTES} to {MAX_EXPIRY_MINUTES} minutes.")
    kept: list[tuple[str, RiskTier]] = []
    for tool, raw_tier in overrides.items():
        spec = catalog.get(tool)
        if spec is None:
            raise ValueError(f"There is no tool called {tool}.")
        try:
            tier = RiskTier(raw_tier)
        except ValueError as exc:
            raise ValueError(f"{raw_tier} is not a risk tier.") from exc
        if TIER_RANK[tier] < TIER_RANK[spec.risk]:
            raise ValueError(f"{tool} is {spec.risk.value} by default; policy can raise a tier, never lower it.")
        if tier is not spec.risk:
            kept.append((tool, tier))
    return Policy(overrides=tuple(sorted(kept)), approval_expiry_minutes=expiry_minutes)


def save_policy(db: Database, policy: Policy, changed_by: str | None = None,
                restored_from: int | None = None) -> int:
    """Make this the current policy and record it as a new version, in one transaction. Returns the version."""
    value = policy.to_dict()
    with db.transaction():
        _write(db, POLICY_KEY, value)
        cursor = db.execute("INSERT INTO policy_versions (policy_json, changed_by, changed_at, restored_from)"
                            " VALUES (?, ?, ?, ?)", (json.dumps(value), changed_by, utc_now(), restored_from))
    return int(cursor.lastrowid or 0)


def _version_dict(row: Any) -> dict[str, Any]:
    return {"version": row["version"], "policy": json.loads(row["policy_json"]), "changed_by": row["changed_by"],
            "changed_at": row["changed_at"], "restored_from": row["restored_from"]}


def policy_history(db: Database, limit: int = 50) -> list[dict[str, Any]]:
    """Saved policy versions, newest first."""
    rows = db.query("SELECT * FROM policy_versions ORDER BY version DESC LIMIT ?", (limit,))
    return [_version_dict(r) for r in rows]


def policy_version(db: Database, version: int) -> dict[str, Any] | None:
    row = db.query_one("SELECT * FROM policy_versions WHERE version = ?", (version,))
    return _version_dict(row) if row else None


def current_policy_version(db: Database) -> int | None:
    row = db.query_one("SELECT MAX(version) AS v FROM policy_versions")
    return int(row["v"]) if row and row["v"] is not None else None


def load_llm_settings(db: Database) -> LlmSettings:
    """The AI model settings: the environment (backend/.env) first, replaced by what was saved in Settings."""
    base = LlmSettings.from_env()
    stored = _read(db, LLM_KEY)
    if not stored or stored.get("provider") not in PROVIDERS:
        return base
    provider = stored["provider"]
    model = str(stored.get("model") or "") or DEFAULT_MODELS[provider]
    return LlmSettings(provider, model, base.ollama_base_url, str(stored.get("base_url") or ""),
                       base.structured_override)


def _unusable_host(host: str) -> bool:
    """Link-local (cloud metadata services live there), multicast and unspecified addresses."""
    try:
        address = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return False
    return address.is_link_local or address.is_multicast or address.is_unspecified


def validated_llm(provider: str, model: str, base_url: str) -> dict[str, str]:
    """The AI model choice from the Settings form, checked before it is saved."""
    if provider not in PROVIDERS:
        raise ValueError(f"Choose one of: {', '.join(PROVIDERS)}.")
    model = model.strip()
    if model and not MODEL_PATTERN.match(model):
        raise ValueError("The model name can contain letters, digits and . _ : / @ + - only.")
    if provider == "openai_compatible" and not model:
        raise ValueError("An OpenAI-compatible endpoint needs a model name (the model ID your provider lists).")
    url = base_url.strip().rstrip("/") if provider == "openai_compatible" else ""
    if url:
        parsed = urlparse(url)
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("Enter the endpoint without a user name, password or query (the key goes in Keys).")
        if _unusable_host(parsed.hostname or ""):
            raise ValueError("That address cannot be an AI model endpoint (link-local or unspecified address).")
    problem = LlmSettings(provider, model or DEFAULT_MODELS[provider], "", url).endpoint_problem()  # type: ignore[arg-type]
    if problem:
        raise ValueError(problem.replace("AGENTOS_LLM_BASE_URL", "The endpoint"))
    return {"provider": provider, "model": model, "base_url": url}


def model_drive(db: Database) -> dict[str, Any] | None:
    return _read(db, "ollama.drive")


def active_model(db: Database, *, start: bool = False) -> tuple[LlmSettings, str | None]:
    preferred = load_llm_settings(db)
    if preferred.provider != "ollama":
        return preferred, None
    fallback = _read(db, "ollama.fallback")
    cloud = LlmSettings(**fallback) if fallback else None
    return select_model(preferred, model_drive(db), cloud, serve=SERVER.serve if start else None)


def active_model_status(db: Database, read_secret) -> dict[str, Any]:
    try:
        model, notice = active_model(db)
    except LlmUnavailable as exc:
        return {**load_llm_settings(db).status(read_secret), "configured": False, "problem": str(exc)}
    return {**model.status(read_secret), "drive_notice": notice}


def save_llm(db: Database, value: Mapping[str, str], folder: str | None = None) -> None:
    with db.transaction():
        old = load_llm_settings(db)
        if value["provider"] == "ollama" and folder:
            existing = model_drive(db)
            if existing is None or existing.get("path") != folder:
                _write(db, "ollama.drive", describe(folder))
            if not old.is_local:
                _write(db, "ollama.fallback", {"provider": old.provider, "model": old.model,
                                              "base_url": old.base_url, "ollama_base_url": old.ollama_base_url,
                                              "structured_override": old.structured_override})
        else:
            db.execute("DELETE FROM settings WHERE key IN ('ollama.drive','ollama.fallback')")
        _write(db, LLM_KEY, value)


def stored_llm(db: Database) -> dict[str, str] | None:
    """What was saved in Settings, or None when the model comes from backend/.env."""
    value = _read(db, LLM_KEY)
    if not value or value.get("provider") not in PROVIDERS:
        return None
    return {"provider": str(value["provider"]), "model": str(value.get("model") or ""),
            "base_url": str(value.get("base_url") or "")}


def forget_llm(db: Database) -> None:
    """Go back to the model from backend/.env."""
    db.execute("DELETE FROM settings WHERE key IN (?, 'ollama.drive', 'ollama.fallback')", (LLM_KEY,))


RESOURCE_KEY = "execution.budgets"


def load_budgets(db: Database) -> BudgetSettings:
    value = _read(db, RESOURCE_KEY) or {}
    try:
        return BudgetSettings(
            value.get("active_time_limit_seconds", 600), value.get("tool_call_limit", 30),
            value.get("token_budget", 100_000), value.get("max_active_runs", 3),
        ).validated()
    except ValueError:
        return BudgetSettings()


def validated_budgets(active_seconds: int, tool_calls: int, token_budget: int | None,
                      max_active_runs: int) -> BudgetSettings:
    budgets = BudgetSettings(active_seconds, tool_calls, token_budget, max_active_runs).validated()
    if active_seconds > 86_400 or tool_calls > 10_000 or max_active_runs > 32:
        raise ValueError("Execution limits are above the supported maximum.")
    if token_budget is not None and token_budget > 1_000_000_000:
        raise ValueError("The token budget is above the supported maximum.")
    return budgets


def save_budgets(db: Database, budgets: BudgetSettings) -> None:
    _write(db, RESOURCE_KEY, budgets.to_dict())
