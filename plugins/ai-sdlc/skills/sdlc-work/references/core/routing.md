# Routing — pick the task type

**Purpose:** decide which workflow runs. Task type is separate from mode (how much rigor).

| Type | Use when | Role order | Ends with |
|---|---|---|---|
| `feature` | Adding or changing observable behavior, or a behavior-preserving refactor with stated invariants | Intent? → Spec? → Architect? → Developer → Reviewer | Verified ACs ready for human merge review |
| `bug` | An accepted contract is broken | Architect (Quick: bounded Developer triage) → Developer → Reviewer | `VERIFIED FIX`, `PARTIAL` or `UNVERIFIED` |
| `spike` | A feasibility or design question with no production change | Researcher: scope → research → optional experiment → decision | `PROCEED`, `CLARIFY` or `STOP` |

Outside Extended, skip settled decisions marked `?`. Intent and Spec own their namesake stages. Architect owns Plan and Diagnosis Plan, except for low-risk Quick Bug triage by Developer. Developer owns Implementation and repairs. Reviewer owns Review. Researcher owns all Spike stages.

## Judgment calls

- Respect a type the user gives unless evidence shows a mismatch; then explain and ask.
- Split mixed requests into separate tasks in order (finish a spike before its feature).
- Bug: report reproduction honestly as `REPRODUCED`, `EVIDENCED_NOT_REPRODUCED` or `UNVERIFIED`. Do not patch on correlation alone. If the fix needs a new product rule, stop and route it through Feature Spec.
- `VERIFIED FIX` needs the original symptom resolved, a regression test, and an `AI PASS` review.
- Spike never edits production code. A scratch experiment needs its own explicit grant.
