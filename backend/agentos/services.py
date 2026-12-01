"""Wires the backend services together. Tests build them with an in-memory database and a scripted generator."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from agentos.audit import AuditLog
from agentos.catalog import Catalog, default_catalog
from agentos.credentials import get_secret, load_dev_env
from agentos.db import Database
from agentos.governance import Policy
from agentos.orchestration.planner import GeneratorFactory, PlanningService
from agentos.profiles import ProfileStore

LlmStatus = Callable[[], dict[str, Any]]


@dataclass(frozen=True)
class AppServices:
    db: Database
    audit: AuditLog
    profiles: ProfileStore
    catalog: Catalog
    policy: Policy
    planning: PlanningService
    llm_status: LlmStatus

    @classmethod
    def create(cls, db: Database, generator_factory: GeneratorFactory, llm_status: LlmStatus,
               policy: Policy | None = None, catalog: Catalog | None = None) -> AppServices:
        audit = AuditLog(db)
        catalog = catalog or default_catalog()
        policy = policy or Policy.default()
        planning = PlanningService(db, audit, catalog, policy, generator_factory)
        return cls(db, audit, ProfileStore(db), catalog, policy, planning, llm_status)

    @classmethod
    def default(cls) -> AppServices:
        from agentos.llm.providers import LlmSettings, planner_factory

        load_dev_env()
        return cls.create(
            Database.open_default(),
            planner_factory(LlmSettings.from_env, get_secret),
            lambda: LlmSettings.from_env().status(get_secret),
        )
