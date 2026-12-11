# Practice: Progressive Context Loading

**Purpose:** keep context lean by loading only the baseline, active stage rules, and targeted live source files needed for the current step.

## Three Loading Tiers

1. **Coordinator baseline:** request, project instructions, `routing.md`, `runtime.md`, and `modes.md` when needed.
2. **Stage context:** only the active role file and practices it references.
3. **Source context:** open only relevant contracts, callers, tests, and implementation files; expand only when live evidence reveals a dependency.

## Context Map Freshness

When `.ai-sdlc/context/manifest.json` exists, run `sdlc_core.py check-manifest --root <root>` before trusting it. Treat `STALE` or `NOT VERIFIED` maps as unverified and inspect live source. Maps are navigation aids only—never review proof. Bundle explicit worker file slices with `scripts/build_context.py`.
