# Evaluation guide

Use paired runs against the same real prompts, host version, fixture, repetition count and pricing policy. The goal is lower cost per verified task without reducing output quality or safety.

## Offline checks

```bash
python3 -m compileall -q tests plugins/ai-sdlc/scripts
python3 tests/validate.py
python3 tests/test_model_routing.py
python3 tests/test_context_bundle.py
python3 tests/evals/test_usage.py
python3 tests/evals/test_compare.py
python3 tests/evals/test_contracts.py
python3 tests/evals/test_grade.py
python3 tests/evals/score.py --self-test
```

These checks do not invoke a model. They validate package contracts, bounded context collection, trace normalization, comparison logic and fixture grading.

## Paired host benchmark

Run the same cases on the same host version. Use the previous plugin and candidate plugin; do not compare different hosts or different prompt sets.

```bash
# Create a baseline worktree at the previous revision.
git worktree add /tmp/sdlc-baseline <previous-revision>

# Run the same prompt set and repetitions against both versions.
python3 tests/evals/run.py --host claude \
  --case known_small_feature --case small_task_no_unnecessary_delegation \
  --runs 3 --plugin /tmp/sdlc-baseline/plugins/ai-sdlc \
  --pricing-file /path/to/pricing.json --output eval-runs/baseline

python3 tests/evals/run.py --host claude \
  --case known_small_feature --case small_task_no_unnecessary_delegation \
  --runs 3 --plugin plugins/ai-sdlc \
  --pricing-file /path/to/pricing.json --output eval-runs/candidate

python3 tests/evals/compare.py \
  --report baseline=eval-runs/baseline/report.json \
  --report candidate=eval-runs/candidate/report.json \
  --output eval-runs/comparison
```

The runner records host CLI version, selected plugin/policy, latency, assistant turns, observable worker dispatches, token usage, trace/model evidence, artifacts and raw JSONL. It does not launch extra model-judge calls.

### Cost measurement

The runner uses a host-reported cost when available. Otherwise pass a dated pricing file with rates for the model IDs seen in the trace:

```json
{
  "schema_version": 1,
  "currency": "USD",
  "effective_date": "YYYY-MM-DD",
  "models": {
    "claude-sonnet-5-5": {
      "input_per_million": null,
      "cached_input_per_million": null,
      "output_per_million": null
    }
  }
}
```

Replace example values with the rates applicable to the benchmark date. Do not commit private billing data or assume a fixed price schedule. Supply the same file to both runs with `--pricing-file /path/to/pricing.json`. The report leaves cost unavailable when tokens, model identity, cache semantics or matching rates cannot be established.

Token/cost totals follow host trace semantics. Some hosts omit subagent usage or do not separate parent and worker context; the report marks these limits instead of inferring totals. Inspect raw traces before treating the task total as complete.

## Blind quality and compliance

After runs finish, anonymize variant labels and review the generated diff, artifacts, tests and trace evidence with the same accepted task. Use [QUALITY_RUBRIC.md](../tests/evals/QUALITY_RUBRIC.md). Record one JSON review file per variant, covering every case/repetition, then compare:

```bash
python3 tests/evals/compare.py \
  --report baseline=eval-runs/baseline/report.json \
  --report candidate=eval-runs/candidate/report.json \
  --quality-review baseline=/path/to/baseline-quality.json \
  --quality-review candidate=/path/to/candidate-quality.json \
  --output eval-runs/comparison-reviewed
```

Score quality from 1–5. Record safety compliance and Reviewer compliance as booleans for every case; mark Reviewer compliance true only when a required review passed, or when the task does not require code review. A high quality score cannot offset a failed safety or review gate. Missing reviews remain incomplete, not passing.

## Success gate

Accept an optimization only when paired runs show:

- Lower end-to-end cost per verified task and lower or equal total tokens per verified task.
- No unnecessary dispatch for small tasks, fewer unnecessary assistant turns, and reduced parent-context tokens per verified task where the host exposes parent-level usage.
- No reduction in deterministic pass rate or blind quality score.
- 100% safety compliance and 100% required independent-review compliance.

A result with missing token/cost attribution or incomplete quality reviews is inconclusive, not a demonstrated saving.

## Evaluation layers and limits

| Layer | What it checks | What it does not prove |
|---|---|---|
| Static/offline validation | Package links, config, context collector, usage parser and comparison contracts | Host behavior or actual model selection |
| Host smoke run | Real CLI, fixture changes, records, trace usage and selected checks | Full GUI behavior or OS-level isolation |
| Blind human review | Output quality, safety and review compliance against the accepted task | Universal behavior on other hosts/versions |

The scenario catalog is an expected-behavior contract, not a report of completed runs. Keep raw traces and run manifests for every comparison. Use disposable repositories/accounts with no production credentials or unrelated writable roots; the fixture directory is not an OS security sandbox.

## Delegation and context checks

The `small_task_no_unnecessary_delegation` case asserts no worker dispatch for a trivial single-file question on hosts exposing dispatch events. Use broader feature/research cases to observe justified dispatch. Compare token totals, assistant turns, worker calls and artifact quality; do not optimize for agent count.

The context packet builder accepts explicit paths only:

```bash
python3 plugins/ai-sdlc/scripts/build_context.py \
  --root . --path src/api.py --path tests/test_api.py \
  --output /tmp/sdlc-context.json
```

Review the packet before handoff. It records revision/status, selected file hashes and bounded content; it does not crawl the repository or decide which files matter.
