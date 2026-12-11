# Practice: Behavioral TDD

**Purpose:** prove every behavioral Feature slice and reproducible Bug fix with failure-detecting tests on public seams.

## Cycle (One Vertical Behavior at a Time)

1. **RED:** write one test targeting an accepted AC or reproduced Bug symptom on a public/system-visible seam; run it and observe failure for the intended behavioral reason.
2. **GREEN:** implement the smallest complete change that makes it pass; re-run and record exact output.
3. **REFACTOR (optional):** simplify while green and re-run affected checks.

## Exceptions & Evidence

- Pure docs, text config, or mechanical renames may use pre/post checks instead of artificial RED. Never fabricate RED/GREEN runs; escalate untestable high-risk changes.
- Report `TDD: BUILT_IN | UPSTREAM | NOT_APPLICABLE | NOT RUN` with exact commands/results. Reviewer verifies assertions catch plausible bugs rather than checking implementation call counts.
