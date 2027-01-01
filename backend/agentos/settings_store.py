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


FALLBACKS_KEY = "llm.fallbacks"
MAX_FALLBACKS = 3
MAX_MODELS = MAX_FALLBACKS + 1
LOCAL_ONLY = ("A model on this computer is first in the list, so the models after it must run on this computer too: "
              "AgentOS never sends your goals to the cloud on its own. Put a cloud model first if you want cloud "
              "models in the list.")
ONE_ENDPOINT = ("Only one OpenAI-compatible endpoint can be used at a time, because there is one endpoint key "
                "(AGENTOS_LLM_API_KEY). Use the same endpoint address, or choose another provider for this model.")


def _identity(settings: LlmSettings) -> tuple[str, str, str]:
    return settings.provider, settings.model, settings.base_url


def endpoint_hosts(*models: LlmSettings) -> set[str]:
    """The OpenAI-compatible endpoint hosts among these models (the endpoint key is sent to each of them)."""
    return {urlparse(m.base_url).hostname or "" for m in models if m.provider == "openai_compatible"} - {""}


def stored_fallbacks(db: Database) -> list[dict[str, str]]:
    """The backup models saved in Settings, in the order they are tried."""
    value = _read(db, FALLBACKS_KEY) or {}
    items = value.get("models") if isinstance(value.get("models"), list) else []
    return [{"provider": str(i.get("provider")), "model": str(i.get("model") or ""),
             "base_url": str(i.get("base_url") or "")}
            for i in items[:MAX_FALLBACKS] if isinstance(i, dict) and i.get("provider") in PROVIDERS]


def _as_settings(item: Mapping[str, str], ollama_base_url: str) -> LlmSettings:
    provider = item["provider"]
    model = item.get("model") or DEFAULT_MODELS[provider]  # type: ignore[index]
    return LlmSettings(provider, model, ollama_base_url, item.get("base_url") or "")  # type: ignore[arg-type]


def load_fallbacks(db: Database) -> tuple[LlmSettings, ...]:
    """Backups that may be used with the chosen model now: none in the cloud while the chosen model is local."""
    preferred = load_llm_settings(db)
    backups = tuple(_as_settings(i, preferred.ollama_base_url) for i in stored_fallbacks(db))
    return tuple(b for b in backups if b.is_local) if preferred.is_local else backups


def validated_fallbacks(primary: LlmSettings, items: list[Mapping[str, str]]) -> list[dict[str, str]]:
    """The backup list from the Settings form, checked against the chosen model before it is saved."""
    if len(items) > MAX_FALLBACKS:
        raise ValueError(f"Choose at most {MAX_FALLBACKS} backup models.")
    cleaned = [validated_llm(str(i.get("provider", "")), str(i.get("model", "")), str(i.get("base_url", "")))
               for i in items]
    backups = [_as_settings(c, primary.ollama_base_url) for c in cleaned]
    seen = {_identity(primary)}
    for backup in backups:
        if _identity(backup) in seen:
            raise ValueError(f"{backup.label} ({backup.model}) is listed twice. Each model in the list must be "
                             "different.")
        seen.add(_identity(backup))
    if primary.is_local and any(not b.is_local for b in backups):
        raise ValueError(LOCAL_ONLY)
    if len(endpoint_hosts(primary, *backups)) > 1:
        raise ValueError(ONE_ENDPOINT)
    return cleaned


def save_fallbacks(db: Database, items: list[dict[str, str]]) -> None:
    _write(db, FALLBACKS_KEY, {"models": items})


def validated_models(items: list[Mapping[str, str]], ollama_base_url: str) -> list[dict[str, str]]:
    """The ordered model list from the Settings form: 1 to MAX_MODELS different models, checked before saving. The
    models are tried in this order, each when the ones before it cannot answer."""
    if not items:
        raise ValueError("Add at least one AI model.")
    if len(items) > MAX_MODELS:
        raise ValueError(f"Choose at most {MAX_MODELS} AI models.")
    first = validated_llm(str(items[0].get("provider", "")), str(items[0].get("model", "")),
                          str(items[0].get("base_url", "")))
    return [first, *validated_fallbacks(_as_settings(first, ollama_base_url), list(items[1:]))]


def save_models(db: Database, items: list[dict[str, str]], folder: str | None = None) -> None:
    """Save the ordered list in one transaction: the first model is tried first, the rest after it in order."""
    with db.transaction():
        save_llm(db, items[0], folder)
        save_fallbacks(db, items[1:])


def saved_models(db: Database) -> list[dict[str, str]]:
    """The model list in the order it is tried. Until a list is saved here, the first model is backend/.env's."""
    current = load_llm_settings(db)
    first = stored_llm(db) or {"provider": current.provider, "model": current.model, "base_url": current.base_url}
    return [first, *stored_fallbacks(db)]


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
    """The chosen model's status, plus each backup's. Planning can run when any of them is ready, so `configured`
    is true then, and `problem` still says what is wrong with the chosen model."""
    backups = [{**b.status(read_secret), "base_url": b.base_url} for b in load_fallbacks(db)]
    ready_backup = any(b["configured"] for b in backups)
    try:
        model, notice = active_model(db)
    except LlmUnavailable as exc:
        status = {**load_llm_settings(db).status(read_secret), "configured": False, "problem": str(exc)}
    else:
        status = {**model.status(read_secret), "drive_notice": notice}
    return {**status, "configured": bool(status["configured"]) or ready_backup, "primary_ready":
            bool(status["configured"]), "fallbacks": backups, "fallbacks_skipped": len(stored_fallbacks(db))
            - len(backups), "models": _statuses_in_order(db, status, read_secret)}


def _statuses_in_order(db: Database, first: Mapping[str, Any], read_secret) -> list[dict[str, Any]]:
    """Each model's own status, in list order. A cloud model after a model on this computer is marked skipped: it is
    not used, so goals stay on this device."""
    preferred = load_llm_settings(db)
    rest = [_as_settings(i, preferred.ollama_base_url) for i in stored_fallbacks(db)]
    head = {key: first.get(key) for key in ("provider", "label", "model", "configured", "problem", "key_name",
                                            "is_cloud", "privacy_note")}
    return [{**head, "base_url": preferred.base_url, "skipped": False},
            *({**m.status(read_secret), "base_url": m.base_url, "skipped": preferred.is_local and not m.is_local}
              for m in rest)]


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
