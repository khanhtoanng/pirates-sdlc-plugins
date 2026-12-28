# Documentation

**Purpose:** human-facing guides for installing, using, maintaining, and evaluating `ai-sdlc`. Nothing in `docs/` is loaded as agent runtime instructions.

Use `sdlc-work` for a Feature (new behavior), Bug (broken agreement), Spike (bounded research) or resume. Quick keeps a settled, low-risk change in chat. Standard pauses for consequential decisions and can save a task summary. Extended requires owner approval for each applicable stage revision up to independent review. Auto picks the smallest safe mode.

Planning and review are read-only. Grant product edits, publication and deployment separately. Keep one task home in `.sdlc/changes/<task-id>/`.

## Guides

- [Greenfield pilot](GREENFIELD.md) — start one journey, review the contract and resume safely.
- [Hosts](HOSTS.md) — install and verify the plugin in Claude Code and Cursor.
- [Task records](TASK_RECORDS.md) — understand `.sdlc/changes/<task-id>/` artifacts and resume behavior.
- [Architecture](ARCHITECTURE.md) — Coordinator, role, script, and learning boundaries.
- [Evaluation](EVALUATION.md) — offline CI validation and live interleaved host benchmarks.
- [Migration](MIGRATION.md) · [Changelog](CHANGELOG.md) · [Sources](SOURCES.md)
