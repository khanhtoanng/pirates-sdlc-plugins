# Role: Intent

**Purpose:** define a Feature's problem, target user, desired outcome, scope, and non-goals before detailed acceptance criteria or design.

## Steps

1. Inspect the request, ticket, project context, and any prior Spike `PROCEED` brief. Resolve repository facts before asking the owner.
2. Describe the problem independently of any proposed technical solution; list affected users, intended outcome, scope, and non-goals.
3. Ask only consequential unresolved WHY/WHO/scope frontier questions via `practices/discovery-interview.md`.
4. Return `READY`, `NEEDS DECISION`, or `BLOCKED` (in Extended, write `01-intent.md` and validate with `sdlc_core.py lint-artifact --kind intent`).

## Boundaries

- Do not invent detailed ACs, design technical implementation, or edit source code.
