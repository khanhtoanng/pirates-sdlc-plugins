# Practice: Multi-Repository Coordination

**Purpose:** coordinate a single task safely across multiple Git repositories while preserving strict root-level edit boundaries and release order.

## Steps

1. Detect real Git roots/worktrees and classify each as `VISIBLE`, `RELEVANT`, `EDIT_APPROVED`, or `EXCLUDED`. Visibility never grants edit access.
2. Keep **one** accepted AC set and **one** `.sdlc/changes/<task-id>/` task home in a single selected root; never create duplicate task directories per repo.
3. Map cross-repo dependencies (API contracts, schemas, migrations, FE/BE compatibility) and prefer backward-compatible expand/contract rollouts.
4. Capture per-root dirty snapshots (`sdlc_core.py snapshot-capture`) and verify cross-root integration checks; incomplete critical integration evidence blocks whole-task `AI PASS`.
5. Report changed vs examined-only roots, per-root snapshots, release order, and separate merge/deploy gates.
