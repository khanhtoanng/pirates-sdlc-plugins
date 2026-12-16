---
name: sdlc-setup
description: Inspect or map AI SDLC for a local single-repo or multi-repo workspace (Claude Code, Cursor). Use for first-time setup, reusable project context, roots discovery, or repository integration—not product implementation.
argument-hint: "<inspect|map> [workspace roots] [claude|cursor|all]"
---

# sdlc-setup — Workspace Inspection & Context Map

**Purpose:** inspect a workspace read-only, optionally generate an owner-approved `.ai-sdlc/context/` navigation map.

## Operations

- **`inspect` (read-only):** discover actual Git roots, existing instructions (`AGENTS.md`, `CLAUDE.md`, `.cursor/rules`), test commands, and `scripts/sdlc_core.py doctor` readiness. Classify roots as `VISIBLE`, `RELEVANT`, `EDIT_APPROVED`, or `EXCLUDED`. Write nothing.
- **`map` (approval-first):** inspect source, tests, build/CI, and contracts, then propose a concise `.ai-sdlc/context/` bundle (`index.md`, `architecture.md`, `testing.md`, optional `contracts.md`, and `manifest.json` with source revision and Git blob SHAs). Link to source paths instead of copying code. **Wait for explicit owner approval** before writing.
- Check existing maps with `sdlc_core.py check-manifest --root <root>`. Inspect relevant live files before trusting stale or unverified entries. Leave existing workspace YAML untouched.

## Boundaries

- Never overwrite manually maintained files; report `CONFLICT` and ask.
- Never generate project `AGENTS.md`, `CLAUDE.md`, hooks, MCP configs, or copy plugin runtime files into a repo.
