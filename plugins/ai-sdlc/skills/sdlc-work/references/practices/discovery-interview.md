# Practice: Decision-Driven Discovery Interview

**Purpose:** resolve consequential product ambiguities in `Intent` and `Spec` in the fewest rounds without asking repository-discoverable questions.

## Steps

1. Inspect the repository, contracts, tests, and accepted decisions first; never ask facts already evidenced in code.
2. Build a dependency tree of unresolved consequential product decisions and select only the **current frontier** (questions whose prerequisites are settled).
3. Present the frontier in one concise round: for each item state **Decision** (phrased so **Yes** accepts), **Recommendation**, **Why it matters**, **Basis**, and **If No** alternative.
4. Across stage-agent boundaries, return `NEEDS DECISION` with compact frontier state so the Coordinator asks the owner and re-dispatches with answers. Skip when material decisions are settled.
