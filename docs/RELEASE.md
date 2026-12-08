# Release Engineering & Checklist

This document defines the versioning strategy, release workflow, and rollback procedures for AgentOS.

---

## 1. Versioning Strategy

AgentOS follows **Semantic Versioning (`MAJOR.MINOR.PATCH`)**:
- `0.x.y`: Active MVP / pre-1.0 development; minor versions may include breaking schema or UX changes.
- `1.0.0+`: Controlled public releases with backward-compatible upgrades.

### Version Locations (Must Stay Synchronized)

| File | Field | Current Value |
|---|---|---|
| `app/package.json` | `"version"` | `"0.1.0"` |
| `backend/pyproject.toml` | `version` | `"0.1.0"` |
| `backend/agentos/app.py` | `VERSION` | `"0.1.0"` |
| `CHANGELOG.md` | Top release heading | `[Unreleased]` |

Tagging convention: `vX.Y.Z` (e.g., `v0.1.0`), or pre-release `vX.Y.Z-rc.1`.

---

## 2. Release Artifacts

- **Primary Artifact:** `packaging/dist/installer/AgentOS-Setup-<version>.exe` (Windows x64 NSIS installer built via `npm --prefix app run dist`).
- **Verification Output:** `agentos-backend.exe --self-check` log and SHA-256 checksum of `AgentOS-Setup-<version>.exe`.
- **Docker:** Not applicable (Windows-native desktop architecture).

---

## 3. Pre-Release Checklist

Before triggering or approving a release:

- [ ] All backend tests pass (`cd backend && uv run pytest -q`)
- [ ] Frontend typecheck and production build succeed (`cd app && npm run typecheck && npm run build`)
- [ ] Electron headless smoke test passes (`cd app && npm run smoke`)
- [ ] Packaged backend self-check passes (`packaging/dist/agentos-backend/agentos-backend.exe --self-check`)
- [ ] Version numbers match across `app/package.json`, `backend/pyproject.toml`, and `backend/agentos/app.py`
- [ ] `CHANGELOG.md` moves `[Unreleased]` entries under `[X.Y.Z] - YYYY-MM-DD`
- [ ] `README.md` and `docs/CONFIGURATION.md` reflect all current environment variables and connectors
- [ ] No secrets, `.env`, `client_secret*.json`, or `.sqlite3` files exist in `git ls-files`
- [ ] Root `LICENSE` is approved and present
- [ ] Fresh install of `AgentOS-Setup-<version>.exe` verified on a clean Windows user account

---

## 4. Controlled GitHub Release Workflow

`.github/workflows/release.yml` is **manual-only (`workflow_dispatch`)** and gated by a GitHub Actions Environment (`release-approval`) configured with required human reviewers:

1. Maintainer updates versions and `CHANGELOG.md`, merges to the release branch, and creates/pushes an annotated tag `vX.Y.Z` (or provides the version input).
2. Maintainer triggers **Actions → Release → Run workflow**.
3. CI runs `pytest`, `typecheck`, `npm run dist`, `agentos-backend.exe --self-check`, and generates SHA-256 checksums.
4. The `publish` job pauses at the `release-approval` environment gate until a reviewer explicitly approves.
5. Once approved, it creates a **Draft** GitHub Release with `AgentOS-Setup-<version>.exe` and `SHA256SUMS.txt` attached for final human verification before clicking Publish.

---

## 5. Rollback Procedure

1. If an issue is discovered while the GitHub Release is still a **Draft**, delete the draft release and tag without publishing.
2. If an issue is discovered after publishing:
   - Mark the GitHub Release as superseded / add a warning note and point users to the last known good `vX.Y.Z` installer.
   - Because `deleteAppDataOnUninstall: false` is set in `app/electron-builder.yml`, users can uninstall the faulty version and reinstall the previous `.exe`.
   - Warn users if a forward-only SQLite migration (`backend/agentos/migrations.py`) ran on `%APPDATA%\AgentOS\data\agentos.sqlite3` that requires restoring a pre-upgrade DB backup.
