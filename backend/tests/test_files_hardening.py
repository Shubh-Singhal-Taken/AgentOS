"""File & Data connector hardening: a failed cross-device copy leaves no debris, AgentOS's own data folder is never in
scope, the current user's removable drives under /run/media stay usable, and symlinks cannot lead out of the scope.

Linux rules are checked on a miniature file system (LinuxFiles(fs_root=..., home=...)), so they run on the Windows
development machine too. Symlinks are tested twice: simulated (os.path.realpath redirected, works everywhere) and real
(skipped where the test runner may not create symlinks, for example Windows without Developer Mode).
"""
from __future__ import annotations

import errno
import logging
import os
import shutil
from collections.abc import Callable
from pathlib import Path

import pytest

from agentos.catalog import FilesMoveArgs, FilesPathArgs, FilesSearchArgs
from agentos.tools import files as files_module
from agentos.tools import files_platform
from agentos.tools.base import ToolContext, ToolError
from agentos.tools.files import FileScope, FileTools, PathGuard, is_within
from agentos.tools.files_platform import LinuxFiles, WindowsFiles

CTX = ToolContext(run_id="r" * 32, step_key="S1", profile_id="p" * 32)
PRICING = "Tier B moves to 12 EUR."
SECRET_WORD = "zebracorn"


@pytest.fixture()
def linux(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(files_platform, "platform_name", lambda: files_platform.LINUX)


@pytest.fixture()
def fake_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    """/etc, /run, /home/alice (the user, with .ssh) and /home/bob; the real data folder is kept out of the way."""
    monkeypatch.setenv("AGENTOS_DATA_DIR", str(tmp_path / "agentos-data"))
    root = tmp_path / "fsroot"
    home = root / "home" / "alice"
    for folder in (root / "etc", root / "run" / "user" / "1000", home / "Documents", home / ".ssh",
                   root / "home" / "bob"):
        folder.mkdir(parents=True)
    (home / "Documents" / "atlas-pricing.md").write_text(PRICING, encoding="utf-8")
    return root, home


def real(path: Path) -> Path:
    return Path(os.path.realpath(path))


def linux_platform(root: Path, home: Path) -> LinuxFiles:
    return LinuxFiles(fs_root=root, home=home, user="alice")


def linux_tools(root: Path, home: Path) -> FileTools:
    platform = linux_platform(root, home)
    scope = FileScope(mode="selected_folders", folders=(str(root),))
    return FileTools(lambda: scope, trash=lambda p: Path(p).unlink(), search_index=None,
                     protected=platform.protected_locations(), exceptions=platform.protected_exceptions())


def cross_device(monkeypatch: pytest.MonkeyPatch) -> None:
    def exdev(*_: object) -> None:
        raise OSError(errno.EXDEV, "Invalid cross-device link")

    monkeypatch.setattr(files_platform.os, "link", exdev)


def move(tools: FileTools, source: Path, destination: Path) -> object:
    return tools.move(FilesMoveArgs(source=str(source), destination=str(destination)), CTX)


# --- copy fallback leaves no debris (finding 2) ----------------------------------------------------------------------

def test_a_copy_that_fails_midway_leaves_no_partial_destination(linux: None, fake_root: tuple[Path, Path],
                                                                monkeypatch: pytest.MonkeyPatch) -> None:
    root, home = fake_root
    docs = home / "Documents"
    cross_device(monkeypatch)
    tools = linux_tools(root, home)

    def disk_full(src: object, dst: object, *_: object) -> None:
        dst.write(src.read(4))  # type: ignore[attr-defined]
        raise OSError(errno.ENOSPC, "No space left on device")

    with monkeypatch.context() as patched:
        patched.setattr(files_module.shutil, "copyfileobj", disk_full)
        with pytest.raises(ToolError) as caught:
            move(tools, docs / "atlas-pricing.md", docs / "moved.md")

    assert caught.value.error_class == "failed"
    assert not (docs / "moved.md").exists()
    assert (docs / "atlas-pricing.md").read_text(encoding="utf-8") == PRICING
    assert move(tools, docs / "atlas-pricing.md", docs / "moved.md").verified  # a retry is not "already exists"


def test_a_failure_to_copy_file_times_does_not_fail_the_move(linux: None, fake_root: tuple[Path, Path],
                                                             monkeypatch: pytest.MonkeyPatch,
                                                             caplog: pytest.LogCaptureFixture) -> None:
    root, home = fake_root
    docs = home / "Documents"
    cross_device(monkeypatch)

    def refuse(*_: object, **__: object) -> None:
        raise PermissionError(errno.EPERM, "Operation not permitted")

    monkeypatch.setattr(files_module.shutil, "copystat", refuse)

    with caplog.at_level(logging.WARNING, logger="agentos.files"):
        result = move(linux_tools(root, home), docs / "atlas-pricing.md", docs / "moved.md")

    assert result.verified and not (docs / "atlas-pricing.md").exists()
    assert (docs / "moved.md").read_text(encoding="utf-8") == PRICING
    assert caplog.records and all("atlas" not in r.getMessage() and "Tier B" not in r.getMessage()
                                  for r in caplog.records)


def test_a_source_that_cannot_be_removed_after_copying_is_left_as_the_only_copy(
        linux: None, fake_root: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    root, home = fake_root
    docs = home / "Documents"
    source = docs / "atlas-pricing.md"
    cross_device(monkeypatch)
    original_unlink = Path.unlink

    def locked(self: Path, missing_ok: bool = False) -> None:
        if real(self) == real(source):
            raise PermissionError(errno.EACCES, "Permission denied")
        original_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", locked)

    with pytest.raises(ToolError) as caught:
        move(linux_tools(root, home), source, docs / "moved.md")

    assert caught.value.error_class == "failed"
    assert source.read_text(encoding="utf-8") == PRICING and not (docs / "moved.md").exists()


# --- AgentOS's own data folder (finding 6) ---------------------------------------------------------------------------

def test_linux_data_dir_in_a_non_dot_xdg_folder_is_protected(linux: None, fake_root: tuple[Path, Path],
                                                             monkeypatch: pytest.MonkeyPatch) -> None:
    root, home = fake_root
    monkeypatch.delenv("AGENTOS_DATA_DIR", raising=False)
    monkeypatch.setenv("XDG_DATA_HOME", str(home / "data"))
    database = home / "data" / "agentos" / "agentos.sqlite3"
    database.parent.mkdir(parents=True)
    database.write_text("synthetic", encoding="utf-8")

    assert real(home / "data" / "agentos") in linux_platform(root, home).protected_locations()
    with pytest.raises(ToolError) as caught:
        linux_tools(root, home).read(FilesPathArgs(path=str(database)), CTX)
    assert caught.value.error_class == "forbidden"


def test_linux_data_dir_override_inside_documents_is_never_read_moved_or_deleted(
        linux: None, fake_root: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    root, home = fake_root
    data_dir = home / "Documents" / "agentos-data"
    monkeypatch.setenv("AGENTOS_DATA_DIR", str(data_dir))
    database = data_dir / "agentos.sqlite3"
    data_dir.mkdir()
    database.write_text("synthetic", encoding="utf-8")
    tools = linux_tools(root, home)

    for attempt in (lambda: tools.read(FilesPathArgs(path=str(database)), CTX),
                    lambda: tools.delete(FilesPathArgs(path=str(database)), CTX),
                    lambda: move(tools, database, home / "Documents" / "copy.sqlite3")):
        with pytest.raises(ToolError) as caught:
            attempt()
        assert caught.value.error_class == "forbidden"
    assert database.read_text(encoding="utf-8") == "synthetic"
    assert tools.search(FilesSearchArgs(query="agentos sqlite3"), CTX).output == []


@pytest.mark.parametrize("override", [True, False])
def test_windows_data_dir_is_protected(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, override: bool) -> None:
    monkeypatch.setattr(files_platform, "fixed_drives", lambda: ())  # no Win32 calls, so this also runs on Linux CI
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    if override:
        monkeypatch.setenv("AGENTOS_DATA_DIR", str(tmp_path / "Documents" / "agentos-data"))
        expected = tmp_path / "Documents" / "agentos-data"
    else:
        monkeypatch.delenv("AGENTOS_DATA_DIR", raising=False)
        expected = tmp_path / "Roaming" / "AgentOS" / "data"

    assert real(expected) in WindowsFiles().protected_locations()


# --- removable drives under /run/media (finding 7) -------------------------------------------------------------------

def test_the_current_users_removable_drives_are_usable_but_the_rest_of_run_is_not(
        linux: None, fake_root: tuple[Path, Path]) -> None:
    root, home = fake_root
    for owner in ("alice", "bob"):
        drive = root / "run" / "media" / owner / "USB"
        drive.mkdir(parents=True)
        (drive / "report.txt").write_text("synthetic", encoding="utf-8")
    platform = linux_platform(root, home)
    guard = PathGuard(FileScope(mode="selected_folders", folders=(str(root),)), platform.protected_locations(),
                      platform.protected_exceptions())

    assert guard.check(str(root / "run" / "media" / "alice" / "USB" / "report.txt")).name == "report.txt"
    for refused in (root / "run" / "media" / "bob" / "USB" / "report.txt", root / "run" / "media" / "stray.txt",
                    root / "run" / "user" / "1000" / "bus"):
        with pytest.raises(ToolError) as caught:
            guard.check(str(refused), must_exist=False)
        assert caught.value.error_class == "forbidden"


def test_the_removable_drive_carve_out_never_reopens_the_data_dir(linux: None, fake_root: tuple[Path, Path],
                                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    root, home = fake_root
    data_dir = root / "run" / "media" / "alice" / "USB" / "agentos"
    monkeypatch.setenv("AGENTOS_DATA_DIR", str(data_dir))
    platform = linux_platform(root, home)
    guard = PathGuard(FileScope(mode="selected_folders", folders=(str(root),)), platform.protected_locations(),
                      platform.protected_exceptions())

    with pytest.raises(ToolError) as caught:
        guard.check(str(data_dir / "agentos.sqlite3"), must_exist=False)

    assert caught.value.error_class == "forbidden"


def test_the_carve_out_is_the_resolved_media_folder_of_the_current_user(fake_root: tuple[Path, Path],
                                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    root, home = fake_root
    monkeypatch.setattr(files_platform, "current_user_name", lambda: "alice")

    assert LinuxFiles(fs_root=root, home=home).protected_exceptions() == (real(root / "run" / "media" / "alice"),)


def test_whole_pc_mode_on_linux_allows_the_users_usb_drive(linux: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(files_platform, "current_user_name", lambda: "alice")
    guard = PathGuard(FileScope(mode="whole_pc"))

    allowed = guard.check(os.path.abspath("/run/media/alice/USB/report.txt"), must_exist=False)

    assert allowed.name == "report.txt"
    with pytest.raises(ToolError):
        guard.check(os.path.abspath("/run/media/bob/USB/report.txt"), must_exist=False)


# --- symlinks that lead out of the scope (finding 8) -----------------------------------------------------------------

def _escape_target(root: Path, home: Path, target: str) -> Path:
    folder = {"etc": root / "etc", "ssh": home / ".ssh", "other_user": root / "home" / "bob"}[target]
    (folder / "escape-target.txt").write_text(f"{SECRET_WORD} private", encoding="utf-8")
    return folder


def _simulate_links(monkeypatch: pytest.MonkeyPatch, links: dict[Path, Path]) -> None:
    """Make os.path.realpath resolve each `link` to its target, as it would for a real symlink."""
    original: Callable[..., str] = os.path.realpath

    def resolve(path: object, *args: object, **kwargs: object) -> str:
        resolved = original(path, *args, **kwargs)
        for link, target in links.items():
            if is_within(Path(resolved), link):
                return original(os.path.normpath(os.path.join(target, os.path.relpath(resolved, link))))
        return resolved

    monkeypatch.setattr(os.path, "realpath", resolve)


def _make_links(mode: str, docs: Path, folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """docs/escape -> folder and docs/escape-link.txt -> folder/escape-target.txt."""
    if mode == "real":
        try:
            os.symlink(folder, docs / "escape", target_is_directory=True)
            os.symlink(folder / "escape-target.txt", docs / "escape-link.txt")
        except (OSError, NotImplementedError) as exc:
            pytest.skip(f"this test runner cannot create symlinks ({type(exc).__name__})")
        return
    (docs / "escape").mkdir()
    for copy in (docs / "escape" / "escape-target.txt", docs / "escape-link.txt"):
        shutil.copyfile(folder / "escape-target.txt", copy)  # what the link would show without the guard
    _simulate_links(monkeypatch, {real(docs / "escape"): real(folder),
                                  real(docs / "escape-link.txt"): real(folder / "escape-target.txt")})


@pytest.mark.parametrize("mode", ["simulated", "real"])
@pytest.mark.parametrize("target", ["etc", "ssh", "other_user"])
def test_a_symlink_out_of_the_scope_is_refused_for_read_search_and_move(
        linux: None, fake_root: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, mode: str, target: str) -> None:
    root, home = fake_root
    docs = home / "Documents"
    folder = _escape_target(root, home, target)
    tools = linux_tools(root, home)
    _make_links(mode, docs, folder, monkeypatch)

    attempts = [lambda: tools.read(FilesPathArgs(path=str(docs / "escape" / "escape-target.txt")), CTX),
                lambda: tools.read(FilesPathArgs(path=str(docs / "escape-link.txt")), CTX),
                lambda: move(tools, docs / "escape-link.txt", docs / "stolen.txt"),
                lambda: move(tools, docs / "escape" / "escape-target.txt", docs / "stolen.txt"),
                lambda: move(tools, docs / "atlas-pricing.md", docs / "escape" / "planted.md")]
    for attempt in attempts:
        with pytest.raises(ToolError) as caught:
            attempt()
        assert caught.value.error_class == "forbidden"

    assert tools.search(FilesSearchArgs(query=SECRET_WORD, include_text=True), CTX).output == []
    assert (folder / "escape-target.txt").read_text(encoding="utf-8") == f"{SECRET_WORD} private"
    assert not (folder / "planted.md").exists() and not (docs / "stolen.txt").exists()
    assert (docs / "atlas-pricing.md").read_text(encoding="utf-8") == PRICING
