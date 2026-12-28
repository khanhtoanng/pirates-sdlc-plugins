# Practice: Evidence-Scoped Learning & Guardrails

**Purpose:** convert recurring evidenced mistakes into zero-token executable guardrails instead of bloating root prompt files.

## Selection & Scope

- Inspect only user-authorized task records (`scripts/collect_lessons.py`) and current session evidence; never scan unrelated workspaces.
- Promote a lesson only on $\ge 2$ independent task occurrences, or 1 severe safety, authorization, or data-integrity failure.

## Enforcement Ladder (Highest First)

1. **`L1_arch`:** module/API shape making the invalid state unreachable.
2. **`L2_types`:** type signatures, schemas, or config validators rejecting invalid inputs.
3. **`L3_lint`:** static/AST check wired into CI emitting `ERROR [<rule-id>]: <violation>. Fix: <exact replacement>.`
4. **`L4_test`:** deterministic regression or contract test.
5. **`L5_scoped_rule`:** owner-approved last resort using path-scoped rules (`.cursor/rules/<slug>.mdc` with `alwaysApply: false`; `.claude/rules/<slug>.md` with `paths`)—never append prose to root `AGENTS.md` or `CLAUDE.md`.
