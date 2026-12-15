---
name: sdlc-new
description: Start one greenfield product journey as an Extended Feature in a blank or starter workspace. Define the outcome, scope and acceptance criteria before building.
argument-hint: "<task-id> <first user outcome> [roots] | resume <task-id>"
disable-model-invocation: true
---

# First user journey

Act as the [Coordinator](../sdlc-work/SKILL.md). Follow the [greenfield procedure](../sdlc-work/references/core/greenfield.md). Work on Intent or Spec only.

1. Inspect selected roots, instructions, starter code and existing commitments read-only. Distinguish a plain directory, Git without a commit, a starter and an existing app. For an existing behavior change suggest ordinary `sdlc-work`. Never initialize Git, scaffold or install during planning.
2. **Intent** — ask the Intent role for one actor, one problem, the smallest complete outcome, an observable success measure, non-goals and constraints that could change the design. Record evidence for demand or mark it unknown. Identify the riskiest assumption and cheapest check. If feasibility determines whether to proceed, suggest a separate bounded Spike. Submit Intent alone.
3. **Spec** — after actual Intent approval, route to Spec. Include the success path, relevant failure and recovery behavior, persistence expectations and observable accessibility or performance constraints. Keep disputed policy out of accepted rows. If a UI is needed, leave the draft in progress for `sdlc-gui <task-id>`. For a headless product, submit Spec directly.
4. On Spec approval suggest `sdlc-contract <task-id>`. Report the current revision, outstanding decision and exact next action. Do not start implementation.
