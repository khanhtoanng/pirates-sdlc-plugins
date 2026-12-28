from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re

import quality
from sensitive_paths import is_sensitive as is_sensitive_path

from .contracts import (
    LintViolation,
    MAX_REPAIR_CYCLES,
    OPTIONAL_STAGES,
    STAGE_ARTIFACTS,
    VALID_MODES,
    VALID_REQUESTED_MODES,
    VALID_STAGE_STATUSES,
    VALID_TASK_TYPES,
    _safe_inside_root,
    _validate_task_id,
)
from .greenfield import SCAFFOLD_MANIFEST, _inspect_scaffold, _scaffold_files, template_manifest
from .snapshot import capture_snapshot
from .lint import _plan_ids, _review_fields, _section, _table, lint_artifact

def init_task_state(
    root: Path,
    task_id: str,
    task_type: str,
    mode: str = "extended",
    requested_mode: str = "extended",
    mode_reason: str = "explicit",
    request_ref: str = "user_request",
    edit_scope: list[str] | None = None,
    *,
    greenfield: bool = False,
) -> Path:
    _validate_task_id(task_id)
    if greenfield and (task_type, mode) != ("feature", "extended"):
        raise ValueError(LintViolation("GREENFIELD_ROUTE", "Invalid greenfield route",
                                       "Use --task-type feature --mode extended").format())
    if task_type not in STAGE_ARTIFACTS:
        raise ValueError(
            LintViolation(
                "INVALID_TASK_TYPE",
                f"Invalid task_type '{task_type}'",
                f"Use one of {', '.join(VALID_TASK_TYPES)}",
            ).format()
        )
    if mode not in VALID_MODES or requested_mode not in VALID_REQUESTED_MODES:
        raise ValueError(
            LintViolation(
                "INVALID_MODE",
                f"Invalid mode='{mode}' or requested_mode='{requested_mode}'",
                "Use mode in (quick, standard, extended) and requested_mode in (auto, quick, standard, extended)",
            ).format()
        )
    task_dir = _safe_inside_root(root, Path(".sdlc/changes") / task_id)
    state_path = task_dir / "state.json"
    if task_dir.exists():
        raise ValueError(
            LintViolation(
                "TASK_ID_COLLISION",
                f"Task directory '{task_dir}' already exists",
                "Choose a unique task-id suffix or resume the existing task directory",
            ).format()
        )
    route = STAGE_ARTIFACTS[task_type]
    first_stage, _ = route[0]
    stages = {}
    for idx, (stage_name, artifact_name) in enumerate(route):
        stages[stage_name] = {
            "status": "in_progress" if idx == 0 else "pending",
            "revision": 1 if idx == 0 else 0,
            "artifact": artifact_name,
            "evidence": [],
            "approval": None,
        }
    payload = {
        "schema_version": 1,
        "task_id": task_id,
        "task_type": task_type,
        "requested_mode": requested_mode,
        "mode": mode,
        "mode_reason": mode_reason,
        "current_stage": first_stage,
        "status": "in_progress",
        "repair_cycles": 0,
        "premise_resets": [],
        "request_ref": request_ref,
        "repository_roots": [root.resolve().name],
        "edit_scope": edit_scope or [],
        "stages": stages,
    }
    # Resolve actual repository paths at initialization. Legacy scope labels are grants, not paths.
    roots = [root.resolve()]
    for scope in edit_scope or []:
        selected = root.resolve() / scope
        if (selected / ".git").exists() or Path(scope).is_absolute():
            if selected.is_symlink() or not selected.is_dir():
                raise ValueError("QUALITY_ROOT: use a real edit root")
            if selected.resolve() not in roots:
                roots.append(selected.resolve())
    if len(set(r.name for r in roots)) != len(roots):
        raise ValueError("QUALITY_ROOT: ambiguous repository names")
    if len(roots) > 1:
        payload["repository_roots"] = [r.name for r in roots]
        payload["additional_roots"] = [str(r) for r in roots[1:]]
    if greenfield:
        payload["greenfield"] = True
    task_dir.mkdir(parents=True, exist_ok=False)
    state_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return state_path


def _stage_files(task_dir: Path, task_type: str, stage: str) -> dict[str, str]:
    """Pin the canonical artifact plus the entire optional stage evidence directory."""
    base = task_dir / "evidence"
    folder = base / stage
    artifact = task_dir / dict(STAGE_ARTIFACTS[task_type])[stage]
    paths = [artifact]
    for directory in (base, folder):
        if directory.is_symlink() or (directory.exists() and not directory.is_dir()):
            raise ValueError(f"Expected a real directory at {directory.name}")
    if folder.exists():
        # Inspect each entry before descending. An unreadable directory must fail closed.
        pending = [folder]
        while pending:
            for path in sorted(pending.pop().iterdir()):
                rel = path.relative_to(task_dir)
                if path.is_symlink() or is_sensitive_path(rel) or ".git" in rel.parts:
                    raise ValueError(f"Excluded evidence path {rel}")
                if path.is_dir():
                    pending.append(path)
                else:
                    paths.append(path)
    hashes = {}
    for path in paths:
        rel = path.relative_to(task_dir).as_posix()
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Expected regular file {rel}")
        hashes[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashes


def _check_pins(task_dir: Path, state: dict, names: list[str]) -> list[LintViolation]:
    stages = state["stages"]
    for name in names:
        entry = stages[name]
        if entry["status"] not in ("awaiting_human_approval", "approved"):
            continue
        try:
            revision = entry["revision"]
            if not entry.get("files_sha256") or entry.get("submitted_revision") != revision:
                raise ValueError("missing or stale submission pins, reopen and obtain fresh approval")
            if entry["status"] == "approved":
                app = entry.get("approval")
                if (not isinstance(app, dict) or app.get("stage") != name or app.get("revision") != revision
                        or not isinstance(app.get("response_ref"), str) or not app["response_ref"].strip()):
                    return [LintViolation("STALE_OR_EMPTY_APPROVAL", f"{name} r{revision} lacks matching approval",
                                          "Reopen and approve the exact revision")]
            live = _stage_files(task_dir, state["task_type"], name)
            pinned = entry["files_sha256"]
            if live == pinned:
                if name == "implementation":
                    _verify_checks(task_dir, state)
                    if entry.get("verified_snapshot"):
                        roots = _review_roots(task_dir, state)
                        if entry["verified_snapshot"] != capture_snapshot(roots).sha256:
                            raise ValueError("source drift: repeat verification and request a fresh review")
                if name == "review" and entry.get("snapshot_bound"):
                    _verify_review(task_dir, state)
                continue
            if isinstance(pinned, dict):
                changed = sorted(key for key in live.keys() | pinned.keys() if live.get(key) != pinned.get(key))
                reason = f"changed files {changed[:5]}"
            else:
                reason = "invalid file hashes"
        except (ValueError, OSError) as exc:
            reason = str(exc)
        return [LintViolation("EVIDENCE_DRIFT", f"{name} r{entry['revision']}: {reason}",
                              f"Restore the files or reopen {name} with --status in_progress --bump-revision")]
    return []


def _template_policy(task_dir: Path, state: dict) -> str | None:
    if state.get("greenfield"):
        plan = state["stages"]["plan"]
        if plan["status"] == "approved" and SCAFFOLD_MANIFEST in plan.get("files_sha256", {}):
            manifest = json.loads((task_dir / SCAFFOLD_MANIFEST).read_bytes())
            if manifest == template_manifest():
                return manifest["files"][quality.POLICY]
    return None


def _review_roots(task_dir: Path, state: dict) -> list[Path]:
    home = task_dir.resolve().parents[2]
    roots = [home]
    for raw in state.get("additional_roots", []):
        root = Path(raw)
        if (not root.is_absolute() or root.resolve() != root or not (root / ".git").exists()
                or not any((home / scope).resolve() == root for scope in state.get("edit_scope", []))):
            raise ValueError(f"QUALITY_ROOT: missing or out-of-scope repository {root}")
        roots.append(root)
    if (len(roots) > 1 or len(state.get("repository_roots", [])) > 1) and [r.name for r in roots] != state["repository_roots"]:
        raise ValueError("QUALITY_ROOT: restore the approved repository list")
    return roots


MANUAL_CHECK = re.compile(r"^Command: (\S[^\n]*)\nOutcome: (PASS|FAIL)\nEvidence: (\S[^\n]*)$", re.M)


def _verify_checks(task_dir: Path, state: dict) -> None:
    roots = _review_roots(task_dir, state)
    text = (task_dir / state["stages"]["implementation"]["artifact"]).read_text()
    for root in roots:
        folder = task_dir / "evidence/implementation/quality"
        if root != roots[0]:
            folder /= root.name
        report = folder / quality.REPORT
        approved = _template_policy(task_dir, state) if root == roots[0] else None
        policy = quality.policy(root, approved_sha=approved)
        if policy or report.exists():
            quality.verify(root, folder, capture_snapshot([root]), config=policy)
            ref = report.relative_to(task_dir).as_posix()
            if f"Verification: {ref}" not in text.splitlines():
                raise ValueError(f"IMPL_VERIFICATION: cite Verification: {ref}")
        elif len(roots) > 1:
            section = _section(text, root.name)
            if not MANUAL_CHECK.search(section) and not re.search(r"^NOT RUN: \S", section, re.M):
                raise ValueError(f"QUALITY_MISSING: add manual evidence under ## {root.name}")


def _verify_review(task_dir: Path, state: dict) -> None:
    path = task_dir / state["stages"]["review"]["artifact"]
    snapshots = re.findall(r"^Snapshot: ([a-f0-9]{64})$", path.read_text(), re.M)
    roots = _review_roots(task_dir, state)
    if len(snapshots) != 1 or snapshots[0] != capture_snapshot(roots).sha256:
        raise ValueError("REVIEW_GATE: verify and request a fresh review of the current snapshot")
    implementation = (task_dir / state["stages"]["implementation"]["artifact"]).read_text()
    for root in roots:
        evidence = _section(implementation, root.name) if len(roots) > 1 else implementation
        if not quality.policy(root, approved_sha=_template_policy(task_dir, state) if root == roots[0] else None):
            outcomes = [m[2] for m in MANUAL_CHECK.finditer(evidence)]
            if not outcomes or "FAIL" in outcomes:
                raise ValueError(f"REVIEW_GATE: unresolved verification gap in {root.name}")


def _verify_scaffold(task_dir: Path, state: dict) -> None:
    if state.get("greenfield"):
        pins = state["stages"]["plan"]["files_sha256"]
        if SCAFFOLD_MANIFEST in pins:
            record = task_dir.resolve()
            if record.parts[-3:] != (".sdlc", "changes", state["task_id"]):
                raise ValueError("ERROR [SCAFFOLD_GATE]: Unexpected record path. Fix: Use the original task home.")
            _inspect_scaffold(record.parents[2], record, pins, verify=True)


def _submission(task_dir: Path, state: dict, stage: str) -> dict[str, str]:
    if stage in ("implementation", "review"):
        _verify_scaffold(task_dir, state)
    task_type = state["task_type"]
    try:
        hashes = _stage_files(task_dir, task_type, stage)
    except (ValueError, OSError) as exc:
        raise ValueError(LintViolation("INVALID_EVIDENCE", str(exc),
                                       "Use a regular stage file and safe local evidence").format()) from exc
    path = task_dir / dict(STAGE_ARTIFACTS[task_type])[stage]
    errors = lint_artifact(path, stage)
    if stage == "review" and (errors or "AI PASS" not in _review_fields(path.read_text(encoding="utf-8"))[1]):
        raise ValueError(LintViolation("REVIEW_GATE", "Review lacks one verified independent pass",
                                       "Keep blocked work open and request a fresh independent review").format())
    if errors:
        raise ValueError(errors[0].format())
    if stage == "implementation":
        _verify_checks(task_dir, state)
    if stage == "review":
        _verify_review(task_dir, state)
    if stage in ("spec", "plan"):
        rows = _table((task_dir / "02-spec.md").read_text(encoding="utf-8"), "Acceptance criteria")[1:]
        if not rows or any(re.search(r"\b(PROPOSED|UNKNOWN)\b", " ".join(row)) for row in rows):
            raise ValueError(LintViolation("AC_UNRESOLVED", "Spec contains unsettled rules",
                                           "Resolve each rule with the owner before submission").format())
        if stage == "plan":
            expected = {row[0] for row in rows}
            plan = path.read_text(encoding="utf-8")
            for section in ("Implementation tasks", "Verification"):
                actual = _plan_ids(plan, section)
                if actual != expected:
                    raise ValueError(LintViolation(
                        "AC_COVERAGE", f"{section} missing {sorted(expected-actual)}, unknown {sorted(actual-expected)}",
                        "Map every Spec AC ID in both Plan tables and remove unknown IDs").format())
            if state.get("greenfield") and SCAFFOLD_MANIFEST in hashes:
                _scaffold_files(task_dir, hashes)
    return hashes


def transition_stage(
    task_dir: Path,
    stage: str,
    new_status: str,
    bump_revision: bool = False,
    response_ref: str | None = None,
    premise_reset: str | None = None,
    repair: bool = False,
) -> dict:
    task_dir = Path(task_dir)
    state_path = task_dir / "state.json"
    errors = validate_state_dir(task_dir, reopening=stage if bump_revision else None)
    if errors:
        raise ValueError(errors[0].format())
    state = json.loads(state_path.read_text(encoding="utf-8"))
    task_type = state["task_type"]
    route = [s for s, _ in STAGE_ARTIFACTS[task_type]]
    if stage not in route:
        raise ValueError(
            LintViolation(
                "UNKNOWN_STAGE",
                f"Stage '{stage}' does not belong to '{task_type}' route {route}",
                f"Use one of {', '.join(route)}",
            ).format()
        )
    if new_status not in VALID_STAGE_STATUSES:
        raise ValueError(
            LintViolation(
                "INVALID_STAGE_STATUS",
                f"Invalid stage status '{new_status}'",
                f"Use one of {', '.join(VALID_STAGE_STATUSES)}",
            ).format()
        )
    idx = route.index(stage)
    stages = state["stages"]

    entry = stages[stage]
    prior = entry["status"]
    closing_review = stage == "review" and prior == "in_progress" and new_status == "approved"
    sealed = prior in ("awaiting_human_approval", "approved")
    if ((new_status == "approved" and not closing_review and (prior != "awaiting_human_approval" or bump_revision))
            or (sealed and new_status != "approved" and not bump_revision)
            or (bump_revision and new_status != "in_progress")
            or (new_status == "awaiting_human_approval" and prior != "in_progress")
            or new_status in ("pending", "invalidated")
            or (prior == "not_applicable" and not bump_revision)):
        raise ValueError(LintViolation(
            "GREENFIELD_GATE" if state.get("greenfield") else "STAGE_GATE",
            f"Cannot move {stage} from {prior} to {new_status}",
            "Submit before approving, or reopen with --status in_progress --bump-revision").format())
    for prev in route[:idx]:
        if stages[prev]["status"] != "approved" and not (
                prev in OPTIONAL_STAGES[task_type] and stages[prev]["status"] == "not_applicable"):
            raise ValueError(LintViolation("PREREQUISITE_GATE_UNMET", f"{prev} is incomplete",
                                           f"Obtain human approval for {prev} first").format())
    if (stage == "experiment"
            and (stages["experiment_plan"]["status"] == "not_applicable") != (new_status == "not_applicable")):
        raise ValueError("EXPERIMENT_GATE: skip both experiment stages or approve the experiment plan first")

    returning_from_review = stage == "implementation" and state["current_stage"] == "review"
    if new_status == "not_applicable":
        if stage not in OPTIONAL_STAGES[task_type]:
            raise ValueError(
                LintViolation(
                    "MANDATORY_STAGE_SKIP",
                    f"Stage '{stage}' is mandatory for '{task_type}' and cannot be marked not_applicable",
                    "Complete the stage artifact or change task_type if misrouted",
                ).format()
            )
        art_file = Path(task_dir) / stages[stage]["artifact"]
        if art_file.exists():
            raise ValueError(
                LintViolation(
                    "PLACEHOLDER_ARTIFACT_FORBIDDEN",
                    f"Optional not_applicable stage '{stage}' has file '{art_file.name}' on disk",
                    f"Remove '{art_file.name}' before marking '{stage}' not_applicable",
                ).format()
            )
        stages[stage]["status"] = "not_applicable"
        stages[stage]["revision"] = 0
        stages[stage]["approval"] = None
    else:
        if bump_revision or prior == "invalidated":
            entry["revision"] += 1
            entry["approval"] = None
            entry.pop("files_sha256", None)
            entry.pop("submitted_revision", None)
            entry.pop("verified_snapshot", None)
            entry.pop("snapshot_bound", None)
            for name in route[idx + 1:]:
                downstream = stages[name]
                if downstream["status"] != "pending":
                    downstream["status"] = "invalidated"
                    downstream["approval"] = None
                    downstream.pop("files_sha256", None)
                    downstream.pop("submitted_revision", None)
                    downstream.pop("verified_snapshot", None)
                    downstream.pop("snapshot_bound", None)
        elif entry["revision"] == 0:
            entry["revision"] = 1

        if new_status == "approved" and stage in ("implementation", "review"):
            _verify_scaffold(task_dir, state)

        if new_status == "awaiting_human_approval" or closing_review:
            entry["files_sha256"] = _submission(task_dir, state, stage)
            entry["submitted_revision"] = entry["revision"]
            if stage == "implementation":
                roots = _review_roots(task_dir, state)
                if all((root / ".git").exists() for root in roots):
                    entry["verified_snapshot"] = capture_snapshot(roots).sha256
            if stage == "review":
                entry["snapshot_bound"] = True

        if new_status == "approved":
            if closing_review:
                response_ref = "Verified independent review " + entry["artifact"]
            if not response_ref or not response_ref.strip():
                raise ValueError(
                    LintViolation(
                        "MISSING_APPROVAL_REF",
                        f"Approving '{stage}' requires a non-empty human response_ref",
                        "Pass --response-ref '<exact user approval text>'",
                    ).format()
                )
            entry["approval"] = {
                "stage": stage,
                "revision": entry["revision"],
                "response_ref": response_ref.strip(),
            }
        entry["status"] = new_status
        state["current_stage"] = stage
        all_done = all(stages[s]["status"] in ("approved", "not_applicable") for s in route)
        state["status"] = "completed" if all_done else new_status

    if returning_from_review or repair or premise_reset is not None:
        if stage != "implementation" or new_status != "in_progress":
            raise ValueError("REPAIR_STAGE: start a repair in implementation")
        premise_reset = premise_reset or ""
        cycles = int(state.get("repair_cycles", 0)) + 1
        if cycles > MAX_REPAIR_CYCLES:
            raise ValueError(
                LintViolation(
                    "REPAIR_CAP_EXCEEDED",
                    f"Repair cycle {cycles} exceeds the {MAX_REPAIR_CYCLES}-cycle cap",
                    "Stop repairs and return NEEDS DECISION to the owner",
                ).format()
            )
        if cycles >= 2 and not premise_reset.strip():
            raise ValueError(
                LintViolation(
                    "PREMISE_RESET_REQUIRED",
                    f"Repair cycle {cycles} requires an explicit Premise Reset falsifying the shared prior assumption",
                    "Supply --premise-reset '<shared failed assumption and live test>' before editing",
                ).format()
            )
        state["repair_cycles"] = cycles
        if premise_reset.strip():
            state.setdefault("premise_resets", []).append({"cycle": cycles, "note": premise_reset.strip()})

    state_path.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    return state


def validate_state_dir(task_dir: Path, *, reopening: str | None = None) -> list[LintViolation]:
    violations: list[LintViolation] = []
    task_dir = Path(task_dir)
    state_file = task_dir / "state.json"
    if any(p.is_symlink() for p in (state_file, task_dir, task_dir.parent, task_dir.parent.parent)):
        return [LintViolation("LINKED_RECORD", "Linked task record", "Use the original task home")]
    if not state_file.is_file():
        return [
            LintViolation(
                "MISSING_STATE_JSON",
                f"No state.json found in '{task_dir}'",
                "Initialize Extended state with 'sdlc_core.py state-init'",
            )
        ]
    try:
        state = json.loads(state_file.read_text(encoding="utf-8"))
    except ValueError as exc:
        return [LintViolation("INVALID_STATE_JSON", f"Malformed JSON in state.json: {exc}", "Write valid UTF-8 JSON")]

    if (not isinstance(state, dict) or state.get("task_id") != task_dir.resolve().name
            or state.get("mode") not in VALID_MODES or not isinstance(state.get("stages"), dict)
            or type(state.get("repair_cycles")) is not int or not 0 <= state["repair_cycles"] <= MAX_REPAIR_CYCLES
            or not isinstance(state.get("edit_scope", []), list)
            or any(not isinstance(root, str) or not root.strip() for root in state.get("edit_scope", []))):
        return [LintViolation("INVALID_RECORD", "Invalid task identity, mode, stages, scope or repair count",
                              "Restore the original task record")]
    if state.get("schema_version") != 1:
        violations.append(LintViolation("STATE_SCHEMA_VERSION", "schema_version must be 1", "Set 'schema_version': 1"))
    task_type = state.get("task_type")
    if task_type not in VALID_TASK_TYPES:
        violations.append(
            LintViolation("INVALID_TASK_TYPE", f"Invalid task_type {task_type!r}", "Use feature, bug, or spike")
        )
        return violations

    stages = state.get("stages") or {}
    if "verification" in stages or (task_dir / "verification.md").exists():
        violations.append(
            LintViolation(
                "STANDALONE_VERIFICATION_FORBIDDEN",
                "Standalone verification stage or verification.md exists",
                "Record verification evidence inside Developer's implementation stage artifact",
            )
        )
    expected_map = dict(STAGE_ARTIFACTS[task_type])
    if set(stages.keys()) != set(expected_map.keys()):
        violations.append(
            LintViolation(
                "STAGE_MAP_MISMATCH",
                f"Stages {sorted(stages.keys())} do not match {task_type} stages {sorted(expected_map.keys())}",
                f"Include exactly {list(expected_map.keys())}",
            )
        )
        return violations

    expected_files: set[str] = set()
    current_stage = state.get("current_stage")
    route = list(expected_map.keys())
    if state.get("greenfield") and (task_type, state.get("mode")) != ("feature", "extended"):
        violations.append(LintViolation("GREENFIELD_ROUTE", "Invalid greenfield route", "Use Extended Feature"))
    for name, artifact in expected_map.items():
        entry = stages[name]
        if (not isinstance(entry, dict) or entry.get("artifact") != artifact
                or type(entry.get("revision")) is not int or entry["revision"] < 0
                or entry.get("status") not in VALID_STAGE_STATUSES
                or (entry["revision"] == 0 and entry["status"] not in ("pending", "invalidated", "not_applicable"))):
            return [LintViolation("INVALID_STAGE", f"Malformed {name} stage", "Restore canonical stage metadata")]
    pinned = route[:route.index(reopening)] if reopening in route else route
    violations.extend(_check_pins(task_dir, state, pinned))
    if current_stage not in route:
        violations.append(
            LintViolation("INVALID_CURRENT_STAGE", f"Unknown current_stage {current_stage!r}", f"Use one of {route}")
        )
    else:
        complete = all(entry["status"] in ("approved", "not_applicable") for entry in stages.values())
        expected = "completed" if complete else stages[current_stage]["status"]
        if state.get("status") != expected:
            violations.append(LintViolation("STATE_STATUS", "Task and stage disagree", "Restore the original record"))
        cur_idx = route.index(current_stage)
        for s in route[:cur_idx]:
            if stages[s].get("status") not in ("approved", "not_applicable"):
                violations.append(
                    LintViolation(
                        "UNAPPROVED_UPSTREAM_STAGE",
                        f"Upstream stage '{s}' has status '{stages[s].get('status')}' before '{current_stage}'",
                        f"Approve '{s}' or mark optional Spike stage not_applicable first",
                    )
                )
        for s in route[cur_idx + 1:]:
            if stages[s].get("status") not in ("pending", "not_applicable", "invalidated"):
                violations.append(
                    LintViolation(
                        "PREMATURE_DOWNSTREAM_STAGE",
                        f"Downstream stage '{s}' has premature status '{stages[s].get('status')}'",
                        "Run and approve only one Extended stage per turn",
                    )
                )

    for s_name, art_name in expected_map.items():
        meta = stages[s_name]
        st = meta.get("status")
        if st == "not_applicable" and s_name not in OPTIONAL_STAGES[task_type]:
            violations.append(LintViolation("MANDATORY_STAGE_SKIP", f"{s_name} is mandatory", "Reopen the stage"))
        if st in ("approved", "awaiting_human_approval") and s_name in pinned:
            expected_files.add(art_name)
        elif st == "not_applicable" and s_name in pinned and (task_dir / art_name).exists():
            violations.append(
                LintViolation(
                    "PLACEHOLDER_ARTIFACT_FORBIDDEN",
                    f"Stage '{s_name}' is not_applicable but '{art_name}' exists",
                    f"Delete placeholder '{art_name}'",
                )
            )

    actual_md = {p.name for p in task_dir.glob("*.md")}
    missing = sorted(expected_files - actual_md)
    extra = sorted(actual_md - set(expected_map.values()))
    if missing:
        violations.append(
            LintViolation("MISSING_STAGE_ARTIFACT", f"Missing required artifact(s): {missing}", "Write current stage artifact before handoff")
        )
    if extra:
        violations.append(
            LintViolation("UNEXPECTED_STAGE_ARTIFACT", f"Unexpected markdown file(s) in task record: {extra}", "Use canonical stage filenames only")
        )
    return violations


# --- 4. Per-Root Snapshot & SHA-256 Reviewer Pinning ---
