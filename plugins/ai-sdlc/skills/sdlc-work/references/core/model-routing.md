# Role-based model routing

This file defines how the Coordinator applies `config/model-routing.json`. The JSON file is the single source of truth for role assignments; this document owns resolution, host adaptation, fallback and reporting.

## Default policy

| Role | Canonical model | Effort policy | Dispatch |
|---|---|---|---|
| Intent | Claude Opus 5.5 (`claude-opus-5-5`) | inherit | Native role agent |
| Spec | Claude Opus 5.5 (`claude-opus-5-5`) | inherit | Native role agent |
| Architect (Feature plan and Bug diagnosis/plan) | Claude Opus 5.5 (`claude-opus-5-5`) | inherit | Native role agent |
| All other roles | Parent/session model | inherit | Inline by default |

The word **Plan** refers to the Architect role; it is not a separate role. Unlisted roles use the defaults in `config/model-routing.json`. The model assignments do not change stage order, role ownership, approval requirements, or edit authority.

## Resolution procedure

For each applicable stage:

1. Read `config/model-routing.json` and resolve the exact role key. Do not infer a model from the task type, role name, or another role's setting.
2. If the role specifies `dispatch: native_agent`, invoke the configured agent (`sdlc-opus-stage`) using the host adapter. The Coordinator remains responsible for the workflow, approvals, canonical state, task directory and handoff.
3. Give the role agent the exact role instruction path, task type/mode, request, accepted upstream artifacts, source references, relevant roots and snapshot, allowed write paths, canonical task directory, and stage exit conditions. The agent must not rely on hidden parent-chat context.
4. Verify the model actually selected from host-visible dispatch evidence. A profile's requested model is not proof that the host honored it.
5. If the requested model cannot be selected, use only the configured `inherit_parent` fallback. Report the fallback; never silently claim that Opus ran. Do not substitute an unconfigured model.
6. Return the role result to the Coordinator. The Coordinator validates it and owns all state transitions and human approvals.

The role agent is a stage executor, not a second Coordinator. It cannot reclassify the task, change accepted scope/ACs, approve its own artifact, grant permissions, dispatch the next SDLC stage, implement source code during Intent/Spec/Architect, or bypass an Extended checkpoint.

## Effort semantics

`effort: inherit` means **do not set a per-role effort override**. The adapter must omit the host's effort/reasoning parameter rather than writing a fixed value such as `high` or `xhigh`.

This is intentionally not a promise that every host copies the parent's numeric effort to a different model. Hosts resolve omitted effort differently. In Claude Code, when a subagent uses a different model, the parent session's effort does not automatically apply; the host uses its subagent-effort setting or the selected model's default. Claude Opus 5.5 currently has its own default effort unless a supported setting overrides it. Therefore, report the actual effort only when the host exposes it; otherwise report `host_default` or `unknown`, never a guessed inherited value.

## Host adapters

| Host | Requested model mapping | Effort behavior | Verification / fallback |
|---|---|---|---|
| Claude Code | `claude-opus-5-5` in the native `sdlc-opus-stage` agent profile | Omit `effort`; use host resolution | Verify the dispatched agent's model in the session/task trace. If unavailable, fall back to parent model and report it. |
| Cursor | Resolve the canonical Opus 5.5 request against the models exposed to the active Task/subagent tool; do not invent a slug | Omit a separate effort override. If the host requires an effort-bearing model slug, record that host-defined effort; it is not inherited | Verify the actual subagent model from the dispatch trace. A frontmatter declaration alone is insufficient. Fall back visibly when the runtime does not honor it. |
| GitHub Copilot | `claude-opus-5.5` in the Copilot custom-agent profile | Omit reasoning-level fields; allow host resolution | Verify the model in the CLI/VS Code agent trace. Model availability is plan/policy dependent; report an inherited-session fallback if unavailable. |
| Codex | No built-in Anthropic Opus mapping is declared | Omit model-specific effort | Use the parent model and report `fallback`; do not claim Opus 5.5. |

Host capabilities and model availability can change. The adapter docs and real traces take precedence over an assumed capability. Do not treat the matrix as proof that a given user's account can access the requested model.

## Route evidence

After each model-routed role, report one machine-readable line:

```text
MODEL_ROUTE: role=<intent|spec|architect>; requested_model=claude-opus-5-5; actual_model=<host-reported-model|unknown>; effort_policy=inherit; actual_effort=<host-reported-value|host_default|unknown>; status=<applied|fallback|not_verified>
```

- `applied`: host evidence confirms the requested Opus 5.5 model.
- `fallback`: the role ran on the configured parent-model fallback.
- `not_verified`: model or effort evidence is unavailable; do not claim successful routing.
- A role result without this line is incomplete for model-routing observability. Missing evidence is not a pass.

## Configuration changes

Change role assignments only in `plugins/ai-sdlc/config/model-routing.json`. Keep host-specific model identifiers in `host_adapters`; do not copy model IDs into role procedures. Validate configuration and agent-profile consistency with `python3 tests/test_model_routing.py`. Model routing is an optimization/quality policy, not a security boundary or substitute for independent review.
