"""Linux port: the backend must import and behave safely on Linux while Windows behaviour stays the same.

The platform is injected (files_platform.platform_name, explicit `platform` arguments) so every Linux rule is checked
on the Windows development machine too, and on the Linux CI runner.
"""
from __future__ import annotations

import errno
import os
import subprocess
import sys
from pathlib import Path, PurePosixPath, PureWindowsPath

import pytest

from agentos import ollama_drive as drive
from agentos import selfcheck
from agentos.catalog import FilesMoveArgs, FilesPathArgs, FilesSearchArgs
from agentos.db import default_data_dir
from agentos.llm.generator import SYSTEM_PROMPT, system_prompt
from agentos.orchestration.planner import LlmUnavailable
from agentos.tools import files_platform
from agentos.tools.base import ToolContext, ToolError
from agentos.tools.files import FileScope, FileTools, PathGuard
from agentos.tools.files_platform import LinuxFiles, WindowsFiles
from agentos.tools.google_auth import is_local_json_path

CTX = ToolContext(run_id="r" * 32, step_key="S1", profile_id="p" * 32)
BACKEND_DIR = Path(__file__).resolve().parents[1]
WIN32_MODULES = ("win32api", "win32file", "win32job", "win32com", "win32com.client", "pythoncom", "pywintypes")
IMPORT_TIMEOUT_S = 180


@pytest.fixture()
def linux(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(files_platform, "platform_name", lambda: files_platform.LINUX)


@pytest.fixture()
def fake_root(tmp_path: Path) -> tuple[Path, Path]:
    """A miniature Linux file system: /etc, /home/alice (the user) and /home/bob (another user)."""
    root = tmp_path / "fsroot"
    home = root / "home" / "alice"
    for folder in (root / "etc", home / "Documents", home / ".ssh", root / "home" / "bob"):
        folder.mkdir(parents=True)
    (root / "etc" / "hosts").write_text("127.0.0.1 localhost", encoding="utf-8")
    (root / "home" / "bob" / "diary.txt").write_text("synthetic", encoding="utf-8")
    (home / "Documents" / "atlas-pricing.md").write_text("Tier B moves to 12 EUR.", encoding="utf-8")
    return root, home


def linux_tools(root: Path, home: Path) -> FileTools:
    scope = FileScope(mode="selected_folders", folders=(str(root),))
    protected = LinuxFiles(fs_root=root, home=home).protected_locations()
    return FileTools(lambda: scope, trash=lambda p: Path(p).unlink(), protected=protected)


def real(path: Path) -> Path:
    return Path(os.path.realpath(path))


# --- protected locations -------------------------------------------------------------------------------------------

@pytest.mark.parametrize("path", ["/etc/passwd", "/usr/bin/env", "/bin/sh", "/sbin/init", "/lib/modules",
                                  "/lib64/ld-linux-x86-64.so.2", "/boot/vmlinuz-linux", "/proc/1/environ",
                                  "/sys/kernel", "/dev/sda", "/run/user/1000/bus", "/var/log/pacman.log",
                                  "/root/notes.txt"])
def test_linux_system_folders_are_refused_even_in_whole_pc_mode(linux: None, path: str) -> None:
    guard = PathGuard(FileScope(mode="whole_pc"))
    anchored = os.path.abspath(path)  # unchanged on Linux; on a Windows host, the same path on the current drive

    with pytest.raises(ToolError) as caught:
        guard.check(anchored, must_exist=False)

    assert caught.value.error_class == "forbidden"


def test_linux_whole_pc_scope_is_the_file_system_root(linux: None) -> None:
    assert FileScope(mode="whole_pc").roots() == (real(Path("/")),)


def test_linux_protected_list_covers_system_folders_secrets_and_other_users(fake_root: tuple[Path, Path]) -> None:
    root, home = fake_root

    protected = set(LinuxFiles(fs_root=root, home=home).protected_locations())

    for system in ("etc", "usr", "bin", "sbin", "lib", "lib64", "boot", "proc", "sys", "dev", "run", "var", "root"):
        assert real(root / system) in protected
    for secret in (".ssh", ".gnupg", ".local/share/keyrings", ".mozilla", ".config/google-chrome", ".config/chromium"):
        assert real(home / secret) in protected
    assert real(root / "home" / "bob") in protected
    assert real(home) not in protected


def test_linux_guard_refuses_other_users_and_system_files_but_allows_the_users_own(
        fake_root: tuple[Path, Path]) -> None:
    root, home = fake_root
    scope = FileScope(mode="selected_folders", folders=(str(root),))
    guard = PathGuard(scope, LinuxFiles(fs_root=root, home=home).protected_locations())

    for refused in (root / "etc" / "hosts", root / "home" / "bob" / "diary.txt", home / ".ssh" / "id_ed25519"):
        with pytest.raises(ToolError) as caught:
            guard.check(str(refused), must_exist=False)
        assert caught.value.error_class == "forbidden"
    assert guard.check(str(home / "Documents" / "atlas-pricing.md")).name == "atlas-pricing.md"


@pytest.mark.parametrize("relative", [".bashrc", ".config/app/settings.json", "Documents/.env", ".local/share/x.db"])
def test_linux_hidden_dotfiles_and_dot_folders_are_never_read(linux: None, fake_root: tuple[Path, Path],
                                                              relative: str) -> None:
    root, home = fake_root
    secret = home / relative
    secret.parent.mkdir(parents=True, exist_ok=True)
    secret.write_text("synthetic", encoding="utf-8")

    with pytest.raises(ToolError) as caught:
        linux_tools(root, home).read(FilesPathArgs(path=str(secret)), CTX)

    assert caught.value.error_class == "forbidden"


def test_linux_relative_paths_get_a_posix_example(linux: None, fake_root: tuple[Path, Path]) -> None:
    root, home = fake_root
    guard = PathGuard(FileScope(mode="selected_folders", folders=(str(root),)), ())

    with pytest.raises(ToolError) as caught:
        guard.check("Documents/notes.txt")

    assert caught.value.error_class == "validation" and "/home/you/Documents/notes.txt" in caught.value.message


def test_windows_adapter_keeps_the_windows_example_and_recycle_bin() -> None:
    windows = WindowsFiles()

    assert windows.path_example == r"C:\Users\you\Documents\notes.txt"
    assert windows.trash_name == "Recycle Bin" and windows.has_search_index


# --- search ----------------------------------------------------------------------------------------------------------

def test_linux_search_has_no_windows_index_and_scans_posix_folders(linux: None, fake_root: tuple[Path, Path]) -> None:
    root, home = fake_root

    result = linux_tools(root, home).search(FilesSearchArgs(query="atlas pricing"), CTX)

    assert [hit["name"] for hit in result.output] == ["atlas-pricing.md"]
    assert "folder scan" in result.summary


def test_linux_scan_skips_other_users_and_system_folders(linux: None, fake_root: tuple[Path, Path]) -> None:
    root, home = fake_root
    (root / "etc" / "diary-copy.txt").write_text("synthetic", encoding="utf-8")

    result = linux_tools(root, home).search(FilesSearchArgs(query="diary"), CTX)

    assert result.output == []


# --- move and delete -------------------------------------------------------------------------------------------------

def _raise_exdev(*_: object) -> None:
    raise OSError(errno.EXDEV, "Invalid cross-device link")


def test_linux_move_within_one_file_system_never_overwrites(linux: None, fake_root: tuple[Path, Path]) -> None:
    root, home = fake_root
    docs = home / "Documents"
    (docs / "other.md").write_text("keep me", encoding="utf-8")
    tools = linux_tools(root, home)

    with pytest.raises(ToolError) as caught:
        tools.move(FilesMoveArgs(source=str(docs / "atlas-pricing.md"), destination=str(docs / "other.md")), CTX)

    assert caught.value.error_class == "validation"
    assert (docs / "other.md").read_text(encoding="utf-8") == "keep me" and (docs / "atlas-pricing.md").exists()
    result = tools.move(FilesMoveArgs(source=str(docs / "atlas-pricing.md"), destination=str(docs / "new.md")), CTX)
    assert result.verified and (docs / "new.md").exists() and not (docs / "atlas-pricing.md").exists()


def test_linux_move_across_file_systems_copies_then_removes_the_source(linux: None, fake_root: tuple[Path, Path],
                                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    root, home = fake_root
    docs = home / "Documents"
    monkeypatch.setattr(files_platform.os, "link", _raise_exdev)

    result = linux_tools(root, home).move(
        FilesMoveArgs(source=str(docs / "atlas-pricing.md"), destination=str(docs / "moved.md")), CTX)

    assert result.verified and not (docs / "atlas-pricing.md").exists()
    assert (docs / "moved.md").read_text(encoding="utf-8") == "Tier B moves to 12 EUR."


def test_linux_move_across_file_systems_still_never_overwrites(linux: None, fake_root: tuple[Path, Path],
                                                               monkeypatch: pytest.MonkeyPatch) -> None:
    root, home = fake_root
    docs = home / "Documents"
    (docs / "other.md").write_text("keep me", encoding="utf-8")
    monkeypatch.setattr(files_platform.os, "link", _raise_exdev)

    with pytest.raises(ToolError) as caught:
        linux_tools(root, home).move(
            FilesMoveArgs(source=str(docs / "atlas-pricing.md"), destination=str(docs / "other.md")), CTX)

    assert caught.value.error_class == "validation"
    assert (docs / "other.md").read_text(encoding="utf-8") == "keep me" and (docs / "atlas-pricing.md").exists()


def test_linux_move_reports_other_errors_without_copying(linux: None, fake_root: tuple[Path, Path],
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    root, home = fake_root
    docs = home / "Documents"

    def refuse(*_: object) -> None:
        raise PermissionError(errno.EACCES, "Permission denied")

    monkeypatch.setattr(files_platform.os, "link", refuse)

    with pytest.raises(ToolError) as caught:
        linux_tools(root, home).move(
            FilesMoveArgs(source=str(docs / "atlas-pricing.md"), destination=str(docs / "moved.md")), CTX)

    assert caught.value.error_class == "failed"
    assert (docs / "atlas-pricing.md").exists() and not (docs / "moved.md").exists()


def test_linux_move_copies_when_hard_links_are_not_permitted(linux: None, fake_root: tuple[Path, Path],
                                                             monkeypatch: pytest.MonkeyPatch) -> None:
    """link(2) answers EPERM on vfat/exFAT (USB sticks) and under fs.protected_hardlinks: copy instead."""
    root, home = fake_root
    docs = home / "Documents"

    def not_permitted(*_: object) -> None:
        raise PermissionError(errno.EPERM, "Operation not permitted")

    monkeypatch.setattr(files_platform.os, "link", not_permitted)

    result = linux_tools(root, home).move(
        FilesMoveArgs(source=str(docs / "atlas-pricing.md"), destination=str(docs / "moved.md")), CTX)

    assert result.verified and not (docs / "atlas-pricing.md").exists()
    assert (docs / "moved.md").read_text(encoding="utf-8") == "Tier B moves to 12 EUR."


def test_linux_delete_goes_to_the_trash(linux: None, fake_root: tuple[Path, Path]) -> None:
    root, home = fake_root
    target = home / "Documents" / "atlas-pricing.md"

    result = linux_tools(root, home).delete(FilesPathArgs(path=str(target)), CTX)

    assert result.verified and not target.exists()
    assert "Trash" in result.summary and "Recycle Bin" not in result.summary


# --- planner prompt --------------------------------------------------------------------------------------------------

def test_planner_folder_rule_names_the_platforms_path_form() -> None:
    windows, linux = system_prompt("win32"), system_prompt("linux")

    assert 'files.search "folder" must be a full Windows path.' in windows
    assert "Windows path" not in linux
    assert 'files.search "folder" must be a full absolute path such as /home/you/Documents.' in linux
    assert windows.replace('a full Windows path.', "X") == linux.replace(
        'a full absolute path such as /home/you/Documents.', "X")
    assert SYSTEM_PROMPT == system_prompt(sys.platform)


# --- data directory --------------------------------------------------------------------------------------------------

def test_linux_data_dir_follows_xdg(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("AGENTOS_DATA_DIR", raising=False)
    xdg = tmp_path / "xdg-data"
    monkeypatch.setenv("XDG_DATA_HOME", str(xdg))

    assert default_data_dir(platform="linux") == xdg / "agentos"


@pytest.mark.parametrize("xdg", [None, "", "relative/data"])
def test_linux_data_dir_defaults_to_local_share(monkeypatch: pytest.MonkeyPatch, xdg: str | None) -> None:
    monkeypatch.delenv("AGENTOS_DATA_DIR", raising=False)
    if xdg is None:
        monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    else:
        monkeypatch.setenv("XDG_DATA_HOME", xdg)  # the XDG spec says relative values are ignored

    assert default_data_dir(platform="linux") == Path.home() / ".local" / "share" / "agentos"


def test_data_dir_override_wins_on_every_platform(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("AGENTOS_DATA_DIR", str(tmp_path / "custom"))

    assert default_data_dir(platform="linux") == default_data_dir(platform="win32") == tmp_path / "custom"


def test_windows_data_dir_is_unchanged(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("AGENTOS_DATA_DIR", raising=False)
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "ignored"))

    assert default_data_dir(platform="win32") == tmp_path / "Roaming" / "AgentOS" / "data"


# --- self-check, model drive, Google client file --------------------------------------------------------------------

def test_self_check_only_requires_windows_modules_on_windows() -> None:
    assert {"win32com.client", "pythoncom"} <= set(selfcheck.modules_for("win32"))
    linux_modules = selfcheck.modules_for("linux")
    assert "win32com.client" not in linux_modules and "pythoncom" not in linux_modules
    assert {"fastapi", "send2trash", "keyring", "sqlite_vec"} <= set(linux_modules)


def test_model_drives_are_reported_unavailable_without_windows_drive_support(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(drive, "DRIVES_SUPPORTED", False)

    assert drive.volumes() == []
    with pytest.raises(ValueError, match="only on Windows"):
        drive.describe(str(BACKEND_DIR))
    with pytest.raises(LlmUnavailable, match="only on Windows"):
        drive.OllamaServer().serve(BACKEND_DIR)


def test_google_client_files_must_be_absolute_local_json_paths_per_platform() -> None:
    assert is_local_json_path(PurePosixPath("/home/alice/Keys/client.json"), "linux")
    assert not is_local_json_path(PurePosixPath("client.json"), "linux")
    assert not is_local_json_path(PurePosixPath("/home/alice/Keys/client.txt"), "linux")
    assert is_local_json_path(PureWindowsPath(r"D:\Keys\client.json"), "win32")
    assert not is_local_json_path(PureWindowsPath(r"\\server\share\client.json"), "win32")
    assert not is_local_json_path(PureWindowsPath("client.json"), "win32")


def test_the_app_imports_without_any_win32_module() -> None:
    """On Linux pywin32 is not installed. Simulate that on Windows by blocking every win32 module before import."""
    code = "\n".join([
        "import sys",
        f"for name in {WIN32_MODULES!r}:",
        "    sys.modules[name] = None",
        "import agentos.app",
        "from agentos import ollama_drive",
        "from agentos.tools.files import FileTools",
        "assert ollama_drive.DRIVES_SUPPORTED is False",
        "assert ollama_drive.volumes() == []",
    ])

    completed = subprocess.run([sys.executable, "-c", code], cwd=BACKEND_DIR, capture_output=True, text=True,
                               timeout=IMPORT_TIMEOUT_S, check=False)

    assert completed.returncode == 0, completed.stderr[-2000:]
