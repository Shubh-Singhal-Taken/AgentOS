# Troubleshooting Guide

## 1. Startup & Runtime Errors

### `AGENTOS_TOKEN must be set by the desktop app (at least 32 characters)`
- **Cause:** Running `uv run python -m agentos` directly in a terminal without launching Electron.
- **Fix:** Start the full app with `npm run dev` in `app/`, or use standalone CLI modes `--self-check` / `--llm-check` in `backend/`.

### `Backend unreachable` or `Backend exited with code ...`
- **Cause:** Missing Python `.venv`, missing dependency, or failed import in packaged build.
- **Fix:**
  1. In development, run `cd backend; uv sync --locked` and `uv run python -m agentos --self-check`.
  2. In packaged builds, run `packaging\dist\agentos-backend\agentos-backend.exe --self-check`.

### `uv` fails with `permission denied (os error 5)` in restricted shells
- **Cause:** `uv` caches Python toolchains outside the workspace (e.g., `D:\dev-cache\uv-python`).
- **Fix:** Run `uv` commands from a standard Windows PowerShell terminal with access to your Python cache directory.

---

## 2. AI Model & Embeddings

### LLM planning fails or `Command Center` says model is not configured
- **Fix:** Open **Settings & Governance → AI model** and **Keys**, or run `cd backend; uv run python -m agentos --llm-check` to inspect available models and API connectivity.
- Note: `openai_compatible` endpoints require `AGENTOS_LLM_MODEL` to be filled in explicitly (`backend/agentos/llm/providers.py`).

### Removable Ollama drive shows unplugged
- **Cause:** AgentOS tracks removable model volumes by Windows volume label and serial (`backend/agentos/ollama_drive.py`).
- **Fix:** Reconnect the USB/external drive or configure a cloud fallback provider in **Settings & Governance → AI model**.

### Memory search says `keyword` instead of `hybrid`
- **Cause:** `fastembed` looks for a pre-cached local `all-MiniLM-L6-v2` model in `FASTEMBED_CACHE_PATH` (`D:\dev-cache\fastembed` by default, `local_files_only=True` in `backend/agentos/embeddings.py`).
- **Fix:** This is a graceful fallback; keyword search continues working. To enable hybrid vector search, set `FASTEMBED_CACHE_PATH` to a directory containing the cached model files.

---

## 3. Connector Issues

### Google: `Google sign-in expired or was revoked` (`invalid_grant`)
- **Cause:** Google OAuth apps left in **Testing** mode issue refresh tokens that expire after **7 days** (or if revoked at `myaccount.google.com`).
- **Fix:** Open **Integrations → Google** and click **Reconnect Google**.

### Google: `This is not a Desktop app OAuth client`
- **Cause:** Downloaded a *Web application* or *Service account* JSON instead of a **Desktop app** OAuth Client ID JSON (`backend/agentos/tools/google_auth.py`).
- **Fix:** In Google Cloud Console → **Credentials → Create credentials → OAuth client ID**, choose **Desktop app** and save the new `.json` file path.

### Slack: `That token rotates and expires after 12 hours` (`xoxe.`)
- **Cause:** Token rotation was enabled on the Slack app (`backend/agentos/tools/slack.py`).
- **Fix:** Create the app from [docs/testing/slack-app-manifest.json](testing/slack-app-manifest.json) (which sets `token_rotation_enabled: false`) or turn off token rotation under **OAuth & Permissions**, reinstall the app to the workspace, and paste the `xoxb-...` Bot User OAuth Token.

### Slack: `not_in_channel` or `channel_not_found`
- **Cause:** Bot has not been invited to the channel (required for both public and private channels).
- **Fix:** In Slack, open the channel (e.g., `#atlas-dev`) and type `/invite @AgentOS`.

### Discord: Messages come back with empty text
- **Cause:** **Message Content Intent** is disabled in the Discord Developer Portal (`backend/agentos/tools/discord.py`).
- **Fix:** Enable **Message Content Intent** under **Developer Portal → Your App → Bot**, then re-test.

---

## 4. Packaging & Installer

### Windows SmartScreen blocks `AgentOS-Setup-0.1.0.exe`
- **Cause:** The MVP installer is unsigned (`app/electron-builder.yml`).
- **Fix:** Verify the installer came from your trusted build, then click **More info → Run anyway**.
