"""Fill "{{S4.output}}"-style templates in step arguments with the outputs of earlier steps.

A value that is exactly one template keeps the output's own type (a list stays a list). A template inside longer
text is replaced by text: strings as they are, anything else as JSON. Templates are filled at execution time, and
the filled arguments are validated again before anything runs.
"""
from __future__ import annotations

import json
import re
from typing import Any

TEMPLATE = re.compile(r"\{\{\s*(S\d{1,2})((?:\.[A-Za-z0-9_]+)*)\s*\}\}")
WHOLE = re.compile(r"^\s*" + TEMPLATE.pattern + r"\s*$")
MALFORMED = re.compile(r"\{\{\s*S\d{1,2}[^}]*\}\}")
OUTPUT = "output"


class TemplateError(ValueError):
    """A template points at a step or field that does not exist."""


def required_fields(steps: Any, key: str) -> tuple[str, ...]:
    """The top-level fields that other steps take from step `key` ({{S5.output.agenda}} → "agenda")."""
    fields: set[str] = set()
    for step in steps:
        if key not in step.depends_on:
            continue
        for match in TEMPLATE.finditer(json.dumps(step.args, ensure_ascii=False)):
            parts = [p for p in match.group(2).split(".") if p]
            if match.group(1) == key and parts[:1] == [OUTPUT] and len(parts) > 1 and not parts[1].isdigit():
                fields.add(parts[1])
    return tuple(sorted(fields))


def _lookup(step: str, path: str, outputs: dict[str, Any], lenient: bool) -> Any:
    if step not in outputs:
        raise TemplateError(f"{{{{{step}...}}}} has no output to use: {step} has not finished successfully.")
    parts = [p for p in path.split(".") if p]
    if parts and parts[0] == OUTPUT:
        parts = parts[1:]
    elif parts:
        raise TemplateError(f"Write {{{{{step}.output...}}}} to use the output of {step}.")
    value = outputs[step]
    for part in parts:
        if isinstance(value, list) and not part.isdigit():
            if not lenient:  # an action must name the item it uses; never guess which result was meant
                raise TemplateError(f"{step} returned a list. Use {{{{{step}.output.0.{part}}}}} for its first item, "
                                    "or another index.")
            # In a read step, "{{S1.output.path}}" on a list of results means the first (best) result's path.
            if not value:
                raise TemplateError(f"{step} found nothing, so there is no '{part}' to use.")
            value = value[0]
        if isinstance(value, dict) and part in value:
            value = value[part]
        elif isinstance(value, list) and part.isdigit() and int(part) < len(value):
            value = value[int(part)]
        else:
            raise TemplateError(f"The output of {step} has no field '{'.'.join(parts)}'.")
    return value


def _as_text(value: Any) -> str:
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)


def _resolve_text(text: str, outputs: dict[str, Any], lenient: bool) -> Any:
    whole = WHOLE.match(text)
    if whole:
        return _lookup(whole.group(1), whole.group(2), outputs, lenient)
    if MALFORMED.search(TEMPLATE.sub("", text)):
        raise TemplateError("An argument contains a template that could not be read. Use {{S1.output}} or "
                            "{{S1.output.field}}.")
    return TEMPLATE.sub(lambda m: _as_text(_lookup(m.group(1), m.group(2), outputs, lenient)), text)


def resolve(value: Any, outputs: dict[str, Any], *, lenient: bool = True) -> Any:
    """Return a copy of value with every template filled in. The input is never modified. With lenient=False (for
    actions) a field of a list must name its index explicitly."""
    if isinstance(value, str):
        return _resolve_text(value, outputs, lenient)
    if isinstance(value, dict):
        return {key: resolve(item, outputs, lenient=lenient) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [resolve(item, outputs, lenient=lenient) for item in value]
    return value
