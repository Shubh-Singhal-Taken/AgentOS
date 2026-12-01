"""File & Data connector: find, read, move and recycle files inside the allowed scope.

Never touched, in any scope: Windows, Program Files, ProgramData, AppData (browser profiles, app secrets), other
Windows users' folders, .ssh, the Recycle Bin, hidden or system files. Deletes go to the Recycle Bin, and moves
never overwrite. Search uses the Windows Search index when available and falls back to a bounded folder scan.
"""
from __future__ import annotations

import ctypes
import logging
import os
import re
import shutil
import stat
import string
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from docx import Document as WordDocument
from pypdf import PdfReader
from send2trash import send2trash

from agentos.catalog import FilesMoveArgs, FilesPathArgs, FilesSearchArgs
from agentos.tools.base import ToolContext, ToolError, ToolResult

log = logging.getLogger("agentos.files")

SCOPE_MODES = ("selected_folders", "user_folders", "whole_pc")
MAX_READ_CHARS = 60_000
MAX_READ_BYTES = 25 * 1024 * 1024
MAX_SCAN_FILES = 20_000
MAX_TERMS = 6
DRIVE_FIXED = 3
ERROR_NOT_SAME_DEVICE = 17  # Windows: rename across drives
HIDDEN_OR_SYSTEM = stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM
TEXT_SUFFIXES = frozenset({
    ".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".log", ".yaml", ".yml", ".xml", ".html", ".htm",
    ".ini", ".py", ".js", ".ts", ".tsx", ".sql",
})
SEARCH_PROVIDER = "Provider=Search.CollatorDSO;Extended Properties='Application=Windows';"
TERM_PATTERN = re.compile(r"[^\W_]+(?:[-.][^\W_]+)*")


def _norm(path: Path) -> str:
    return os.path.normcase(os.path.normpath(str(path)))


def is_within(path: Path, root: Path) -> bool:
    try:
        return os.path.commonpath([_norm(path), _norm(root)]) == _norm(root)
    except ValueError:  # different drives
        return False


def _fixed_drives() -> tuple[Path, ...]:
    drives = []
    for letter in string.ascii_uppercase:
        root = f"{letter}:\\"
        if os.path.exists(root) and ctypes.windll.kernel32.GetDriveTypeW(root) == DRIVE_FIXED:
            drives.append(Path(root))
    return tuple(drives)


def _is_hidden_or_system(path: Path) -> bool:
    try:
        return bool(os.stat(path).st_file_attributes & HIDDEN_OR_SYSTEM)
    except (OSError, AttributeError):
        return False


def sensitive_reason(path: Path) -> str | None:
    """Why a resolved path must never be read or changed, or None. Dot-folders and dotfiles (.aws, .azure, .config,
    .docker, .gnupg, .kube, .git, .env ...) are where apps keep tokens and settings; a hidden or system folder
    anywhere above the file is treated the same way."""
    if any(part.startswith(".") for part in path.parts[1:]):
        return "is a dotfile or inside a dot-folder, where apps keep credentials and settings"
    anchor = Path(path.anchor)
    for folder in (path, *path.parents):
        if folder == anchor:
            break  # drive roots always carry the hidden and system attributes
        if _is_hidden_or_system(folder):
            return "is, or is inside, a hidden or system folder"
    return None


def protected_locations() -> tuple[Path, ...]:
    env, home = os.environ, Path.home()
    candidates: list[str] = [
        env.get("SystemRoot", r"C:\Windows"), env.get("ProgramFiles", r"C:\Program Files"),
        env.get("ProgramFiles(x86)", ""), env.get("ProgramData", r"C:\ProgramData"), env.get("APPDATA", ""),
        env.get("LOCALAPPDATA", ""), str(home / "AppData"), str(home / ".ssh"),
    ]
    for drive in _fixed_drives():
        candidates += [str(drive / "$Recycle.Bin"), str(drive / "System Volume Information")]
    users_dir = home.parent
    try:
        candidates += [str(p) for p in users_dir.iterdir() if p.is_dir() and _norm(p) != _norm(home)]
    except OSError:
        log.warning("Could not list %s; other users' folders are still outside the default scope", users_dir)
    return tuple(Path(os.path.realpath(c)) for c in candidates if c)


@dataclass(frozen=True)
class FileScope:
    mode: str = "user_folders"
    folders: tuple[str, ...] = ()

    def roots(self) -> tuple[Path, ...]:
        if self.mode == "selected_folders":
            return tuple(Path(os.path.realpath(f)) for f in self.folders)
        if self.mode == "whole_pc":
            return _fixed_drives()
        return (Path(os.path.realpath(Path.home())),)

    def to_dict(self) -> dict[str, Any]:
        return {"mode": self.mode, "folders": list(self.folders)}


class PathGuard:
    def __init__(self, scope: FileScope, protected: tuple[Path, ...] | None = None) -> None:
        self._scope = scope
        self._roots = scope.roots()
        self._protected = protected_locations() if protected is None else protected

    def allowed(self, path: Path) -> bool:
        resolved = Path(os.path.realpath(path))
        return (any(is_within(resolved, r) for r in self._roots)
                and not any(is_within(resolved, p) for p in self._protected)
                and sensitive_reason(resolved) is None)

    def check(self, raw: str, *, must_exist: bool = True) -> Path:
        text = raw.strip().strip('"')
        if not text:
            raise ToolError("validation", "No path was given.")
        candidate = Path(text).expanduser()
        if not candidate.is_absolute():
            raise ToolError("validation", f"Use a full path such as C:\\Users\\you\\Documents\\notes.txt (got '{text}').")
        resolved = Path(os.path.realpath(candidate))
        if any(is_within(resolved, p) for p in self._protected):
            raise ToolError("forbidden", f"{resolved} is in a protected location that AgentOS never touches.")
        if not any(is_within(resolved, r) for r in self._roots):
            raise ToolError("forbidden", f"{resolved} is outside the folders AgentOS may use (scope: {self._scope.mode}).")
        reason = sensitive_reason(resolved)
        if reason:
            raise ToolError("forbidden", f"{resolved} {reason}, so AgentOS never touches it.")
        if must_exist and not resolved.exists():
            raise ToolError("not_found", f"{resolved} does not exist.")
        return resolved


def _terms(query: str) -> list[str]:
    return TERM_PATTERN.findall(query)[:MAX_TERMS]


def _sql_path(root: Path) -> str:
    return str(root).replace("\\", "/").rstrip("/").replace("'", "''")


def build_search_sql(query: str, roots: tuple[Path, ...], limit: int) -> str:
    """Windows Search SQL. Terms are reduced to letters, digits, '-' and '.', so quotes and wildcards cannot leak in."""
    terms = _terms(query)
    if not terms:
        raise ToolError("validation", "The search needs at least one word.")
    scope = " OR ".join(f"SCOPE='file:{_sql_path(r)}'" for r in roots)
    names = " AND ".join(f"System.FileName LIKE '%{t}%'" for t in terms)
    content = " AND ".join(f'"{t}"' for t in terms)
    return (f"SELECT TOP {int(limit)} System.ItemPathDisplay FROM SYSTEMINDEX "
            f"WHERE ({scope}) AND (({names}) OR CONTAINS(*, '{content}'))")


class SearchIndex(Protocol):
    def search(self, sql: str) -> list[str]: ...


class WindowsSearchIndex:
    """Queries the Windows Search index through its OLE DB provider. Each call initialises COM for its thread."""

    def search(self, sql: str) -> list[str]:
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        try:
            connection = win32com.client.Dispatch("ADODB.Connection")
            connection.Open(SEARCH_PROVIDER)
            records = win32com.client.Dispatch("ADODB.Recordset")
            records.Open(sql, connection)
            paths: list[str] = []
            while not records.EOF:
                paths.append(str(records.Fields.Item("System.ItemPathDisplay").Value))
                records.MoveNext()
            records.Close()
            connection.Close()
            return paths
        finally:
            pythoncom.CoUninitialize()


_DEFAULT_INDEX = object()


def _read_text(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".docx":
        return "\n".join(p.text for p in WordDocument(str(path)).paragraphs)
    if suffix == ".pdf":
        try:
            return "\n".join(page.extract_text() or "" for page in PdfReader(str(path)).pages)
        except Exception as exc:  # pypdf raises many error types for damaged files
            raise ToolError("failed", f"Could not read the PDF ({type(exc).__name__}).") from exc
    if suffix in TEXT_SUFFIXES:
        return path.read_text(encoding="utf-8", errors="replace")
    raise ToolError("validation", f"AgentOS cannot read {suffix or 'files without an extension'} files yet.")


def _move_without_overwriting(source: Path, destination: Path) -> None:
    """Windows' rename never replaces an existing file, so the existence check and the move are one step. Across
    drives the copy is opened with exclusive create ('xb'), which also fails if the destination appeared meanwhile."""
    exists = ToolError("validation", f"{destination} already exists. AgentOS never overwrites files.")
    try:
        os.rename(source, destination)
        return
    except FileExistsError as exc:
        raise exists from exc
    except OSError as exc:
        if getattr(exc, "winerror", None) != ERROR_NOT_SAME_DEVICE:
            raise ToolError("failed", f"Could not move {source.name} ({exc.strerror or type(exc).__name__}).") from exc
    try:
        with source.open("rb") as src, destination.open("xb") as dst:
            shutil.copyfileobj(src, dst)
    except FileExistsError as exc:
        raise exists from exc
    shutil.copystat(source, destination)
    source.unlink()


def _modified(path: Path) -> str:
    return datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat(timespec="seconds")


class FileTools:
    def __init__(self, scope: Callable[[], FileScope], *, trash: Callable[[str], Any] = send2trash,
                 search_index: SearchIndex | None | object = _DEFAULT_INDEX,
                 protected: tuple[Path, ...] | None = None) -> None:
        self._scope = scope
        self._trash = trash
        self._index: SearchIndex | None = WindowsSearchIndex() if search_index is _DEFAULT_INDEX else search_index  # type: ignore[assignment]
        self._protected = protected

    def _guard(self) -> PathGuard:
        return PathGuard(self._scope(), self._protected)

    def _scan(self, guard: PathGuard, roots: tuple[Path, ...], terms: list[str]) -> Iterator[Path]:
        wanted = [t.lower() for t in terms]
        seen = 0
        for root in roots:
            for folder, dirs, files in os.walk(root):
                dirs[:] = [d for d in dirs if not d.startswith(".") and guard.allowed(Path(folder) / d)]
                for name in files:
                    seen += 1
                    if seen > MAX_SCAN_FILES:
                        return
                    if all(t in name.lower() for t in wanted):
                        yield Path(folder) / name

    def search(self, args: FilesSearchArgs, context: ToolContext) -> ToolResult:
        guard = self._guard()
        if args.folder:
            folder = guard.check(args.folder)
            if not folder.is_dir():
                raise ToolError("validation", f"{folder} is not a folder.")
            roots: tuple[Path, ...] = (folder,)
        else:
            roots = self._scope().roots()
        method = "the Windows Search index"
        found: list[Path] | None = None
        if self._index is not None:
            try:
                found = [Path(p) for p in self._index.search(build_search_sql(args.query, roots, args.max_results * 3))]
            except ToolError:
                raise
            except Exception as exc:  # index unavailable or service stopped: fall back to scanning
                log.warning("Windows Search failed (%s); scanning folders instead", type(exc).__name__)
        if found is None:
            method = "a folder scan"
            found = list(self._scan(guard, roots, _terms(args.query)))
        hits: list[dict[str, Any]] = []
        for path in found:
            if len(hits) >= args.max_results:
                break
            if path.is_file() and guard.allowed(path):
                hits.append({"path": str(path), "name": path.name, "size": path.stat().st_size,
                             "modified": _modified(path)})
        return ToolResult(hits, f"Found {len(hits)} file(s) matching \u201c{args.query}\u201d using {method}.",
                          verification="Each path was checked against the allowed scope.")

    def read(self, args: FilesPathArgs, context: ToolContext) -> ToolResult:
        path = self._guard().check(args.path)
        if path.is_dir():
            raise ToolError("validation", f"{path} is a folder. Use files.search to find files in it.")
        if path.stat().st_size > MAX_READ_BYTES:
            raise ToolError("validation", f"{path.name} is larger than {MAX_READ_BYTES // (1024 * 1024)} MB.")
        text = _read_text(path)
        output = {"path": str(path), "name": path.name, "text": text[:MAX_READ_CHARS],
                  "truncated": len(text) > MAX_READ_CHARS, "characters": len(text)}
        return ToolResult(output, f"Read {path.name} ({len(text):,} characters).")

    def move(self, args: FilesMoveArgs, context: ToolContext) -> ToolResult:
        guard = self._guard()
        source = guard.check(args.source)
        destination = guard.check(args.destination, must_exist=False)
        if source.is_dir():
            raise ToolError("validation", "Only single files can be moved.")
        if not destination.parent.is_dir():
            raise ToolError("validation", f"The folder {destination.parent} does not exist.")
        _move_without_overwriting(source, destination)
        if not destination.exists() or source.exists():
            raise ToolError("failed", "The move could not be confirmed. Check both folders.")
        return ToolResult({"from": str(source), "to": str(destination)}, f"Moved {source.name} to {destination}.",
                          verification="Checked that the file is in the new place and gone from the old one.")

    def delete(self, args: FilesPathArgs, context: ToolContext) -> ToolResult:
        path = self._guard().check(args.path)
        if path.is_dir():
            raise ToolError("validation", "Only single files can be deleted.")
        self._trash(str(path))
        if path.exists():
            raise ToolError("failed", f"{path.name} is still there after sending it to the Recycle Bin.")
        return ToolResult({"recycled": str(path)}, f"Moved {path.name} to the Recycle Bin.",
                          verification="Checked that the file left its folder; it can be restored from the Recycle Bin.")
