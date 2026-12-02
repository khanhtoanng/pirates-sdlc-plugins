# Model routing

The plugin uses role-based model selection rather than one model for every SDLC stage. The installed policy lives in [model-routing.json](../plugins/ai-sdlc/config/model-routing.json); the normative runtime procedure is [model-routing.md](../plugins/ai-sdlc/skills/sdlc-work/references/core/model-routing.md).

## Default role assignments

| Role | Model | Effort policy |
|---|---|---|
| Intent | Claude Opus 5.5 | Host default |
| Spec | Claude Opus 5.5 | Host default |
| Architect / Plan | Claude Opus 5.5 | Host default |
| Developer, Reviewer, Researcher and other roles | Parent/session model | Host default |

The Plan stage is the Architect role. It is not a separate role or a separate model assignment.

## Effort policy

`host_default` means the adapter omits a per-role effort/reasoning override. It does **not** guarantee that a subagent inherits the parent's numeric effort. The host resolves the effective effort from its own session/subagent settings and model defaults. Record the actual value only when host metadata exposes it; otherwise record `unknown`.

## Host support

- Claude Code uses the `sdlc-opus-stage` agent profile with the canonical model ID `claude-opus-5-5`. Confirm dispatch in host-generated runtime evidence.
- Cursor must resolve Opus 5.5 against model IDs exposed to the active Task tool. Treat routing as unverified until a real dispatch smoke test confirms the selected model. Do not infer support from agent discovery or frontmatter.
- GitHub Copilot uses the Copilot-native `sdlc-opus-stage` profile and model ID `claude-opus-5.5`. Access depends on the user's plan and organization policy; require trace evidence.
- Codex has no Opus mapping in this default configuration. The Coordinator uses the parent-model fallback and reports it.

Host support and model availability can change. A requested model or profile is not proof that it was selected.

## Route evidence

The Coordinator writes the `MODEL_ROUTE` receipt after inspecting host-generated dispatch/runtime evidence. The stage agent must not author or self-certify it. A route is `applied` only when evidence identifies the actual requested model. Use `fallback` only when the host confirms the parent model ran; otherwise use `not_verified`.

The receipt includes the requested and actual model, effort policy, actual effort when available, status, and a host trace/metadata reference. Missing evidence is not a pass.

## Change the defaults

Edit the `roles` map in `plugins/ai-sdlc/config/model-routing.json` to change role assignments. Keep canonical model names independent from provider-specific host IDs in `host_adapters`. Set `effort_policy: host_default` to omit per-role effort overrides.

Run:

```bash
python3 tests/test_model_routing.py
python3 tests/validate.py
```
