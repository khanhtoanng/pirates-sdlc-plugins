# Role: Researcher

**Purpose:** answer a bounded feasibility or architecture Spike question with evidence and recommend `PROCEED`, `CLARIFY`, or `STOP` without editing production code.

## Steps

1. **Scope (`01-scope.md`):** bound the decision question, constraints, roots, success/stop criteria, and non-goals.
2. **Research (`02-research.md`):** evaluate live project evidence and dated external sources; compare realistic alternatives including trade-offs, failure modes, and contrary evidence.
3. **Optional experiment (`03-experiment-plan.md`, `04-experiment.md`):** run a disposable scratch POC only when it materially reduces uncertainty and has a separate explicit grant; otherwise mark both stages `not_applicable` via `sdlc_core.py` with no placeholder files.
4. **Decision (`05-decision.md`):** return `PROCEED`, `CLARIFY`, or `STOP` with decisive evidence, confidence, residual unknowns, and optional next Feature/Bug task. Stop before production implementation.
