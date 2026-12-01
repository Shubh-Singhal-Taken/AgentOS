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


def _lookup(step: str, path: str, outputs: dict[str, Any]) -> Any:
    if step not in outputs:
        raise TemplateError(f"{{{{{step}...}}}} has no output to use: {step} has not finished successfully.")
    parts = [p for p in path.split(".") if p]
    if parts and parts[0] == OUTPUT:
        parts = parts[1:]
    elif parts:
        raise TemplateError(f"Write {{{{{step}.output...}}}} to use the output of {step}.")
    value = outputs[step]
    for part in parts:
        if isinstance(value, dict) and part in value:
            value = value[part]
        elif isinstance(value, list) and part.isdigit() and int(part) < len(value):
            value = value[int(part)]
        else:
            raise TemplateError(f"The output of {step} has no field '{'.'.join(parts)}'.")
    return value


def _as_text(value: Any) -> str:
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)


def _resolve_text(text: str, outputs: dict[str, Any]) -> Any:
    whole = WHOLE.match(text)
    if whole:
        return _lookup(whole.group(1), whole.group(2), outputs)
    if MALFORMED.search(TEMPLATE.sub("", text)):
        raise TemplateError("An argument contains a template that could not be read. Use {{S1.output}} or "
                            "{{S1.output.field}}.")
    return TEMPLATE.sub(lambda m: _as_text(_lookup(m.group(1), m.group(2), outputs)), text)


def resolve(value: Any, outputs: dict[str, Any]) -> Any:
    """Return a copy of value with every template filled in. The input is never modified."""
    if isinstance(value, str):
        return _resolve_text(value, outputs)
    if isinstance(value, dict):
        return {key: resolve(item, outputs) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [resolve(item, outputs) for item in value]
    return value
