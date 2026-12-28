---
name: sdlc-work
description: Coordinate feature delivery, bug diagnosis/fix, or bounded technical research across one or more repositories. Select Quick, Standard or Extended; Extended requires approval after each applicable artifact stage. Use for engineering work, not general Q&A.
argument-hint: "[feature|bug|spike] [auto|quick|standard|extended] <request> [selected roots] | resume <task-id or record>"
disable-model-invocation: true
---

# sdlc-work — Coordinator

**Purpose:** take one engineering request, run the right roles in order, and return verified results. You own routing, mode, permissions, task state and human handoffs.

`<plugin>` below means the plugin root (two folders above this file). Run its scripts with `python3 <plugin>/scripts/sdlc_core.py <command>`.

## 1. Route

1. Outside Extended, pass `--stage` for the earliest unsettled decision. Skip settled planning and use `implementation` for a clear scoped edit. Run `next-action` with the explicit `--task-type` and `--mode`, or `--task-dir` for an Extended resume. Supply current `--authority` and `--edit-scope` separately. Only the host or owner grants edits.
2. For ambiguity, use [routing](references/routing.md) and [modes](references/modes.md). Pass suggestions as `--inferred-type` and `--inferred-mode`. Split mixed work, clarify missing business rules and rerun with `--risk` for new high risk.
3. Follow [runtime](references/rules.md) and the returned action. Use the applied route for `route-header` on line 1. Only the returned `event` belongs in routing evaluations.

On resume, if the saved state has `greenfield: true`, apply the [greenfield procedure](../sdlc-greenfield/references/procedure.md) throughout. Preserve any pending human checkpoint.

## Run

Links are relative to this skill folder. Read live instructions, callers and tests, using graphify where installed. Apply [rules](references/rules.md) and the returned role in references/roles/. Choose the [Quick](references/quick.md), [Standard](references/standard.md) or [Extended](references/extended.md) loop. Resume Standard with next-action --task-file and Extended with --task-dir. Supply current grants on every turn.
