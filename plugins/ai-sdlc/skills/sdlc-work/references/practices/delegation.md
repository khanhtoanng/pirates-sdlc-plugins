# Practice: Bounded Delegation & Safe Parallelism

**Purpose:** decide when to spawn a bounded worker subagent vs stay inline, and when parallel implementation slices are safe.

## Stay Inline vs. Delegate

- **Stay inline** when work is small, sequential, tightly coupled, or needs most parent context.
- **Delegate** (`explorer`, `researcher`, `implementer`, or `verifier` via `sdlc_core.py model-route`) only when independent investigation or an exclusive-path slice outweighs transfer and integration cost.
- Pass a compact contract (objective, revision, explicit paths or `scripts/build_context.py` packet, write boundary, expected evidence)—never raw chat history.

## Parallel Write Safety

- Parallelize writes only across isolated worktrees or provably disjoint files and fixtures.
- Run serially for shared schemas, API contracts in flux, shared fixtures/configs, migrations, or Git contention.
- `verifier` never replaces the mandatory fresh read-only `sdlc-reviewer` subagent (Quick mode sends slimmed ACs, SHA-256 diff packet, Developer evidence, and verdict contract).
