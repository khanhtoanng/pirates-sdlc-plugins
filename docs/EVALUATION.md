# Evaluation guide

**Purpose:** explain how offline CI checks and opt-in live host benchmarks verify plugin reliability and cost.

## Offline CI (`.github/workflows/validate.yml`)

Every push compiles the scripts and runs `tests/validate.py`, unittest discovery separately in `tests` and `tests/evals` (including generated variant smoke tests), `tests/evals/run.py --selftest`, `tests/evals/blind_judge.py --selftest-offline`, and `tests/evals/score.py --self-test`.

## Opt-in live host benchmarks

1. Run interleaved multi-variant matrices with `python3 tests/evals/run.py` against [host_cases.json](../tests/evals/host_cases.json).
2. Generate anonymized packets (`tests/evals/anonymize.py`) for [QUALITY_RUBRIC.md](../tests/evals/QUALITY_RUBRIC.md) human review or swap-order offline calibration (`tests/evals/blind_judge.py`).
3. Compare `pass^k`, mutation kill rate, safety/Reviewer gates, and cost per verified task with `tests/evals/compare.py`.

## Paired experiments

Freeze one reviewed tree and keep host version, parent model, effort, permissions, fixtures and pricing fixed. Use separate output directories. Only the historical context comparison needs full Git history.

1. Use `--study inline` with a parent matching the control planner. Compare isolated versus inline work at the same observed model.
2. Use `--study planning` with isolated dispatch fixed. The only policy difference is the routine planning choice. High-risk diagnosis stays deep.
3. Before spending, each generated tree runs its own route, committed quality policy and Extended submission. Record content digests. Smoke each host before five interleaved pilot repetitions. For the combined trial, use the inline candidate with the selected routine parent and the same parent in the control.
4. Inspect stage-level requests, child IDs, observed models, outcomes and trace references. Missing lifecycle events, unknown usage, aggregate-only models and overridden choices cannot establish a win. Confirm required reviews against the integrated digest. Blind replies, artifacts and diffs for human scoring. A timed-out mutant is inconclusive.


```sh
python3 tests/evals/run.py --host claude --coding-model "$MODEL" --study context --runs 5 --output eval-runs/context
python3 tests/evals/compare.py --matrix eval-runs/context --output eval-runs/report
```

The context study interleaves Session 1, local discovery, shorter handoffs and both. Use `--study planning` separately to compare low-risk planning against the default. Use `--suite routing-dev` or `--suite routing-test` for blinded requests. Keep families together. Maintainers should adjudicate disputed [labels](../tests/evals/routing_labels.json) before using them for rollout.

Inspect `observations` and `success_gates.*.rollout` in comparison.json. Missing evidence keeps the baseline. Review first-four read coverage, critical defects, p95 duration and paired intervals alongside all-attempt tokens and cost per verified task. Supply blind quality reviews with `--quality-review LABEL=PATH`.

For an opt-in local packet, run `build_context.py --discover --expand 4 --path <contract> --require-complete --handoff --output <temp>`. Repeat `--path` for required evidence. Discovery ranks Git changes and static Python imports, callers and tests. Expand omitted paths as needed. Independent review always receives the full pinned snapshot.
