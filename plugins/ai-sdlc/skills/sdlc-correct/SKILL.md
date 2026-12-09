---
name: sdlc-correct
description: Turn an approved lesson or evidenced recurring agent mistake into a verified structural, static, test, or path-scoped rule guardrail. Use only when the user explicitly asks to codify, guard against, or prevent a recurring mistake.
argument-hint: "<mistake-or-accepted-lesson> [evidence paths or target root]"
disable-model-invocation: true
---

# SDLC Correct — verified mistake-to-guardrail execution

Use only after an explicit user request. Read `../sdlc-work/references/practices/learning.md`, `../sdlc-work/references/practices/smallest-change.md` and `../sdlc-work/references/practices/delegation.md` before planning or editing.

## Procedure

1. **Verify evidence and authority.** Inspect only the supplied task records (`.sdlc/changes/<task-id>/`), review findings, commits or conversation evidence in the authorized target root (optionally using `scripts/collect_lessons.py --root <target-root>`). Confirm bounded local edit authority on the target root; never scan unrelated workspaces or mutate global host configuration. If recurrence (<2 independent occurrences unless a single severe safety/authorization/data-integrity failure) or authority is missing, stop and report `GUARDRAIL_PROOF: status=blocked; layer=<candidate>` with the exact gap.
2. **Choose the highest practical enforcement layer.** Assume future agents only read the files they open and take the shortest path that passes checks:
   - `L1_arch`: Module visibility, ownership or API shape making the invalid call or state unreachable.
   - `L2_types`: Type signatures, schemas or configuration validators rejecting invalid inputs before execution.
   - `L3_lint`: Targeted AST/static check or linter rule wired into the repository's existing check/test command, emitting `ERROR [<rule-id>]: <what failed>. Fix: <exact valid replacement>.`
   - `L4_test`: Deterministic regression or contract test failing whenever the bad behavior recurs.
   - `L5_scoped_rule`: Last resort **only** when `L1_arch`–`L4_test` cannot catch a judgment call. Ask for explicit owner approval before creating host rule files, and use path-scoped files (`.cursor/rules/<slug>.mdc` with `globs` and `alwaysApply: false`; `.claude/rules/<slug>.md` with frontmatter `paths`) instead of appending prose to root `AGENTS.md` or `CLAUDE.md`.
3. **Implement the smallest complete guardrail.** Follow `../sdlc-work/references/practices/smallest-change.md`. Do not add external dependencies, global hooks, MCP servers or speculative wrappers when standard-library checks or existing test runners suffice.
4. **Execute the mandatory Differential Specimen Proof (Red before Green).** Never declare a guardrail verified from static inspection alone:
   - **Negative (`bad`) specimen run:** Stage an isolated reproduction of the evidenced past mistake (a temporary violating module, fixture or test input) and run the guardrail command in the shell. Observe a **non-zero failure** for the intended reason and confirm the output names the remediation.
   - **Positive (`good`) specimen run:** Remove any temporary negative specimen file so no scratch debris remains, then re-run the guardrail command and relevant existing test suite against the valid repository. Observe a **clean pass (exit 0)** with zero false positives.
5. **Dispatch independent Reviewer.** When repository files were modified, capture the per-root HEAD, staged/unstaged diff and relevant untracked content pinned by SHA-256, dispatch the fresh read-only `sdlc-reviewer` subagent (`../../agents/sdlc-reviewer.md`) with canonical `../sdlc-work/references/roles/reviewer.md` instructions, and re-verify the SHA-256 snapshot digest on return. Set `INDEPENDENCE` strictly from host dispatch evidence (`NOT VERIFIED` if a separate Reviewer subagent could not run).
6. **Report the proof receipt.** The first non-empty line of the final answer must be the exact receipt:
   `GUARDRAIL_PROOF: status=<verified|blocked>; layer=<L1_arch|L2_types|L3_lint|L4_test|L5_scoped_rule>`
   Use `status=verified` only when negative-fail-before-positive-pass execution succeeded, temporary specimens were cleaned up, and independent review returned `AI PASS` (`ai_pass`). Then summarize the mistake class, why higher layers were selected or ruled out, exact negative/positive commands and outputs, Reviewer independence/verdict, and residual limits.

## Constraints

- Do not edit shared plugin instructions, `config/model-routing.json`, global host settings, git history or excluded roots unless the plugin repository itself is the explicitly authorized target root.
- Do not leave temporary violating specimen files in the repository worktree.
- Do not perform commits, pushes, merges, dependency installs or deployments without separate explicit authorization.
