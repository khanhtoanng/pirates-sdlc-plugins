# Task records

**Purpose:** explain where durable SDLC records live and how `state.json` and stage artifacts work.

Every durable plugin-generated record lives under `.sdlc/changes/<task-id>/` in one selected task-home root:

- **Quick:** chat output only unless the user explicitly asks for a record.
- **Standard:** optional single `task.md` when work spans sessions or multiple repositories.
- **Extended:** `state.json` + ordered stage artifacts managed and validated by `plugins/ai-sdlc/scripts/sdlc_core.py` (`state-init`, `state-transition`, `state-validate`, `lint-artifact`).

External tickets, PRs, and ADRs remain source references, not alternate state stores. If durable storage is unavailable in Extended mode, the Coordinator stops and reports `HANDOFF: NOT DURABLE`. See [Migration](MIGRATION.md) for pre-0.9.0 records.
