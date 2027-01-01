"""Settings & Governance routes: every profile can look, only an Admin can change anything.

Keys go straight to Windows Credential Manager. Responses only say whether each key is set and where it comes from;
values are never returned, logged or written to the audit trail.
"""
from __future__ import annotations

from typing import Annotated, Any, Literal
from urllib.parse import urlparse

from fastapi import APIRouter
from fastapi import Path as PathParam
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from agentos.api import RUN_ID_PATTERN, Acting, ApiError, Services, _connections, ok
from agentos.governance import Role
from agentos.orchestration.resources import BudgetSettings
from agentos.llm.providers import DEFAULT_MODELS, KEY_NAMES, LABELS, PROVIDERS, LlmSettings
from agentos.privacy import delete_profile
from agentos.profiles import Profile
from agentos.services import AppServices
from agentos.settings_store import (MAX_EXPIRY_MINUTES, MAX_FALLBACKS, MAX_MODELS, MIN_EXPIRY_MINUTES, ONE_ENDPOINT,
                                    endpoint_hosts, forget_llm, load_llm_settings, save_fallbacks, save_llm,
                                    save_models, save_policy, saved_models, stored_fallbacks, stored_llm,
                                    validated_fallbacks, validated_llm, validated_models, validated_policy)
from agentos.settings_store import current_policy_version, policy_history, policy_version
from agentos.settings_store import load_budgets, save_budgets, validated_budgets
from agentos.tools.base import ToolError
from agentos.tools.files import FileScope, PathGuard
from agentos.settings_store import model_drive
from agentos.tools.setup import FILE_SCOPE_KEY, load_file_scope, save_file_scope

# Keys managed on the Settings screen. Bot tokens and the Google sign-in are managed in Integrations.
MANAGED_KEYS: dict[str, str] = {
    "AGENTOS_LLM_API_KEY": "AI model: OpenAI-compatible endpoint (for example TokenRouter)",
    "GEMINI_API_KEY": "AI model: Gemini",
    "GROQ_API_KEY": "AI model: Groq",
    "NVIDIA_API_KEY": "AI model: NVIDIA (build.nvidia.com)",
    "TAVILY_API_KEY": "Web research (Tavily)",
    "GITHUB_CLIENT_ID": "GitHub: client ID of your OAuth App with Device Flow enabled (not secret)",
}
ENDPOINT_KEY = KEY_NAMES["openai_compatible"]
MAX_FOLDERS = 20
KeyName = Annotated[str, PathParam(pattern=r"^[A-Z][A-Z0-9_]{2,40}$")]
ProfileId = Annotated[str, PathParam(pattern=RUN_ID_PATTERN)]
FolderPath = Annotated[str, Field(min_length=1, max_length=500)]

settings_router = APIRouter(prefix="/api")


class LlmBody(BaseModel):
    provider: str = Field(max_length=40)
    model: str = Field(default="", max_length=200)
    base_url: str = Field(default="", max_length=500)
    models_folder: str | None = Field(default=None, max_length=500)


class KeyBody(BaseModel):
    value: str = Field(min_length=8, max_length=500, pattern=r"^\S+$")


class FileScopeBody(BaseModel):
    mode: Literal["selected_folders", "user_folders", "whole_pc"]
    folders: list[FolderPath] = Field(default_factory=list, max_length=MAX_FOLDERS)


class PolicyBody(BaseModel):
    overrides: dict[str, str] = Field(default_factory=dict)
    approval_expiry_minutes: int


class RoleBody(BaseModel):
    role: Role


class DeleteProfileBody(BaseModel):
    confirm_name: str = Field(min_length=1, max_length=60)


class ResourceBody(BaseModel):
    active_time_limit_seconds: int = Field(gt=0, le=86_400)
    tool_call_limit: int = Field(gt=0, le=10_000)
    token_budget: int | None = Field(default=100_000, gt=0, le=1_000_000_000)
    max_active_runs: int = Field(gt=0, le=32)


def _admin(acting: Profile) -> None:
    if not acting.role.can_manage:
        raise ApiError(403, "forbidden", "Only an Admin can change settings.")


def _key_source(services: AppServices, name: str) -> str | None:
    if services.connections is None:
        return None
    try:
        return services.connections.secret_source(name)
    except Exception:  # Credential Manager unavailable: the key shows as not set, and saving reports the error
        return None


def _policy_data(services: AppServices) -> dict[str, Any]:
    policy = services.current_policy
    return {"version": current_policy_version(services.db), "approval_expiry_minutes": policy.approval_expiry_minutes, "min_expiry_minutes": MIN_EXPIRY_MINUTES,
            "max_expiry_minutes": MAX_EXPIRY_MINUTES,
            "tools": [{"name": spec.name, "connector": spec.connector, "description": spec.description,
                       "default": spec.risk.value, "effective": policy.effective_tier(spec.name, spec.risk).value}
                      for spec in services.catalog]}


def settings_data(services: AppServices, acting: Profile) -> dict[str, Any]:
    providers = [{"id": p, "label": LABELS[p], "default_model": DEFAULT_MODELS[p], "key_name": KEY_NAMES.get(p)}
                 for p in PROVIDERS]
    return {
        "can_edit": acting.role.can_manage,
        "llm": {**services.llm_status(), "base_url": load_llm_settings(services.db).base_url,
                "saved": stored_llm(services.db), "providers": providers,
                "saved_fallbacks": stored_fallbacks(services.db), "max_fallbacks": MAX_FALLBACKS,
                "saved_models": saved_models(services.db), "max_models": MAX_MODELS,
                "models_folder": (model_drive(services.db) or {}).get("path", "")},
        "keys": [{"name": name, "purpose": purpose, "source": _key_source(services, name)}
                 for name, purpose in MANAGED_KEYS.items()],
        "file_scope": load_file_scope(services.db).to_dict(),
        "resources": load_budgets(services.db).to_dict(),
        "file_scope_chosen": services.db.query_one("SELECT 1 FROM settings WHERE key=?", (FILE_SCOPE_KEY,)) is not None,
        "has_started_run": services.db.query_one("SELECT 1 FROM runs WHERE profile_id=? AND started_at IS NOT NULL LIMIT 1",
                                                 (acting.profile_id,)) is not None,
        "policy": _policy_data(services),
    }


def _changed(services: AppServices, acting: Profile, event: str, note: str | None = None,
             **payload: Any) -> JSONResponse:
    services.audit.append(event, actor=f"profile:{acting.profile_id}", profile_id=acting.profile_id, payload=payload)
    return ok({"note": note, "settings": settings_data(services, acting)})


def _managed(name: str) -> None:
    if name not in MANAGED_KEYS:
        raise ApiError(404, "not_found", "That key is not managed here. Bot tokens and the Google sign-in are in "
                                         "Integrations.")


@settings_router.get("/settings")
def get_settings(services: Services, acting: Acting) -> JSONResponse:
    return ok(settings_data(services, acting))


def _known_endpoint_hosts(services: AppServices) -> set[str]:
    """Endpoint hosts the key is already sent to: the chosen model's and any saved backup's."""
    hosts = {urlparse(load_llm_settings(services.db).base_url).hostname or ""}
    hosts |= {urlparse(b["base_url"]).hostname or "" for b in stored_fallbacks(services.db)
              if b["provider"] == "openai_compatible"}
    return hosts - {""}


def _guard_endpoint_key(services: AppServices, new_url: str) -> str | None:
    """The endpoint key belongs to the endpoint it was issued for, so it is never sent to a new host: a saved key is
    removed (the Admin pastes the new endpoint's key under Keys), and a key from backend/.env blocks the change. This
    holds whether the new endpoint is the chosen model's or a backup's."""
    new_host = urlparse(new_url).hostname
    known = _known_endpoint_hosts(services)
    old_host = ", ".join(sorted(known))
    if not new_host or new_host in known:
        return None
    source = _key_source(services, ENDPOINT_KEY)
    if source == "env":
        raise ApiError(409, "conflict", f"{ENDPOINT_KEY} is set in backend/.env for {old_host or 'another endpoint'}. "
                                        f"Remove it there first so it is never sent to {new_host}, then paste that "
                                        "endpoint's key under Keys.")
    if source == "stored" and services.connections is not None:
        try:
            services.connections.delete_secret(ENDPOINT_KEY)
        except Exception as exc:
            raise ApiError(500, "storage", "Windows Credential Manager could not remove the old endpoint's key, so "
                                           "the endpoint was not changed. Try again.") from exc
        return f"The saved {ENDPOINT_KEY} was removed because the endpoint changed to {new_host}. Paste that " \
               "endpoint's key under Keys."
    return None


@settings_router.post("/settings/llm")
def set_llm(body: LlmBody, services: Services, acting: Acting) -> JSONResponse:
    _admin(acting)
    try:
        value = validated_llm(body.provider, body.model, body.base_url)
    except ValueError as exc:
        raise ApiError(422, "validation", str(exc)) from exc
    provider = value["provider"]
    chosen = LlmSettings(provider, value["model"] or DEFAULT_MODELS[provider],  # type: ignore[arg-type,index]
                         load_llm_settings(services.db).ollama_base_url, value["base_url"])
    backups = [LlmSettings(b["provider"], b["model"] or DEFAULT_MODELS[b["provider"]],  # type: ignore[arg-type]
                           chosen.ollama_base_url, b["base_url"]) for b in stored_fallbacks(services.db)]
    if len(endpoint_hosts(chosen, *backups)) > 1:
        raise ApiError(422, "validation", ONE_ENDPOINT.replace("for this backup", "for the backup first"))
    note = _guard_endpoint_key(services, value["base_url"])
    if chosen.is_local and any(not b.is_local for b in backups):
        note = " ".join(filter(None, [note, "Your cloud backup models are not used while a model on this computer is "
                                            "chosen, so goals stay on this device."]))
    try:
        save_llm(services.db, value, body.models_folder)
    except ValueError as exc:
        raise ApiError(422, "validation", str(exc)) from exc
    return _changed(services, acting, "settings.llm_changed", note, provider=value["provider"], model=value["model"],
                    endpoint_host=urlparse(value["base_url"]).hostname or "")


class FallbackModel(BaseModel):
    provider: str = Field(max_length=40)
    model: str = Field(default="", max_length=200)
    base_url: str = Field(default="", max_length=500)


class FallbacksBody(BaseModel):
    models: list[FallbackModel] = Field(default_factory=list, max_length=MAX_FALLBACKS)


@settings_router.post("/settings/llm/fallbacks")
def set_fallbacks(body: FallbacksBody, services: Services, acting: Acting) -> JSONResponse:
    """The backup models tried in order when the chosen one cannot answer. Admins only."""
    _admin(acting)
    try:
        items = validated_fallbacks(load_llm_settings(services.db), [m.model_dump() for m in body.models])
    except ValueError as exc:
        raise ApiError(422, "validation", str(exc)) from exc
    notes = [_guard_endpoint_key(services, i["base_url"]) for i in items if i["provider"] == "openai_compatible"]
    save_fallbacks(services.db, items)
    return _changed(services, acting, "settings.llm_fallbacks_changed", " ".join(filter(None, notes)) or None,
                    models=[{"provider": i["provider"], "model": i["model"],
                             "endpoint_host": urlparse(i["base_url"]).hostname or ""} for i in items])


class ModelsBody(BaseModel):
    models: list[FallbackModel] = Field(min_length=1, max_length=MAX_MODELS)
    models_folder: str | None = Field(default=None, max_length=500)


@settings_router.post("/settings/llm/models")
def set_models(body: ModelsBody, services: Services, acting: Acting) -> JSONResponse:
    """The AI models in the order they are tried: each one is asked when the ones before it cannot answer (down,
    rate-limited, missing key or model). No model is "main" or "backup". Admins only."""
    _admin(acting)
    try:
        items = validated_models([m.model_dump() for m in body.models],
                                 load_llm_settings(services.db).ollama_base_url)
    except ValueError as exc:
        raise ApiError(422, "validation", str(exc)) from exc
    endpoint = next((i["base_url"] for i in items if i["provider"] == "openai_compatible"), "")
    note = _guard_endpoint_key(services, endpoint) if endpoint else None
    folder = body.models_folder if items[0]["provider"] == "ollama" else None
    try:
        save_models(services.db, items, folder)
    except ValueError as exc:
        raise ApiError(422, "validation", str(exc)) from exc
    return _changed(services, acting, "settings.llm_models_changed", note,
                    models=[{"provider": i["provider"], "model": i["model"],
                             "endpoint_host": urlparse(i["base_url"]).hostname or ""} for i in items])


@settings_router.post("/settings/llm/reset")
def reset_llm(services: Services, acting: Acting) -> JSONResponse:
    _admin(acting)
    forget_llm(services.db)
    return _changed(services, acting, "settings.llm_changed", reset=True)


@settings_router.post("/settings/keys/{name}")
def save_key(name: KeyName, body: KeyBody, services: Services, acting: Acting) -> JSONResponse:
    connections = _connections(services, acting)
    _managed(name)
    try:
        connections.write_secret(name, body.value)
    except Exception as exc:  # Credential Manager refused the write: say so without echoing the key
        raise ApiError(500, "storage", "Windows Credential Manager could not save the key. Try again.") from exc
    return _changed(services, acting, "settings.key_saved", key=name)


@settings_router.delete("/settings/keys/{name}")
def delete_key(name: KeyName, services: Services, acting: Acting) -> JSONResponse:
    connections = _connections(services, acting)
    _managed(name)
    try:
        connections.delete_secret(name)
    except Exception as exc:
        raise ApiError(500, "storage", "Windows Credential Manager could not remove the key. Try again.") from exc
    note = f"{name} is still set in backend/.env; remove it there too." if _key_source(services, name) == "env" else None
    return _changed(services, acting, "settings.key_removed", note, key=name)


def _checked_folders(raw: list[str]) -> tuple[str, ...]:
    """Each folder must exist and sit outside protected and hidden locations (the same rules the file tools use)."""
    guard = PathGuard(FileScope(mode="whole_pc"))
    folders: list[str] = []
    for text in raw:
        try:
            path = guard.check(text)
        except ToolError as exc:
            raise ApiError(422, "validation", exc.message) from exc
        if not path.is_dir():
            raise ApiError(422, "validation", f"{path} is a file. Choose a folder.")
        if path.parent == path:
            raise ApiError(422, "validation", f"{path} is a whole drive. Choose a folder inside it, or pick Whole PC.")
        if str(path) not in folders:
            folders.append(str(path))
    return tuple(folders)


@settings_router.post("/settings/file-scope")
def set_file_scope(body: FileScopeBody, services: Services, acting: Acting) -> JSONResponse:
    _admin(acting)
    folders = _checked_folders(body.folders)
    if body.mode == "selected_folders" and not folders:
        raise ApiError(422, "validation", "Add at least one folder, or choose another scope.")
    scope = FileScope(mode=body.mode, folders=folders)
    save_file_scope(services.db, scope)
    return _changed(services, acting, "settings.file_scope_changed", mode=scope.mode, folders=list(scope.folders))


@settings_router.post("/settings/policy")
def set_policy(body: PolicyBody, services: Services, acting: Acting) -> JSONResponse:
    _admin(acting)
    try:
        policy = validated_policy(services.catalog, body.overrides, body.approval_expiry_minutes)
    except ValueError as exc:
        raise ApiError(422, "validation", str(exc)) from exc
    version = save_policy(services.db, policy, changed_by=acting.profile_id)
    services.apply_policy(policy)
    return _changed(services, acting, "settings.policy_changed", version=version,
                    overrides={tool: tier.value for tool, tier in policy.overrides},
                    approval_expiry_minutes=policy.approval_expiry_minutes)


@settings_router.post("/profiles/{profile_id}/role")
def set_role(profile_id: ProfileId, body: RoleBody, services: Services, acting: Acting) -> JSONResponse:
    _admin(acting)
    before = services.profiles.get(profile_id)
    if before is None:
        raise ApiError(404, "not_found", "No profile with that ID.")
    try:
        after = services.profiles.set_role(profile_id, body.role)
    except ValueError as exc:
        raise ApiError(409, "conflict", str(exc)) from exc
    except LookupError as exc:
        raise ApiError(404, "not_found", "No profile with that ID.") from exc
    services.audit.append("profile.role_changed", actor=f"profile:{acting.profile_id}", profile_id=profile_id,
                          payload={"display_name": after.display_name, "from": before.role.value,
                                   "to": after.role.value})
    return ok([p.to_dict() for p in services.profiles.list()])


@settings_router.post("/settings/resources")
def set_resources(body: ResourceBody, services: Services, acting: Acting) -> JSONResponse:
    _admin(acting)
    try:
        budgets = validated_budgets(body.active_time_limit_seconds, body.tool_call_limit, body.token_budget,
                                    body.max_active_runs)
    except ValueError as exc:
        raise ApiError(422, "validation", str(exc)) from exc
    save_budgets(services.db, budgets)
    services.apply_budgets(budgets)
    return _changed(services, acting, "settings.resources_changed", **budgets.to_dict())


@settings_router.get("/settings/policy/history")
def get_policy_history(services: Services, acting: Acting) -> JSONResponse:
    """Every saved policy, newest first. Everyone can look; only an Admin can change or restore."""
    return ok(policy_history(services.db))


@settings_router.post("/settings/policy/restore/{version}")
def restore_policy(version: Annotated[int, PathParam(ge=1, le=1_000_000)], services: Services,
                   acting: Acting) -> JSONResponse:
    """Make an earlier policy current again, as a new version. It is validated against today's catalog, so a restore
    can never lower a tool below its default tier."""
    _admin(acting)
    saved = policy_version(services.db, version)
    if saved is None:
        raise ApiError(404, "not_found", "No policy version with that number.")
    stored = saved["policy"]
    try:
        policy = validated_policy(services.catalog, stored.get("overrides") or {},
                                  int(stored.get("approval_expiry_minutes", 15)))
    except (TypeError, ValueError) as exc:
        raise ApiError(409, "conflict", f"Version {version} cannot be restored: {exc}") from exc
    new_version = save_policy(services.db, policy, changed_by=acting.profile_id, restored_from=version)
    services.apply_policy(policy)
    return _changed(services, acting, "settings.policy_restored", version=new_version, restored_from=version)


@settings_router.delete("/profiles/{profile_id}")
def remove_profile(profile_id: ProfileId, body: DeleteProfileBody, services: Services, acting: Acting) -> JSONResponse:
    """Admin only: delete a profile with its runs, memory, team and recommendations. The person's display name must be
    typed to confirm. The last Admin cannot be deleted; nothing belonging to another profile is touched."""
    _admin(acting)
    target = services.profiles.get(profile_id)
    if target is None:
        raise ApiError(404, "not_found", "No profile with that ID.")
    if body.confirm_name.strip() != target.display_name:
        raise ApiError(422, "validation", "Type the profile's name exactly to confirm deleting it.")
    try:
        counts = delete_profile(services.db, profile_id)
    except LookupError as exc:
        raise ApiError(404, "not_found", "No profile with that ID.") from exc
    except ValueError as exc:
        raise ApiError(409, "conflict", str(exc)) from exc
    services.audit.append("profile.deleted", actor=f"profile:{acting.profile_id}", profile_id=profile_id,
                          payload={"role": target.role.value, "removed": counts})
    return ok({"profile_id": profile_id, "removed": counts,
               "profiles": [p.to_dict() for p in services.profiles.list()]})
