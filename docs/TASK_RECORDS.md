# Standard task records

Use the [Standard loop](../plugins/ai-sdlc/skills/sdlc-work/references/standard.md). Run from the workspace root with the installed sdlc_core.py path.

    python sdlc_core.py task-init --task-id demo --task-type feature --edit-scope . --source jira:DEMO-1
    python sdlc_core.py baseline-capture --root . --output .sdlc/changes/demo/baseline.json
    python sdlc_core.py task-update --task-file .sdlc/changes/demo/task.md --baseline .sdlc/changes/demo/baseline.json
    python sdlc_core.py next-action --task-file .sdlc/changes/demo/task.md --authority implement --edit-scope .

Fill the body and update state through the CLI. Repeat --root per repository. Use matching root arguments for snapshot-capture and snapshot-verify. Use --baseline for both. Baselines are local to their recorded absolute roots.

For trusted workspace commands use quality-run and quality-verify with --workspace and --output. Install PyYAML for this optional operation. The default remains the committed quality policy. Example .ai-sdlc/workspace.yaml follows.

    roots:
      - path: .
        tests: [python, -m, unittest]
        lint: [ruff, check, .]

# Task records

**Purpose:** explain where durable SDLC records live and how `state.json` and stage artifacts work.

Every durable plugin-generated record lives under `.sdlc/changes/<task-id>/` in one selected task-home root:

- **Quick:** chat output only unless the user explicitly asks for a record.
- **Standard:** optional single `task.md` when work spans sessions or multiple repositories.
- **Extended:** `state.json` + ordered stage artifacts managed and validated by `plugins/ai-sdlc/scripts/sdlc_core.py` (`state-init`, `state-transition`, `state-validate`, `lint-artifact`).

External tickets, PRs, and ADRs remain source references, not alternate state stores. If durable storage is unavailable in Extended mode, the Coordinator stops and reports `HANDOFF: NOT DURABLE`. See [Migration](MIGRATION.md) for pre-0.9.0 records.

## Offline decisions

Run these commands from the project root. Pass the installed script path as `core`.

```sh
python3 "$core" next-action --task-type feature --mode quick --authority implement --edit-scope api
python3 "$core" next-action --task-dir .sdlc/changes/booking
```

The resolver prints a decision without writing files. Only the host supplies current authority. Save just `event` for evaluation. The requested, inferred and applied pairs contain task type and mode. For research only, pass `--authority research`.

Extended submission pins the artifact and `evidence/<stage>/`. Reopen the earliest changed or unpinned stage with `--status in_progress --bump-revision`, then submit and approve again. Hashes detect changes to trusted local records. The host authenticates the approver and independent Reviewer.

## Project quality

Review and commit [a project policy](../plugins/ai-sdlc/templates/python-sqlite/.ai-sdlc/quality.json) at `.ai-sdlc/quality.json`. Each required command is an argument array executed in the project root. Only run trusted policies. The booking pilot checks formatting, type annotations, imports, duplicate reservations and concurrent writes followed by reload.

```sh
out=.sdlc/changes/booking/evidence/implementation/quality
python3 "$core" quality-run --output "$out"
python3 "$core" quality-verify --output "$out"
```

Use a temporary directory outside the worktree for record-free runs. Keep logs free of secrets. In Extended, cite `Verification: evidence/implementation/quality/results.json`. A `NOT RUN: <reason>` line records a gap and never satisfies a required check. Recheck after source or policy changes.

For multiple repositories pass each approved absolute path to `state-init --edit-scope`. Use the task-home report above, then append `/<root-name>` to the quality output folder for each additional repository. Cite each report separately. Use unique root names and include all of them when capturing the review snapshot. Record the returned `Snapshot: <sha256>` in the review. Drift requires renewed verification and fresh review.

Without a policy, record the exact command, outcome and evidence location on consecutive lines. Group by `## <root-name>` for multiple repositories.

```text
Command: python3 -m unittest discover -s tests
Outcome: PASS
Evidence: evidence/implementation/tests.log
```

For a downstream Python project, pin both references to the same reviewed kit commit. The [reusable workflow](../.github/workflows/project-quality.yml) checks the caller’s project and uploads logs with the tested SHA. It rejects pull requests that change the policy. Manage policy updates separately.

```yaml
on: [pull_request]
permissions:
  contents: read
jobs:
  checks:
    uses: khanhtoanng/pirates-sdlc-plugins/.github/workflows/project-quality.yml@<full-sha>
    with:
      kit-ref: <full-sha>
```

Standard and Extended both check committed quality policies at review. For Standard keep reports in the same task-relative locations as Extended. Workspace commands are supplementary. Manual checks require nonempty, task-relative files inside `evidence/implementation/`. Keep every command, outcome and log unchanged through review. An unresolved NOT RUN blocks completion even if another command passed. Use STALE before replacing evidence. Reverify older unpinned records before relying on a historical pass.
