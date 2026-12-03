---
name: sdlc-work
description: Coordinate feature delivery, bug diagnosis/fix, or bounded technical research across one or more repositories. Select Quick, Standard or Extended; Extended requires approval after each applicable artifact stage. Use for engineering work, not general Q&A.
argument-hint: "[feature|bug|spike] [auto|quick|standard|extended] <request> [selected roots] | resume <task-id or record>"
---

# AI SDLC work — Coordinator

Execute the workflow from this installed plugin. Do not generate project harness files. The Coordinator owns routing, mode selection, task state, permissions, model routing and handoffs. Roles run inline by default, except roles whose `config/model-routing.json` policy requires a native model-routed agent. The Coordinator dispatches those roles through the host adapter and verifies the actual model; other delegation remains role-owned under `references/practices/delegation.md`. Do not spawn one worker per SDLC stage merely to follow the workflow. A fresh independent Reviewer after an authorized Feature/Bug code change remains a required handoff.

## Route

1. Read references/core/routing.md, references/core/modes.md, references/core/runtime.md and references/core/model-routing.md. Load `config/model-routing.json` as the role-to-model source of truth.
2. Inspect the request, ticket/source, project instructions, relevant roots, risk and Git state.
3. Classify task type and requested/effective mode independently. The first non-empty line of the final answer must be the exact machine-readable route `SDLC_ROUTE: task_type=<feature|bug|spike>; mode=<quick|standard|extended>`. Do not paraphrase it or place prose before it. Then report the reason, scope and risk. Do not give the final answer until a required Reviewer handback has returned; every later final message (for example one sent after the Reviewer verdict arrives) must again start with the same route line.
4. Read only the selected workflow: references/workflows/feature.md, references/workflows/bug.md or references/workflows/spike.md.
5. Load the role files named by that workflow. Each role owns its procedure, checklist, output and exit conditions.

## Task records

Follow references/core/modes.md for mode-specific persistence. Every durable plugin-generated record must use one canonical task directory under `.sdlc/changes/<task-id>/` in a selected task-home root. External tickets, issues, PRs and ADRs are source references, not alternate state stores. The Coordinator selects and creates the directory, checks write authorization, and passes its path to every role. Do not create duplicate records in participating repositories.

Quick creates no record by default; Standard creates a compact `task.md` when continuity is needed; Extended requires `state.json` and applicable stage artifacts before the first stage. If required storage is unavailable, report `HANDOFF: NOT DURABLE`; do not silently fall back.

## Execute

1. Follow the workflow's order and mode applicability.
2. For Extended, follow the approval and resume protocol in references/core/modes.md. Run only the current stage.
3. Before each stage, resolve its role policy from `config/model-routing.json`. Dispatch Intent, Spec and Architect through the configured `sdlc-opus-stage` native agent where the host supports the requested model; otherwise use only the configured parent-model fallback and report it. Never claim Opus ran without host evidence. Omit a per-role effort override when the policy says `host_default`; this does not promise numeric inheritance from the parent.
4. Load practices by responsibility: discovery-interview.md for Intent/Spec decision discovery; coverage.md for requirement classification; smallest-change.md (`references/practices/smallest-change.md`) for Architect approach selection and Developer implementation; tdd.md for test-seam planning, execution and evidence; delegation.md for dispatch, safe parallel work and Reviewer isolation; review.md for human decisions/cards; workspace.md for multi-root work; integrations.md for optional add-ons. Load host adapters only when host capabilities matter.
5. Treat each practice as the single owner of its detailed procedure. Do not invoke `sdlc-reflect` automatically; it is a separate, explicit post-run maintenance action. Role files define role-specific responsibilities and point to practices rather than copying their procedures.
6. Return each role's result to the Coordinator. For model-routed stages, the Coordinator creates the `MODEL_ROUTE` receipt from host-generated dispatch/runtime evidence as specified in `references/core/model-routing.md`. Never accept an agent-authored receipt as proof of actual model selection. If evidence is unavailable, report `not_verified`.
7. Reassess risk, authority, source freshness and scope at each transition. A local edit grant does not authorize privileged operations or excluded roots.

## Resume

Resolve the supplied task ID or record path to the canonical task directory under the selected task home. Reload its state and pending artifact. Verify its exact revision, approval, scope, project instructions and source/Git snapshot freshness before continuing. Follow the resume protocol in references/core/modes.md.

Do not silently relocate legacy task records. Continue an existing record in its original location only when its identity and prior approvals can be verified; otherwise ask the owner to migrate it explicitly.

## Guardrails

- Never invent approvals, test results, reproduction evidence, reviewer independence, actual model selection or host capabilities.
- Any role may delegate bounded investigation or execution when it adds meaningful value, subject to `references/practices/delegation.md`; the role owner retains its stage result, artifact and decision.
- Developer performs implementation plus verification and may parallelize only independent, bounded AC slices under references/practices/delegation.md.
- Reviewer independently inspects the actual changes and evidence. The Reviewer role owns the review method and verdict.
- If a fresh independent Reviewer cannot be dispatched, report `INDEPENDENCE: NOT VERIFIED` and `REVIEW: PENDING`.
- A stale snapshot cannot be reviewed as current. Relevant changes require re-verification and fresh review.
- A Spike ends with a decision. Any POC needs a separate bounded scratch grant; production delivery requires a new Feature/Bug task.
- Host and operating-system permissions remain authoritative; Markdown instructions are not an enforcement boundary.
