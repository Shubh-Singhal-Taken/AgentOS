"""Shared contracts for tool executors: results, errors, context and the registry that maps tools to handlers."""
from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

log = logging.getLogger("agentos.tools")

CONNECTOR_LABELS: dict[str, str] = {
    "files": "Local files",
    "web": "Web research",
    "google": "Google (Gmail and Calendar)",
    "slack": "Slack",
    "discord": "Discord",
    "github": "GitHub",
    "memory": "Memory",
}


class ToolError(Exception):
    """A tool could not do its job. error_class: validation, not_connected, not_found, forbidden, failed, transient.

    maybe_sent says whether a write may still have taken effect: True (the request may have arrived, only its answer
    is missing), False (it certainly did not run) or None (unknown). The engine never reports a write that may have
    happened as a plain failure, because that would invite running it twice."""

    def __init__(self, error_class: str, message: str, *, transient: bool = False,
                 maybe_sent: bool | None = None) -> None:
        super().__init__(message)
        self.error_class = error_class
        self.message = message
        self.transient = transient
        self.maybe_sent = maybe_sent


@dataclass(frozen=True)
class ToolResult:
    output: Any
    summary: str
    verified: bool = True
    verification: str = ""


@dataclass(frozen=True)
class ToolContext:
    run_id: str
    step_key: str
    profile_id: str
    # Set only for approved actions: a stable key for provider-native idempotency (Discord nonce, Calendar event ID,
    # Gmail Message-ID) and when this attempt began, so a read-back check only looks at the right window.
    idempotency_key: str | None = None
    attempt_started_at: str | None = None


@dataclass(frozen=True)
class ConnectorState:
    name: str
    ready: bool
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "label": CONNECTOR_LABELS.get(self.name, self.name), "ready": self.ready,
                "detail": self.detail}


Handler = Callable[[Any, ToolContext], ToolResult]
# Looks for the effect of an earlier attempt of the same action (same args, same idempotency key) without acting.
# Returns its result when it is proven present, None when it is not found; raises ToolError when it cannot tell.
Recovery = Callable[[Any, ToolContext], "ToolResult | None"]
StatusProbe = Callable[[], ConnectorState]


class ToolRegistry:
    def __init__(self) -> None:
        self._handlers: dict[str, Handler] = {}
        self._recoveries: dict[str, Recovery] = {}
        self._probes: dict[str, StatusProbe] = {}

    def register(self, tool: str, handler: Handler) -> None:
        self._handlers[tool] = handler

    def register_recovery(self, tool: str, recovery: Recovery) -> None:
        self._recoveries[tool] = recovery

    def can_recover(self, tool: str) -> bool:
        return tool in self._recoveries

    def recover(self, tool: str, args: BaseModel, context: ToolContext) -> ToolResult | None:
        """Read-only existence check for an earlier attempt. Never performs the action."""
        recovery = self._recoveries.get(tool)
        if recovery is None:
            return None
        try:
            return recovery(args, context)
        except ToolError:
            raise
        except Exception as exc:
            log.exception("Recovery check for %s failed unexpectedly", tool)
            raise ToolError("failed", f"The check for an earlier {tool} attempt failed ({type(exc).__name__}).") from exc

    def register_connector(self, connector: str, probe: StatusProbe) -> None:
        self._probes[connector] = probe

    def connector_state(self, connector: str) -> ConnectorState:
        probe = self._probes.get(connector)
        if probe is None:
            return ConnectorState(connector, False, "Not available in this build yet.")
        return probe()

    def connector_states(self) -> list[ConnectorState]:
        return [self.connector_state(name) for name in CONNECTOR_LABELS]

    def ready_connectors(self) -> frozenset[str]:
        return frozenset(state.name for state in self.connector_states() if state.ready)

    def run(self, tool: str, args: BaseModel, context: ToolContext) -> ToolResult:
        handler = self._handlers.get(tool)
        if handler is None:
            raise ToolError("not_connected", f"{tool} is not available yet.")
        try:
            return handler(args, context)
        except ToolError:
            raise
        except Exception as exc:  # executor boundary: never let a connector crash the run
            log.exception("Tool %s failed unexpectedly", tool)
            raise ToolError("failed", f"{tool} failed unexpectedly ({type(exc).__name__}).") from exc
