# Evaluation

[cases.json](../tests/evals/cases.json) nests executable host cases under their scenarios. [grade.py](../tests/evals/grade.py) scores observations and host turns. Offline checks use synthetic data and local fixtures.

    python tests/evals/validate_contracts.py
    python tests/evals/grade.py --self-test
    python tests/evals/run.py --selftest
    python -m unittest discover -s tests/evals
    python -m unittest discover -s tests/evals/research
    python tests/evals/research/blind_judge.py --selftest-offline

Research includes [routing labels](../tests/evals/research/routing_labels.json) and the [blind quality rubric](../tests/evals/research/QUALITY_RUBRIC.md). Keep current defaults unless safety, authority and review gates hold and local usage evidence supports a change. Report uncertainty and missing evidence. The multi-turn Standard fixture is available for authorized host runs.

The standard_dirty_resume case starts with local README changes. The harness captures a separate baseline before the first turn and verifies the task capture against it. Each turn runs in a new session. Rescoring uses the recorded live decision and digest because the copied workspace has a different absolute root. The Extended Feature case ends with verified independent review in the implementation approval turn.

## Repeatable behavior checks

From the repository root run `python3 tests/test_behavior_replay.py` with Python 3.12 and Git. The same tests run in core unittest discovery. They use local project copies, no model calls and no external services. A nonzero exit means that at least one baseline, negative control or recovery step disagreed with the expected behavior.

| User journey | Before the mutation | Deliberate change in the temporary copy | Expected observation and recovery |
|---|---|---|---|
| Pirates CLI, next-action with --risk | A scoped Quick request escalates to Extended. The equivalent low-risk request implements. | Ignore the risk flag. | Only the high-risk answer changes to implement. Restore the flag and observe escalation again. |
| Booking, duplicate slot | The first client confirms and the second sees conflict. The integration test races two writers and reloads the winner. | Return confirmed for a duplicate. | Unit and integration fail, the client observes the wrong answer, Standard rejects the submission. Restore the source and verify both repositories. |
| Standard resume | Save a baseline with a dirty client README, submit D1 and approve A. | Resume without permission, later change the service after verified completion. | Renew the grant, preserve the README, close with a synthetic host export, then reject the stale service result. |

The CLI test uses the actual Pirates package. The booking case drives a separate generated client against the shipped SQLite starter. Refresh the explicit mutation if the source shape changes. The tests reject no-op mutations.
