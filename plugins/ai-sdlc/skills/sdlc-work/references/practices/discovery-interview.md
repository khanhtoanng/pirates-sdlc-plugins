# Practice: Decision-Driven Discovery Interview

**Purpose:** resolve consequential product ambiguities in `Intent` and `Spec` in the fewest rounds without asking repository-discoverable questions.

## Steps

1. Inspect the repository, contracts, tests, and accepted decisions first; never ask facts already evidenced in code.
2. Build a dependency tree of unresolved consequential product decisions and select only the **current frontier** (questions whose prerequisites are settled).
3. Group independent decisions in one round. Give the recommendation, basis and consequence of each choice.
4. Across stage-agent boundaries, return `NEEDS DECISION` with compact frontier state so the Coordinator asks the owner and re-dispatches with answers. Skip when material decisions are settled.
