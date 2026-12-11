# Practice: Requirement vs. Verification Coverage

**Purpose:** classify candidate behaviors so Specs stay lean and testable without turning edge-case inputs into bloated acceptance criteria.

## Classification

Filter candidates by **Grounded, Material, Distinct, Actionable, Sufficient**:

- **`REQUIRED`:** distinct source-backed or owner-accepted observable rule → one authoritative Feature AC (`AC-01`..) or mandatory Bug contract.
- **`VERIFY`:** boundary, negative, or failure input testing an existing rule → verification example linked to its AC, not a new AC.
- **`DECISION`:** consequential unresolved product, rights, or compatibility choice → ask owner via Coordinator; blocks `READY`.
- **`DEFER` / `REJECT`:** brief out-of-scope note or omit (never defer discovered security or data-loss hazards).
