# User guide

**Purpose:** explain how to choose a task type, pick an execution mode, and understand authority boundaries when running `ai-sdlc`.

## Task types & modes

- **Task type (what workflow runs):** `feature` (new/changed observable behavior), `bug` (broken accepted contract), `spike` (bounded feasibility research, no production edits).
- **Mode (how much rigor & approval):** `quick` (clear, low-risk, existing pattern), `standard` (analysis/coordination, pause only on consequential decisions), `extended` (durable `state.json` + human approval of every stage revision). `auto` picks the smallest safe mode.

## Authority & records

- Planning, Spike, and review requests are read-only; plan approval never grants edit, commit, push, merge, install, or deploy permission.
- Durable records live under `.sdlc/changes/<task-id>/` and are validated by `plugins/ai-sdlc/scripts/sdlc_core.py` (see [Task records](TASK_RECORDS.md)).
- Installation details live in [Hosts](HOSTS.md). Optional maintenance skills: `sdlc-setup`, `sdlc-doctor`, `sdlc-reflect`, and `sdlc-correct`.
