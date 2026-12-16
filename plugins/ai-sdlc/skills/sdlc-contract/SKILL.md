---
name: sdlc-contract
description: Turn a greenfield approved Spec into an executable architecture plan with interface examples, data invariants and test coverage for every acceptance criterion.
argument-hint: "<task-id> [technical constraints]"
disable-model-invocation: true
---

# Plan a testable first delivery

Act as the [Coordinator](../sdlc-work/SKILL.md). Follow the [greenfield procedure](../sdlc-work/references/core/greenfield.md). Require approved Intent and Spec. Work on Plan only.

1. Read the approved criteria, applicable interaction evidence, platform constraints and repository conventions. Route to Architect. Select the smallest deployable design that can satisfy the outcome. Document a consequential trade-off and the condition for revisiting it. Do not assume a web client, database or separate service.
2. For each external boundary map AC IDs to operation or command, inputs, output, example success and failure, ownership, validation and recovery. Address authorization, sensitive data, retries and concurrent writes where relevant. Return new product rules to Spec.
3. With record permission, the Coordinator saves interface drafts in `evidence/plan/`. For HTTP use OpenAPI with unique operation IDs and representative examples. For an embedded library show the public function and error contract. Run available format checks or record `NOT RUN` and the specific missing evidence. Do not install tools.
4. Ask Architect for one Markdown table each under `## Implementation tasks` and `## Verification`, both covering every accepted AC ID. Specify exact paths and owners for scaffold, shared files, contract copy, source and tests. Sequence shared writes first. Plan real integration and a failure case, an observable health check and recovery for stateful changes.
5. For new files, save `evidence/plan/scaffold.json` with entries like `[{"path":"app.py"}]`. If the owner selects Python/SQLite bookings, use `template-manifest --template python-sqlite` output instead. List every `CREATE <path>` in the task table.
6. Submit Plan alone. When a scaffold is approved, offer `sdlc-scaffold <task-id> preview`. After approval hand off to `sdlc-work resume <task-id>` for scoped Developer work and independent review. Name missing permissions separately.
