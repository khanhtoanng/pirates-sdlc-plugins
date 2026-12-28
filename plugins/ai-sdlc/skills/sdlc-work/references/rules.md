# Runtime rules — authority and evidence

**Purpose:** the rules the Coordinator applies at every step. Scripts enforce formats; this file covers what needs judgment.

## Authority

- Planning, spike and review requests are read-only.
- A scoped implement/fix request allows ordinary local edits inside approved roots only.
- Never without separate approval: unrelated or excluded roots, destructive changes, installs, secrets, spending, commits, pushes, merges, migrations, deploys.
- Repository roots are `VISIBLE`, `RELEVANT`, `EDIT_APPROVED` or `EXCLUDED`. Being able to read a root is not permission to edit it.
- Host permissions are the real boundary; Markdown is not.

## Evidence

- Label claims `OBSERVED`, `ASSUMPTION`, `NOT RUN` or `NOT VERIFIED`.
- A role's `READY` is a proposal. Check its evidence and the current snapshot before the next handoff.
- A matching observed model is `applied`. A verified substitution is `fallback`. Missing proof is `not_verified`. Model evidence never establishes reviewer independence.

## Repair loop

- After `CHANGES REQUESTED`, in Extended reopen Implementation with `--status in_progress --bump-revision`. This counts one repair. After three repairs, return `NEEDS DECISION`.
- Before cycle 2 or 3, supply `--premise-reset` describing the assumption shared by the failed attempts and a live test of it.
- If Reviewer returns `BLOCKED` with a `FALSIFICATION_PROBE`, you may run one read-only probe yourself on the same pinned snapshot, then dispatch a fresh Reviewer with the probe output. This does not count as a repair cycle.

## Human handoffs

Ask the owner only for consequential WHY / WHAT / HOW / scope / risk decisions, or Extended approvals. Point to the authoritative AC or plan table instead of restating it.

## Final report

Route and mode, task-record path, accepted expectation, changed and excluded roots, verification evidence, `NOT RUN` items, review status, residual risks, and the next human action.

## Independent review

Only the Reviewer runs separately. Capture a snapshot across all roots, then dispatch a fresh read-only sdlc-reviewer with the reference, digest, accepted requirements, test evidence and excluded baseline paths. The Coordinator checks host evidence for separation from implementation, records INDEPENDENCE: VERIFIED or INDEPENDENCE: NOT VERIFIED and checks the returned reference and digest. Without proof, report REVIEW: PENDING. A different model alone proves nothing. Verify the snapshot again before reporting AI PASS.
Use model-route with high risk for deep review. Record model receipts only for observed models. All planning runs inline.
Parallelize only disjoint approved slices with clear ownership. Integrate and verify the combined diff before one independent review.

Before dispatch run review-packet --task-file <file> for Standard (stage review, PENDING) or review-packet --task-dir <dir> for Extended (review in progress). Use the Quick procedure for session-only work. Include both returned digest fields in dispatch and result. Only the host supplies SDLC_REVIEW_DIR and exports events outside project roots. Never synthesize or edit host records. Standard --independence takes the dispatch ID. Extended Review needs Dispatch: <id> on its own line. Missing receipt or REVIEW_PENDING means REVIEW: PENDING. Keep implementation and logs unchanged until completion.
