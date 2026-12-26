"""What the File & Data connector does differently on Windows and Linux.

Windows: protected locations are the Windows folder, Program Files, ProgramData, AppData, other users' folders, .ssh,
the Recycle Bin and System Volume Information of each fixed drive; "whole PC" means every fixed drive; search can use
the Windows Search index; a rename never replaces an existing file.

Linux: protected locations are the system folders (/etc, /usr, /bin, /sbin, /lib*, /boot, /proc, /sys, /dev, /run,
/var, /root), other users' homes under /home and the user's own secrets (.ssh, .gnupg, keyrings, browser profiles);
the one exception is the user's own removable drives at /run/media/<user>. "Whole PC" means /; there is no index, so
search scans folders; a move is a hard link plus unlink, because rename(2) silently replaces an existing file.

On both, AgentOS's own data folder (db.default_data_dir, including AGENTOS_DATA_DIR) is protected wherever it is.

Hidden files (dotfiles, dot-folders, and on Windows the hidden or system attribute) are refused on both, in files.py.
The platform is chosen when it is needed (platform_name), not at import, so tests can simulate either one.
"""
from __future__ import annotations

import ctypes
import errno
import getpass
import logging
import os
import string
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from agentos.db import default_data_dir

log = logging.getLogger("agentos.files")

WINDOWS = "windows"
LINUX = "linux"
DRIVE_FIXED = 3
ERROR_NOT_SAME_DEVICE = 17  # Windows: rename across drives
LINUX_SYSTEM_FOLDERS = ("etc", "usr", "bin", "sbin", "lib", "lib32", "lib64", "libx32", "boot", "proc", "sys", "dev",
                        "run", "var", "root")
LINUX_HOME_SECRETS = (".ssh", ".gnupg", ".local/share/keyrings", ".mozilla", ".config/google-chrome",
                      ".config/chromium")
# link(2) failures that mean "use a copy instead": another file system (EXDEV), one without hard links (some FUSE:
# ENOTSUP/EOPNOTSUPP; vfat and exFAT USB sticks: EPERM), too many links (EMLINK), or fs.protected_hardlinks refusing a
# file the user does not own (EPERM). The copy is opened with exclusive create, so it still never overwrites.
LINUX_COPY_ERRNOS = frozenset({errno.EXDEV, errno.ENOTSUP, errno.EOPNOTSUPP, errno.EMLINK, errno.EPERM})
LINUX_MEDIA_FOLDER = ("run", "media")  # udisks mounts removable drives at /run/media/<user>/<label> (Arch, Fedora)


class FilesPlatform(Protocol):
    name: str
    path_example: str
    trash_name: str
    has_search_index: bool

    def whole_pc_roots(self) -> tuple[Path, ...]: ...

    def protected_locations(self) -> tuple[Path, ...]: ...

    def protected_exceptions(self) -> tuple[Path, ...]: ...

    def rename_no_replace(self, source: Path, destination: Path) -> None: ...

    def needs_copy(self, error: OSError) -> bool: ...


def platform_name() -> str:
    return WINDOWS if sys.platform == "win32" else LINUX


def _norm(path: Path) -> str:
    return os.path.normcase(os.path.normpath(str(path)))


def _real(paths: list[Path]) -> tuple[Path, ...]:
    return tuple(Path(os.path.realpath(p)) for p in paths)


def current_user_name() -> str:
    """The login name of the user running AgentOS: from the password database on Linux (environment variables can be
    changed by anyone who starts the process), otherwise what getpass reports."""
    try:
        import pwd  # Unix only

        return pwd.getpwuid(os.getuid()).pw_name
    except (ImportError, KeyError, AttributeError):
        return getpass.getuser()


def _data_dir(platform: str) -> list[Path]:
    """The folder that holds AgentOS's own database (AGENTOS_DATA_DIR, %APPDATA%\\AgentOS\\data or the XDG one). Its
    files are AgentOS's memory and settings, never the user's documents, so the File & Data connector stays out."""
    return [default_data_dir(platform=platform)]


def fixed_drives() -> tuple[Path, ...]:
    drives = []
    for letter in string.ascii_uppercase:
        root = f"{letter}:\\"
        if os.path.exists(root) and ctypes.windll.kernel32.GetDriveTypeW(root) == DRIVE_FIXED:
            drives.append(Path(root))
    return tuple(drives)


@dataclass(frozen=True)
class WindowsFiles:
    name: str = WINDOWS
    path_example: str = r"C:\Users\you\Documents\notes.txt"
    trash_name: str = "Recycle Bin"
    has_search_index: bool = True

    def whole_pc_roots(self) -> tuple[Path, ...]:
        return fixed_drives()

    def protected_locations(self) -> tuple[Path, ...]:
        env, home = os.environ, Path.home()
        candidates: list[str] = [
            env.get("SystemRoot", r"C:\Windows"), env.get("ProgramFiles", r"C:\Program Files"),
            env.get("ProgramFiles(x86)", ""), env.get("ProgramData", r"C:\ProgramData"), env.get("APPDATA", ""),
            env.get("LOCALAPPDATA", ""), str(home / "AppData"), str(home / ".ssh"),
        ]
        for drive in fixed_drives():
            candidates += [str(drive / "$Recycle.Bin"), str(drive / "System Volume Information")]
        users_dir = home.parent
        try:
            candidates += [str(p) for p in users_dir.iterdir() if p.is_dir() and _norm(p) != _norm(home)]
        except OSError:
            log.warning("Could not list %s; other users' folders are still outside the default scope", users_dir)
        return _real([Path(c) for c in candidates if c] + _data_dir("win32"))

    def protected_exceptions(self) -> tuple[Path, ...]:
        return ()

    def rename_no_replace(self, source: Path, destination: Path) -> None:
        os.rename(source, destination)  # Windows' rename fails with FileExistsError instead of replacing

    def needs_copy(self, error: OSError) -> bool:
        return getattr(error, "winerror", None) == ERROR_NOT_SAME_DEVICE


@dataclass(frozen=True)
class LinuxFiles:
    """`fs_root`, `home` and `user` exist so tests can point the rules at a miniature file system; normally they are /,
    the user's home folder and the user's login name."""
    fs_root: Path = Path("/")
    home: Path | None = None
    user: str | None = None
    name: str = LINUX
    path_example: str = "/home/you/Documents/notes.txt"
    trash_name: str = "Trash"
    has_search_index: bool = False

    def _home(self) -> Path:
        return self.home if self.home is not None else Path.home()

    def whole_pc_roots(self) -> tuple[Path, ...]:
        return _real([self.fs_root])

    def _other_homes(self, home: Path) -> list[Path]:
        homes = self.fs_root / "home"
        own = os.path.realpath(home)
        try:
            return [p for p in homes.iterdir() if p.is_dir() and os.path.realpath(p) != own]
        except OSError:
            return []  # no /home (containers): nothing to add

    def protected_locations(self) -> tuple[Path, ...]:
        home = self._home()
        candidates = [self.fs_root / name for name in LINUX_SYSTEM_FOLDERS]
        candidates += [home / secret for secret in LINUX_HOME_SECRETS]
        candidates += self._other_homes(home)
        return _real(candidates + _data_dir(LINUX))

    def protected_exceptions(self) -> tuple[Path, ...]:
        """The user's own removable drives, /run/media/<user>, inside the protected /run. Other users' media folders
        and everything else under /run stay protected; a protected location inside the drive (the data folder, say)
        stays protected too. Resolved with realpath like every protected location."""
        user = self.user if self.user is not None else current_user_name()
        if not user or user in (os.curdir, os.pardir) or os.sep in user or "/" in user:
            return ()
        return _real([self.fs_root.joinpath(*LINUX_MEDIA_FOLDER, user)])

    def rename_no_replace(self, source: Path, destination: Path) -> None:
        """link(2) fails with FileExistsError when the destination exists, so checking and moving are one step."""
        os.link(source, destination)
        try:
            os.unlink(source)
        except OSError:
            os.unlink(destination)  # keep exactly one copy: the original
            raise

    def needs_copy(self, error: OSError) -> bool:
        return error.errno in LINUX_COPY_ERRNOS


def current() -> FilesPlatform:
    return WindowsFiles() if platform_name() == WINDOWS else LinuxFiles()
