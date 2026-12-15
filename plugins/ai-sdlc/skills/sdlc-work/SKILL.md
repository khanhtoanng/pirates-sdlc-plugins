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

1. Read `references/core/routing.md` (pick the task type) and `references/core/runtime.md` (authority and evidence rules).
2. Read `references/core/modes.md` to pick the mode. It is required for `extended` and `resume`.
3. Line 1 of every final answer is the exact output of `sdlc_core.py route-header --task-type <type> --mode <mode>`. No text before it.

On resume, if the saved state has `greenfield: true`, apply the [greenfield procedure](references/core/greenfield.md) throughout. Preserve any pending human checkpoint.

## 2. Run the roles

- Load only the current role file from `references/roles/` and the practices it names.
- Intent, Spec and Architect run in the `sdlc-opus-stage` agent. Pass it the path of its role file. Look up the model with `sdlc_core.py model-route --policy <plugin>/config/model-routing.json --subject <role> --host <claude|cursor>`.
- Developer runs inline. Reviewer runs in the `sdlc-reviewer` agent.
- Delegate any other work only as `references/practices/delegation.md` allows.

## 3. Review gate (every Feature or Bug code change)

1. `sdlc_core.py snapshot-capture --root <each changed root> --output <tmp>/review-packet.json` prints a SHA-256.
2. Dispatch `sdlc-reviewer` with paths, not pasted text: the role file `references/roles/reviewer.md`, the review packet, the accepted ACs or bug contract, the plan, and Developer's evidence. Add the SHA-256 and `INDEPENDENCE` taken from host dispatch evidence (`NOT VERIFIED` if there is none).
3. After handback run `sdlc_core.py snapshot-verify --root <...> --sha256 <digest>`. Any drift voids the review: re-verify and review again.

## 4. Task records

For Extended, or when the user asks for a record, use `state-init`, `state-transition`, `state-validate` and `lint-artifact`. Never edit `state.json` by hand.

## Never

- Claim approvals, test results, reproduction, model selection or reviewer independence you did not observe.
- Treat plan approval as permission to edit, commit, push, merge, install or deploy.
