# Model routing

The plugin uses role-based model selection rather than one model for every SDLC stage. The installed policy lives in [model-routing.json](../plugins/ai-sdlc/config/model-routing.json); the normative runtime procedure is [model-routing.md](../plugins/ai-sdlc/skills/sdlc-work/references/core/model-routing.md).

## Default role assignments

| Role | Model | Effort |
|---|---|---|
| Intent | Claude Opus 5.5 | Inherit (no per-role override) |
| Spec | Claude Opus 5.5 | Inherit (no per-role override) |
| Architect / Plan | Claude Opus 5.5 | Inherit (no per-role override) |
| Developer, Reviewer, Researcher and other roles | Parent/session model | Inherit |

The Plan stage is the Architect role. It is not a separate role or a separate model assignment.

## What "inherit effort" means

The configuration deliberately omits a fixed reasoning effort. It does not force `high` or `xhigh`. Each host resolves the effort according to its own model/session settings.

This does not guarantee that a subagent on Opus receives the same numeric effort as a parent running Sonnet or another model. For example, current Claude Code documentation states that a subagent on another model does not inherit the parent's selected effort; it uses the subagent-effort setting or the selected model's default. If the host cannot expose the effective value, the run records `unknown` rather than guessing.

## Host support

- Claude Code uses the `sdlc-opus-stage` agent profile with the canonical model ID `claude-opus-5-5`.
- Cursor must resolve Opus 5.5 using a model identifier actually exposed to its active Task tool. Model-frontmatter support must be verified in the real session; if the selected model is not observable or honored, record a fallback/not-verified route.
- GitHub Copilot uses the Copilot-native agent profile and the model ID `claude-opus-5.5`. Access depends on the user's plan and organization policy.
- Codex does not have an Opus mapping in this default configuration. The Coordinator uses the parent-model fallback and must report that fallback.

See each [host adapter](../plugins/ai-sdlc/skills/sdlc-work/references/hosts/) for host details.

## Change the defaults

Edit only the `roles` map in `plugins/ai-sdlc/config/model-routing.json` to change role assignments. Keep canonical model names independent from provider-specific host IDs in `host_adapters`. Do not add a reasoning-level suffix when the role's effort policy is `inherit`.

Run:

```bash
python3 tests/test_model_routing.py
python3 tests/validate.py
```

A route is not considered applied merely because the configuration requested a model. Inspect the host dispatch evidence and require a `MODEL_ROUTE` record containing the requested model, actual model, effort policy, actual effort (or `unknown`) and status.
