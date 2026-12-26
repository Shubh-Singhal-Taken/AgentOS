"""File & Data connector: find, read, move and recycle files inside the allowed scope.

Never touched, in any scope: the operating system's own folders, other users' folders, app secrets (.ssh, browser
profiles, keyrings) and hidden files. On Windows that means Windows, Program Files, ProgramData, AppData, the Recycle
Bin and hidden or system files; on Linux /etc, /usr, /var, /root and the other system folders listed in
files_platform. Deletes go to the Recycle Bin (Windows) or the Trash (Linux), and moves never overwrite. Search uses
the Windows Search index when available and otherwise a bounded folder scan.
"""
from __future__ import annotations

import logging
import math
import os
import re
import shutil
import stat
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from docx import Document as WordDocument
from pypdf import PdfReader
from send2trash import send2trash

from agentos.catalog import FilesMoveArgs, FilesPathArgs, FilesSearchArgs
from agentos.tools import files_platform
from agentos.tools.base import ToolContext, ToolError, ToolResult
from agentos.tools.files_platform import DRIVE_FIXED, ERROR_NOT_SAME_DEVICE  # noqa: F401  (kept importable here)

log = logging.getLogger("agentos.files")

SCOPE_MODES = ("selected_folders", "user_folders", "whole_pc")
MAX_READ_CHARS = 60_000
MAX_READ_BYTES = 25 * 1024 * 1024
MAX_SCAN_FILES = 20_000
MAX_CONTENT_SCAN_BYTES = 256 * 1024
MAX_SCAN_READ_BYTES = 32 * 1024 * 1024
SCAN_TIME_BUDGET_S = 6.0
MAX_INCLUDED_TEXTS = 5
MAX_INCLUDED_CHARS = 8_000
INDEX_OVERFETCH = 3
MAX_TERMS = 6
NAMED_FOLDER_DEPTH = 4  # how deep a folder given by name is looked for below each allowed folder
NAMED_FOLDER_VISITS = 2000
NAMED_FOLDER_LIMIT = 5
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
    return files_platform.current().protected_locations()


@dataclass(frozen=True)
class FileScope:
    mode: str = "user_folders"
    folders: tuple[str, ...] = ()

    def roots(self) -> tuple[Path, ...]:
        if self.mode == "selected_folders":
            return tuple(Path(os.path.realpath(f)) for f in self.folders)
        if self.mode == "whole_pc":
            return files_platform.current().whole_pc_roots()
        return (Path(os.path.realpath(Path.home())),)

    def to_dict(self) -> dict[str, Any]:
        return {"mode": self.mode, "folders": list(self.folders)}


def is_protected(path: Path, protected: tuple[Path, ...], exceptions: tuple[Path, ...] = ()) -> bool:
    """True if `path` is inside a protected location. An exception (such as /run/media/<user> inside /run) only lifts
    the protected locations that contain it, never one inside it."""
    for location in protected:
        if not is_within(path, location):
            continue
        if not any(is_within(path, e) and is_within(e, location) and _norm(e) != _norm(location) for e in exceptions):
            return True
    return False


class PathGuard:
    def __init__(self, scope: FileScope, protected: tuple[Path, ...] | None = None,
                 exceptions: tuple[Path, ...] | None = None) -> None:
        """Without `protected`, the platform's protected locations and their exceptions apply; with it, only the
        `exceptions` given (none by default)."""
        self._scope = scope
        self._roots = scope.roots()
        platform = files_platform.current() if protected is None else None
        self._protected = platform.protected_locations() if platform else protected
        self._exceptions = exceptions if exceptions is not None else (
            platform.protected_exceptions() if platform else ())

    def _is_protected(self, resolved: Path) -> bool:
        return is_protected(resolved, self._protected, self._exceptions)

    def allowed(self, path: Path) -> bool:
        resolved = Path(os.path.realpath(path))
        return (any(is_within(resolved, r) for r in self._roots)
                and not self._is_protected(resolved)
                and sensitive_reason(resolved) is None)

    def check(self, raw: str, *, must_exist: bool = True) -> Path:
        text = raw.strip().strip('"')
        if not text:
            raise ToolError("validation", "No path was given.")
        candidate = Path(text).expanduser()
        if not candidate.is_absolute():
            example = files_platform.current().path_example
            raise ToolError("validation", f"Use a full path such as {example} (got '{text}').")
        resolved = Path(os.path.realpath(candidate))
        if self._is_protected(resolved):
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
    """Windows Search SQL. Terms are reduced to letters, digits, '-' and '.', so quotes and wildcards cannot leak in.
    Any term may match the path or the content; results are ranked again by how many terms they contain."""
    terms = _terms(query)
    if not terms:
        raise ToolError("validation", "The search needs at least one word.")
    scope = " OR ".join(f"SCOPE='file:{_sql_path(r)}'" for r in roots)
    paths = " OR ".join(f"System.ItemPathDisplay LIKE '%{t}%'" for t in terms)
    return (f"SELECT TOP {int(limit)} System.ItemPathDisplay FROM SYSTEMINDEX "
            f"WHERE ({scope}) AND (FREETEXT(*, '{' '.join(terms)}') OR {paths}) ORDER BY System.Search.Rank DESC")


def _path_terms(path: Path, wanted: list[str]) -> set[str]:
    text = str(path).lower()
    return {t for t in wanted if t in text}


def _content_terms(path: Path, wanted: list[str]) -> set[str]:
    if path.suffix.lower() not in TEXT_SUFFIXES:
        return set()
    try:
        if path.stat().st_size > MAX_CONTENT_SCAN_BYTES:
            return set()
        text = path.read_text(encoding="utf-8", errors="ignore").lower()
    except OSError:
        return set()
    return {t for t in wanted if t in text}


def _looks_like_path(text: str) -> bool:
    stripped = text.strip()
    return (os.path.isabs(stripped) or stripped.startswith(("~", ".")) or ":" in stripped
            or "\\" in stripped or "/" in stripped)


def _folders_named(guard: PathGuard, roots: tuple[Path, ...], name: str) -> tuple[Path, ...]:
    """Allowed folders whose name equals `name` (case-insensitive), searched a few levels deep within fixed limits."""
    wanted = " ".join(name.split()).casefold()
    found: list[Path] = []
    visited = 0
    for root in roots:
        if root.name.casefold() == wanted:
            found.append(root)
        for folder, dirs, _ in os.walk(root):
            depth = len(Path(folder).relative_to(root).parts)
            dirs[:] = [d for d in dirs if not d.startswith(".") and guard.allowed(Path(folder) / d)] \
                if depth < NAMED_FOLDER_DEPTH else []
            for d in dirs:
                if d.casefold() == wanted:
                    found.append(Path(folder) / d)
            visited += 1
            if visited >= NAMED_FOLDER_VISITS or len(found) >= NAMED_FOLDER_LIMIT:
                return tuple(found[:NAMED_FOLDER_LIMIT])
    return tuple(found[:NAMED_FOLDER_LIMIT])


def _needed(terms: list[str]) -> int:
    """A file must contain at least half of the search words (in its path or text) to count as a match."""
    return max(1, math.ceil(len(terms) / 2))


def _below_root(path: Path, roots: tuple[Path, ...]) -> Path:
    for root in roots:
        if is_within(path, root):
            return Path(os.path.relpath(path, root))
    return Path(path.name)


def _best_first(scored: list[tuple[int, float, Path]]) -> list[Path]:
    return [path for _, _, path in sorted(scored, key=lambda item: (item[0], item[1]), reverse=True)]


class _ScanBudget:
    """Keeps a folder scan bounded however large the scope is: number of files, total time and bytes read."""

    def __init__(self) -> None:
        self.files = 0
        self.bytes_read = 0
        self.deadline = time.monotonic() + SCAN_TIME_BUDGET_S

    def exhausted(self) -> bool:
        self.files += 1
        return self.files > MAX_SCAN_FILES or time.monotonic() > self.deadline

    def may_read(self, path: Path) -> bool:
        if path.suffix.lower() not in TEXT_SUFFIXES or self.bytes_read > MAX_SCAN_READ_BYTES:
            return False
        try:
            size = path.stat().st_size
        except OSError:
            return False
        if size > MAX_CONTENT_SCAN_BYTES:
            return False
        self.bytes_read += size
        return True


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


def _default_index() -> SearchIndex | None:
    """The Windows Search index on Windows; elsewhere None, so search scans folders."""
    return WindowsSearchIndex() if files_platform.current().has_search_index else None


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
    """The platform's no-replace rename (Windows rename, Linux link + unlink) fails if the destination exists, so the
    existence check and the move are one step. Across drives or file systems the copy is opened with exclusive create
    ('xb'), which also fails if the destination appeared meanwhile."""
    platform = files_platform.current()
    try:
        platform.rename_no_replace(source, destination)
        return
    except FileExistsError as exc:
        raise _already_exists(destination) from exc
    except OSError as exc:
        if not platform.needs_copy(exc):
            raise ToolError("failed", f"Could not move {source.name} ({_reason(exc)}).") from exc
    _copy_then_remove(source, destination)


def _reason(error: OSError) -> str:
    return error.strerror or type(error).__name__


def _already_exists(destination: Path) -> ToolError:
    return ToolError("validation", f"{destination} already exists. AgentOS never overwrites files.")


def _discard(path: Path) -> bool:
    """Remove a copy AgentOS made itself. False (and a warning without the name) if it cannot be removed."""
    try:
        path.unlink(missing_ok=True)
        return True
    except OSError as exc:
        log.warning("Could not remove an incomplete copy made by a move (%s)", type(exc).__name__)
        return False


def _copy_exclusive(source: Path, destination: Path) -> None:
    """Copy into a new file (exclusive create, so an existing file is never touched). If the copy fails after the new
    file was created, for example on a full disk, the partial file is removed so a retry does not find it."""
    try:
        with source.open("rb") as src:
            try:
                dst = destination.open("xb")
            except FileExistsError as exc:
                raise _already_exists(destination) from exc
            try:
                with dst:
                    shutil.copyfileobj(src, dst)
            except BaseException:
                _discard(destination)
                raise
    except OSError as exc:
        raise ToolError("failed", f"Could not copy {source.name} ({_reason(exc)}); it was not moved.") from exc


def _copy_then_remove(source: Path, destination: Path) -> None:
    """Move across drives or file systems: copy, carry the file times over (best effort), then remove the original. If
    the original cannot be removed, the copy is removed instead, so the file is never left in two places."""
    _copy_exclusive(source, destination)
    try:
        shutil.copystat(source, destination)
    except OSError as exc:  # times and permission bits are a nicety; the content is already complete
        log.warning("Moved a file without its original times or permissions (%s)", type(exc).__name__)
    try:
        source.unlink()
    except OSError as exc:
        if _discard(destination):
            raise ToolError("failed", f"Could not remove {source.name} from its folder after copying it "
                                      f"({_reason(exc)}), so the copy was removed and the file was not moved.") from exc
        raise ToolError("failed", f"Could not remove {source.name} from its folder after copying it ({_reason(exc)}), "
                                  f"and the copy at {destination} could not be removed either. Check both folders."
                        ) from exc


def _modified(path: Path) -> str:
    return datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat(timespec="seconds")


class FileTools:
    def __init__(self, scope: Callable[[], FileScope], *, trash: Callable[[str], Any] = send2trash,
                 search_index: SearchIndex | None | object = _DEFAULT_INDEX,
                 protected: tuple[Path, ...] | None = None, exceptions: tuple[Path, ...] | None = None) -> None:
        self._scope = scope
        self._trash = trash
        self._index: SearchIndex | None = _default_index() if search_index is _DEFAULT_INDEX else search_index  # type: ignore[assignment]
        self._protected = protected
        self._exceptions = exceptions

    def _guard(self) -> PathGuard:
        return PathGuard(self._scope(), self._protected, self._exceptions)

    def _scan(self, guard: PathGuard, roots: tuple[Path, ...], terms: list[str]) -> list[Path]:
        """Walk the scope within fixed limits (files, time and bytes read) and rank files by how many search words
        appear in their path below the scope folder, or in their text. Best match first, newest first on ties."""
        wanted = [t.lower() for t in terms]
        needed = _needed(wanted)
        scored: list[tuple[int, float, Path]] = []
        budget = _ScanBudget()
        for root in roots:
            for folder, dirs, files in os.walk(root):
                dirs[:] = [d for d in dirs if not d.startswith(".") and guard.allowed(Path(folder) / d)]
                for name in files:
                    if budget.exhausted():
                        return _best_first(scored)
                    path = Path(folder) / name
                    matched = _path_terms(path.relative_to(root), wanted)
                    if len(matched) < len(wanted) and budget.may_read(path):
                        matched |= _content_terms(path, wanted)
                    if len(matched) >= needed:
                        try:
                            scored.append((len(matched), path.stat().st_mtime, path))
                        except OSError:
                            continue  # removed or locked while scanning
        return _best_first(scored)

    def _rank(self, found: list[Path], terms: list[str], roots: tuple[Path, ...]) -> list[Path]:
        """Index results come in the index's own rank order; put the ones with the most search words below the scope
        folder first, so the scope's own path (user name, Documents...) does not count as a match."""
        wanted = [t.lower() for t in terms]
        return sorted(found, key=lambda p: len(_path_terms(_below_root(p, roots), wanted)), reverse=True)

    def _with_text(self, hits: list[dict[str, Any]]) -> None:
        for hit in hits[:MAX_INCLUDED_TEXTS]:
            try:
                text = _read_text(Path(hit["path"]))
            except ToolError as exc:
                hit["text"], hit["truncated"] = f"(not readable: {exc.message})", False
                continue
            hit["text"], hit["truncated"] = text[:MAX_INCLUDED_CHARS], len(text) > MAX_INCLUDED_CHARS

    def _search_roots(self, guard: PathGuard, folder: str | None) -> tuple[tuple[Path, ...], str]:
        """Where to search. A path is checked against the scope as before. A plain name ("Q3 notes", "Atlas notes"),
        which models often copy from the goal, is matched to folders of that name inside the scope; if none exists,
        every allowed folder is searched instead of failing. The scope is never widened."""
        scope_roots = self._scope().roots()
        if not folder:
            return scope_roots, ""
        if _looks_like_path(folder):
            path = guard.check(folder)
            if not path.is_dir():
                raise ToolError("validation", f"{path} is not a folder.")
            return (path,), ""
        named = _folders_named(guard, scope_roots, folder)
        if named:
            return named, f", inside the folder named \u201c{folder.strip()}\u201d"
        return scope_roots, f"; \u201c{folder.strip()}\u201d is not a folder path, so every allowed folder was searched"

    def search(self, args: FilesSearchArgs, context: ToolContext) -> ToolResult:
        guard = self._guard()
        roots, folder_note = self._search_roots(guard, args.folder)
        terms = _terms(args.query)
        method = "the Windows Search index"
        found: list[Path] = []
        if self._index is not None:
            try:
                sql = build_search_sql(args.query, roots, args.max_results * INDEX_OVERFETCH)
                found = self._rank([Path(p) for p in self._index.search(sql)], terms, roots)
            except ToolError:
                raise
            except Exception as exc:  # index unavailable or service stopped: fall back to scanning
                log.warning("Windows Search failed (%s); scanning folders instead", type(exc).__name__)
        if not found:  # the index may not cover this folder (for example a project folder on another drive)
            method = "a folder scan"
            found = self._scan(guard, roots, terms)
        hits: list[dict[str, Any]] = []
        for path in found:
            if len(hits) >= args.max_results:
                break
            if path.is_file() and guard.allowed(path):
                hits.append({"path": str(path), "name": path.name, "size": path.stat().st_size,
                             "modified": _modified(path)})
        if args.include_text:
            self._with_text(hits)
        read_note = f", with the text of {min(len(hits), MAX_INCLUDED_TEXTS)}" if args.include_text and hits else ""
        return ToolResult(hits, f"Found {len(hits)} file(s) matching \u201c{args.query}\u201d using {method}{read_note}"
                                f"{folder_note}.",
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

    def recover_move(self, args: FilesMoveArgs, context: ToolContext) -> ToolResult | None:
        """Read-only: an earlier move took effect if the file is at the destination and gone from the source."""
        guard = self._guard()
        source = guard.check(args.source, must_exist=False)
        destination = guard.check(args.destination, must_exist=False)
        if destination.is_file() and not source.exists():
            return ToolResult({"from": str(source), "to": str(destination)}, f"{source.name} had already been moved.",
                              verification="The file is already in the new place and gone from the old one.")
        return None

    def recover_delete(self, args: FilesPathArgs, context: ToolContext) -> ToolResult | None:
        """Read-only: an earlier delete took effect if the file is no longer in its folder."""
        path = self._guard().check(args.path, must_exist=False)
        if path.exists():
            return None
        trash = files_platform.current().trash_name
        return ToolResult({"recycled": str(path)}, f"{path.name} had already left its folder.",
                          verification=f"The file is no longer in its folder; check the {trash} to restore it.")

    def delete(self, args: FilesPathArgs, context: ToolContext) -> ToolResult:
        path = self._guard().check(args.path)
        if path.is_dir():
            raise ToolError("validation", "Only single files can be deleted.")
        trash = files_platform.current().trash_name
        self._trash(str(path))
        if path.exists():
            raise ToolError("failed", f"{path.name} is still there after sending it to the {trash}.")
        return ToolResult({"recycled": str(path)}, f"Moved {path.name} to the {trash}.",
                          verification=f"Checked that the file left its folder; it can be restored from the {trash}.")
