# Role and worker model routing

This procedure resolves the central `config/model-routing.json` policy. Role routing and worker profiles are separate: roles own SDLC stages; worker profiles describe bounded subtasks.

## Policy ownership

- `roles` owns stage-role model assignments. Intent, Spec and Architect remain on the configured Opus route.
- `worker_profiles` owns logical subtask profiles. Profiles do not create SDLC stages or grant authority.
- `host_adapters` maps canonical models and worker profiles to host model IDs and declares how actual selection is verified.
- Do not copy model IDs into role or practice instructions.

## Resolve a worker

Before native subagent dispatch:

1. Choose one profile from the task's purpose: `explorer` for read-only code discovery, `researcher` for bounded evidence/alternatives, `implementer` for an approved file-bounded code slice, or `verifier` for a narrow check.
2. Read the profile's canonical model and resolve it through the active host adapter's `worker_profiles` mapping.
3. Dispatch only when the host exposes native subagent support and the mapped model is selectable. Omit per-worker effort when `effort_policy: host_default`.
4. Verify the actual model and dispatch from host-generated evidence. A profile name, requested model, agent's self-report or worker self-report is not proof.
5. If model selection or native dispatch is unavailable, use the configured parent-model inline fallback only when the work is still safe inline. Record the fallback; otherwise report `not_verified` and do not claim a worker ran.

A worker profile is a model preference, not an isolation or permission boundary. The parent role supplies the exact task contract and remains accountable for the result.

## Effort semantics

`host_default` means omit a per-role or per-worker effort override. It does not promise numeric inheritance from the parent. Record actual effort only when the host exposes it; otherwise use `unknown`.

## Coordinator route receipt

For stage roles, the Coordinator writes:

```text
MODEL_ROUTE: role=<intent|spec|architect>; requested_model=<canonical-id>; actual_model=<host-reported-model|unknown>; effort_policy=host_default; actual_effort=<host-reported-value|unknown>; status=<applied|fallback|not_verified>; evidence_ref=<host-event-or-metadata-reference|unavailable>
```

For delegated work, record the worker profile, requested/actual model, dispatch status and evidence in the parent role's existing handoff. Do not create a second task-state store.

- `applied`: host evidence confirms the requested model actually ran.
- `fallback`: host evidence confirms the configured parent-session fallback ran inline.
- `not_verified`: dispatch/model identity cannot be established. This is not a pass.

The stage agent and worker must not author or self-certify route receipts.

## Host constraints

The mapping is a request, not proof that a user's account can access a model. Cursor mappings marked `discover` require live discovery and smoke evidence. Unsupported mappings (for example Codex in the current policy) must stay inline rather than silently substituting a model.

## Validation

Run `python3 tests/test_model_routing.py` and `python3 tests/validate.py`. Routing changes must preserve stage order, approval gates, write authority and independent Reviewer requirements.
