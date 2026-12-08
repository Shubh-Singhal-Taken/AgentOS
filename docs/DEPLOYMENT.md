# Deployment & Packaging Guide

AgentOS is packaged as a **Windows x64 desktop installer** (`AgentOS-Setup-<version>.exe`).

> **Why Docker is not used:** AgentOS depends directly on Windows-native APIs (`pywin32`, Windows Credential Manager, Windows Search OLE DB, `send2trash` Recycle Bin, and an Electron Windows shell), so there is no Dockerfile or container deployment target.

---

## 1. Packaging Architecture

1. **Backend executable (`packaging/agentos-backend.spec` + `packaging/backend_entry.py`):**
   - PyInstaller bundles `backend/agentos` into a one-folder Windows binary at `packaging/dist/agentos-backend/agentos-backend.exe` (including dynamic libraries for `sqlite_vec` and `onnxruntime`, and hidden imports for LangChain providers and `keyring.backends`).
2. **Electron + NSIS Installer (`app/electron-builder.yml`):**
   - `electron-vite build` compiles main, preload, and renderer into `app/out/`.
   - `electron-builder` copies `packaging/dist/agentos-backend/` into `resources/backend/` and produces `packaging/dist/installer/AgentOS-Setup-0.1.0.exe`.
   - Configured as a per-user NSIS installer (`perMachine: false`, `oneClick: false`, `allowToChangeInstallationDirectory: true`).

---

## 2. Building the Installer Locally

From `app/`:

```powershell
# 1. Build only the PyInstaller backend binary
npm run pack:backend

# 2. Verify the packaged backend binary contains all required runtime modules
..\packaging\dist\agentos-backend\agentos-backend.exe --self-check

# 3. Full distribution build (backend + electron-vite + NSIS installer)
npm run dist
```

Expected output:
- `packaging/dist/installer/AgentOS-Setup-0.1.0.exe`

---

## 3. Clean-Machine Installation & Data Layout

- **Executable & resources:** Installed per user (customizable install folder, Start Menu and Desktop shortcuts created). No Python or Node.js installation is required on the target PC.
- **User data:** Stored in `%APPDATA%\AgentOS\data\agentos.sqlite3` (plus Electron caches in `%APPDATA%\AgentOS`).
- **Secrets:** Stored in the Windows user's **Windows Credential Manager** under service name `"AgentOS"`.
- **SmartScreen note:** Because the MVP installer is unsigned (`app/electron-builder.yml` has no code-signing certificate), Windows SmartScreen may warn on first run. Verify the build checksum/source before selecting **More info → Run anyway**.

---

## 4. Rollback & Uninstallation

- **Data preservation:** `app/electron-builder.yml` sets `deleteAppDataOnUninstall: false`. Uninstalling AgentOS removes application binaries while preserving `%APPDATA%\AgentOS` (runs, memory, settings, and audit trail) and Windows Credential Manager entries.
- **Rollback:**
  1. Uninstall the newer version via Windows **Apps & features** (or the NSIS uninstaller).
  2. Re-install the previous `AgentOS-Setup-<prev-version>.exe`.
  3. Note: SQLite schema migrations (`backend/agentos/migrations.py`) are forward-only; if rolling back across a schema migration version, restore a backup copy of `%APPDATA%\AgentOS\data\agentos.sqlite3` before launching the older binary.
