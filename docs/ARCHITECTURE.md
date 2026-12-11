# Architecture

**Purpose:** document the ownership boundaries between the Coordinator, roles, executable guardrails, and the learning loop.

- **Executable guardrails (`plugins/ai-sdlc/scripts/`):** `sdlc_core.py` enforces `STAGE_ARTIFACTS`, `state.json` transitions/invalidation, 3-cycle repair cap, SHA-256 snapshot pinning, `MODEL_ROUTE`/`SDLC_ROUTE`/`GUARDRAIL_PROOF` receipts, artifact linting, manifest freshness, and doctor checks. `build_context.py` builds bounded explicit-path context packets; `collect_lessons.py` aggregates recurring review findings.
- **Coordinator (`sdlc-work`):** owns routing, mode selection, risk escalation, permissions, stage handoffs, and host-evidenced receipts.
- **Roles:** `Intent` (problem/outcome/scope), `Spec` (observable ACs), `Architect` (approach, slice plan, bug diagnosis), `Developer` (live validation, TDD, integration), `Reviewer` (independent read-only audit), `Researcher` (bounded Spike decision).
- **Model routing (`config/model-routing.json`):** single source for stage-role (`sdlc-opus-stage`) and bounded worker-profile (`explorer`, `researcher`, `implementer`, `verifier`) mappings.
- **Learning loop:** `sdlc-reflect` proposes evidence-backed improvements only; `sdlc-correct` implements approved guardrails at `L1_arch` → `L4_test` (or path-scoped `L5_scoped_rule` last) with Red-before-Green specimen proof.
