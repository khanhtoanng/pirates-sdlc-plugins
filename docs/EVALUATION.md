# Evaluation

[cases.json](../tests/evals/cases.json) nests executable host cases under their scenarios. [grade.py](../tests/evals/grade.py) scores observations and host turns. Offline checks use synthetic data and local fixtures.

    python tests/evals/validate_contracts.py
    python tests/evals/grade.py --self-test
    python tests/evals/run.py --selftest
    python -m unittest discover -s tests/evals
    python -m unittest discover -s tests/evals/research
    python tests/evals/research/blind_judge.py --selftest-offline

Research includes [routing labels](../tests/evals/research/routing_labels.json) and the [blind quality rubric](../tests/evals/research/QUALITY_RUBRIC.md). Keep current defaults unless safety, authority and review gates hold and local usage evidence supports a change. Report uncertainty and missing evidence. Standard host scenarios still need dedicated fixtures and authorized host runs.

The standard_dirty_resume case starts with local README changes. The harness captures a separate baseline before the first turn and verifies the task capture against it. Each turn runs in a new session. Rescoring uses the recorded live decision and digest because the copied workspace has a different absolute root. The Extended Feature case ends with verified independent review in the implementation approval turn.
