# Model routing

This page explains how model routing is governed; it deliberately does not maintain a second copy of the routing table.

## Sources of truth

- `plugins/ai-sdlc/config/model-routing.json` owns stage-role assignments, reusable worker profiles, canonical model names, host-specific identifiers, dispatch strategy, effort policy and fallback.
- `plugins/ai-sdlc/skills/sdlc-work/references/core/model-routing.md` owns the Coordinator's resolution procedure, evidence requirements and route receipt.
- `plugins/ai-sdlc/skills/sdlc-work/references/hosts/` owns broader host capability and invocation constraints.

The Plan stage is owned by the Architect role; it is not a separate role key. Worker profiles (`explorer`, `researcher`, `implementer`, `verifier`) are for bounded subtasks, not SDLC stages. Inspect the JSON policy for current assignments instead of relying on a copied documentation table.

## Evidence

A requested model or agent profile is not proof that the model ran. The Coordinator records the actual model and effort only from host-generated dispatch/runtime evidence. Missing evidence must remain `not_verified`; do not infer the selected model or numeric effort.

## Change the defaults

Edit the appropriate `roles`, `worker_profiles` or `host_adapters` entry in `plugins/ai-sdlc/config/model-routing.json`. Keep provider-specific IDs in the host adapter configuration, not in role procedures or this guide. If a host cannot verify the mapped worker model, use the configured inline fallback when safe; do not claim a native dispatch.

Validate with:

```bash
python3 tests/test_model_routing.py
python3 tests/validate.py
```
