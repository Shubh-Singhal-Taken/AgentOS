"""Wires the backend services together. Tests build them with an in-memory database, a scripted generator and
fake tools."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from agentos.audit import AuditLog
from agentos.catalog import Catalog, default_catalog
from agentos.credentials import get_secret, load_dev_env
from agentos.db import Database
from agentos.governance import Policy
from agentos.orchestration.approvals import ApprovalService
from agentos.orchestration.goal import InterpreterFactory
from agentos.orchestration.executor import ExecutionEngine
from agentos.adaptation import similar_successful_plan
from agentos.memory.threads import ThreadStore
from agentos.memory_store import MemoryStore
from agentos.team import TeamStore
from agentos.orchestration.planner import (GeneratorFactory, LlmUnavailable, PlanningService, Recall, RecalledMemory,
                                           RunContext)
from agentos.orchestration.replanning import ReplannerFactory
from agentos.orchestration.resources import BudgetSettings, ResourceLedger
from agentos.orchestration.reasoning import Reasoner, ReasonerFactory
from agentos.profiles import ProfileStore
from agentos.tools.base import CONNECTOR_LABELS, ToolRegistry
from agentos.tools.setup import Connections

LlmStatus = Callable[[], dict[str, Any]]
RECALL_LIMIT = 5  # remembered items given to the planner per goal
RECALL_TEAM_LIMIT = 8  # team members the goal mentions


def _no_reasoner() -> Reasoner:
    raise LlmUnavailable("No AI model is configured, so steps that need writing (agendas, summaries) cannot run.")


def _unconnected(registry: ToolRegistry, catalog: Catalog) -> Callable[[], tuple[str, ...]]:
    used = sorted({spec.connector for spec in catalog})

    def labels() -> tuple[str, ...]:
        ready = registry.ready_connectors()
        return tuple(CONNECTOR_LABELS.get(c, c) for c in used if c not in ready)

    return labels


def _memory_recall(db: Database) -> Recall:
    store = MemoryStore(db)

    def recall(profile_id: str, query: str) -> tuple[RecalledMemory, ...]:
        """Confirmed memory items, the team members the goal mentions, and the outline of a similar plan that
        succeeded before. Suggestions an agent saved are never recalled until confirmed."""
        items: list[RecalledMemory] = [(i.item_id, i.type, i.content, i.source or "manual")
                                       for i in store.search(profile_id, query, limit=RECALL_LIMIT)]
        team = TeamStore(db)
        items += [(m.member_id, "team", team.describe(profile_id, m), f"team:{m.member_id}")
                  for m in team.mentioned_in(profile_id, query)[:RECALL_TEAM_LIMIT]]
        earlier = similar_successful_plan(db, profile_id, query)
        if earlier is not None:
            items.append((earlier[0], "episode", earlier[1], f"plan:{earlier[0]}"))
        return tuple(items)

    return recall


def _thread_context(db: Database) -> RunContext:
    """Contextual memory: the conversation turns before the one that started a run, plus what it captured."""
    return ThreadStore(db).context_for_run


@dataclass(frozen=True)
class AppServices:
    db: Database
    audit: AuditLog
    profiles: ProfileStore
    catalog: Catalog
    policy: Policy
    planning: PlanningService
    llm_status: LlmStatus
    registry: ToolRegistry
    approvals: ApprovalService
    engine: ExecutionEngine
    connections: Connections | None = None  # connect/disconnect controls; None when connectors are faked in tests

    @classmethod
    def create(cls, db: Database, generator_factory: GeneratorFactory, llm_status: LlmStatus,
               policy: Policy | None = None, catalog: Catalog | None = None, *, registry: ToolRegistry | None = None,
               reasoner_factory: ReasonerFactory | None = None, approvals: ApprovalService | None = None,
               connections: Connections | None = None, synchronous: bool = False,
               interpreter_factory: InterpreterFactory | None = None,
               replanner_factory: ReplannerFactory | None = None, resource_settings: BudgetSettings | None = None,
               resources: ResourceLedger | None = None) -> AppServices:
        audit = AuditLog(db)
        catalog = catalog or default_catalog()
        policy = policy or Policy.default()
        registry = registry or ToolRegistry()  # nothing connected unless the caller provides connectors
        resources = resources or ResourceLedger(db, audit)
        resource_settings = resource_settings or BudgetSettings()
        profiles = ProfileStore(db)
        planning = PlanningService(db, audit, catalog, policy, generator_factory,
                                   unconnected=_unconnected(registry, catalog), recall=_memory_recall(db),
                                   interpreter_factory=interpreter_factory, budgets=resource_settings,
                                   resources=resources, run_context=_thread_context(db))
        approvals = approvals or ApprovalService(db, audit, expiry_minutes=policy.approval_expiry_minutes)
        engine = ExecutionEngine(db, audit, catalog, policy, registry, approvals, profiles, planning,
                                 reasoner_factory or _no_reasoner, synchronous=synchronous,
                                 replanner_factory=replanner_factory, resources=resources,
                                 max_active_runs=resource_settings.max_active_runs)
        return cls(db, audit, profiles, catalog, policy, planning, llm_status, registry, approvals, engine,
                   connections)

    @property
    def current_policy(self) -> Policy:
        """The policy in force now (Settings can replace the one the app started with)."""
        return self.engine.policy

    def apply_policy(self, policy: Policy) -> None:
        """Use a newly saved policy from now on: plans are checked with it, every step decides with it again just
        before it runs, and new approval requests expire on its schedule."""
        self.planning.policy = policy
        self.engine.policy = policy
        self.approvals.expiry = timedelta(minutes=policy.approval_expiry_minutes)

    def apply_budgets(self, budgets: BudgetSettings) -> None:
        """Apply defaults to new runs and the global admission cap; existing per-run limits remain unchanged."""
        self.planning.budgets = budgets
        self.engine.max_active_runs = budgets.max_active_runs
        self.engine.admit_queued()

    @classmethod
    def default(cls) -> AppServices:
        from agentos.llm.providers import (LlmSettings, interpreter_factory, planner_factory, reasoner_factory,
                                           replanner_factory)
        from agentos.settings_store import active_model, active_model_status, load_budgets, load_policy
        from agentos.tools.setup import build_connectors

        load_dev_env()
        db = Database.open_default()
        resources = ResourceLedger(db, AuditLog(db))
        resource_settings = load_budgets(db)
        registry, connections = build_connectors(db, get_secret)

        def read_llm() -> LlmSettings:  # read on every request, so a model or key saved in Settings works without a restart
            return active_model(db, start=True)[0]

        return cls.create(
            db,
            planner_factory(read_llm, get_secret, usage=resources.record_usage),
            lambda: active_model_status(db, get_secret),
            load_policy(db),
            registry=registry,
            reasoner_factory=reasoner_factory(read_llm, get_secret, usage=resources.record_usage),
            interpreter_factory=interpreter_factory(read_llm, get_secret, usage=resources.record_usage),
            replanner_factory=replanner_factory(read_llm, get_secret, usage=resources.record_usage),
            resource_settings=resource_settings, resources=resources,
            connections=connections,
        )
