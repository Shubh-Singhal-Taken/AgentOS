"""Plan schema and validation: the gate between the LLM's draft and anything that can run.

A step may reference an earlier step's output with a template such as "{{S4.output}}" or "{{S3.output.start}}".
The referenced step must be in depends_on. A field whose value is a template is checked again at execution time,
after the template is filled in.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from agentos.catalog import AgentName, Catalog
from agentos.governance import Policy, RiskTier, Role

MAX_STEPS = 12
STEP_KEY_PATTERN = r"^S\d{1,2}$"
TEMPLATE_REF = re.compile(r"\{\{\s*(S\d{1,2})(?:\.[A-Za-z0-9_.]+)?\s*\}\}")
WHOLE_TEMPLATE = re.compile(r"^\s*\{\{\s*S\d{1,2}(?:\.[A-Za-z0-9_.]+)?\s*\}\}\s*$")
# A template may stand in for a value whose type is only known at run time, but never for an argument the tool
# does not have (extra_forbidden) or one that is missing.
NEVER_DEFERRED = frozenset({"extra_forbidden", "missing"})


class PlanStepDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(pattern=STEP_KEY_PATTERN)
    title: str = Field(min_length=1, max_length=160)
    agent: AgentName
    tool: str | None = None
    args: dict[str, Any] = Field(default_factory=dict)
    depends_on: list[str] = Field(default_factory=list)
    expected_outcome: str = Field(min_length=1, max_length=400)


class PlanDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str = Field(min_length=1, max_length=400)
    needs_clarification: bool = False
    clarifying_question: str | None = Field(default=None, max_length=400)
    steps: list[PlanStepDraft] = Field(default_factory=list)


@dataclass(frozen=True)
class ValidatedStep:
    key: str
    title: str
    agent: str
    tool: str | None
    args: dict[str, Any]
    depends_on: tuple[str, ...]
    expected_outcome: str
    risk_tier: RiskTier
    requires_approval: bool
    deferred_fields: tuple[str, ...]


@dataclass(frozen=True)
class PlanValidation:
    ok: bool
    errors: tuple[str, ...]
    steps: tuple[ValidatedStep, ...]
    summary: str
    clarifying_question: str | None


def _template_refs(value: Any) -> set[str]:
    if isinstance(value, str):
        return set(TEMPLATE_REF.findall(value))
    if isinstance(value, dict):
        return set().union(*(_template_refs(v) for v in value.values())) if value else set()
    if isinstance(value, list):
        return set().union(*(_template_refs(v) for v in value)) if value else set()
    return set()


def _is_templated(args: dict[str, Any], location: tuple[Any, ...]) -> bool:
    """True if the value at (or above) this error location is a whole "{{Sx...}}" template. Union-typed fields
    add a branch name to the location, so the walk stops at the first string it reaches."""
    value: Any = args
    for part in location:
        if isinstance(value, str):
            break
        if isinstance(value, dict) and part in value:
            value = value[part]
        elif isinstance(value, list) and isinstance(part, int) and 0 <= part < len(value):
            value = value[part]
        else:
            return False
    return isinstance(value, str) and bool(WHOLE_TEMPLATE.match(value))


def _dependency_errors(step: PlanStepDraft, known: set[str]) -> list[str]:
    errors = [f"{step.key}: depends on unknown step {dep}." for dep in step.depends_on if dep not in known]
    if step.key in step.depends_on:
        errors.append(f"{step.key}: a step cannot depend on itself.")
    for ref in sorted(_template_refs(step.args)):
        if ref not in step.depends_on:
            errors.append(f"{step.key}: uses {{{{{ref}...}}}} but {ref} is not in depends_on.")
    return errors


def _has_cycle(steps: list[PlanStepDraft]) -> bool:
    remaining = {s.key: set(s.depends_on) for s in steps}
    while remaining:
        ready = [k for k, deps in remaining.items() if not deps & remaining.keys()]
        if not ready:
            return True
        for key in ready:
            del remaining[key]
    return False


def _tool_check(step: PlanStepDraft, catalog: Catalog, policy: Policy, role: Role
                ) -> tuple[RiskTier, bool, tuple[str, ...], list[str]]:
    if step.tool is None:
        errors = [f"{step.key}: has arguments but no tool."] if step.args else []
        return RiskTier.READ, False, (), errors
    spec = catalog.get(step.tool)
    if spec is None:
        return RiskTier.READ, False, (), [f"{step.key}: Unknown tool '{step.tool}'."]
    errors: list[str] = []
    if spec.agent != step.agent:
        errors.append(f"{step.key}: tool {spec.name} belongs to the {spec.agent} agent, not {step.agent}.")
    deferred: list[str] = []
    try:
        spec.args_model.model_validate(step.args)
    except ValidationError as exc:
        for err in exc.errors():
            location = tuple(err["loc"])
            if err["type"] not in NEVER_DEFERRED and _is_templated(step.args, location):
                field = str(location[0])
                if field not in deferred:
                    deferred.append(field)
                continue
            field = ".".join(str(p) for p in location) or "(arguments)"
            errors.append(f"{step.key}: argument '{field}' {err['msg']}.")
    decision = policy.decide(role, spec.name, spec.risk)
    if not decision.allowed and role.can_run_tools:
        errors.append(f"{step.key}: {decision.reason}")
    return decision.tier, decision.requires_approval, tuple(deferred), errors


def validate_plan(draft: PlanDraft, catalog: Catalog, policy: Policy, role: Role) -> PlanValidation:
    if draft.needs_clarification:
        question = (draft.clarifying_question or "").strip()
        errors = () if question else ("needs_clarification is true but clarifying_question is empty.",)
        return PlanValidation(not errors, errors, (), draft.summary, question or None)

    errors: list[str] = []
    if not role.can_run_tools:
        errors.append("Auditor profiles can review plans but cannot create runnable plans.")
    steps = draft.steps
    if not steps:
        errors.append("The plan has no steps.")
    if len(steps) > MAX_STEPS:
        errors.append(f"The plan has {len(steps)} steps; the limit is {MAX_STEPS}.")
    keys = [s.key for s in steps]
    duplicates = sorted({k for k in keys if keys.count(k) > 1})
    if duplicates:
        errors.append(f"Duplicate step keys: {', '.join(duplicates)}.")

    known = set(keys)
    validated: list[ValidatedStep] = []
    for step in steps:
        dep_errors = _dependency_errors(step, known)
        tier, needs_approval, deferred, tool_errors = _tool_check(step, catalog, policy, role)
        errors.extend(dep_errors + tool_errors)
        validated.append(ValidatedStep(step.key, step.title, step.agent, step.tool, dict(step.args),
                                       tuple(step.depends_on), step.expected_outcome, tier, needs_approval, deferred))
    if steps and all(dep in known for s in steps for dep in s.depends_on) and _has_cycle(steps):
        errors.append("The steps' dependencies form a cycle.")
    return PlanValidation(not errors, tuple(errors), tuple(validated), draft.summary, None)
