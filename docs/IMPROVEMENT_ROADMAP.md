# AI SDLC optimization rollout

## Implemented in this PR

1. **Smart delegation and worker model routing**
   - Added reusable `explorer`, `researcher`, `implementer` and `verifier` profiles.
   - Added host-specific model mappings with verified fallback behavior.
   - Made dispatch conditional on independent value, bounded scope and integration cost.
   - Standardized compact worker contracts; Reviewer remains independent and non-delegating.

2. **Progressive context loading**
   - Defined Coordinator, stage and source-context loading levels.
   - Reused the existing project-context handoff rather than creating another task store.
   - Added an explicit-path context builder with revision, hashes, dirty state, sensitive-file exclusion and a strict content budget.

3. **Cost and quality evaluation baseline**
   - Added host trace parsing for input/output/cached tokens, model/cost evidence, assistant turns and observable worker dispatches.
   - Added optional dated pricing rates when a host does not report cost.
   - Extended paired report comparison for tokens, cost and latency.
   - Added blind human quality scoring with separate safety and Reviewer compliance gates.

## Evidence still required

Run paired baseline/candidate host tests with identical prompts, host version, repetitions and pricing. This PR adds measurement; it does not claim savings before real runs are completed. Parent-context and subagent usage remain host-dependent and are reported unavailable when the trace cannot distinguish them.

## Out of scope

- Adaptive or self-modifying routing.
- Context graphs or automated repository-wide indexing.
- New multi-agent orchestration layers.
- Automatic model-as-judge calls that add unmeasured cost.

Optimize cost per verified task, not token count or worker count alone.
