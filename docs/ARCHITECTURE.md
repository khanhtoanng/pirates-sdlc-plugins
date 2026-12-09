# Architecture

This page is for maintainers. For how to use the plugin, start with the [User guide](USER_GUIDE.md); for installation and host capabilities, see [Hosts](HOSTS.md).

## Operating model

One installed plugin coordinates Feature, Bug and Spike work across Claude Code and Cursor.

- **Task type** chooses the workflow: Feature changes product behavior, Bug repairs a violated contract, and Spike answers a bounded research question.
- **Mode** chooses execution depth and approval behavior: Quick, Standard or Extended. Auto selects a mode.
- **Coordinator** owns routing, risk, task-record location, state, permissions, model policy resolution, stage transitions and human handoffs.
- **Roles** define responsibilities. Each role owner may delegate bounded investigation or execution when it adds meaningful value; native subagent dispatch is optional, not a requirement for every stage. The Coordinator owns workflow and approval gates, while each parent role owns synthesis and its final result.

## Role ownership

| Role | Responsibility |
|---|---|
| Intent | Feature problem, user, outcome, scope and non-goals |
| Spec | Observable behavior, acceptance criteria and source mapping |
| Architect | Feature technical approach, AC-to-slice mapping, logical dependency graph and proposed delivery plan; Bug assessment, diagnosis and minimum repair plan |
| Developer | Validate the plan against the current baseline and host/worktree capabilities; actual dispatch, authorized implementation, TDD, integration and verification |
| Reviewer | Independent review of the actual integrated diff and Developer evidence |
| Researcher | Spike scope, evidence-based research, optional scratch experiment and decision |

Architect owns the logical delivery graph. Developer owns execution feasibility and actual dispatch. A material plan change returns through the Coordinator and Architect; Developer does not silently redesign an approved plan.

## Workflow order

- **Feature:** Intent (when needed) → Spec (when needed) → Architect (when design, dependencies or delivery slicing are needed) → Developer → independent Reviewer.
- **Bug:** Architect → Developer → independent Reviewer. A clearly reproduced, low-risk Bug may use bounded Developer triage in Quick.
- **Spike:** Researcher scope → research → optional approved experiment → decision. Production implementation is a separate Feature/Bug task.

Workflow files define role applicability, order and Extended artifact names. Architect proposes complete, outcome-oriented slices and genuine blocker relationships. Developer validates safe execution and may parallelize only independent, non-conflicting slices; final integration verification and independent review remain mandatory.

## Model routing

The Coordinator resolves stage-role routing and bounded worker profiles from `plugins/ai-sdlc/config/model-routing.json`; worker profiles do not create new SDLC stages. Actual selection is recorded only from host-generated evidence; see [Model routing](MODEL_ROUTING.md). Model choice does not change role ownership or approval gates.

## Shared practice ownership

- `discovery-interview.md` owns dependency-aware decision interviews shared by Intent and Spec; it does not replace requirement classification.
- `coverage.md` classifies accepted rules versus verification examples and consequential questions.
- `project-context.md` owns generated project-map trust/freshness and role-specific context consumption; `sdlc-setup map` owns generation.
- `learning.md` owns evidence scope, lesson durability, recurrence thresholds, enforcement layers and differential specimen proof contracts for the opt-in `sdlc-reflect` and `sdlc-correct` skills; `scripts/collect_lessons.py` owns deterministic recurrence scanning across local `.sdlc/changes/*` records.
- `smallest-change.md` owns the shared approach-selection ladder, pass-through wrapper collapse and `shortcut:` bounded-simplification markers used by Architect and Developer.
- `tdd.md` owns test-seam guidance, RED/GREEN/REFACTOR and TDD evidence.
- `delegation.md` owns role-owned delegation decisions and worker contracts, plan-to-dispatch boundaries, actual worker dispatch, safe parallel execution and independent Reviewer isolation.
- `review.md` owns human decision policy and review handoff cards, including Architect plan review.
- Role files own role procedures and outputs; `runtime.md` owns Coordinator invariants (including `FALSIFICATION_PROBE` mediation and Cycle-2 `Premise Reset`); `modes.md` owns mode, task-record persistence and Extended state/approval policy.

## Learning boundary

`sdlc-reflect` and `sdlc-correct` are optional maintenance skills, not SDLC roles or workflow stages. `sdlc-reflect` is strictly proposal-only: it reviews selected task evidence (optionally aggregating local `.sdlc/changes/*` records via `scripts/collect_lessons.py`) and proposes scoped improvements without editing files, changing model routing or creating PRs. When the owner explicitly invokes `sdlc-correct` on an approved lesson or recurring mistake, it implements the highest practical guardrail (`L1_arch` → `L2_types` → `L3_lint` → `L4_test`, reserving path-scoped `L5_scoped_rule` as last resort), proves it against both a failing negative specimen and the passing repository, and dispatches an independent `sdlc-reviewer` check before reporting `GUARDRAIL_PROOF`.

## Task-record ownership

The normative persistence and state-transition contract lives in `core/modes.md`; the human-facing location and file guide is [Task records](TASK_RECORDS.md). Project context is a separate, optional navigation layer under `.ai-sdlc/context/`; it never replaces task records or source evidence.

## Evidence and authority

Feature evidence follows the accepted AC revision through plan, code, tests and review. Bug evidence follows the original expected/actual symptom through diagnosis, repair, regression tests and review. Spike evidence supports a bounded verdict and stops before production implementation.

Verification and review are tied to each relevant Git root's current snapshot, including dirty changes and relevant untracked files. A code change invalidates affected verification; a post-review change requires fresh verification and review.

A scoped implement/fix request may authorize ordinary local edits. Plan approval is not edit authority. Commits, pushes, merges, installs, secrets, cloud changes, production migrations and deployment require separate authorization.

## Multi-repository work

Classify each root as VISIBLE, RELEVANT, EDIT_APPROVED or EXCLUDED. Keep one accepted AC set and one task record, track evidence per root, and order delivery by actual integration dependencies. Visibility alone never grants edit access.
