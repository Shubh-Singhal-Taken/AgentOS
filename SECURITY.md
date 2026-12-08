# Security Policy

## Security Architecture Summary

AgentOS is a local-first Windows desktop application with built-in governance boundaries:

- **Localhost-only backend:** FastAPI binds exclusively to `127.0.0.1` (`backend/agentos/app.py`) and authenticates every request with a per-launch 32-byte random `X-AgentOS-Token` compared via `hmac.compare_digest`.
- **Sandboxed Electron renderer:** `contextIsolation: true`, `sandbox: true`, `nodeIntegration: false`, and an allowlisted IPC bridge (`app/src/main/ipc.ts`).
- **Native approval boundary:** High-impact tool actions cannot be approved via the generic IPC API channel; they require a native Electron dialog (`app/src/main/decide.ts`) bound to the SHA-256 hash of the exact filled-in tool arguments (`X-AgentOS-Confirmed`).
- **Credential isolation:** API keys, OAuth refresh tokens, and bot tokens are stored in Windows Credential Manager via `keyring` (`backend/agentos/credentials.py`) and are never returned to the renderer, stored in SQLite, or written to audit logs (sensitive keys are redacted in `backend/agentos/audit.py`).
- **Append-only audit log:** SQLite triggers prevent `UPDATE` and `DELETE` on `audit_events`, and every entry is SHA-256 hash-chained (`Verify chain` detects tampering).

## Reporting a Vulnerability

Please **do not** open a public GitHub issue for security vulnerabilities, exposed credentials, or governance bypasses.

Instead:
1. Use **GitHub Private Vulnerability Reporting** (Repository **Security → Advisories → Report a vulnerability**) if enabled on the repository.
2. If private advisories are not yet enabled, contact the repository owner privately before disclosing details publicly.

Include as much of the following as possible:
- Affected component or file path (e.g., `backend/agentos/orchestration/executor.py`, `app/src/main/ipc.ts`).
- Reproduction steps or proof of concept.
- Potential impact (e.g., approval bypass, credential exposure, path traversal outside `FileScope`).

## Handling Exposed Credentials

If a development key or token is ever accidentally committed or shared:
1. Revoke or rotate the credential immediately at the provider (Google Cloud, Slack App dashboard, Discord Developer Portal, GitHub, Gemini, Groq, Tavily, or OpenAI-compatible provider).
2. Remove the credential from `backend/.env` or Windows Credential Manager.
3. Contact the repository owner before attempting any Git history cleanup.
