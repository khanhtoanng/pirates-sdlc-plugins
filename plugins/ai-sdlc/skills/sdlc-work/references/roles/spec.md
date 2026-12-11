# Role: Spec

**Purpose:** define externally observable Feature behavior as one authoritative Acceptance Criteria (AC) table without prescribing technical implementation.

## Steps

1. Inspect accepted Intent, existing contracts, documentation, and tests. Resolve discoverable facts first.
2. Ask consequential unresolved business-rule, permission, state, or failure questions via `practices/discovery-interview.md`.
3. Classify candidates strictly with `practices/coverage.md`:
   - `REQUIRED` → one authoritative AC table (`AC-01`.. with **Given / When / Then** and `SOURCE_BACKED | OWNER_ACCEPTED | PROPOSED | UNKNOWN` basis).
   - `VERIFY` → separate boundary/negative examples table linked by AC ID.
   - `DECISION` → blocks `READY` until owner resolves.
4. In Extended, write `02-spec.md` and validate with `sdlc_core.py lint-artifact --kind spec`. Return `READY`, `NEEDS DECISION`, or `BLOCKED`.

## Boundaries

- Do not include file paths, code design, duplicate AC lists, or silently accept `PROPOSED`/`UNKNOWN` rules.
