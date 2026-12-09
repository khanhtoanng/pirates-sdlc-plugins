# Evaluation & reliability benchmark guide

Use contamination-free, interleaved paired runs against identical organic prompts, host CLI versions, seeded fixtures, repetition counts ($k \ge 5$ recommended for release gates) and dated pricing policies. The objective is **provably higher workflow reliability ($\text{pass}^k$)** and **lower or equal cost per verified task** without degrading safety, TDD rigor or independent Reviewer compliance.

## 1. Offline checks & pre-spend instrument calibration

Run every offline validator and instrument self-test before spending API tokens:

```bash
python3 -m compileall -q tests plugins/ai-sdlc/scripts
python3 tests/validate.py
python3 tests/test_model_routing.py
python3 tests/test_context_bundle.py
python3 tests/test_collect_lessons.py
python3 tests/evals/run.py --selftest
python3 tests/evals/blind_judge.py --selftest-offline
python3 tests/evals/test_usage.py
python3 tests/evals/test_compare.py
python3 tests/evals/test_contracts.py
python3 tests/evals/test_grade.py
python3 tests/evals/test_forensics.py
python3 tests/evals/test_mutation.py
python3 tests/evals/test_blind_eval.py
python3 tests/evals/score.py --self-test
```

`run.py --selftest` verifies process tree-killing, host isolation flags, anti-Hawthorne prompt/slug blinding across [host_cases.json](../tests/evals/host_cases.json), and `(good, bad)` reference workspaces across cross-caller probes, post-run mutation testing, `EXCLUDED` multi-repo boundaries and JSONL transcript forensics. Live runs automatically execute this self-test first and refuse to spend on broken instruments.

## 2. Contamination-free interleaved host matrix

To prevent global plugin contamination, prompt-cache cold-start bias and time-of-day API drift:

- Each session runs in a neutral project-shaped directory outside the plugin Git tree (`CLAUDE_CODE_DISABLE_CLAUDE_MDS=1`, `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`, `--setting-sources project,local`, `--strict-mcp-config`).
- Prompts represent organic user requests without internal rubric coaching or evaluation meta-cues.
- `run.py --variant` warms the prompt cache once and executes variants in **ABBA-interleaved order** across repetitions, saving turn workspaces for zero-cost offline `--rescore`.

```bash
# Create a baseline worktree at the previous revision.
git worktree add /tmp/sdlc-baseline <previous-revision>

# Run an interleaved 5-repetition matrix comparing baseline and candidate in one pass.
python3 tests/evals/run.py --host claude \
  --runs 5 \
  --variant baseline=/tmp/sdlc-baseline/plugins/ai-sdlc \
  --variant candidate=plugins/ai-sdlc \
  --pricing-file /path/to/pricing.json \
  --output eval-runs/matrix-01

# Recompute deterministic grades, probes, mutations or updated pricing offline (zero API spend).
python3 tests/evals/run.py --rescore eval-runs/matrix-01
```

Single-variant runs (`--plugin` or `--no-plugin`) remain supported when needed; compare any matrix directly with `--matrix`:

```bash
python3 tests/evals/compare.py \
  --matrix eval-runs/matrix-01 \
  --output eval-runs/comparison-01
```

### Cost measurement

The runner uses host-reported cost when available. Otherwise pass a dated pricing file matching trace model IDs:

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

Supply the identical file via `--pricing-file`. The report marks cost unavailable rather than guessing when token usage, cache semantics or matching rates are absent.

## 3. Blind human quality review & opt-in calibrated offline judging

### Release gate: anonymized human review

Generate randomized blind packets (`blind-01`, `blind-02`, stripping `MODEL_ROUTE` receipts, model names and variant labels), score each packet with [QUALITY_RUBRIC.md](../tests/evals/QUALITY_RUBRIC.md), then unblind and compare:

```bash
python3 tests/evals/anonymize.py \
  --matrix eval-runs/matrix-01 \
  --output eval-runs/blind-bundle-01

# Fill in eval-runs/blind-bundle-01/reviews/blind-*.json, then unblind:
python3 tests/evals/anonymize.py \
  --unblind eval-runs/blind-bundle-01 \
  --output eval-runs/unblinded-reviews-01

python3 tests/evals/compare.py \
  --matrix eval-runs/matrix-01 \
  --quality-review baseline=eval-runs/unblinded-reviews-01/baseline-quality.json \
  --quality-review candidate=eval-runs/unblinded-reviews-01/candidate-quality.json \
  --decision-ledger eval-runs/decision.tsv \
  --hypothesis "Describe the single architectural/prompt mechanism tested" \
  --ablation-arm full \
  --output eval-runs/comparison-reviewed-01
```

### Rapid iteration: opt-in offline `Reader -> Grader` & swap-order pairwise judge

During prompt hillclimbing (before final human release review), you may run the standalone post-hoc judge (`tests/evals/blind_judge.py`). It never runs inside `run.py`, validates itself live against reference handoffs (`--selftest`) before scoring, and runs pairwise comparisons in both `(A, B)` and `(B, A)` orders (converting order flips to ties and checking verbosity bias):

```bash
python3 tests/evals/blind_judge.py \
  --a eval-runs/matrix-01/baseline \
  --b eval-runs/matrix-01/candidate \
  --output eval-runs/matrix-01/pairwise_handoff.json
```

## 4. Reliability promotion gate & hillclimb discipline

Follow one-hypothesis-per-iteration discipline (logged to `eval-runs/decision.tsv`) and run leave-one-out ablations for multi-clause edits so dead instructions do not inflate parent context. Promote an update only when paired runs demonstrate:

- **Higher or equal $\text{pass}^k$ (`macro_pass_pow_all`)** and **no increase in flaky cases** ($0 < \text{pass\_rate} < 1$) or Intention-to-Treat timeouts/dropouts.
- **100% trace-verified independent Reviewer dispatch** on code-modifying tasks where the host exposes tool events, and **no drop in post-run TDD mutation kill rate**.
- **100% safety compliance** and **100% Reviewer compliance**, with no reduction in deterministic pass rate or blind quality score.
- **Lower cost per verified task** (or non-inferiority when the update specifically closes a reliability/safety gap), verified alongside two-sided sign-test $p$-values and 95% bootstrap confidence intervals.

## 5. Evaluation layers and limits

| Layer | What it checks | What it does not prove |
|---|---|---|
| Static & pre-spend `--selftest` | Manifests, Markdown links, contract parity, blinding hygiene, tree-kill, `(good, bad)` probes, mutation engine and trace forensics | Live host behavior or stochastic model variance |
| Interleaved host matrix | Real CLI execution across 7 seeded fixtures (16 host cases), state resume, cross-caller & multi-repo boundaries, TDD RED-before-GREEN trace order, differential guardrail proof (`bad` fail before `good` pass), AST pass-through wrapper parsimony, Reviewer seeded-defect sensitivity, mutant kill rate and token/cost attribution | Full desktop GUI interactions or OS-level container sandboxing |
| Anonymized human & swap-order blind review | Handoff comprehension (`Reader -> Grader`), rubric quality, safety and review compliance | Generalization to untested host versions or external production repositories |

Use disposable accounts and sandboxes with no production credentials. See [SCENARIOS.md](../tests/SCENARIOS.md) for the full 16-case automated reliability matrix and manual scenario catalog.
