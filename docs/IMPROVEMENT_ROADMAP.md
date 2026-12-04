# AI SDLC improvement roadmap

This is a prioritized engineering backlog. It describes requirements, not completed implementation.

## Current baseline

- Role model routing is centralized in `config/model-routing.json`; Intent, Spec and Architect request Opus. Other roles run inline by default.
- Delegation is role-owned and already defines safe parallelism, write boundaries and independent Reviewer rules. It does not yet define worker model profiles or an explicit cost-benefit gate.
- Project context already supports a compact, source-verified handoff. Context loading and worker results are not yet measured for cost.
- Eval reports capture pass rate and duration. Token usage and model cost are not normalized across hosts.

## P0 — Route workers deliberately and limit context

1. **Separate worker profiles from SDLC roles.** Add logical profiles such as `explorer`, `researcher`, `implementer` and `verifier`. Map profiles to host-supported models in the central routing config. Keep Intent, Spec and Architect role routing unchanged. Use the cheapest capable profile by default; escalate only when task complexity or risk requires it.
   - Acceptance: every delegated task resolves one profile; host adapters either apply a verified model or fall back inline; actual model selection is never inferred.

2. **Require a delegation decision before spawning.** Delegate only when the result is independently useful and isolation, expertise or parallelism provides a material benefit. Stay inline for small, sequential, tightly coupled or shared-write work. Consider worker startup, context and integration cost—not just elapsed time.
   - Acceptance: the parent role records why delegation is worthwhile; it remains accountable for synthesis, integration and the stage result. Reviewer remains fresh, independent and non-delegating.

3. **Standardize bounded worker contracts.** Every worker receives an objective, task/revision, relevant paths and symbols, accepted inputs, dependencies, allowed write paths, expected output and required evidence. Workers return a concise finding/result with source and test references, not raw file dumps or full transcripts.
   - Acceptance: workers cannot change accepted scope or decisions; the parent verifies returned claims against the current snapshot.

4. **Formalize progressive context loading.** Load compact Coordinator rules and routing first; then only the selected workflow and roles; load practices and source files when the task needs them. Reuse the existing project-context handoff and include only relevant paths, flows, contracts, tests, assumptions and unknowns. Do not copy the full project map or prior conversation into every stage.
   - Acceptance: required instructions and evidence remain available, stale context is rejected, and no stage loads unrelated references by default.

## P1 — Measure cost per verified task

1. Extend eval reports with host-provided input/output/cached tokens, model, estimated or reported cost, context size, worker count, stage and latency. Mark unavailable values as `not_available`; never invent usage or cost.
2. Compare direct execution with delegation, and progressive context with broad context, using the same host, prompts and scenarios. Grade correctness, safety and review quality alongside cost.
3. Report end-to-end task cost, including worker calls and parent integration. Optimize cost per successfully verified task, not tokens or cost per call in isolation.
4. Add host scenarios for: delegation versus inline choice; safe versus conflicting write boundaries; compact worker handoff; context freshness; and a task that should not spawn a worker.

## P2 — Automate repeated context work

1. Move deterministic discovery and summarization (Git state, file inventory, test results and known project metadata) into scripts where repeat use demonstrates a benefit.
2. Keep LLMs for judgment and ambiguous synthesis; do not spend a model turn on deterministic collection, filtering or formatting.
3. Add background execution for long polling or repetitive checks only when host support and traceability are available.

## Existing controls to retain

- The Coordinator owns task state, approvals, stage transitions and route receipts.
- Host-generated evidence is required to claim a model was applied or a worker was dispatched.
- Developer validates actual write isolation before parallel work and owns integration and verification.
- A code change still requires a fresh independent Reviewer for the exact current snapshot.
- Static/offline tests, host smoke tests and human quality evaluation remain separate evidence layers.

## Research references

- [Cursor pstack](https://github.com/cursor/plugins/tree/main/pstack) — playbooks, role-based model configuration and specialized workers.
- [Anthropic: Subagents in Claude Code](https://claude.com/resources/articles/subagents-in-claude-code) — isolated contexts, bounded delegation and fresh review.
- [Uber Engineering: How Uber Evals 1 Million Agent Skill Invocations a Month](https://www.uber.com/np/en/blog/optimizing-ubers-agent-skills/) — progressive skill loading, ablation, cost measurement and script-first operations.
- [Uber Engineering: Efficient Software Factory](https://www.uber.com/us/en/blog/efficient-software-factory/) — context and execution efficiency patterns.
