---
name: sdlc-reflect
description: Review evidence from a completed SDLC task and propose durable, scoped improvements. Use only when the user explicitly asks to reflect, learn from a run, or identify improvements from selected task evidence.
argument-hint: "[task-id or task-record path] [optional evidence paths]"
disable-model-invocation: true
---

# sdlc-reflect — Proposal-Only Post-Run Learning

**Purpose:** extract recurring, evidence-backed engineering improvements from completed task records without modifying any files.

## Steps

1. Read `../sdlc-work/references/practices/learning.md`.
2. Inspect only user-selected conversation/task evidence. When an authorized `.sdlc/changes/` directory is provided, run `python3 <plugin>/scripts/collect_lessons.py --root <root> --task-id <id>`, repeating the flag for selected tasks. Validate repeated symbols and failed checks against the actual cause. Never scan unrelated workspaces.
3. Return **Accepted** (evidence, scope, highest enforceable layer `L1_arch`–`L5_scoped_rule`, validation check, and optional `sdlc-correct` command), **Rejected**, and **Backlog**.

## Boundaries

- Strictly proposal-only: never edit files, alter model routing, install packages, or open PRs.
- Require $\ge 2$ independent task occurrences for recurrence, or 1 severe safety/auth/data-integrity failure.
