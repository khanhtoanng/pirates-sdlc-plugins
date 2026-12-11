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
- A model or subagent counts as used only when the host trace shows it. Otherwise record `fallback` or `not_verified`.

## Repair loop

- At most 3 Developer-fix → fresh-review cycles ending in `CHANGES REQUESTED`; then return `NEEDS DECISION` to the owner (`state-transition --premise-reset` enforces the cap and cycle 2–3 reset note).
- Before cycle 2 or 3, Developer writes a **Premise Reset**: the assumption shared by the failed attempts and a live test of it.
- If Reviewer returns `BLOCKED` with a `FALSIFICATION_PROBE`, you may run one read-only `verifier` worker on the same pinned snapshot, then dispatch a fresh Reviewer with the probe output. This does not count as a repair cycle.

## Human handoffs

Ask the owner only for consequential WHY / WHAT / HOW / scope / risk decisions, or Extended approvals. Point to the authoritative AC or plan table instead of restating it.

## Final report

Route and mode, task-record path, accepted expectation, changed and excluded roots, verification evidence, `NOT RUN` items, review status, residual risks, and the next human action.
