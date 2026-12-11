# AI SDLC — local-first plugin for Claude Code and Cursor

**Purpose:** coordinate Feature, Bug, and Spike engineering work across one or more repositories with explicit approval gates, independent read-only review, and executable Python guardrails—without installing automatic hooks or MCP servers.

**Version 0.12.0.**

## Install

- **Claude Code:** `/plugin marketplace add khanhtoanng/pirates-sdlc-plugins`, then `/plugin install ai-sdlc@ai-sdlc-local`
- **Cursor:** copy `plugins/ai-sdlc` to `~/.cursor/plugins/local/ai-sdlc` and reload (see [Hosts](docs/HOSTS.md))

## Invoke

- **Feature / Bug / Spike:** `/ai-sdlc:sdlc-work [feature|bug|spike] [auto|quick|standard|extended] <request>`
- **Optional maintenance:** `sdlc-setup` (`inspect|map|configure`), `sdlc-doctor`, `sdlc-reflect` (proposal-only), `sdlc-correct` (verified structural guardrails)

## Repository boundaries

- `plugins/ai-sdlc/scripts/`: executable Python guardrails (`sdlc_core.py`, `build_context.py`, `collect_lessons.py`)
- `plugins/ai-sdlc/skills/` & `agents/`: lean runtime instructions for Claude Code and Cursor
- `docs/`: human guides only (never loaded as agent instructions)
- `tests/`: offline validators, unit tests, and opt-in host evaluation harness

Start with [docs/USER_GUIDE.md](docs/USER_GUIDE.md) or the [documentation index](docs/README.md).
