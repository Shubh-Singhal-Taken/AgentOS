"""Wires the backend services together. Tests build them with an in-memory database, a scripted generator and
fake tools."""
from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from agentos.audit import AuditLog
from agentos.catalog import Catalog, default_catalog
from agentos.credentials import get_secret, load_dev_env
from agentos.db import Database
from agentos.governance import Policy
from agentos.llm.failover import Switch, SwitchHook
from agentos.orchestration.approvals import ApprovalService
from agentos.orchestration.goal import InterpreterFactory
from agentos.orchestration.executor import ExecutionEngine
from agentos.memory.pipelines.structured import EMAIL
from agentos.memory.router import MemoryRouter, OwnAddresses, no_addresses
from agentos.memory.threads import ThreadStore
from agentos.orchestration.planner import GeneratorFactory, LlmUnavailable, PlanningService, Recall, RunContext
from agentos.orchestration.replanning import ReplannerFactory
from agentos.orchestration.resources import BudgetSettings, ResourceLedger
from agentos.orchestration.reasoning import Reasoner, ReasonerFactory
from agentos.privacy import SUMMARY_CHARS, excerpt
from agentos.profiles import ProfileStore
from agentos.tools.base import CONNECTOR_LABELS, ToolRegistry
from agentos.tools.setup import Connections

log = logging.getLogger(__name__)
LlmStatus = Callable[[], dict[str, Any]]


def _no_reasoner() -> Reasoner:
    raise LlmUnavailable("No AI model is configured, so steps that need writing (agendas, summaries) cannot run.")


def _unconnected(registry: ToolRegistry, catalog: Catalog) -> Callable[[], tuple[str, ...]]:
    used = sorted({spec.connector for spec in catalog})

    def labels() -> tuple[str, ...]:
        ready = registry.ready_connectors()
        return tuple(CONNECTOR_LABELS.get(c, c) for c in used if c not in ready)

    return labels


def _memory_recall(db: Database, own_addresses: OwnAddresses) -> Recall:
    """Confirmed memory items, the team members the goal mentions, the people, channels, meetings and repositories it
    names with their relations (graph memory), and the outline of a similar plan that succeeded before, merged by the
    retrieval router. Suggestions an agent saved are never recalled until confirmed."""
    return MemoryRouter(db, own_addresses=own_addresses).recall


def _google_addresses(connections: Connections) -> OwnAddresses:
    """The connected Google account's address, read when needed (it changes when someone reconnects)."""
    def read() -> frozenset[str]:
        try:
            account = connections.google.account() or ""
        except Exception:  # the keyring can be locked; graph memory then simply cannot tell which address is yours
            log.warning("Could not read the connected Google account for graph memory")
            return frozenset()
        return frozenset({account.lower()}) if EMAIL.match(account) else frozenset()
    return read


def _audit_switch(audit: AuditLog) -> SwitchHook:
    """Record each AI model switch: which part of AgentOS, which models could not answer and why (a short excerpt with
    secrets removed), and which model answered instead. Never prompts, outputs or keys."""
    def record(switch: Switch) -> None:
        audit.append("llm.failover", actor="system:llm", payload={
            "component": switch.component, "failed": list(switch.failed), "used": switch.used,
            "reasons": [excerpt(reason, SUMMARY_CHARS) for reason in switch.reasons]})
    return record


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
    own_addresses: OwnAddresses = no_addresses  # the person's own mailbox, "You" in graph memory

    @classmethod
    def create(cls, db: Database, generator_factory: GeneratorFactory, llm_status: LlmStatus,
               policy: Policy | None = None, catalog: Catalog | None = None, *, registry: ToolRegistry | None = None,
               reasoner_factory: ReasonerFactory | None = None, approvals: ApprovalService | None = None,
               connections: Connections | None = None, synchronous: bool = False,
               interpreter_factory: InterpreterFactory | None = None,
               replanner_factory: ReplannerFactory | None = None, resource_settings: BudgetSettings | None = None,
               resources: ResourceLedger | None = None, own_addresses: OwnAddresses | None = None) -> AppServices:
        audit = AuditLog(db)
        own_addresses = own_addresses or (_google_addresses(connections) if connections else no_addresses)
        catalog = catalog or default_catalog()
        policy = policy or Policy.default()
        registry = registry or ToolRegistry()  # nothing connected unless the caller provides connectors
        resources = resources or ResourceLedger(db, audit)
        resource_settings = resource_settings or BudgetSettings()
        profiles = ProfileStore(db)
        planning = PlanningService(db, audit, catalog, policy, generator_factory,
                                   unconnected=_unconnected(registry, catalog),
                                   recall=_memory_recall(db, own_addresses),
                                   interpreter_factory=interpreter_factory, budgets=resource_settings,
                                   resources=resources, run_context=_thread_context(db))
        approvals = approvals or ApprovalService(db, audit, expiry_minutes=policy.approval_expiry_minutes)
        engine = ExecutionEngine(db, audit, catalog, policy, registry, approvals, profiles, planning,
                                 reasoner_factory or _no_reasoner, synchronous=synchronous,
                                 replanner_factory=replanner_factory, resources=resources,
                                 max_active_runs=resource_settings.max_active_runs, own_addresses=own_addresses)
        return cls(db, audit, profiles, catalog, policy, planning, llm_status, registry, approvals, engine,
                   connections, own_addresses)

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
        from agentos.settings_store import active_model, active_model_status, load_budgets, load_fallbacks, load_policy
        from agentos.tools.setup import build_connectors

        load_dev_env()
        db = Database.open_default()
        resources = ResourceLedger(db, AuditLog(db))
        resource_settings = load_budgets(db)
        registry, connections = build_connectors(db, get_secret)

        def read_llm() -> LlmSettings:  # read on every request, so a model or key saved in Settings works without a restart
            return active_model(db, start=True)[0]

        models = {"read_fallbacks": lambda: load_fallbacks(db), "on_switch": _audit_switch(AuditLog(db)),
                  "usage": resources.record_usage}
        return cls.create(
            db,
            planner_factory(read_llm, get_secret, **models),
            lambda: active_model_status(db, get_secret),
            load_policy(db),
            registry=registry,
            reasoner_factory=reasoner_factory(read_llm, get_secret, **models),
            interpreter_factory=interpreter_factory(read_llm, get_secret, **models),
            replanner_factory=replanner_factory(read_llm, get_secret, **models),
            resource_settings=resource_settings, resources=resources,
            connections=connections,
        )
