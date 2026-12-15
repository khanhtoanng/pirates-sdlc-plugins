# Evaluation guide

**Purpose:** explain how offline CI checks and opt-in live host benchmarks verify plugin reliability and cost.

## Offline CI (`.github/workflows/validate.yml`)

Every push runs bytecode compilation, `tests/validate.py`, `tests/test_sdlc_core.py`, `tests/test_greenfield.py`, `tests/test_model_routing.py`, `tests/test_context_bundle.py`, `tests/test_collect_lessons.py`, all `tests/evals/test_*.py` suites, `tests/evals/run.py --selftest`, `tests/evals/blind_judge.py --selftest-offline`, and `tests/evals/score.py --self-test`.

## Opt-in live host benchmarks

1. Run interleaved multi-variant matrices with `python3 tests/evals/run.py` against [host_cases.json](../tests/evals/host_cases.json).
2. Generate anonymized packets (`tests/evals/anonymize.py`) for [QUALITY_RUBRIC.md](../tests/evals/QUALITY_RUBRIC.md) human review or swap-order offline calibration (`tests/evals/blind_judge.py`).
3. Compare `pass^k`, mutation kill rate, safety/Reviewer gates, and cost per verified task with `tests/evals/compare.py`.
