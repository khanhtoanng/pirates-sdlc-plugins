# Evaluation guide

**Purpose:** explain how offline CI checks and opt-in live host benchmarks verify plugin reliability and cost.

## Offline CI (`.github/workflows/validate.yml`)

Every push runs bytecode compilation, `tests/validate.py`, `tests/test_sdlc_core.py`, `tests/test_greenfield.py`, `tests/test_model_routing.py`, `tests/test_context_bundle.py`, `tests/test_collect_lessons.py`, all `tests/evals/test_*.py` suites, `tests/evals/run.py --selftest`, `tests/evals/blind_judge.py --selftest-offline`, and `tests/evals/score.py --self-test`.

## Opt-in live host benchmarks

1. Run interleaved multi-variant matrices with `python3 tests/evals/run.py` against [host_cases.json](../tests/evals/host_cases.json).
2. Generate anonymized packets (`tests/evals/anonymize.py`) for [QUALITY_RUBRIC.md](../tests/evals/QUALITY_RUBRIC.md) human review or swap-order offline calibration (`tests/evals/blind_judge.py`).
3. Compare `pass^k`, mutation kill rate, safety/Reviewer gates, and cost per verified task with `tests/evals/compare.py`.

## Session 2 experiments

Keep the Session 1 defaults until repeated host results support a change. With full Git history, a configured host and a fixed coding model, use separate output directories.

```sh
python3 tests/evals/run.py --host claude --coding-model "$MODEL" --study context --runs 5 --output eval-runs/context
python3 tests/evals/compare.py --matrix eval-runs/context --output eval-runs/report
```

The context study interleaves Session 1, local discovery, shorter handoffs and both. Use `--study planning` separately to compare low-risk planning against the default. Use `--suite routing-dev` or `--suite routing-test` for blinded requests. Keep families together. Maintainers should adjudicate disputed [labels](../tests/evals/routing_labels.json) before using them for rollout.

Inspect `observations` and `success_gates.*.rollout` in comparison.json. Missing evidence keeps the baseline. Review first-four read coverage, critical defects, p95 duration and paired intervals alongside all-attempt tokens and cost per verified task. Supply blind quality reviews with `--quality-review LABEL=PATH`.

For an opt-in local packet, run `build_context.py --discover --expand 4 --path <contract> --require-complete --handoff --output <temp>`. Repeat `--path` for required evidence. Discovery ranks Git changes and static Python imports, callers and tests. Expand omitted paths as needed. Independent review always receives the full pinned snapshot.
