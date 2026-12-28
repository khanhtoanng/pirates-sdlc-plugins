# Changelog

## Unreleased reliability changes

- Verify required checks across modes and bind manual logs, roots and approvals to reviews.
- Align repair limits, transition retries and multi-session evaluation with the runtime.
- Require a host-provided reviewer export. See [migration](MIGRATION.md#evidence-bound-review).
- Replay CLI risk escalation and concurrent booking behavior in temporary copies.

## 0.17.0-rc.1 (unreleased)

- Added Standard task records, baseline-aware review and advisory Claude Code hooks.
- Consolidated four skills, inline planning, independent review and schema 5 routing.
- Added opt-in workspace commands, local usage counts and a unified evaluation catalog.
- See [Migration](MIGRATION.md) for command changes.

## 0.16.0-rc.1

- Unify planning under a read-only agent. Add separate inline and model trials with evidence gates.
- Verify per-root quality, manual evidence and review digests. Retire setup configuration generation.

- Add opt-in context discovery, compact handoffs and controlled planning comparisons.
- Scaffold the approved Python/SQLite starter with build, contract and acceptance checks.
- Preserve failed checks for owner-reviewed regression proposals.
- Add manual `sdlc-scaffold` and a read-only CLI for checking approved new paths, collisions and copied files in a single root.
- Require an explicit independent pass for greenfield review submission. Re-check scaffold output on Implementation and Review submission and approval.
- Add three manual skills and an opt-in [Extended Feature profile](GREENFIELD.md) with stage file hashes and cross-table acceptance checks.
- Support review before the first Git commit, reject broken revisions and block sensitive tracked diffs. Exclude environment variants from context and learning. Offer complete-only context packets.
- Discover both unit suites in CI and run offline evaluator self-tests.

## 0.12.0 — closed-loop guardrails, simplification receipts and adversarial review probes

- Added the explicit opt-in `sdlc-correct` skill and `scripts/collect_lessons.py` to convert recurring evidenced mistakes ($\ge 2$ independent local `.sdlc/changes/*` occurrences or 1 critical safety failure) into verified guardrails while keeping `sdlc-reflect` strictly proposal-only.
- Enforced differential specimen verification (`GUARDRAIL_PROOF` receipt requiring a failing negative specimen with self-healing remediation text followed by a passing clean codebase check and independent `sdlc-reviewer` review) and path-scoped `L5_scoped_rule` fallbacks over root prompt bloat.
- Strengthened `smallest-change.md`, Architect, Developer and Reviewer contracts with `Subtract before you add`, single-caller pass-through wrapper bans, Ponytail-style `shortcut: <limit>, <when to upgrade>` bounded-simplification receipts, Cycle-2 `Premise Reset` (`Attack the Premise`), and Coordinator-mediated `FALSIFICATION_PROBE` checks via the bounded `verifier` profile.
- Expanded `tests/evals/` to 16 blinded host cases across 7 seeded fixtures (`ledger_api`, `payout_review_repo`), adding trace forensics for `guardrail_red_before_green`, AST pass-through wrapper grading, Reviewer seeded-defect sensitivity checks, and a Windows `taskkill` fallback in `run.py`.

## 0.11.0 — Claude Code and Cursor only

- **Breaking:** removed Codex and GitHub Copilot (CLI and VS Code) support: the portable root `plugin.json`, `.agents/plugins/marketplace.json`, `com.github.copilot/` agents, the Codex and Copilot host adapters, their model-routing adapters and their eval-runner code paths. See the [migration guide](MIGRATION.md).
- Claude Code: complete manifest metadata (author, homepage, repository, keywords) and an enriched `ai-sdlc-local` marketplace entry; documented persistent install with `/plugin marketplace add` and `/plugin install`.
- Cursor: complete manifest metadata (`displayName`, author, repository, keywords), a new `.cursor-plugin/marketplace.json`, and `readonly: true` on the Reviewer agent so Cursor enforces read-only review instead of relying on instructions alone.
- Validation now checks both hosts' manifests and marketplaces, version parity, Reviewer read-only configuration, and that no removed-host files or references remain.
- Fixed `test_context_bundle.py` failing on Windows checkouts with CRLF line endings.

## 0.10.1

- Reviewer independence is Coordinator-supplied from host dispatch evidence; review input is a SHA-256-pinned diff and relevant untracked content.
- Align Quick Reviewer payload, planning-role dispatch, dependency-safe interview rounds and explicit `sdlc-work` invocation.
- Use evidence-based security-bug mode selection while keeping independent review mandatory; apply a three-cycle repair cap in all modes.
- Clarify task-record snapshot exclusions, pre-existing test failures, Spike decision-brief reuse and canonical status vocabulary.
- Align Copilot host discovery, Codex fallback skill copies and removed-reference checks; extend static validation for these contracts.

## 0.10.0

- Added approval-first `sdlc-setup map` generation for a compact, source-tracked project context bundle; Architect, Developer and Reviewer consume it with live-source verification.

- Added a shared decision-driven discovery interview for Intent and Spec, with dependency-aware question rounds and explicit recommendations. Existing `coverage.md` remains the sole requirement classifier.
- Added the opt-in `sdlc-reflect` skill and shared evidence-scoped learning policy. Reflection proposes improvements only; it does not scan unrelated transcripts, mutate shared instructions, change model routing or open PRs.
- Added seven manual eval scenarios for discovery quality, unnecessary questioning, evidence scope, recurrence and promotion safeguards. Bumped plugin manifests to 0.10.0.

- Added a central role-based model router: Intent, Spec and Architect/Plan request Claude Opus 5.5; `host_default` omits per-role effort overrides without promising numeric inheritance, and Coordinator-owned receipts require host evidence.
- Added host-native Opus stage-agent profiles, route observability, offline routing-policy tests and maintainer documentation.
- Added a prioritized improvement roadmap based on the eval review and Cursor pstack patterns.
- Tightened the host eval routing contract so the first non-empty line of the final assistant answer must be the exact `SDLC_ROUTE` header; added regression cases for prose-first and paraphrased headers.

- Made Spec output human-first: one authoritative acceptance-criteria table with full observable rules, per-AC source/basis labels, separate verification examples, concise scope and consequential decisions.
- Made Architect Feature plans actionable: summary-first implementation table mapping each task to actual file operations/paths, specific code responsibilities, ACs and genuine blockers; added explicit unknown-path behavior and a compact Bug repair-plan format.
- Aligned human review handoffs with the Spec and plan tables and added illustrative Spec and Architect plan examples.

## 0.9.0 — smallest complete change

- Added a shared smallest-complete-solution decision ladder to Architect and Developer, preferring removal, existing project capabilities, platform/standard-library features and installed dependencies before adding the minimum necessary code.
- Required concrete justification for new dependencies, abstractions, wrappers, options and configuration; preserved safety and accepted behavior over minimizing line count.
- Strengthened caller/consumer impact tracing and evidence-based Bug root-cause repair, including verification of affected callers.
- Clarified that Developer may simplify implementation within approved outcomes and boundaries, while material design or plan changes still return through Architect and the Coordinator.
- Reorganized human documentation around a documentation index, user guide, host guide, task-record guide and evaluation guide; retained compatibility links for older pages.
- Made `.sdlc/changes/<task-id>/` the canonical location for all durable plugin-generated task records. External tickets, PRs and ADRs are source references, not alternate plugin-state stores.
- Defined Quick, Standard and Extended persistence behavior and one task home for multi-repository work.
- Clarified host plugin discovery, installation, automated runner coverage and actual Reviewer delegation.
- Added migration guidance for tasks created before the canonical task-record policy.

## 0.8.0 — consolidated modes and role workflows

- Clarified Quick, Standard and Extended behavior, including revision-aware Extended approval, pause/resume and invalidation.
- Standardized Feature, Bug and Spike role sequences and Extended artifact maps.
- Made each role instruction self-contained with its own procedure, checklist, output and exit conditions.
- Combined Developer implementation and verification; kept Reviewer independent and evidence-based.
- Expanded workflow, artifact-path and host-behavior evaluation coverage.

## 0.7.0 — Extended approvals and executable evaluations

- Added approval at every applicable Extended stage, with durable state and resume checks.
- Added opt-in host execution, independent file/state checks and multi-turn fixtures.
- Added offline validation and grader tests; no automatic paid model calls, hooks or MCP installation.

## 0.6.0 — task routing and stage contracts

- Separated task type (`feature | bug | spike`) from mode (`auto | quick | standard | extended`).
- Added Feature AC, Bug reproduction/regression and Spike decision/STOP contracts.
- Added verification, snapshot freshness, scope/authority and multi-repository rules.
- Added route examples, behavioral eval scenarios and evidence scoring.

## 0.5.0 — local-first plugin runtime

- Replaced project-harness generation with one plugin and the `sdlc-work`, `sdlc-setup` and `sdlc-doctor` skills.
- Added multi-repository coordination, host adapters, local installation guidance and evaluation tooling.
