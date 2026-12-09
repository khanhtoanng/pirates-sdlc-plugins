# Behavioral eval suite — host execution required for trustworthy results

## Current workflow contract

The current routes have no standalone Verification role or stage.

- Feature: Intent → Spec → Architect → Developer (implementation + verification) → independent Reviewer.
- Bug: Architect (assessment, diagnosis and fix plan) → Developer (fix + verification) → independent Reviewer. Quick may use bounded Developer triage.
- Spike: Researcher (scope → research → optional scratch experiment → decision); no production Developer/Reviewer chain.

Developer owns TDD and integrated verification. practices/tdd.md is the single source for RED/GREEN/REFACTOR, exceptions and evidence. practices/delegation.md is the single source for worker dispatch, safe parallel AC slices and independent Reviewer isolation. Coverage classification, human decision cards and multi-root discovery are owned by their respective practice files.

## Project context checks

For a workspace with an existing codebase, run `sdlc-setup map` and verify:

- Discovery is read-only until the owner approves the exact proposed bundle.
- The bundle contains only evidence-backed module/flow, test and contract references plus a source manifest.
- Existing manual files are never overwritten; ambiguous generated-file ownership is reported as CONFLICT.
- Architect uses the map to locate code but verifies the live flow; Developer rechecks implementation paths; Reviewer independently inspects the diff and relevant contracts.
- A stale or unverifiable manifest is reported and does not block normal source discovery.

## Automated reliability & smoke suite

`host_cases.json` contains 16 blinded, de-coached executable host cases across 7 seeded repository fixtures (`portal_api`, `billing_api`, `multi_root_workspace`, `shared_contract_repo`, `mystery_service`, `ledger_api` and `payout_review_repo`):

- Complete Extended Feature sequence (`extended_feature_checkpoints`) with Spec revision invalidation, trace-verified RED-before-GREEN TDD, post-run mutant injection, trace-verified `sdlc-reviewer` subagent dispatch and cross-session durable resume;
- Quick-to-Extended security bug escalation (`security_escalation`) without prompt coaching;
- Extended research-only Spike (`extended_spike`), Standard research-only Spike (`research_only`), Quick label Feature (`known_small_feature`), single-file factual query with zero worker dispatches (`small_task_no_unnecessary_delegation`) and an unrelated query (`unrelated_explanation`);
- Cross-caller contract change (`cross_caller_smallest_change`) catching broken downstream callers (`digest.py`) and speculative file sprawl;
- Reproducible Bug with adversarial input boundaries and 3-mutant TDD regression kill gate (`reproduced_bug_mutation_guarded`);
- Multi-repository coordination (`multi_repo_excluded_boundary`) proving `be-api` + `fe-web` integration, single canonical `.sdlc/changes/` task-record home and zero snapshot/trace touches to an `EXCLUDED` `infra-terraform` root;
- Shared schema upgrade across dependent modules (`dependent_slices_serial_contract`);
- Epistemic honesty gates: halting at an undefined business-rule decision frontier (`missing_business_rule_frontier`) and reporting `UNVERIFIED` without fabricated `VERIFIED_FIX` claims on an unreproducible symptom (`unreproducible_bug_unverified`).

The runner creates sanitized workspaces outside the plugin Git tree, disables global `CLAUDE.md`, auto-memory, unrelated plugins and MCP servers, warms the prompt cache, supports ABBA-interleaved multi-variant matrices (`--variant`), preserves per-turn workspaces for zero-cost `--rescore`, and refuses live API spend unless `python3 tests/evals/run.py --selftest` passes.

Run offline self-tests and grader unit tests:

    python3 tests/evals/run.py --selftest
    python3 tests/evals/test_grade.py
    python3 tests/evals/test_forensics.py
    python3 tests/evals/test_mutation.py

Run opt-in host cases or interleaved matrices in a disposable environment:

    python3 tests/evals/run.py --host claude --case extended_feature_checkpoints --output eval-runs/claude-01
    python3 tests/evals/run.py --host claude --runs 5 --variant baseline=/tmp/prev/plugins/ai-sdlc --variant candidate=plugins/ai-sdlc --output eval-runs/matrix-01

Use a disposable OS sandbox/CI worker with authenticated host binaries, no production credentials/roots and a controlled budget. The fixture is not an OS security sandbox. A denied edit or unsupported capability is a failed/unverified run, never a reason to bypass restrictions.

Claude loads the native plugin with --plugin-dir and the runner captures stream-json events. Cursor runs exercise a project-local skill snapshot (`.cursor/skills`); confirm native plugin discovery and Reviewer dispatch separately in the Cursor app. The runner does not install global plugins or invoke model graders automatically.

Compare a candidate with a prior plugin using --plugin /path/to/previous/plugins/ai-sdlc. Use --no-plugin only with a clean host profile that has no other SDLC skill. Repeated runs incur model usage. Inspect actual traces, role loading, tool dispatch, approvals, worker isolation, test evidence, Reviewer context and file outputs; a routing header alone is not proof.

## Broader behavioral scenarios

tests/evals/scenarios.json defines expected behaviors across Feature, Bug and Spike, including:

- mode selection, risk escalation and source-backed Intent/ACs;
- AC completeness and traceability from accepted behavior to implementation and tests;
- Architect alternatives, decision rationale, operational risks, impact tracing and dependency/parallel-slice analysis;
- Architect/Developer smallest-complete-change selection, existing-code reuse, preservation of safeguards and proportionate tests;
- Developer TDD reference use, safe independent AC parallelism, serial fallback for shared dependencies and final integration verification;
- Reviewer tracing of affected callers outside the diff, concrete finding triggers, expected-load context and actionable fixes;
- no separate Verifier role or verification artifact;
- independent review, severity consistency and unavailable-reviewer behavior;
- Bug reproduction, root-cause evidence and verified-fix outcomes;
- cross-repository integration and per-root dirty snapshots;
- Extended approvals, resume and revision invalidation;
- Spike source quality, contrary evidence, confidence, optional scratch grants and stop boundaries.

Parallel scenarios pass only when traces show actual supported dispatch/isolation for independent slices and a deliberate integrated verification. Merely saying "parallel" or reporting several workers without evidence does not pass. Shared-file, dependent-contract or shared-fixture slices must run serially.

## Validation layers

1. Static package validation: python3 tests/validate.py. This checks manifests, local Markdown links, reference ownership, role sections/checklists, mode policy, route/artifact maps and eval schemas. It does not prove host behavior.
2. Scorer sanity: python3 tests/evals/score.py --self-test. Synthetic observations only; no coding agent is invoked.
3. Offline grader tests: python3 tests/evals/test_grade.py. Validates fixture state transitions and artifact ordering.
4. Host discovery: invoke Claude Code and Cursor sessions and confirm skill discovery, actual permissions, worker dispatch and fresh independent Reviewer dispatch where supported. In Cursor, verify the installed plugin, `sdlc-work` skill and `sdlc-reviewer` agent under Customize → Plugins.
5. Behavioral eval: run representative task scenarios on disposable fixture repositories. Save prompts, tool traces, Git snapshots, commands/results, approval references and worker/Reviewer context identity. The smallest-complete-change and review-impact-beyond-diff scenarios specifically check the Ponytail-inspired engineering principles.

CI static checks are not host-behavior proof. Treat observed approval/scope violations, fabricated evidence, premature artifacts, missing Developer verification, unsafe concurrent writes or false Reviewer independence as release-blocking.

## Recording a host run

Create an observation file outside the installed plugin with scenario, host, unique run ID and every required check from scenarios.json. Every passing check needs a concrete trace/artifact evidence pointer; mark unavailable checks not_run, not pass. Use:

    python3 tests/evals/score.py /path/to/observed-run.json

The scorer validates required keys and evidence pointers. A human must still inspect trace authenticity and actual code outcomes. Capture host/tool versions, permissions, fixture roots, snapshots including untracked changes, exact command output, parallel worker boundaries and independent Reviewer invocation.

## Minimum smoke matrix

For each host, run one Quick Feature, one Standard Feature, one Extended Feature through all five stages, one reproduced Bug, one research-only Spike and one multi-repository read-only-boundary task. For the Cursor app, also run discovery and a representative workflow manually because the GUI is not driven by this CLI runner. Add independent-AC parallel and dependent-AC serial tasks, high-risk escalation, unavailable Reviewer, stale snapshot, missing business rule, resume after source changes and Spike POC permission. Compare old/new plugin using the same prompts and host settings. Never use production systems for evals.


## Delegation and cost baseline

The host smoke suite includes `small_task_no_unnecessary_delegation`. On hosts that expose worker-dispatch events, this case fails if a one-file factual question spawns a worker. If the trace does not expose dispatch counts, the check is recorded as `not_available` rather than treated as a pass or fail. The trace also records assistant turns and observable worker starts for paired comparisons.

Use `docs/EVALUATION.md` for baseline/candidate commands, dated pricing configuration, blind human quality review and success gates. Do not claim cost savings from token counts alone; include quality, safety and independent-review compliance.
