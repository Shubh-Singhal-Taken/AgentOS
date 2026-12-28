"""Multi-model failover: when the AI model in use cannot answer, the next one in the person's list does, so one
provider being down, rate-limited or misconfigured does not stop planning, writing steps or recovery.

Only an unavailable model moves on to the next: an outage, a quota or rate limit, a missing or rejected key, a model
that no longer exists, or an answer that could not be used (all raised as LlmUnavailable). An answer that is usable but
wrong for the plan is not a reason to switch; the planner repairs those itself. Model calls have no side effects
outside AgentOS, so trying the next model is safe.

A model that just failed is skipped for COOLDOWN_S, so a rate-limited provider is not asked again on every call; when
every model is cooling down they are still all tried, best first. Each switch is reported (component and model labels,
never keys) so the person can see which model answered.

Privacy is decided before this runs: the list it is given never moves from a local model to a cloud one (see
settings_store.model_chain).
"""
from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, TypeVar

from agentos.orchestration.planner import LlmUnavailable

if TYPE_CHECKING:
    from agentos.llm.providers import LlmSettings

log = logging.getLogger(__name__)

COOLDOWN_S = 60.0
MAX_REASON_CHARS = 300
NOTHING_SET_UP = "No AI model is set up. Choose one in Settings → AI model."
Component = TypeVar("Component")
Result = TypeVar("Result")


def model_label(settings: LlmSettings) -> str:
    return f"{settings.label} ({settings.model})"


def _identity(settings: LlmSettings) -> tuple[str, str, str]:
    return settings.provider, settings.model, settings.base_url


@dataclass(frozen=True)
class Switch:
    """A call that one model could not answer and another did."""
    component: str  # planner, interpreter, reasoner, replanner
    failed: tuple[str, ...]  # labels of the models that could not answer, in order
    reasons: tuple[str, ...]  # why, with secrets already masked by the components
    used: str  # label of the model that answered


SwitchHook = Callable[[Switch], None]


class Cooldowns:
    """Which models failed recently. Shared by every component, safe across threads."""

    def __init__(self, seconds: float = COOLDOWN_S, clock: Callable[[], float] = time.monotonic) -> None:
        self._seconds, self._clock = seconds, clock
        self._until: dict[tuple[str, str, str], float] = {}
        self._lock = threading.Lock()

    def cooling(self, settings: LlmSettings) -> bool:
        with self._lock:
            return self._until.get(_identity(settings), 0.0) > self._clock()

    def failed(self, settings: LlmSettings) -> None:
        with self._lock:
            self._until[_identity(settings)] = self._clock() + self._seconds

    def recovered(self, settings: LlmSettings) -> None:
        with self._lock:
            self._until.pop(_identity(settings), None)


COOLDOWNS = Cooldowns()


def run_with_failover(chain: Sequence[LlmSettings], component: str, build: Callable[[LlmSettings], Component],
                      call: Callable[[Component], Result], *, cooldowns: Cooldowns | None = None,
                      on_switch: SwitchHook | None = None, first_problem: str | None = None) -> Result:
    """Ask each model in order until one answers. `build` makes the component for a model (it raises LlmUnavailable
    when, say, the key is missing) and `call` asks it. `first_problem` is why the preferred model could not even be
    chosen (an unplugged model drive), reported if nothing else answers either. Cooldowns default to the shared set,
    looked up at call time."""
    cooldowns = cooldowns if cooldowns is not None else COOLDOWNS
    if not chain:
        raise LlmUnavailable(first_problem or NOTHING_SET_UP)
    order = [s for s in chain if not cooldowns.cooling(s)] + [s for s in chain if cooldowns.cooling(s)]
    failed: list[str] = []
    reasons: list[str] = [first_problem] if first_problem else []
    for settings in order:
        try:
            result = call(build(settings))
        except LlmUnavailable as exc:
            cooldowns.failed(settings)
            failed.append(model_label(settings))
            reasons.append(str(exc)[:MAX_REASON_CHARS])
            log.warning("%s could not answer for the %s; trying the next model", model_label(settings), component)
            continue
        cooldowns.recovered(settings)
        if failed and on_switch is not None:
            _report(on_switch, Switch(component, tuple(failed), tuple(reasons[-len(failed):]), model_label(settings)))
        return result
    raise LlmUnavailable("No AI model could answer. " + " | ".join(reasons))


def _report(on_switch: SwitchHook, switch: Switch) -> None:
    try:
        on_switch(switch)
    except Exception:  # reporting a switch must never undo the answer that was found
        log.exception("Could not record an AI model switch")
