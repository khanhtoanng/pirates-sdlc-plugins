---
name: sdlc-correct
description: Turn an approved lesson or evidenced recurring agent mistake into a verified structural, static, test, or path-scoped rule guardrail. Use only when the user explicitly asks to codify, guard against, or prevent a recurring mistake.
argument-hint: "<mistake-or-accepted-lesson> [evidence paths or target root]"
disable-model-invocation: true
---

# sdlc-correct — Mistake-to-Guardrail Enforcement

**Purpose:** turn an owner-approved recurring mistake into the strongest executable guardrail (`L1_arch`–`L4_test`, or path-scoped `L5_scoped_rule` last) and prove it fails on bad code and passes on clean code.

## Steps

1. Read `../sdlc-work/references/practices/learning.md` and `../sdlc-work/references/practices/smallest-change.md`.
2. Confirm edit authority and recurrence ($\ge 2$ independent occurrences via `collect_lessons.py`, or 1 severe safety/data failure). If missing, stop with `GUARDRAIL_PROOF: status=blocked; layer=<candidate>`.
3. Implement the smallest complete guardrail at the highest practical layer (`L1_arch` → `L2_types` → `L3_lint` emitting `ERROR [<id>]: <violation>. Fix: <replacement>.` → `L4_test`; ask explicit approval before creating path-scoped `L5_scoped_rule`).
4. **Differential Specimen Proof (Red before Green):**
   - Stage an isolated violating (`bad`) specimen, run the check, and observe non-zero failure with remediation output.
   - Remove temporary specimen files, re-run the check and test suite on the clean repo, and observe exit 0.
5. Follow the [coordinator review gate](../sdlc-work/SKILL.md#3-review-gate-every-feature-or-bug-code-change) with the guardrail contract and both proof results. Require an independent pass on the unchanged snapshot.
6. Line 1 of the final answer must be exact: `GUARDRAIL_PROOF: status=<verified|blocked>; layer=<L1_arch|L2_types|L3_lint|L4_test|L5_scoped_rule>` (verified with `sdlc_core.py lint-handoff --kind guardrail`).
