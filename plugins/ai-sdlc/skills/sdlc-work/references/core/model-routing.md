# Role-based model routing

This file defines how the Coordinator applies `config/model-routing.json`. The JSON file is the single source of truth for role assignments; this document owns resolution, host adaptation, fallback and evidence reporting.

## Default policy

| Role | Canonical model | Effort policy | Dispatch |
|---|---|---|---|
| Intent | Claude Opus 5.5 (`claude-opus-5-5`) | host default | Native role agent |
| Spec | Claude Opus 5.5 (`claude-opus-5-5`) | host default | Native role agent |
| Architect (Feature plan and Bug diagnosis/plan) | Claude Opus 5.5 (`claude-opus-5-5`) | host default | Native role agent |
| All other roles | Parent/session model | host default | Inline by default |

The word **Plan** refers to the Architect role; it is not a separate role. Unlisted roles use the defaults in `config/model-routing.json`. The model assignments do not change stage order, role ownership, approval requirements, or edit authority.

## Resolution procedure

For each applicable stage:

1. Read `config/model-routing.json` and resolve the exact role key. Do not infer a model from the task type, role name, or another role's setting.
2. Resolve the canonical model through the selected host adapter. If `dispatch: native_agent`, invoke the configured agent (`sdlc-opus-stage`) only when the host exposes a supported mapping.
3. Give the role agent the exact role instruction path, task type/mode, request, accepted upstream artifacts, source references, relevant roots and snapshot, allowed write paths, canonical task directory, and stage exit conditions. The agent must not rely on hidden parent-chat context.
4. Verify the effective model using host-generated dispatch/runtime evidence. Agent frontmatter, requested tool arguments, coordinator prose, and a role agent's self-report are not evidence that a model actually ran.
5. If native dispatch is unavailable and `fallback: inherit_parent` applies, run the role inline on the parent/session model and record the fallback. If execution cannot be confirmed, report `not_verified`; do not guess.
6. Return the role result to the Coordinator. The Coordinator validates it and owns all state transitions and human approvals.

The role agent is a stage executor, not a second Coordinator. It cannot reclassify the task, change accepted scope/ACs, approve its own artifact, grant permissions, dispatch the next SDLC stage, implement source code during Intent/Spec/Architect, or bypass an Extended checkpoint. The stage agent must not author or self-certify the `MODEL_ROUTE` receipt.

## Effort semantics

`effort_policy: host_default` means **omit any per-role effort/reasoning override**. It does not mean that a subagent inherits the parent's numeric effort. Each host resolves the omitted value according to its own session settings, subagent settings, and selected model defaults.

When the host exposes the effective effort, record it. Otherwise use `unknown`; do not infer a numeric value from the parent model or the model name. A host model identifier that encodes an effort level must be recorded as that actual level, not as inherited.

## Host adapters

| Host | Requested model mapping | Effort behavior | Verification / fallback |
|---|---|---|---|
| Claude Code | `claude-opus-5-5` in the native `sdlc-opus-stage` agent profile | Omit the per-agent override; host default applies | Require host-generated dispatch/runtime evidence. If unavailable, report `not_verified`. |
| Cursor | Discover the exact Opus 5.5 identifier exposed to the active Task/subagent tool; never invent a slug | Omit a separate override. A model slug that encodes effort determines the actual effort | Treat support as unverified until a real dispatch smoke test proves the selected model. Agent discovery or frontmatter alone is insufficient. |
| GitHub Copilot | `claude-opus-5.5` in the Copilot custom-agent profile | Omit reasoning-level fields; host default applies | Availability is plan/organization dependent. Require host trace evidence; otherwise report fallback or `not_verified`. |
| Codex | No Anthropic Opus mapping is declared | Omit model-specific effort | Use the parent model under the configured fallback and report it; do not claim Opus 5.5. |

Host capabilities and model availability can change. Adapter documentation and real traces take precedence over assumed capability. The matrix is policy, not proof that a user's account can access a model.

## Coordinator route receipt

The **Coordinator**, not the stage agent, writes one machine-readable receipt after dispatch:

```text
MODEL_ROUTE: role=<intent|spec|architect>; requested_model=claude-opus-5-5; actual_model=<host-reported-model|unknown>; effort_policy=host_default; actual_effort=<host-reported-value|unknown>; status=<applied|fallback|not_verified>; evidence_ref=<host-trace-event-or-metadata-reference|unavailable>
```

- `applied`: host-generated evidence identifies the actual model and it matches the requested model.
- `fallback`: host evidence confirms the role ran on the configured parent/session-model fallback.
- `not_verified`: the dispatch or actual model cannot be established from host-generated evidence. This is not a pass.
- `evidence_ref` identifies the event, task record, or native runtime metadata used for the claim. Use `unavailable` when no such evidence exists.
- `actual_effort` is the host-reported value or `unknown`. The effort policy alone does not establish actual effort.
- A requested model, agent profile, or agent-authored statement cannot produce an `applied` status.

## Configuration changes

Change role assignments only in `plugins/ai-sdlc/config/model-routing.json`. Keep host-specific model identifiers in `host_adapters`; do not copy model IDs into role procedures. Validate configuration and agent-profile consistency with `python3 tests/test_model_routing.py`. Model routing is an optimization/quality policy, not a security boundary or substitute for independent review.
