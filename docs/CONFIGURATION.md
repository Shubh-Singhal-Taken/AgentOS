# Configuration Guide

## 1. Secret & Configuration Precedence

AgentOS resolves secrets in the following order (`backend/agentos/credentials.py`):

1. **Windows Credential Manager** (`keyring` under service `"AgentOS"` — written automatically when an Admin saves keys in **Settings & Governance** or connects apps in **Integrations**)
2. **OS environment variables** (`os.environ`)
3. **`backend/.env`** (loaded via `python-dotenv` with `override=False`, intended for local development and CLI scripts)

Non-secret configuration (chosen AI provider/model, file scope mode/folders, risk policy overrides, approval expiry, Slack workspace metadata, Google client JSON path) is persisted in the SQLite `settings` table (`backend/agentos/settings_store.py`, `backend/agentos/tools/setup.py`) and overrides `backend/.env` defaults once saved in the UI.

---

## 2. Environment Variables Reference

Documented from `backend/.env.example`, `backend/agentos/llm/providers.py`, `backend/agentos/app.py`, `backend/agentos/db.py`, and `backend/agentos/embeddings.py`:

### AI Model Configuration

| Variable | Default | Description |
|---|---|---|
| `AGENTOS_LLM_PROVIDER` | `gemini` *(Note: `.env.example` sets `openai_compatible`)* | Provider: `gemini`, `groq`, `ollama`, or `openai_compatible` |
| `AGENTOS_LLM_MODEL` | Provider default (`gemini-3.8-flash`, `openai/gpt-oss-20b`, `qwen3:4b`) | Model ID; **required** when `provider=openai_compatible` |
| `AGENTOS_LLM_BASE_URL` | `""` *(example: `https://api.tokenrouter.com/v1`)* | Base URL for `openai_compatible` (`https://`, or `http://` for loopback only) |
| `AGENTOS_LLM_API_KEY` | `""` | API key for `openai_compatible` endpoints |
| `AGENTOS_LLM_STRUCTURED` | Auto (`function_calling` for `openai_compatible`) | Optional override: `function_calling`, `json_schema`, or `json_mode` |
| `GEMINI_API_KEY` | `""` | Google Gemini API key |
| `GROQ_API_KEY` | `""` | Groq API key |
| `OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | Local Ollama server URL |

### Connector & Research Keys

| Variable | Storage Key | Description |
|---|---|---|
| `TAVILY_API_KEY` | `TAVILY_API_KEY` | Tavily API key for `web.search` / `web.fetch` |
| `GOOGLE_OAUTH_CLIENT_FILE` | SQLite `google.client_file` (or env) | Full path to a Google Cloud **Desktop app** OAuth client `.json` file |
| `SLACK_BOT_TOKEN` | `SLACK_BOT_TOKEN` | Slack Bot User OAuth Token (`xoxb-...`) |
| `DISCORD_BOT_TOKEN` | `DISCORD_BOT_TOKEN` | Discord bot token (with **Message Content Intent** enabled) |
| `GITHUB_CLIENT_ID` | `GITHUB_CLIENT_ID` | GitHub OAuth App Client ID with **Device Flow** enabled (no secret needed) |

*(Note: `GOOGLE_OAUTH_TOKEN` and `GITHUB_TOKEN` are managed internally in Windows Credential Manager after interactive OAuth sign-in.)*

### Runtime & Paths (Managed / Optional)

| Variable | Default | Description |
|---|---|---|
| `AGENTOS_TOKEN` | Generated per launch by Electron | 32+ char session token authenticating Electron ↔ FastAPI |
| `AGENTOS_PORT` | `8765` (ephemeral in Electron) | Local loopback port for FastAPI |
| `AGENTOS_DATA_DIR` | `%APPDATA%\AgentOS\data` | Overrides the directory holding `agentos.sqlite3` |
| `FASTEMBED_CACHE_PATH` | `D:\dev-cache\fastembed` | Local cache directory for `sentence-transformers/all-MiniLM-L6-v2` |

---

## 3. Setting Up External Connectors

### Google (Gmail + Google Calendar)
1. In **Google Cloud Console**, enable **Gmail API** and **Google Calendar API**.
2. Under **OAuth consent screen**, choose **External**, leave in **Testing**, and add your test Gmail account under **Test users**.
3. Under **Credentials → Create credentials → OAuth client ID → Desktop app**, download the `.json` file outside the repo (e.g., `D:\Keys\client_secret_...json`).
4. In AgentOS → **Integrations → Google**, paste the file path, click **Save**, then click **Sign in with Google** and approve all 4 scopes (`gmail.readonly`, `gmail.compose`, `calendar.events`, `calendar.freebusy`).

### Slack
1. Go to `https://api.slack.com/apps` → **Create New App → From a manifest**.
2. Select your workspace and paste [docs/testing/slack-app-manifest.json](testing/slack-app-manifest.json) (sets `channels:read`, `channels:history`, `groups:read`, `groups:history`, `chat:write`, `users:read`, and `token_rotation_enabled: false`).
3. Click **Install App → Install to Workspace → Allow** and copy the `xoxb-...` **Bot User OAuth Token** from **OAuth & Permissions**.
4. In Slack, type `/invite @AgentOS` in each channel AgentOS should access (e.g., `#atlas-dev`).
5. Paste the token into AgentOS → **Integrations → Slack** and click **Connect**.

### Discord
1. In the **Discord Developer Portal**, create an Application → **Bot** → **Reset Token** and enable **Message Content Intent**.
2. Under **OAuth2 → URL Generator**, select scope `bot` with permissions **View Channels**, **Read Message History**, and **Send Messages**, then open the URL to invite the bot to your server.
3. Paste the bot token into AgentOS → **Integrations → Discord** and click **Connect**.

### GitHub
1. In GitHub **Settings → Developer settings → OAuth Apps → New OAuth App**, check **Enable Device Flow** (any callback URL works).
2. Save the **Client ID** under **Settings & Governance → Keys** as `GITHUB_CLIENT_ID`.
3. In **Integrations → GitHub**, click **Sign in with GitHub** and enter the displayed code at `https://github.com/login/device`. Access is scoped to `public_repo`.
