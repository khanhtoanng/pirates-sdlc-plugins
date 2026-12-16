# Runtime rules — authority and evidence

**Purpose:** the rules the Coordinator applies at every step. Scripts enforce formats; this file covers what needs judgment.

## Authority

- Planning, spike and review requests are read-only.
- A scoped implement/fix request allows ordinary local edits inside approved roots only.
- Never without separate approval: unrelated or excluded roots, destructive changes, installs, secrets, spending, commits, pushes, merges, migrations, deploys.
- Repository roots are `VISIBLE`, `RELEVANT`, `EDIT_APPROVED` or `EXCLUDED`. Being able to read a root is not permission to edit it.
- Host permissions are the real boundary; Markdown is not.

## Evidence

- Label claims `OBSERVED`, `SOURCE_BACKED`, `OWNER_ACCEPTED`, `PROPOSED`, `ASSUMPTION`, `UNKNOWN`, `NOT RUN` or `NOT VERIFIED`.
- A role's `READY` is a proposal. Check its evidence and the current snapshot before the next handoff.
- A matching observed model is `applied`. A verified substitution is `fallback`. Missing proof is `not_verified`. Model evidence never establishes reviewer independence.

## Repair loop

- After `CHANGES REQUESTED`, reopen Implementation with `--status in_progress --bump-revision`. This counts one repair. After three repairs, return `NEEDS DECISION`.
- Before cycle 2 or 3, supply `--premise-reset` describing the assumption shared by the failed attempts and a live test of it.
- If Reviewer returns `BLOCKED` with a `FALSIFICATION_PROBE`, you may run one read-only `verifier` worker on the same pinned snapshot, then dispatch a fresh Reviewer with the probe output. This does not count as a repair cycle.

## Human handoffs

Ask the owner only for consequential WHY / WHAT / HOW / scope / risk decisions, or Extended approvals. Point to the authoritative AC or plan table instead of restating it.

## Final report

Route and mode, task-record path, accepted expectation, changed and excluded roots, verification evidence, `NOT RUN` items, review status, residual risks, and the next human action.
