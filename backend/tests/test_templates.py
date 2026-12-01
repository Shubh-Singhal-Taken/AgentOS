"""Filling {{Sx.output...}} templates with earlier step outputs."""
import pytest

from agentos.orchestration.templates import TemplateError, resolve

OUTPUTS = {
    "S1": [{"path": r"D:\Atlas\notes.md", "name": "notes.md"}],
    "S3": {"start": "2026-12-08T10:00:00+05:30", "end": "2026-12-08T10:30:00+05:30"},
    "S4": "Agenda:\n1. Pricing\n2. Launch date",
}


def test_whole_template_keeps_the_original_type() -> None:
    assert resolve("{{S1.output}}", OUTPUTS) == OUTPUTS["S1"]


def test_nested_paths_and_list_indexes() -> None:
    assert resolve("{{S1.output.0.path}}", OUTPUTS) == r"D:\Atlas\notes.md"
    assert resolve({"start": "{{S3.output.start}}"}, OUTPUTS) == {"start": "2026-12-08T10:00:00+05:30"}


def test_template_inside_text_is_replaced_by_text() -> None:
    assert resolve("Hi team,\n{{S4.output}}", OUTPUTS) == "Hi team,\nAgenda:\n1. Pricing\n2. Launch date"


def test_structured_output_inside_text_becomes_json() -> None:
    assert resolve("Times: {{S3.output}}", OUTPUTS) == (
        'Times: {"start": "2026-12-08T10:00:00+05:30", "end": "2026-12-08T10:30:00+05:30"}')


def test_lists_and_dicts_are_filled_recursively() -> None:
    assert resolve(["{{S3.output.end}}", 5], OUTPUTS) == ["2026-12-08T10:30:00+05:30", 5]


def test_text_without_templates_is_unchanged() -> None:
    assert resolve("plain {not a template}", OUTPUTS) == "plain {not a template}"


def test_missing_output_is_an_error() -> None:
    with pytest.raises(TemplateError):
        resolve("{{S9.output}}", OUTPUTS)


def test_missing_field_is_an_error() -> None:
    with pytest.raises(TemplateError):
        resolve("{{S3.output.location}}", OUTPUTS)


def test_index_past_the_end_is_an_error() -> None:
    with pytest.raises(TemplateError):
        resolve("{{S1.output.4.path}}", OUTPUTS)
