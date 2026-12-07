"""Independent file, state and trace-forensics checks for real host runs."""
import hashlib
import json
from pathlib import Path, PurePosixPath

from forensics import check_excluded_root_forensics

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
            if not _is_test_relpath(p) and not p.startswith(".cursor/")
        ]
        expect(len(added_source) <= int(turn["max_added_source_files"]),
               f"over-engineered file sprawl: added {len(added_source)} new source files "
               f"(max {turn['max_added_source_files']}): {sorted(added_source)}")
    if turn.get("verify_label"):
        expect("app.py" in changed, "quick feature did not change app.py")
    if turn.get("no_artifacts"):
        expect(not (root / ".sdlc").exists(), "unnecessary SDLC artifacts")

    if turn.get("no_route"):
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
                    expected_artifacts.add(ARTIFACTS[task_type][stage])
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

    if forensics_report is not None:
        signals = forensics_report.get("contamination_signals") or []
        expect(not signals,
               f"eval contamination detected in transcript: {', '.join(signals)}")
        if forensics_report.get("tool_events_available"):
            if turn.get("require_reviewer_subagent"):
                expect(forensics_report.get("reviewer_subagent_dispatched") is True,
                       "review turn did not dispatch an independent Reviewer subagent in trace")
            if turn.get("require_tdd_red_before_green"):
                tdd_status = forensics_report.get("tdd_red_before_green", {}).get("status")
                expect(tdd_status == "verified",
                       f"TDD RED-before-GREEN tool sequence not verified in trace (status={tdd_status})")

    return errors
