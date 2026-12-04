"""The final report of a run: built from the recorded step results only, never written by the LLM, so it cannot
claim more than actually happened."""
from __future__ import annotations

import json
from collections import Counter
from typing import Any

from agentos.catalog import Catalog
from agentos.governance import RiskTier
from agentos.orchestration.planner import RunView, StepView
from agentos.orchestration.states import RunStatus

SUCCEEDED = "succeeded"
RESULT_PREVIEW_CHARS = 4_000
ACTION_TIERS = frozenset({RiskTier.WRITE.value, RiskTier.HIGH_IMPACT.value})
NOT_DONE_LABELS = {"failed": "failed", "skipped": "skipped", "rejected": "rejected", "expired": "expired",
                   "cancelled": "cancelled"}


def final_status(steps: tuple[StepView, ...]) -> RunStatus:
    """SUCCEEDED only if every step succeeded; PARTIALLY_SUCCEEDED if some did; otherwise FAILED."""
    done = sum(1 for s in steps if s.status == SUCCEEDED)
    if steps and done == len(steps):
        return RunStatus.SUCCEEDED
    return RunStatus.PARTIALLY_SUCCEEDED if done else RunStatus.FAILED


def _preview(output: Any) -> str:
    text = output if isinstance(output, str) else json.dumps(output, ensure_ascii=False, indent=1, default=str)
    return text if len(text) <= RESULT_PREVIEW_CHARS else text[:RESULT_PREVIEW_CHARS] + "\n…"


def _headline(status: RunStatus, steps: tuple[StepView, ...]) -> str:
    done = sum(1 for s in steps if s.status == SUCCEEDED)
    total = len(steps)
    not_done = Counter(s.status for s in steps if s.status != SUCCEEDED)
    detail = ", ".join(f"{n} {NOT_DONE_LABELS.get(state, state)}" for state, n in sorted(not_done.items()))
    if status is RunStatus.CANCELLED:
        return f"Cancelled after {done} of {total} steps finished."
    if status is RunStatus.SUCCEEDED:
        checked = all(s.verification for s in steps)
        return f"All {total} steps finished{' and were checked' if checked else ''}."
    return f"{done} of {total} steps finished ({detail})."


def _is_result(step: StepView, used: set[str]) -> bool:
    """What the person asked for: text an agent wrote (reasoning steps), and read results nothing else used.
    Writes and actions are listed under actions instead."""
    if step.status != SUCCEEDED or step.output is None:
        return False
    if step.tool is None:
        return True
    return step.key not in used and step.risk_tier == RiskTier.READ.value


def build_report(run: RunView, status: RunStatus, catalog: Catalog) -> dict[str, Any]:
    steps = run.steps
    used = {dep for step in steps for dep in step.depends_on}
    actions = []
    for step in steps:
        spec = catalog.get(step.tool) if step.tool else None
        if spec is not None and step.risk_tier in ACTION_TIERS:
            actions.append({"key": step.key, "title": step.title, "tool": step.tool, "app": spec.connector,
                            "status": step.status, "summary": step.summary, "verification": step.verification})
    return {
        "status": status.value,
        "headline": _headline(status, steps),
        "counts": dict(Counter(s.status for s in steps)),
        "actions": actions,
        "results": [{"key": s.key, "title": s.title, "text": _preview(s.output)} for s in steps if _is_result(s, used)],
        "not_done": [{"key": s.key, "title": s.title, "status": s.status,
                      "reason": (s.error or {}).get("message")} for s in steps if s.status != SUCCEEDED],
    }
