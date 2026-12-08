"""Filling {{Sx.output...}} templates with earlier step outputs."""
import pytest

from agentos.orchestration.templates import TemplateError, required_fields, resolve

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


def test_a_field_of_a_list_means_the_first_result() -> None:
    assert resolve("{{S1.output.path}}", OUTPUTS) == r"D:\Atlas\notes.md"


def test_actions_must_name_the_list_item_they_use() -> None:
    with pytest.raises(TemplateError, match=r"S1\.output\.0\.path"):
        resolve("{{S1.output.path}}", OUTPUTS, lenient=False)
    assert resolve("{{S1.output.0.path}}", OUTPUTS, lenient=False) == r"D:\Atlas\notes.md"


def test_fields_used_by_later_steps_are_found() -> None:
    class Step:
        def __init__(self, depends_on: list[str], args: dict) -> None:
            self.depends_on, self.args = depends_on, args

    steps = [Step(["S5"], {"start": "{{S5.output.slot_start}}", "body": "Hi {{S5.output.agenda}}"}),
             Step(["S2"], {"x": "{{S2.output.ignored}}"}), Step(["S5"], {"content": "{{S5.output}}"})]

    assert required_fields(steps, "S5") == ("agenda", "slot_start")


def test_a_field_of_an_empty_list_says_nothing_was_found() -> None:
    with pytest.raises(TemplateError, match="found nothing"):
        resolve("{{S1.output.path}}", {"S1": []})


def test_index_past_the_end_is_an_error() -> None:
    with pytest.raises(TemplateError):
        resolve("{{S1.output.4.path}}", OUTPUTS)
