"""Google sign-in for Gmail and Calendar.

- Uses the user's own Google OAuth client of type "Desktop app" (a JSON file from Google Cloud), so nothing secret is
  built into AgentOS. Its path comes from Integrations (saved in settings) or GOOGLE_OAUTH_CLIENT_FILE.
- Sign-in runs Google's installed-app flow in the default browser (loopback redirect with PKCE,
  google-auth-oauthlib). Only the refresh token and the account's address are kept, in Windows Credential Manager.
- Access tokens are refreshed when needed and kept in memory only. If Google refuses the refresh token (expired
  after 7 days in Testing mode, or revoked), the connector shows "Reconnect" instead of failing silently.
"""
from __future__ import annotations

import json
import logging
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path, PurePath
from typing import Any

import httpx

from agentos.db import Database, utc_now
from agentos.tools.base import ConnectorState, ToolError

SCOPES = (
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.compose",
    "https://www.googleapis.com/auth/calendar.events",
    "https://www.googleapis.com/auth/calendar.freebusy",
)
SCOPE_LABELS = ("Read Gmail", "Create drafts and send Gmail", "Create Calendar events", "See free/busy times")
TOKEN_KEY = "GOOGLE_OAUTH_TOKEN"
CLIENT_FILE_ENV = "GOOGLE_OAUTH_CLIENT_FILE"
CLIENT_SETTING = "google.client_file"
AUTH_URI = "https://accounts.google.com/o/oauth2/auth"
TOKEN_URI = "https://oauth2.googleapis.com/token"
REVOKE_URI = "https://oauth2.googleapis.com/revoke"
PROFILE_URI = "https://gmail.googleapis.com/gmail/v1/users/me/profile"
SIGN_IN_TIMEOUT_S = 180
MAX_CLIENT_FILE_BYTES = 64 * 1024
EXPIRY_MARGIN_S = 60
REQUEST_TIMEOUT_S = 20
RECONNECT = "Google sign-in expired or was revoked. Reconnect Google in Integrations."
SUCCESS_PAGE = "AgentOS is connected to Google. You can close this tab and return to AgentOS."

log = logging.getLogger("agentos.google")


class SignInExpired(Exception):
    """Google refused the stored refresh token."""


@dataclass(frozen=True)
class GoogleClient:
    client_id: str
    client_secret: str
    path: str

    def config(self) -> dict[str, Any]:
        return {"installed": {"client_id": self.client_id, "client_secret": self.client_secret,
                              "auth_uri": AUTH_URI, "token_uri": TOKEN_URI, "redirect_uris": ["http://localhost"]}}


def is_local_json_path(file: PurePath, platform: str | None = None) -> bool:
    """A .json file on this computer: on Windows on a drive letter (not a \\\\server\\share network path), elsewhere an
    absolute path."""
    if file.suffix.lower() != ".json":
        return False
    if (platform or sys.platform) == "win32":
        return bool(file.drive) and not file.drive.startswith("\\\\")
    return file.is_absolute()


def load_client(path: str) -> GoogleClient:
    """Read a Desktop app OAuth client file. Raises ValueError with a message for the person setting it up."""
    file = Path(path.strip().strip('"'))
    if not is_local_json_path(file):
        example = r"D:\Keys\client.json" if sys.platform == "win32" else "/home/you/Keys/client.json"
        raise ValueError(f"Give the full path of the .json file on this computer, for example {example}.")
    if not file.is_file():
        raise ValueError(f"No file at {file}.")
    if file.stat().st_size > MAX_CLIENT_FILE_BYTES:
        raise ValueError("That file is too large to be a Google OAuth client file.")
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("That file is not a Google OAuth client JSON file.") from exc
    installed = data.get("installed") if isinstance(data, dict) else None
    if not isinstance(installed, dict):
        raise ValueError("This is not a Desktop app OAuth client. In Google Cloud choose Credentials → Create "
                         "credentials → OAuth client ID → Desktop app, then download its JSON file.")
    client_id, secret = installed.get("client_id"), installed.get("client_secret")
    if not client_id or not secret:
        raise ValueError("The client file has no client_id or client_secret.")
    return GoogleClient(str(client_id), str(secret), str(file))


def refresh_with_google(client: GoogleClient, refresh_token: str) -> tuple[str, float]:
    """Exchange the refresh token for an access token. Returns (access token, expiry as a Unix time)."""
    from google.auth.exceptions import RefreshError, TransportError
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    credentials = Credentials(None, refresh_token=refresh_token, token_uri=TOKEN_URI, client_id=client.client_id,
                              client_secret=client.client_secret, scopes=list(SCOPES))
    try:
        credentials.refresh(Request())
    except RefreshError as exc:
        if "invalid_grant" in str(exc):  # the sign-in expired or was revoked: only a new sign-in helps
            raise SignInExpired() from exc
        raise ToolError("transient", "Google could not refresh the sign-in right now. Try again shortly.",
                        transient=True) from exc
    except TransportError as exc:
        raise ToolError("transient", "Could not reach Google to refresh the sign-in.", transient=True) from exc
    expiry = credentials.expiry.timestamp() if credentials.expiry else time.time() + 3000
    return str(credentials.token), expiry


def browser_sign_in(client: GoogleClient) -> tuple[str, str]:
    """Run the installed-app flow in the default browser. Returns (refresh token, access token)."""
    from google_auth_oauthlib.flow import InstalledAppFlow

    flow = InstalledAppFlow.from_client_config(client.config(), list(SCOPES))
    credentials = flow.run_local_server(host="localhost", port=0, open_browser=True,
                                        timeout_seconds=SIGN_IN_TIMEOUT_S, prompt="consent", access_type="offline",
                                        authorization_prompt_message="", success_message=SUCCESS_PAGE)
    if not credentials or not credentials.refresh_token:
        raise ValueError("Google did not return a long-lived sign-in. Try connecting again.")
    return str(credentials.refresh_token), str(credentials.token)


def gmail_account(access_token: str) -> str:
    try:
        response = httpx.get(PROFILE_URI, headers={"Authorization": f"Bearer {access_token}"}, timeout=REQUEST_TIMEOUT_S)
        response.raise_for_status()
        return str(response.json().get("emailAddress") or "your Google account")
    except (httpx.HTTPError, ValueError):
        return "your Google account"


def revoke_with_google(token: str) -> bool:
    """Ask Google to revoke the sign-in. Returns False if Google did not confirm it."""
    try:
        response = httpx.post(REVOKE_URI, data={"token": token}, timeout=REQUEST_TIMEOUT_S)
    except httpx.HTTPError:
        log.warning("Could not reach Google to revoke the sign-in; the local copy is deleted anyway")
        return False
    return response.status_code == 200


class GoogleAuth:
    def __init__(self, db: Database, read_secret: Callable[[str], str | None], write_secret: Callable[[str, str], None],
                 delete_secret: Callable[[str], None], *,
                 refresher: Callable[[GoogleClient, str], tuple[str, float]] = refresh_with_google,
                 sign_in: Callable[[GoogleClient], tuple[str, str]] = browser_sign_in,
                 account_lookup: Callable[[str], str] = gmail_account,
                 revoke: Callable[[str], bool] = revoke_with_google) -> None:
        self._db = db
        self._read, self._write, self._delete = read_secret, write_secret, delete_secret
        self._refresher, self._sign_in, self._account_lookup, self._revoke = refresher, sign_in, account_lookup, revoke
        self._lock = threading.Lock()
        self._access: tuple[str, float] | None = None
        self._signing_in = False
        self._needs_reconnect = False
        self._last_error: str | None = None

    # ---- the OAuth client -------------------------------------------------------------------------------------

    def client_path(self) -> str | None:
        row = self._db.query_one("SELECT value_json FROM settings WHERE key = ?", (CLIENT_SETTING,))
        if row is not None:
            return str(json.loads(row["value_json"]))
        return self._read(CLIENT_FILE_ENV)

    def set_client_path(self, path: str) -> GoogleClient:
        client = load_client(path)
        self._db.execute("INSERT INTO settings (key, value_json, updated_at) VALUES (?, ?, ?) ON CONFLICT(key) "
                         "DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at",
                         (CLIENT_SETTING, json.dumps(client.path), utc_now()))
        return client

    def _client(self) -> tuple[GoogleClient | None, str | None]:
        path = self.client_path()
        if not path:
            return None, "Add your Google OAuth client (a Desktop app JSON file) to connect Gmail and Calendar."
        try:
            return load_client(path), None
        except ValueError as exc:
            return None, f"The Google OAuth client file cannot be used: {exc}"

    # ---- state ------------------------------------------------------------------------------------------------

    def _stored(self) -> dict[str, Any] | None:
        raw = self._read(TOKEN_KEY)
        if not raw:
            return None
        try:
            stored = json.loads(raw)
        except json.JSONDecodeError:
            return None
        return stored if isinstance(stored, dict) and stored.get("refresh_token") else None

    def account(self) -> str | None:
        stored = self._stored()
        return str(stored.get("account")) if stored else None

    def state(self) -> ConnectorState:
        if self._signing_in:
            return ConnectorState("google", False, "Waiting for you to finish signing in in the browser…")
        client, problem = self._client()
        if client is None:
            return ConnectorState("google", False, problem or "")
        stored = self._stored()
        if stored is None:
            return ConnectorState("google", False, self._last_error or "Not signed in yet.")
        if self._needs_reconnect:
            return ConnectorState("google", False, RECONNECT)
        return ConnectorState("google", True, f"Connected as {stored.get('account') or 'your Google account'}")

    # ---- tokens -----------------------------------------------------------------------------------------------

    def access_token(self) -> str:
        with self._lock:
            if self._access and self._access[1] - EXPIRY_MARGIN_S > time.time():
                return self._access[0]
            stored = self._stored()
            client, problem = self._client()
            if stored is None or client is None:
                raise ToolError("not_connected", problem or "Google is not connected. Connect it in Integrations.")
            try:
                token, expires = self._refresher(client, str(stored["refresh_token"]))
            except SignInExpired as exc:
                self._needs_reconnect = True
                raise ToolError("not_connected", RECONNECT) from exc
            self._access = (token, expires)
            self._needs_reconnect = False
            return token

    def forget_access_token(self) -> None:
        with self._lock:
            self._access = None

    # ---- connect and disconnect -------------------------------------------------------------------------------

    def start_sign_in(self) -> None:
        """Open the browser sign-in in the background; the connector state shows progress."""
        client, problem = self._client()
        if client is None:
            raise ValueError(problem or "Add the Google OAuth client first.")
        with self._lock:
            if self._signing_in:
                return
            self._signing_in = True
        threading.Thread(target=self.sign_in_now, name="agentos-google-sign-in", daemon=True).start()

    def sign_in_now(self) -> None:
        client, problem = self._client()
        try:
            if client is None:
                raise ValueError(problem or "Add the Google OAuth client first.")
            refresh_token, access_token = self._sign_in(client)
            account = self._account_lookup(access_token)
            self._write(TOKEN_KEY, json.dumps({"refresh_token": refresh_token, "account": account}))
            with self._lock:
                self._access = (access_token, time.time() + 3000)
                self._needs_reconnect = False
                self._last_error = None
        except Exception as exc:  # report it on the Integrations screen; never include tokens
            log.warning("Google sign-in did not finish (%s)", type(exc).__name__)
            self._last_error = f"Sign-in did not finish ({type(exc).__name__}). Try connecting again."
        finally:
            self._signing_in = False

    def disconnect(self) -> str | None:
        """Forget the sign-in on this PC and ask Google to revoke it. Returns a note if Google did not confirm."""
        stored = self._stored()
        revoked = self._revoke(str(stored["refresh_token"])) if stored is not None else True
        self._delete(TOKEN_KEY)
        with self._lock:
            self._access = None
            self._needs_reconnect = False
            self._last_error = None
        if revoked:
            return None
        return ("AgentOS forgot the sign-in on this PC, but Google did not confirm the revoke. To be sure, remove "
                "AgentOS at myaccount.google.com → Security → Third-party apps.")
