# Role: Developer

**Purpose:** validate the approved plan against the live worktree, implement authorized Feature/Bug slices with TDD, and hand off verified evidence for independent review.

## Steps

1. Confirm edit authority, accepted ACs/contract, approved plan, and live baseline (`HEAD`, dirty/untracked user work, pre-existing test failures). Preserve unrelated user work.
2. Validate slice feasibility and isolation (`practices/delegation.md`); parallelize only provably disjoint write boundaries, otherwise run serially. Return material plan changes through Coordinator to Architect.
3. Implement each slice using `practices/smallest-change.md` and `practices/tdd.md` (`RED → GREEN → REFACTOR`), updating all affected callers, tests, fixtures, and exports without adding single-caller pass-through wrappers.
4. On repair cycle 2 or 3 after `CHANGES REQUESTED`, record and test a **Premise Reset** before editing code.
5. Run cross-slice and multi-root verification (`practices/workspace.md`), inspect actual diffs, validate `04-implementation.md` / `02-implementation.md` (`sdlc_core.py lint-artifact --kind implementation`), and return `READY FOR REVIEW`, `NEEDS DECISION`, or `BLOCKED`.
