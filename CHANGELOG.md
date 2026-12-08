# Changelog

All notable changes to AgentOS are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- **Packaging & Installer:** PyInstaller one-folder backend spec (`packaging/agentos-backend.spec`) and electron-builder NSIS configuration (`app/electron-builder.yml`) targeting `AgentOS-Setup-0.1.0.exe`.
- **GitHub Connector:** OAuth Device Flow (`backend/agentos/tools/github.py`) for public repositories (`github.list_issues`, `github.list_pull_requests`, `github.create_issue`).
- **Local Semantic Memory & Adaptation:** `fastembed` (`all-MiniLM-L6-v2`) + `sqlite-vec` vector search (`backend/agentos/embeddings.py`, `backend/agentos/memory_store.py`) with automatic keyword fallback, plus run feedback and repeated-goal recommendations (`backend/agentos/adaptation.py`).
- **Removable Ollama Drive Support:** Volume label/serial resolution for local Ollama model folders (`backend/agentos/ollama_drive.py`) with fallback to configured cloud providers.
- **Slack Connector:** Bot-token integration (`backend/agentos/tools/slack.py`) with `slack.list_channels`, `slack.read_channel_history`, `slack.post_message`, non-notifying mention escaping, post read-back verification, and `docs/testing/slack-app-manifest.json`.
- **Completed MVP Screens:** All nine UI screens implemented — Dashboard, Command Center, Execution Workspace, Orchestration, Approvals, Memory, Integrations, Audit Logs, and Settings & Governance.
- **Google & Discord Connectors:** Gmail (`search`, `read`, `draft`, `send`) and Google Calendar (`freebusy`, `create_event`) via Desktop OAuth loopback PKCE (`backend/agentos/tools/google_auth.py`), and Discord REST v10 (`read_channel`, `post_message`) (`backend/agentos/tools/discord.py`).
- **Core Orchestration & Governance:** Custom SQLite-backed execution engine (`backend/agentos/orchestration/executor.py`), deterministic RBAC & risk policy (`backend/agentos/governance.py`), SHA-256 payload-locked approvals with native Electron confirmation (`app/src/main/decide.ts`), hash-chained append-only audit log (`backend/agentos/audit.py`), and local file/Tavily web tools.
- **Repository & Release Infrastructure:** Root `.editorconfig`, `.gitattributes`, expanded `README.md`, `CONTRIBUTING.md`, `SECURITY.md`, `CODE_OF_CONDUCT.md`, GitHub issue/PR templates, CI and manual release workflows, Dependabot config, developer scripts, and technical documentation in `docs/`.
