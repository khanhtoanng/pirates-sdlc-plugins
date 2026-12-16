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

1. Run `next-action` with the explicit `--task-type` and `--mode`, or `--task-dir` for an Extended resume. Supply current `--authority` and `--edit-scope` separately. Only the host or owner grants edits.
2. For ambiguity, use [routing](references/core/routing.md) and [modes](references/core/modes.md). Pass suggestions as `--inferred-type` and `--inferred-mode`. Split mixed work, clarify missing business rules and rerun with `--risk` for new high risk.
3. Follow [runtime](references/core/runtime.md) and the returned action. Use the applied route for `route-header` on line 1. Only the returned `event` belongs in routing evaluations.

On resume, if the saved state has `greenfield: true`, apply the [greenfield procedure](references/core/greenfield.md) throughout. Preserve any pending human checkpoint.

## 2. Run the roles

- Load only the current role file from `references/roles/` and the practices it names.
- Intent, Spec and Architect run in the `sdlc-opus-stage` agent. Pass it the path of its role file. Look up the model with `sdlc_core.py model-route --policy <plugin>/config/model-routing.json --subject <role> --host <claude|cursor>`.
- Developer runs inline. Reviewer runs in the `sdlc-reviewer` agent.
- Delegate any other work only as `references/practices/delegation.md` allows.

## 3. Review gate (every Feature or Bug code change)

1. `sdlc_core.py snapshot-capture --root <each changed root> --output <tmp>/review-packet.json` prints a SHA-256.
2. Dispatch `sdlc-reviewer` with paths, not pasted text: the role file `references/roles/reviewer.md`, the review packet, the accepted ACs or bug contract, the plan, and Developer's evidence. Add the SHA-256 and `INDEPENDENCE` taken from host dispatch evidence (`NOT VERIFIED` if there is none).
3. After handback, run `lint-artifact --kind review --path <handback>` and `snapshot-verify --root <...> --sha256 <digest>`. Require verified independence and one AI PASS. Re-verify and review any drift.

## 4. Task records

Keep Quick in chat and Standard’s `task.md` optional. For Extended, follow the [approval loop](references/core/modes.md). Never edit `state.json` by hand.

## Never

- Claim approvals, test results, reproduction, model selection or reviewer independence you did not observe.
- Treat plan approval as permission to edit, commit, push, merge, install or deploy.
