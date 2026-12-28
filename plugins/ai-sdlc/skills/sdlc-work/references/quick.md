# Quick

Confirm a settled outcome and current edit scope. Reproduce a bug first. Use the Developer role for the smallest scoped change, then run checks and the [review gate](rules.md). Keep research read-only. Escalate unresolved design to Standard and high risk to Extended.

For a code change, put the accepted expectation and implementation checks in temporary implementation.md outside the worktrees. Keep logs and reports under its sibling evidence/implementation/ as in Standard. Run review-packet --quick <file> --root <repo> (repeat --root per repo). Pass both digests to the Reviewer. After host completion rerun the same command with --dispatch <host-id>. Only this verified result allows AI PASS. Report pending if the host lacks evidence. No durable task record is necessary.
