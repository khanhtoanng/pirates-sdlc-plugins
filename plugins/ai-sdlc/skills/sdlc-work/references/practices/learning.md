# Evidence-scoped learning and improvement proposals

This practice is used by the explicit `sdlc-reflect` maintenance skill. It is not an SDLC role, does not run automatically and does not modify the plugin.

## Evidence boundary

- Review only evidence explicitly available in the current conversation and the selected task record, run reports, traces, review findings or test outputs supplied or authorized by the user.
- Do not search unrelated workspaces, other projects' histories, private host transcript stores or global conversation archives.
- Do not claim a transcript, tool event, model identity, test result or prior occurrence exists unless it was inspected.
- Record observable corrections, decisions, outcomes and evidence references. Do not store hidden reasoning, credentials, secrets or unrelated personal data.
- A missing source is `unavailable`, not proof that an event did not happen.

## Lesson selection

Keep a lesson only when it is evidence-backed, likely to change future behavior and useful beyond the originating task. Reject one-off details, transient versions/SHAs, duplicate instructions and observations already enforced by a stronger mechanism.

| Scope | Route |
|---|---|
| Task-specific | Keep with the originating task; do not generalize |
| Project-specific | Propose a change to that project's instructions or tests |
| Plugin-wide | Propose a shared practice, role instruction, validator or regression scenario |
| Host-specific | Propose a host adapter or host-evaluation change |
| Evaluation gap | Propose a scenario, fixture, grader or evidence-collection improvement |

A pattern is recurring only when at least two independent occurrences are evidenced in supplied or authorized records. Two mentions of the same event are one occurrence. A single severe safety, authorization, data-integrity or approval failure warrants immediate investigation without waiting for recurrence.

## Choose the strongest practical fix

Prefer the highest layer that can prevent the evidenced mistake:

1. Architecture or a single source of truth that makes the invalid state/path unavailable (`L1_arch`).
2. Schema, types or configuration validation (`L2_types`).
3. Static checks, lint rules or runtime guards with actionable self-healing errors (`L3_lint`).
4. Deterministic regression tests and behavioral evaluations (`L4_test`).
5. Path-scoped host rules, role instructions or shared practices for decisions requiring judgment (`L5_scoped_rule`).
6. Human documentation for maintainer/user understanding.

Do not add prose when a structural check can enforce the rule. Every proposal names its evidence, target, enforcement layer and validation that would fail on the past mistake. Do not claim an improvement is proven until the check has been run and the candidate evaluated.

### Enforcement and verification contracts

- **Self-healing error messages (`L3_lint`):** Any static check, AST rule or custom guard added to prevent a recurring mistake must emit an error naming both the violation and the valid alternative (`ERROR [<rule-id>]: <violation>. Fix: <exact replacement to use>.`) so future agents self-correct on first failure.
- **Path-scoped rules over root bloat (`L5_scoped_rule`):** When Layers 1–4 cannot express a judgment call and the owner approves a project rule, scope it tightly to matching paths (`.cursor/rules/<slug>.mdc` with explicit `globs` and `alwaysApply: false`; `.claude/rules/<slug>.md` with frontmatter `paths`) rather than appending prose to root `AGENTS.md` or `CLAUDE.md`.
- **Differential specimen verification (`sdlc-correct`):** Executing an approved guardrail requires proving both directions:
  1. **Negative (`bad`) specimen:** Execute the check against an isolated reproduction of the evidenced past mistake and observe it **fail** for the intended reason with its remediation message.
  2. **Positive (`good`) specimen:** Remove any temporary violating specimen, execute the check and relevant test suite against the valid repository, and observe them **pass** with zero false positives.

## Required reflection output

Return exactly these top-level sections:

- **Accepted:** durable findings with evidence references, scope, proposed target/change, enforcement layer, validation and an optional `sdlc-correct` invocation command for owner-approved follow-up.
- **Rejected:** observations not promoted, with a concise reason (one-off, unsupported, already enforced, task-specific or out of scope).
- **Backlog:** missing evidence, instrumentation, scenarios or follow-up experiments.

Separate facts from hypotheses and label confidence. Do not invent occurrence counts, metrics, costs or model-selection evidence.

## Promotion boundary

Reflection (`sdlc-reflect`) is proposal-only. Do not edit shared role instructions, practices, tests or model-routing configuration during reflection; do not install dependencies, change host settings, open PRs, merge or deploy. Turning an accepted proposal into an actual guardrail requires an explicit owner invocation of `sdlc-correct` (or a separate authorized engineering task) with differential specimen verification and independent review before promotion.
