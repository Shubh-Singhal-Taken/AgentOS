"""File & Data connector: the path guard, search, read, move and Recycle Bin delete. Uses temp folders only.
Linux rules are covered in test_linux_port.py."""
import ctypes
import stat
import sys
from pathlib import Path

import pytest
from docx import Document as WordDocument

from agentos.catalog import FilesMoveArgs, FilesPathArgs, FilesSearchArgs
from agentos.tools.base import ToolContext, ToolError
from agentos.tools.files import MAX_READ_CHARS, FileScope, FileTools, PathGuard, build_search_sql

CTX = ToolContext(run_id="r" * 32, step_key="S1", profile_id="p" * 32)
windows_only = pytest.mark.skipif(sys.platform != "win32", reason="Windows folders and file attributes")


@pytest.fixture()
def workspace(tmp_path: Path) -> Path:
    root = tmp_path / "Atlas"
    (root / "Q3-notes").mkdir(parents=True)
    (root / "Q3-notes" / "pricing.md").write_text("# Pricing\nTier B moves to 12 EUR.", encoding="utf-8")
    (root / "Q3-notes" / "roadmap.txt").write_text("Ship the export feature in week 3.", encoding="utf-8")
    return root


def tools_for(root: Path, trashed: list[Path] | None = None) -> FileTools:
    scope = FileScope(mode="selected_folders", folders=(str(root),))
    sink = trashed if trashed is not None else []
    return FileTools(lambda: scope, trash=lambda p: (sink.append(Path(p)), Path(p).unlink()), search_index=None)


def test_guard_rejects_paths_outside_the_selected_folders(workspace: Path, tmp_path: Path) -> None:
    outside = tmp_path / "elsewhere.txt"
    outside.write_text("x", encoding="utf-8")
    guard = PathGuard(FileScope(mode="selected_folders", folders=(str(workspace),)))

    with pytest.raises(ToolError) as caught:
        guard.check(str(outside))
    assert caught.value.error_class == "forbidden"


@windows_only
def test_guard_protects_windows_even_in_whole_pc_mode() -> None:
    guard = PathGuard(FileScope(mode="whole_pc"))

    with pytest.raises(ToolError) as caught:
        guard.check(r"C:\Windows\System32\drivers\etc\hosts")
    assert caught.value.error_class == "forbidden"


@windows_only
def test_guard_protects_app_data_inside_the_user_profile() -> None:
    guard = PathGuard(FileScope(mode="user_folders"))
    appdata = Path.home() / "AppData" / "Roaming"

    with pytest.raises(ToolError) as caught:
        guard.check(str(appdata), must_exist=False)
    assert caught.value.error_class == "forbidden"


def test_guard_requires_a_full_path(workspace: Path) -> None:
    guard = PathGuard(FileScope(mode="selected_folders", folders=(str(workspace),)))

    with pytest.raises(ToolError) as caught:
        guard.check("Q3-notes/pricing.md")
    assert caught.value.error_class == "validation"


def test_search_falls_back_to_scanning_and_finds_by_name(workspace: Path) -> None:
    result = tools_for(workspace).search(FilesSearchArgs(query="pricing"), CTX)

    assert [hit["name"] for hit in result.output] == ["pricing.md"]
    assert result.verified


def test_search_matches_words_in_folder_names_and_ranks_best_first(workspace: Path) -> None:
    result = tools_for(workspace).search(FilesSearchArgs(query="Atlas Q3 notes pricing"), CTX)

    assert result.output[0]["name"] == "pricing.md"
    assert {hit["name"] for hit in result.output} == {"pricing.md", "roadmap.txt"}


def test_the_scope_folders_own_name_does_not_match_every_file(workspace: Path) -> None:
    result = tools_for(workspace).search(FilesSearchArgs(query="Atlas"), CTX)  # the scope folder is named Atlas

    assert result.output == []


def test_search_can_return_the_text_of_the_matches(workspace: Path) -> None:
    result = tools_for(workspace).search(FilesSearchArgs(query="Q3 notes", include_text=True), CTX)

    texts = {hit["name"]: hit["text"] for hit in result.output}
    assert "Tier B moves to 12 EUR." in texts["pricing.md"]
    assert "with the text of 2" in result.summary


def test_search_scans_the_folder_when_the_index_has_no_matches(workspace: Path) -> None:
    class EmptyIndex:
        def search(self, sql: str) -> list[str]:
            return []

    scope = FileScope(mode="selected_folders", folders=(str(workspace),))
    tools = FileTools(lambda: scope, search_index=EmptyIndex())

    result = tools.search(FilesSearchArgs(query="roadmap"), CTX)

    assert [hit["name"] for hit in result.output] == ["roadmap.txt"]
    assert "folder scan" in result.summary


def test_search_sql_strips_quotes_and_wildcards() -> None:
    sql = build_search_sql("pricing' OR 1=1 --%_", (Path(r"C:\Users\someone\Documents"),), limit=10)

    assert "'pricing'" not in sql and "OR 1=1" not in sql
    assert "SCOPE='file:C:/Users/someone/Documents'" in sql


def test_read_returns_text_of_a_markdown_file(workspace: Path) -> None:
    result = tools_for(workspace).read(FilesPathArgs(path=str(workspace / "Q3-notes" / "pricing.md")), CTX)

    assert "Tier B moves to 12 EUR." in result.output["text"]


def test_read_extracts_word_documents(workspace: Path) -> None:
    doc_path = workspace / "Q3-notes" / "minutes.docx"
    document = WordDocument()
    document.add_paragraph("Decision: launch on 15 January.")
    document.save(str(doc_path))

    result = tools_for(workspace).read(FilesPathArgs(path=str(doc_path)), CTX)

    assert "launch on 15 January" in result.output["text"]


def test_read_truncates_very_long_files_and_says_so(workspace: Path) -> None:
    big = workspace / "Q3-notes" / "log.txt"
    big.write_text("a" * (MAX_READ_CHARS + 500), encoding="utf-8")

    result = tools_for(workspace).read(FilesPathArgs(path=str(big)), CTX)

    assert len(result.output["text"]) == MAX_READ_CHARS
    assert result.output["truncated"] is True


def test_move_renames_within_scope_and_verifies(workspace: Path) -> None:
    source = workspace / "Q3-notes" / "roadmap.txt"
    destination = workspace / "Q3-notes" / "roadmap-final.txt"

    result = tools_for(workspace).move(FilesMoveArgs(source=str(source), destination=str(destination)), CTX)

    assert destination.exists() and not source.exists()
    assert result.verified


def test_move_never_overwrites_an_existing_file(workspace: Path) -> None:
    notes = workspace / "Q3-notes"

    with pytest.raises(ToolError) as caught:
        tools_for(workspace).move(FilesMoveArgs(source=str(notes / "roadmap.txt"), destination=str(notes / "pricing.md")), CTX)
    assert caught.value.error_class == "validation"


def test_delete_goes_to_the_recycle_bin_and_is_verified(workspace: Path) -> None:
    trashed: list[Path] = []
    target = workspace / "Q3-notes" / "roadmap.txt"

    result = tools_for(workspace, trashed).delete(FilesPathArgs(path=str(target)), CTX)

    assert trashed == [target.resolve()]
    assert result.verified and not target.exists()


def test_credential_dotfolders_and_dotfiles_are_never_read(workspace: Path) -> None:
    for relative in (".aws/credentials.json", ".config/gh/hosts.yml", "project/.env.json"):
        secret = workspace / relative
        secret.parent.mkdir(parents=True, exist_ok=True)
        secret.write_text('{"token": "synthetic-test-value"}', encoding="utf-8")
        with pytest.raises(ToolError) as caught:
            tools_for(workspace).read(FilesPathArgs(path=str(secret)), CTX)
        assert caught.value.error_class == "forbidden"


@windows_only
def test_files_inside_a_hidden_folder_are_never_read(workspace: Path) -> None:
    folder = workspace / "private"
    folder.mkdir()
    (folder / "notes.md").write_text("synthetic", encoding="utf-8")
    ctypes.windll.kernel32.SetFileAttributesW(str(folder), stat.FILE_ATTRIBUTE_HIDDEN)

    with pytest.raises(ToolError) as caught:
        tools_for(workspace).read(FilesPathArgs(path=str(folder / "notes.md")), CTX)

    assert caught.value.error_class == "forbidden"


def test_delete_refuses_folders(workspace: Path) -> None:
    with pytest.raises(ToolError) as caught:
        tools_for(workspace).delete(FilesPathArgs(path=str(workspace / "Q3-notes")), CTX)
    assert caught.value.error_class == "validation"
