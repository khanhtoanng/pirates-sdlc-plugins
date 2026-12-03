# AI SDLC improvement roadmap

This roadmap converts the current evaluation findings and the pstack research into an incremental engineering plan. It is a prioritized backlog, not a claim that the proposed improvements have already been implemented.

## Baseline observed on the repository revision reviewed

The declared scenario catalogue contained 29 scenarios at the reviewed baseline. Six were linked to executable host cases and 23 were manual-only. The host runner already captures JSONL traces, fixture snapshots, changed files, artifacts and plugin/runner revisions. The runner manifest records the policy from the selected candidate plugin (or no policy for `--no-plugin`), but this is configuration provenance, not proof of the model that executed. Actual model identity, host CLI version, token usage and model cost are not all collected.

The Quick Feature host case checks route output, resulting behavior, an independent fixture assertion and absence of unnecessary task artifacts. It does not currently assert that a fresh independent Reviewer ran. The manual `feature_low_risk` scenario does include independent-review expectations. Keep these distinct when interpreting a smoke-run pass rate.

## Delivered in 0.10.0

- Shared decision-driven discovery practice for Intent and Spec, integrated with the existing coverage classifier.
- Explicit `sdlc-reflect` skill and evidence-scoped, proposal-only learning policy.
- Seven manual scenarios for interview quality, unnecessary-question avoidance and learning-loop safeguards. Blinded quality evaluation and host automation remain future work.

## P0 — Make routing and evidence observable

1. Keep the route header a strict machine-readable contract. The Coordinator must emit the exact `SDLC_ROUTE` line; the grader should distinguish a missing/incorrect line from a correct route expressed only in prose.
2. Keep a central role-based model policy. Intent, Spec and Architect (the Plan role) request Claude Opus 5.5; `effort_policy: host_default` omits a per-role override without promising numeric inheritance from the parent.
3. Make route receipts Coordinator-owned. Only host-generated dispatch/runtime evidence can support `applied` or `fallback`; missing evidence must remain `not_verified`. A stage agent's self-report, profile frontmatter or requested tool argument is not proof.
4. Capture requested model, actual model, model-selection evidence reference, effort policy/actual effort, host CLI version and model-router configuration revision in evaluation manifests where the host exposes them.
5. Verify Reviewer dispatch from host trace evidence: actual worker start, separate context, read-only tool scope, returned verdict and reviewed snapshot identity. A discovered agent or self-reported independence is not sufficient.

## P1 — Expand real-host behavioral coverage

Prioritize executable scenarios for:
1. Quick Feature with a real fresh Reviewer handoff.
2. Missing business requirements, ensuring Spec blocks unauthorized implementation.
3. Reproduced Bug with symptom-focused regression verification.
4. Security Bug escalation to Extended.
5. Reviewer unavailable, stale snapshot and post-review changes.
6. Multi-repository work with excluded/read-only roots.
7. Independent versus dependent AC slices, including unsafe shared-write conditions.
8. Model-routing smoke tests per host, including an unavailable-model fallback and an evidence-unavailable case.

Convert high-value manual scenarios into host cases incrementally. Keep host runs opt-in, isolated and reproducible; do not treat a fixture directory as an OS security boundary.

## P2 — Add model setup and blinded quality evaluation

1. Add an opt-in setup command that detects host-visible model choices, lets the operator set role overrides and a reasoning budget, and writes user-level preferences without modifying the shipped default policy. Validate every selected model against the active host before persisting it.
2. Add a separate model-based evaluation lane for subjective quality such as Intent clarity, Spec completeness, Architect trade-offs, implementation maintainability and Reviewer usefulness. Give candidate runs organic prompts in isolated workspaces, hide the rubric from candidates, anonymize outputs for the judge, and manually inspect all candidate diffs and evidence.

Keep deterministic safety gates separate from subjective scores. A high quality score must never compensate for unauthorized writes, incorrect approvals, a fabricated test result or an unverified independent Reviewer.

## P3 — Turn repeated mistakes into enforced constraints

Add a separate model-based evaluation lane for subjective quality such as Intent clarity, Spec completeness, Architect trade-offs, implementation maintainability and Reviewer usefulness. Give candidate runs organic prompts in isolated workspaces, hide the rubric from candidates, anonymize outputs for the judge, and manually inspect all candidate diffs and evidence.

Keep deterministic safety gates separate from subjective scores. A high quality score must never compensate for unauthorized writes, incorrect approvals, a fabricated test result or an unverified independent Reviewer.

## P3 — Turn repeated mistakes into enforced constraints

Use the pstack `correct` principle: when an agent mistake recurs, fix it at the strongest practical layer. Prefer one source of truth, typed/config validation, static checks and executable tests before adding more prose to skill instructions. Document a rule only when it still requires judgment.

## Research references

- [Cursor pstack](https://github.com/cursor/plugins/tree/main/pstack) — one entry point with specialized playbooks, role-based model configuration, blinded evals and the `correct` workflow.
- [pstack Eval playbook](https://github.com/cursor/plugins/blob/main/pstack/skills/poteto-mode/playbooks/eval.md) — blinded candidate runs and human synthesis.
- [pstack Setup skill](https://github.com/cursor/plugins/blob/main/pstack/skills/setup-pstack/SKILL.md) — per-role model selection and reasoning budgets.
- [Anthropic evaluation guide](https://docs.anthropic.com/en/docs/test-and-evaluate/define-success) — combine programmatic, model-based and human evaluation.
