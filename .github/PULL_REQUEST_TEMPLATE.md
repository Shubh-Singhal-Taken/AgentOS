## Summary

<!-- Describe what this PR changes and why. -->

## Type of Change

- [ ] Bug fix (non-breaking change fixing an issue)
- [ ] Feature (non-breaking change adding functionality)
- [ ] Governance / Security improvement
- [ ] Documentation / Developer Experience / CI
- [ ] Packaging / Release engineering

## Verification

- [ ] `cd app && npm run typecheck` passes
- [ ] `cd app && npm run build` passes
- [ ] `cd backend && uv run pytest -q` passes
- [ ] `cd backend && uv run python -m agentos --self-check` passes
- [ ] `cd app && npm run smoke` passes (required for UI/IPC/routing changes)

## Safety Checklist

- [ ] No `.env`, OAuth client JSONs, tokens, or local databases are included
- [ ] High-impact approval gates, payload hashing, and audit triggers remain intact
- [ ] Documentation updated if configuration, tools, or commands changed
