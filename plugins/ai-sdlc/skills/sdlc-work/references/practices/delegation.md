# Practice: Bounded Delegation & Safe Parallelism

**Purpose:** decide when to spawn a bounded worker subagent vs stay inline, and when parallel implementation slices are safe.

## Optional workers

Start with zero. Only the coordinator delegates. No nesting. Use at most two concurrent optional workers in the pilot, separate from mandatory review. Before each optional dispatch require independent completion, a concise contract with a testable outcome and enough time saved or specialist value to justify transfer and integration. A short lookup, a single test or a model price difference alone stays inline.

- **Stay inline** when work is small, sequential, tightly coupled, or needs most parent context.
- **Delegate** (`explorer`, `researcher`, `implementer`, or `verifier` via `model-route --kind worker_profile`) only when independent investigation or an exclusive-path slice outweighs transfer and integration cost.
- Pass a compact contract (objective, revision, explicit paths or `scripts/build_context.py` packet, write boundary, expected evidence)—never raw chat history.

Only an implementer with explicit file ownership may write. Keep discovery, research and verification read-only. A research worker supplies findings to the Spike Researcher.

## Parallel Write Safety

- Stabilize shared contracts first. The coordinator integrates and reruns per-root checks and cross-root tests. Report release order and any missing integration proof. A critical gap blocks a pass.
- Parallelize writes only across isolated worktrees or provably disjoint files and fixtures.
- Run serially for shared schemas, API contracts in flux, shared fixtures/configs, migrations, or Git contention.
- `verifier` never replaces the mandatory fresh read-only `sdlc-reviewer` subagent (Quick mode sends slimmed ACs, SHA-256 diff packet, Developer evidence, and verdict contract).
