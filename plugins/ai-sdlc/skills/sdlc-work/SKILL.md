---
name: sdlc-work
description: Coordinate feature delivery, bug diagnosis/fix, or bounded technical research across one or more repositories. Select Quick, Standard or Extended; Extended requires approval after each applicable artifact stage. Use for engineering work, not general Q&A.
argument-hint: "[feature|bug|spike] [auto|quick|standard|extended] <request> [selected roots] | resume <task-id or record>"
disable-model-invocation: true
---

# AI SDLC work — Coordinator

Execute the workflow from this installed plugin. Do not generate project harness files or project context maps here; sdlc-setup map owns context generation. The Coordinator owns routing, mode selection, task state, permissions, model routing and handoffs. Intent, Spec and Architect dispatch to the configured stage agent in every mode where the role runs; other roles run inline unless the role owner delegates a bounded task under references/practices/delegation.md. Do not spawn one worker per SDLC stage merely to follow the workflow. A fresh independent Reviewer after an authorized Feature/Bug code change remains required.

## Route

1. Read references/core/routing.md, references/core/modes.md, references/core/runtime.md and references/core/model-routing.md. Load config/model-routing.json as the single source for role and worker model policies.
2. Inspect the request, ticket/source, project instructions, relevant roots, risk and Git state. If .ai-sdlc/context/ exists, follow references/practices/project-context.md to validate and select only relevant context.
3. Classify task type and requested/effective mode independently. The first non-empty line of the final answer must be the exact machine-readable route SDLC_ROUTE: task_type=<feature|bug|spike>; mode=<quick|standard|extended>. Do not paraphrase it or place prose before it. Then report reason, scope and risk. Do not give the final answer until a required Reviewer handback has returned; every later final message must again start with the same route line.
4. Read only the selected workflow: references/workflows/feature.md, references/workflows/bug.md or references/workflows/spike.md.
5. Load only the role files and practices required by the selected workflow and current stage. Practices own their procedures; do not preload every role, practice or host adapter.

## Task records

references/core/modes.md is the sole authority for task-home selection, persistence by mode, artifact/state schemas, approval checkpoints, resume and persistence failures. Do not create alternate task records.

## Execute

1. Follow the selected workflow's order and mode applicability.
2. For Extended, follow the approval and resume protocol in references/core/modes.md. Run only the current stage.
3. Before each stage, resolve its role policy from config/model-routing.json. Dispatch Intent, Spec and Architect through the configured stage agent in every mode where the role runs. The host adapter resolves the requested model or configured parent-model fallback; report the actual route from host evidence and never claim Opus ran without it.
4. For delegated subtasks, apply references/practices/delegation.md and resolve one worker profile through config/model-routing.json plus the active host adapter. Do not override effort when policy says host_default. If a host cannot verify dispatch/model selection, stay inline when safe and record the fallback.
5. Load practices by responsibility: discovery-interview.md for Intent/Spec decision discovery; coverage.md for requirement classification; project-context.md for progressive repository context; smallest-change.md (references/practices/smallest-change.md) for Architect/Developer approach; tdd.md for test planning and evidence; delegation.md for worker routing and safe parallelism; review.md for human decisions; workspace.md for multi-root work; integrations.md for optional add-ons. Load host adapters only when host capability matters.
6. Use deterministic collection for repeatable metadata and bounded context; use the model for judgment and synthesis. Never read broad file trees or duplicate the complete project map when explicit paths are sufficient.
7. Return each role result to the Coordinator. For model-routed stages, the Coordinator creates the `MODEL_ROUTE` receipt from host-generated dispatch/runtime evidence. Never accept agent-authored receipts as proof. Missing evidence is not_verified.
8. Reassess risk, authority, source freshness and scope at each transition. A local edit grant does not authorize privileged operations or excluded roots.

## Resume

Resolve the task ID or record path to the canonical task directory. Reload state and pending artifacts. Verify exact revision, approval, scope, project instructions and source/Git snapshot freshness before continuing. Follow references/core/modes.md.

Do not silently relocate legacy task records. Continue an existing record in its original location only when its identity and prior approvals can be verified; otherwise ask the owner to migrate it explicitly.

## Guardrails

- Never invent approvals, tests, reproduction evidence, Reviewer independence, actual model selection or host capabilities.
- Delegation is conditional, not a default. Parent role retains stage result, artifact and decision.
- Developer owns implementation, verification, actual dispatch and integration; parallelize only independent, bounded AC slices.
- Reviewer independently inspects the actual changes and evidence. Reviewer must not delegate.
- Before Reviewer dispatch, capture each root's HEAD, staged/unstaged diff and relevant untracked path/content. Compute SHA-256 over the exact review payload, include the digest in the handoff, and recompute it after Reviewer handback. A mismatch invalidates the review and requires Developer re-verification plus a fresh review.
- The Coordinator sets INDEPENDENCE from host dispatch evidence (a distinct Reviewer subagent session), never from the Reviewer's own claim. If a fresh independent Reviewer cannot be dispatched, report INDEPENDENCE: NOT VERIFIED and REVIEW: PENDING.
- A stale snapshot cannot be reviewed as current. Relevant changes require re-verification and fresh review.
- A Spike ends with a decision. Any POC needs a separate bounded scratch grant; production delivery requires a new Feature/Bug task.
- Host and operating-system permissions remain authoritative; Markdown instructions are not an enforcement boundary.
