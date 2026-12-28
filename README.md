# AI SDLC — local-first plugin for Claude Code and Cursor

**Purpose:** coordinate Feature, Bug, and Spike engineering work across one or more repositories with explicit approval gates, independent read-only review, and executable Python guardrails. Claude Code includes advisory hooks.

**Version 0.17.0-rc.1 (unreleased).** See [migration](docs/MIGRATION.md) and [Standard task records](docs/TASK_RECORDS.md).

Start with `/ai-sdlc:sdlc-work feature quick Change Customer to Client in app.py and verify it`. The coordinator checks scope, makes the change, runs checks and requests independent review. See [Architecture](docs/ARCHITECTURE.md) for the workflow and ownership map.

A verified independent pass requires a [host-managed review export](docs/HOSTS.md#independent-review-export). Missing host evidence leaves review pending. Run [offline behavior checks](docs/EVALUATION.md#repeatable-behavior-checks) to test the local workflow.

## Install

- **Claude Code:** `/plugin marketplace add khanhtoanng/pirates-sdlc-plugins`, then `/plugin install ai-sdlc@ai-sdlc-local`
- **Cursor:** copy `plugins/ai-sdlc` to `~/.cursor/plugins/local/ai-sdlc` and reload (see [Hosts](docs/HOSTS.md))

## Invoke

- **Feature / Bug / Spike:** `/ai-sdlc:sdlc-work [feature|bug|spike] [auto|quick|standard|extended] <request>`
- **[Greenfield pilot](docs/GREENFIELD.md)** — start with `/ai-sdlc:sdlc-greenfield new booking "Book a slot and see it after reload"`. Use `sdlc-greenfield gui` for UI behavior and `sdlc-greenfield contract` for architecture. Preview first files with `sdlc-greenfield scaffold`. Resume delivery through `sdlc-work`.
- **Optional maintenance:** `sdlc-setup` (`inspect|doctor`), `sdlc-learn usage`, `sdlc-learn propose` (proposal-only), `sdlc-learn enforce` (verified structural guardrails)

## Repository boundaries

- `plugins/ai-sdlc/scripts/`: executable Python guardrails ([workflow and quality checks](docs/TASK_RECORDS.md), baselines, usage and lessons)
- `plugins/ai-sdlc/skills/` & `agents/`: lean runtime instructions for Claude Code and Cursor
- `docs/`: human guides only (never loaded as agent instructions)
- `tests/`: offline validators, unit tests, and opt-in host evaluation harness

See the [user guide and documentation index](docs/README.md).
