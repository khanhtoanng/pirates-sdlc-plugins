---
name: sdlc-reflect
description: Review evidence from a completed SDLC task and propose durable, scoped improvements. Use only when the user explicitly asks to reflect, learn from a run, or identify improvements from selected task evidence.
argument-hint: "[task-id or task-record path] [optional evidence paths]"
disable-model-invocation: true
---

# SDLC Reflect — opt-in post-run learning

Use only after an explicit user request. Read `../sdlc-work/references/practices/learning.md` before analyzing evidence.

## Procedure

1. Identify the completed task/run the user selected. Use its task record, report, trace, review findings, test output and corrections only when available and authorized. When an authorized local `.sdlc/changes/` directory is supplied, you may run `scripts/collect_lessons.py --root <task-home-root>` for deterministic recurrence counts across local task records.
2. If no task ID, record or evidence was supplied, use only current conversation evidence and state the limitation. Do not search other projects, unrelated workspaces or host transcript directories.
3. Extract observable failures, user corrections, successful patterns and verification gaps. Link each candidate to concrete evidence; distinguish inspected evidence from inference.
4. Apply the shared durability, scope, recurrence and fix-layer rules. Recurrence requires two independently evidenced occurrences. Escalate one severe safety/authorization/data-integrity/approval failure for immediate investigation.
5. Return **Accepted**, **Rejected** and **Backlog**. For every Accepted item, name its scope, proposed target/change, strongest practical enforcement layer (`L1_arch` to `L5_scoped_rule`), validation that would catch the observed failure, and a pasteable `sdlc-correct` command if the owner wants to codify and verify it.
6. Stop after the proposal. Do not edit files, create task records, change role instructions or model routing, run optimization experiments, open PRs or promote changes.

## Constraints

- Do not capture hidden reasoning, credentials, secrets or unrelated personal data.
- Do not invent missing logs, prior occurrences, actual model identity, usage, cost or evaluation results.
- Reflection is not automatic and does not create persistent memory. The user decides whether a proposal becomes a separate implementation task.
