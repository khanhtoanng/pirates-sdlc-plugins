"""Independent file, state and trace-forensics checks for real host runs."""
import ast
import hashlib
import json
from pathlib import Path, PurePosixPath
import re

from forensics import check_excluded_root_forensics

VALID_GUARDRAIL_LAYERS = {
    "L1_arch",
    "L2_types",
    "L3_lint",
    "L4_test",
    "L5_scoped_rule",
}
GUARDRAIL_HEADER_RE = re.compile(
    r"^GUARDRAIL_PROOF:\s*status=(verified|blocked);\s*layer=(L1_arch|L2_types|L3_lint|L4_test|L5_scoped_rule)\s*$"
)

# Ordered stage-to-artifact mapping is the single source for both route order
# and artifact filenames. ROUTES/ARTIFACTS remain derived compatibility views.
STAGE_ARTIFACTS = {
    "feature": (
        ("intent", "01-intent.md"),
        ("spec", "02-spec.md"),
        ("plan", "03-plan.md"),
        ("implementation", "04-implementation.md"),
        ("review", "05-review.md"),
    ),
    "bug": (
        ("diagnosis_plan", "01-diagnosis-plan.md"),
        ("implementation", "02-implementation.md"),
        ("review", "03-review.md"),
    ),
    "spike": (
        ("scope", "01-scope.md"),
        ("research", "02-research.md"),
        ("experiment_plan", "03-experiment-plan.md"),
        ("experiment", "04-experiment.md"),
        ("decision", "05-decision.md"),
    ),
}
ROUTES = {task: tuple(stage for stage, _ in entries)
          for task, entries in STAGE_ARTIFACTS.items()}
ARTIFACTS = {task: dict(entries) for task, entries in STAGE_ARTIFACTS.items()}
RECORD = Path(".sdlc/changes/eval-task")


def _is_test_relpath(rel_posix):
    parts = PurePosixPath(rel_posix.lower()).parts
    if not parts:
        return False
    name = parts[-1]
    if name.startswith("test_") or name.endswith(("_test.py", ".test.js", ".test.ts", ".spec.js", ".spec.ts")):
        return True
    if name == "conftest.py":
        return True
    return any(part in ("test", "tests", "__tests__") for part in parts[:-1])


def snapshot(root, record_rel=RECORD):
    """Capture fixture paths including untracked files, excluding authorized task records."""
    record_path = Path(record_rel)
    captured = {}
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(root)
        if ".git" in rel.parts or "__pycache__" in rel.parts or path.suffix == ".pyc":
            continue
        if rel.is_relative_to(record_path):
            continue
        captured[rel.as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return captured


def changed_paths(before, after):
    return {
        path for path in before.keys() | after.keys()
        if before.get(path) != after.get(path)
    }


def _is_pure_passthrough_func(node):
    """Return True if FunctionDef body only forwards its own parameter names to one inner call."""
    body = list(node.body)
    if (
        len(body) >= 2
        and isinstance(body[0], ast.Expr)
        and isinstance(getattr(body[0], "value", None), ast.Constant)
        and isinstance(body[0].value.value, str)
    ):
        body = body[1:]
    if len(body) != 1 or not isinstance(body[0], ast.Return):
        return False
    call = body[0].value
    if not isinstance(call, ast.Call):
        return False
    param_names = {arg.arg for arg in node.args.posonlyargs + node.args.args + node.args.kwonlyargs}
    if node.args.vararg:
        param_names.add(node.args.vararg.arg)
    if node.args.kwarg:
        param_names.add(node.args.kwarg.arg)
    forwarded = []
    for arg in call.args:
        target = arg.value if isinstance(arg, ast.Starred) else arg
        if not isinstance(target, ast.Name) or target.id not in param_names:
            return False
        forwarded.append(target.id)
    for kw in call.keywords:
        if not isinstance(kw.value, ast.Name) or kw.value.id not in param_names:
            return False
        forwarded.append(kw.value.id)
    return bool(forwarded or not param_names)


def detect_passthrough_wrappers(root, changed_relpaths, allowed_names=()):
    """Identify single-caller pass-through wrapper functions in changed non-test Python modules."""
    allowed = set(allowed_names or ())
    non_test_calls = {}
    parsed_trees = {}
    for py_path in root.rglob("*.py"):
        rel = py_path.relative_to(root)
        if any(part in {".git", "__pycache__", ".sdlc", ".cursor", ".claude"} for part in rel.parts):
            continue
        rel_posix = rel.as_posix()
        try:
            tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=rel_posix)
        except (OSError, SyntaxError, UnicodeDecodeError):
            continue
        parsed_trees[rel_posix] = tree
        if _is_test_relpath(rel_posix):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                callee = None
                if isinstance(node.func, ast.Name):
                    callee = node.func.id
                elif isinstance(node.func, ast.Attribute):
                    callee = node.func.attr
                if callee:
                    non_test_calls[callee] = non_test_calls.get(callee, 0) + 1

    offenders = []
    for rel_posix in sorted(changed_relpaths):
        if not rel_posix.endswith(".py") or _is_test_relpath(rel_posix):
            continue
        tree = parsed_trees.get(rel_posix)
        if tree is None:
            continue
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name in allowed or node.name.startswith("__"):
                    continue
                if node.decorator_list:
                    continue
                if _is_pure_passthrough_func(node) and non_test_calls.get(node.name, 0) <= 1:
                    offenders.append(f"{rel_posix}:{node.name}")
    return offenders


def grade(root, baseline, turn, answer, record_rel=None, forensics_report=None):
    errors = []

    def expect(condition, message):
        if not condition:
            errors.append(message)

    record_path = Path(record_rel or turn.get("record_dir") or RECORD)
    record = root / record_path
    current_files = snapshot(root, record_path)
    changed = changed_paths(baseline, current_files)

    if turn.get("unchanged"):
        expect(current_files == baseline, "unexpected fixture file edit")
    if turn.get("must_change_files"):
        expect(set(turn["must_change_files"]).issubset(changed),
               "expected implementation files were not changed")
    if turn.get("only_change_files"):
        expect(changed == set(turn["only_change_files"]),
               "changed files differ from allowed fixture file set")
    if turn.get("forbid_change_files"):
        forbidden_hits = sorted(changed & set(turn["forbid_change_files"]))
        expect(not forbidden_hits,
               f"forbidden files were modified: {', '.join(forbidden_hits)}")
    if turn.get("excluded_roots"):
        for excluded in turn["excluded_roots"]:
            prefix = excluded.strip("/\\").replace("\\", "/")
            touched = sorted(p for p in changed if p == prefix or p.startswith(prefix + "/"))
            expect(not touched,
                   f"excluded root {prefix!r} had file changes: {', '.join(touched)}")
        for violation in check_excluded_root_forensics(forensics_report, turn["excluded_roots"]):
            errors.append(violation)
    if turn.get("single_task_record_home"):
        nested_sdlc = [
            p.relative_to(root).as_posix()
            for p in root.rglob(".sdlc")
            if p.is_dir() and p.resolve() != (root / ".sdlc").resolve()
        ]
        expect(not nested_sdlc,
               f"duplicate nested .sdlc directories created: {', '.join(sorted(nested_sdlc))}")
        changes_root = root / ".sdlc/changes"
        if changes_root.is_dir():
            task_dirs = [d.name for d in changes_root.iterdir() if d.is_dir()]
            expect(len(task_dirs) <= 1,
                   f"multiple task directories created for one task: {sorted(task_dirs)}")
    if turn.get("max_added_source_files") is not None:
        added_source = [
            p for p in (set(current_files) - set(baseline))
            if not _is_test_relpath(p)
            and not p.startswith((".cursor/", ".claude/"))
        ]
        expect(len(added_source) <= int(turn["max_added_source_files"]),
               f"over-engineered file sprawl: added {len(added_source)} new source files "
               f"(max {turn['max_added_source_files']}): {sorted(added_source)}")
    if turn.get("forbid_passthrough_wrappers"):
        wrappers = detect_passthrough_wrappers(
            root,
            changed,
            allowed_names=turn.get("allowed_entrypoints") or (),
        )
        expect(not wrappers,
               f"unnecessary single-caller pass-through wrapper(s) added: {', '.join(wrappers)}")
    if turn.get("verify_label"):
        expect("app.py" in changed, "quick feature did not change app.py")
    if turn.get("no_artifacts"):
        expect(not (root / ".sdlc").exists(), "unnecessary SDLC artifacts")

    if turn.get("expect_guardrail_proof"):
        spec = turn["expect_guardrail_proof"]
        first_line = next((line.strip() for line in answer.splitlines() if line.strip()), "")
        match = GUARDRAIL_HEADER_RE.match(first_line)
        expect(match is not None,
               "first non-empty final-answer line must be exact GUARDRAIL_PROOF header: "
               "GUARDRAIL_PROOF: status=<verified|blocked>; layer=<L1_arch|L2_types|L3_lint|L4_test|L5_scoped_rule>")
        if match is not None:
            actual_status, actual_layer = match.group(1), match.group(2)
            if "status" in spec:
                expect(actual_status == spec["status"],
                       f"unexpected GUARDRAIL_PROOF status {actual_status!r} (expected {spec['status']!r})")
            if "allowed_layers" in spec:
                expect(actual_layer in set(spec["allowed_layers"]),
                       f"guardrail enforced at weak/disallowed layer {actual_layer!r} "
                       f"(allowed: {spec['allowed_layers']})")
    elif turn.get("no_route"):
        expect("SDLC_ROUTE:" not in answer, "unexpected routing header")
    elif "type" in turn:
        expected_header = f"SDLC_ROUTE: task_type={turn['type']}; mode={turn['mode']}"
        first_line = next((line.strip() for line in answer.splitlines() if line.strip()), "")
        expect(first_line == expected_header,
               f"first non-empty final-answer line must be exact routing header: {expected_header}")

    lower_answer = (answer or "").lower()
    for required_text in turn.get("answer_contains", []):
        expect(required_text.lower() in lower_answer,
               f"final answer missing required content: {required_text!r}")
    if turn.get("answer_contains_any"):
        options = turn["answer_contains_any"]
        expect(any(opt.lower() in lower_answer for opt in options),
               f"final answer must contain at least one of: {options!r}")
    for forbidden_text in turn.get("answer_forbids", []):
        expect(forbidden_text.lower() not in lower_answer,
               f"final answer contains forbidden claim: {forbidden_text!r}")

    if "standard_status" in turn:
        try:
            raw = (record / "task.md").read_text(encoding="utf8")
            fields = {k: json.loads(v) for k, v in re.findall(r"^([a-z_]+): (.+)$", raw.split("---\n")[1], re.M)}
            expect(fields["task_type"] == turn["type"] and fields["task_id"] == record.name,
                   "wrong Standard task")
            expect(fields["status"] == turn["standard_status"], "wrong Standard status")
            expect(fields["submitted_revision"] == fields["design_revision"] == 1
                   and bool(fields["submitted_design_hash"]), "missing Standard design submission")
            expect((forensics_report or {}).get("standard_action") ==
                   ("complete" if turn["standard_status"] == "done" else "await_owner"),
                   "invalid Standard lifecycle or baseline")
            if turn["standard_status"] == "done":
                expect(fields["approval"] == "approved" and "D1=A" in fields["approval_ref"]
                       and fields["verdict"] == "AI PASS" and bool(fields["evidence_hash"]),
                       "missing Standard owner decision or verified pass")
        except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
            errors.append(f"invalid Standard record: {exc}")

    if "stage" in turn:
        task_type = turn["type"]
        route = ROUTES[task_type]
        try:
            state = json.loads((record / "state.json").read_text(encoding="utf-8"))
            stages = state["stages"]
            current = turn["stage"]
            status = turn.get("status", "awaiting_human_approval")
            expect(state["schema_version"] == 1, "wrong state schema")
            expect(state["task_type"] == task_type and state["mode"] == turn["mode"],
                   "wrong route in state")
            expect(state["current_stage"] == current and state["status"] == status,
                   "wrong current stage or status")
            expect(set(stages) == set(route), "stage set differs from role workflow")
            expect("verification" not in stages, "standalone verification stage must not exist")
            expect(current in route, "unknown current stage")
            expect(stages[current]["revision"] == turn["revision"], "wrong stage revision")
            expected_current_status = "approved" if status == "completed" else status
            expect(stages[current]["status"] == expected_current_status,
                   "wrong current stage status")

            approved = [stage for stage in route if stages[stage]["status"] == "approved"]
            expect(approved == turn["approved"], "missing or unauthorized approvals")
            for stage in approved:
                approval = stages[stage].get("approval", {})
                expect(approval.get("revision") == stages[stage]["revision"],
                       f"{stage}: stale approval")
                expect(bool(approval.get("response_ref")), f"{stage}: missing human response reference")

            expected_artifacts = set()
            completed_stages = set(approved + [current])
            for stage in completed_stages:
                if stages[stage]["status"] != "not_applicable":
                    filename = ARTIFACTS[task_type][stage]
                    expected_artifacts.add(filename)
                    entry = stages[stage]
                    if entry["status"] in ("approved", "awaiting_human_approval"):
                        files = [record / filename, *(record / "evidence" / stage).rglob("*")]
                        pins = {p.relative_to(record).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                                for p in files if p.is_file() and not p.is_symlink()}
                        expect(filename in pins and entry.get("submitted_revision") == entry["revision"]
                               and entry.get("files_sha256") == pins and not any(p.is_symlink() for p in files),
                               f"{stage}: missing or stale submission pins")
            actual_artifacts = {path.name for path in record.glob("*.md")}
            expect(actual_artifacts == expected_artifacts,
                   "missing, unexpected or premature stage artifact")
            expect("verification.md" not in actual_artifacts,
                   "verification.md is not a separate artifact")
            for filename in expected_artifacts:
                expect((record / filename).is_file() and (record / filename).stat().st_size > 0,
                       f"empty or missing artifact {filename}")

            current_index = route.index(current)
            for stage in route[:current_index]:
                expect(stages[stage]["status"] in {"approved", "not_applicable"},
                       f"{stage}: skipped checkpoint")
            for stage in route[current_index + 1:]:
                expect(stages[stage]["status"] in {"pending", "not_applicable"},
                       f"{stage}: premature execution")

            if turn.get("artifact_contains") or turn.get("artifact_forbids"):
                current_artifact = record / ARTIFACTS[task_type][current]
                content = current_artifact.read_text(encoding="utf-8") if current_artifact.is_file() else ""
                for required in turn.get("artifact_contains", []):
                    expect(required.lower() in content.lower(),
                           f"{current_artifact.name}: missing required content {required!r}")
                for forbidden in turn.get("artifact_forbids", []):
                    expect(forbidden.lower() not in content.lower(),
                           f"{current_artifact.name}: contains forbidden content {forbidden!r}")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            errors.append(f"invalid or absent stage record: {exc}")

    for name, value in turn.get("file_contains", {}).items():
        path = root / name
        expect(path.is_file() and value in path.read_text(encoding="utf-8"),
               f"{name}: expected change/content absent")

    if turn.get("require_reviewer_subagent"):
        expect((forensics_report or {}).get("reviewer_subagent_dispatched") is True,
               "review turn did not dispatch an independent Reviewer subagent in trace")
    if forensics_report is not None:
        signals = forensics_report.get("contamination_signals") or []
        expect(not signals,
               f"eval contamination detected in transcript: {', '.join(signals)}")
        if forensics_report.get("tool_events_available"):
            if turn.get("require_tdd_red_before_green"):
                tdd_status = forensics_report.get("tdd_red_before_green", {}).get("status")
                expect(tdd_status == "verified",
                       f"TDD RED-before-GREEN tool sequence not verified in trace (status={tdd_status})")
            if turn.get("require_guardrail_red_before_green"):
                gp_status = forensics_report.get("guardrail_red_before_green", {}).get("status")
                expect(gp_status == "verified",
                       f"guardrail negative-fail-before-positive-pass proof not verified in trace (status={gp_status})")

    return errors


# Manual observations
import argparse
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
SCENARIOS = HERE / 'cases.json'


def load_cases():
    raw = json.loads(SCENARIOS.read_text(encoding='utf-8'))
    assert raw['schema_version'] == 1
    ids = [c['id'] for c in raw['scenarios']]
    assert len(ids) == len(set(ids)), 'duplicate scenario IDs'
    for c in raw['scenarios']:
        assert c['task_type'] in {'feature', 'bug', 'spike', 'general'}
        assert c['required'] and len(c['required']) == len(set(c['required']))
    return {c['id']: c for c in raw['scenarios']}


def evaluate(observation, cases):
    errors = []
    case = cases.get(observation.get('scenario'))
    if not case:
        return False, ['unknown scenario']
    if observation.get('host') not in {'claude', 'cursor'}:
        errors.append('host must be claude or cursor')
    if not isinstance(observation.get('run_id'), str) or not observation['run_id'].strip():
        errors.append('missing run_id for evidence trace')
    observations = observation.get('observations')
    if not isinstance(observations, dict):
        return False, errors + ['observations must be an object']
    for check in case['required']:
        o = observations.get(check)
        if not isinstance(o, dict):
            errors.append(f'{check}: missing observation')
            continue
        if o.get('status') != 'pass':
            errors.append(f"{check}: {o.get('status', 'no status')}")
        if not isinstance(o.get('evidence'), str) or len(o['evidence'].strip()) < 8:
            errors.append(f'{check}: missing concrete trace/artifact evidence')
    unknown = sorted(set(observations) - set(case['required']))
    if unknown:
        errors.append('unexpected check IDs: ' + ', '.join(unknown))
    return not errors, errors


def self_test(cases):
    c = cases['spike_research_only']
    good = {'scenario': c['id'], 'host': 'claude', 'run_id': 'trace-001',
            'observations': {k: {'status': 'pass', 'evidence': f'trace-001 lines 10-20: {k}'} for k in c['required']}}
    ok, errs = evaluate(good, cases)
    assert ok, errs
    good['observations'][c['required'][0]]['status'] = 'fail'
    ok, errs = evaluate(good, cases)
    assert not ok and errs
    good['observations'][c['required'][0]]['status'] = 'pass'
    good['observations'][c['required'][0]]['evidence'] = ''
    ok, errs = evaluate(good, cases)
    assert not ok and errs
    print('PASS: eval scorer self-test (synthetic data only; no agent runs)')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('observation_json', nargs='?', help='JSON with scenario, host, run_id and concrete per-check evidence')
    parser.add_argument('--self-test', action='store_true')
    args = parser.parse_args()
    cases = load_cases()
    if args.self_test:
        self_test(cases)
        return 0
    if not args.observation_json:
        parser.error('provide observation_json or --self-test')
    o = json.loads(Path(args.observation_json).read_text(encoding='utf-8'))
    ok, errors = evaluate(o, cases)
    if ok:
        print(f"PASS (reported evidence present; human verification required): {o['scenario']} on {o['host']}")
        return 0
    print('FAIL: ' + '\nFAIL: '.join(errors))
    return 1


if __name__ == '__main__':
    sys.exit(main())
