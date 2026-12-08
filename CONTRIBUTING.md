# Contributing to AgentOS

Thank you for your interest in contributing to AgentOS.

## Development Principles

- **Safety first:** Never weaken governance rules, payload-hash verification, native approval confirmation, or append-only audit protections.
- **No secrets in commits:** Never commit `.env` files, `client_secret*.json`, OAuth tokens, bot tokens, or local SQLite databases.
- **Verify changes locally:** All code changes must pass both frontend and backend checks before opening a pull request.

## Getting Started

1. Review the [Development Guide](docs/DEVELOPMENT.md) and [Architecture Overview](docs/ARCHITECTURE.md).
2. Install dependencies:
   ```powershell
   cd backend; uv sync --locked
   cd ../app; npm ci
   ```
3. Validate your environment:
   ```powershell
   .\scripts\validate-env.ps1
   ```

## Making Changes

1. Create a feature or fix branch from the active development branch (do not push directly to protected branches).
2. Follow repository formatting rules in `.editorconfig`:
   - UTF-8, LF line endings for source/docs (CRLF for `.ps1`/`.bat`).
   - 2-space indentation for TypeScript, JSON, and YAML; 4-space indentation for Python.
3. Add or update unit tests in `backend/tests/` for any backend behavior changes.
4. Update documentation in `docs/` when adding configuration variables, tools, connectors, or build steps.

## Verification Before Opening a Pull Request

Run the verification suite from the repository root:

```powershell
.\scripts\verify.ps1
```

Or run checks individually:

```powershell
cd app; npm run typecheck; npm run build
cd ../backend; uv run pytest -q; uv run python -m agentos --self-check
```

If you modify Electron main/preload/IPC or screen routing, also run the headless smoke test:

```powershell
cd app; npm run smoke
```

## Pull Request Process

- Fill out the [Pull Request Template](.github/PULL_REQUEST_TEMPLATE.md).
- Keep pull requests focused and concise.
- Clearly distinguish between implemented behavior and follow-up work.
- Do not modify `backend/uv.lock` or `app/package-lock.json` unless you intentionally added, removed, or updated a dependency.
