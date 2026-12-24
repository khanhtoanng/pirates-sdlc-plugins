# Practice: Requirement vs. Verification Coverage

**Purpose:** classify candidate behaviors so Specs stay lean and testable without turning edge-case inputs into bloated acceptance criteria.

## Classification

Filter candidates by **Grounded, Material, Distinct, Actionable, Sufficient**:

- **`REQUIRED`:** distinct source-backed or owner-accepted observable rule → one authoritative Feature AC (`AC-01`..) or mandatory Bug contract.
- **`VERIFY`:** boundary, negative, or failure input testing an existing rule → verification example linked to its AC, not a new AC.
- **`DECISION`:** consequential unresolved product, rights, or compatibility choice → ask owner via Coordinator; blocks `READY`.
- **`DEFER` / `REJECT`:** brief out-of-scope note or omit (never defer discovered security or data-loss hazards).

# Practice: Decision-Driven Discovery Interview

**Purpose:** resolve consequential product ambiguities in `Intent` and `Spec` in the fewest rounds without asking repository-discoverable questions.

## Steps

1. Inspect the repository, contracts, tests, and accepted decisions first; never ask facts already evidenced in code.
2. Build a dependency tree of unresolved consequential product decisions and select only the **current frontier** (questions whose prerequisites are settled).
3. Group independent decisions in one round. Give the recommendation, basis and consequence of each choice.
4. Across stage-agent boundaries, return `NEEDS DECISION` with compact frontier state so the Coordinator asks the owner and re-dispatches with answers. Skip when material decisions are settled.
