# Practice: Smallest Complete Change

**Purpose:** deliver the simplest complete solution across all affected callers without speculative abstractions, wrapper bloat, or unsafe shortcuts.

## Decision Ladder (Pick Earliest Winning Rung)

1. **Omit unrequested scope** — every change serves an accepted AC or necessary prerequisite.
2. **Reuse existing repo code** — extend established helpers/patterns over new abstractions.
3. **Use standard library or platform features.**
4. **Reuse an already-installed dependency.**
5. **Simplest direct code** — subtract touched dead code and collapse single-caller pass-through wrappers or single-value option flags.
6. **Minimum new code** — justify why Rungs 1–5 did not suffice.

## Guardrails

- Update every affected caller, contract, test, fixture, and export (not just the file named in the prompt); fix shared Bug root causes once.
- Mark intentional bounded simplifications inline and in handoffs as `shortcut: <known limit>, <concrete trigger to upgrade>` (never weakening security, auth, data integrity, or ACs).
- Comments explain non-obvious *why* or external invariants only.
