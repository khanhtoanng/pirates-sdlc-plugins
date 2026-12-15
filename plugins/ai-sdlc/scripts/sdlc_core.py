#!/usr/bin/env python3
"""Typed executable contracts, state machine, snapshot SHA-256 verifier, and artifact linter.

Replaces unstructured prose rules across skills, roles, workflows, and practices with
deterministic checks emitting self-healing remediation errors:
    ERROR [<RULE_ID>]: <what failed>. Fix: <exact valid replacement>.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, field
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import Final, Literal, get_args

TaskType = Literal["feature", "bug", "spike"]
Mode = Literal["quick", "standard", "extended"]
RequestedMode = Literal["auto", "quick", "standard", "extended"]
StageStatus = Literal[
    "pending",
    "in_progress",
    "awaiting_human_approval",
    "approved",
    "blocked",
    "needs_decision",
    "cancelled",
    "invalidated",
    "not_applicable",
]
GuardrailLayer = Literal["L1_arch", "L2_types", "L3_lint", "L4_test", "L5_scoped_rule"]
AcBasis = Literal["SOURCE_BACKED", "OWNER_ACCEPTED", "PROPOSED", "UNKNOWN"]
ReproductionStatus = Literal["REPRODUCED", "EVIDENCED_NOT_REPRODUCED", "UNVERIFIED"]
RouteStatus = Literal["applied", "fallback", "not_verified"]

VALID_TASK_TYPES: Final[tuple[str, ...]] = get_args(TaskType)
VALID_MODES: Final[tuple[str, ...]] = get_args(Mode)
VALID_REQUESTED_MODES: Final[tuple[str, ...]] = get_args(RequestedMode)
VALID_STAGE_STATUSES: Final[tuple[str, ...]] = get_args(StageStatus)
VALID_GUARDRAIL_LAYERS: Final[tuple[str, ...]] = get_args(GuardrailLayer)
VALID_AC_BASES: Final[tuple[str, ...]] = get_args(AcBasis)
VALID_REPRODUCTION: Final[tuple[str, ...]] = get_args(ReproductionStatus)
VALID_ROUTE_STATUSES: Final[tuple[str, ...]] = get_args(RouteStatus)

STAGE_ARTIFACTS: Final[dict[str, tuple[tuple[str, str], ...]]] = {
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
OPTIONAL_STAGES: Final[dict[str, frozenset[str]]] = {
    "feature": frozenset(),
    "bug": frozenset(),
    "spike": frozenset({"experiment_plan", "experiment"}),
}

SENSITIVE_PARTS: Final[frozenset[str]] = frozenset({
    ".env", ".aws", ".ssh", ".gnupg", "secrets", "secret", "credentials",
    "credential", "private", "certs",
})
SENSITIVE_SUFFIXES: Final[frozenset[str]] = frozenset({
    ".pem", ".key", ".p12", ".pfx", ".keystore",
})

TASK_ID_RE: Final[re.Pattern[str]] = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
SDLC_ROUTE_RE: Final[re.Pattern[str]] = re.compile(
    r"^SDLC_ROUTE:\s*task_type=(feature|bug|spike);\s*mode=(quick|standard|extended)\s*$"
)
GUARDRAIL_PROOF_RE: Final[re.Pattern[str]] = re.compile(
    r"^GUARDRAIL_PROOF:\s*status=(verified|blocked);\s*layer=(L1_arch|L2_types|L3_lint|L4_test|L5_scoped_rule)\s*$"
)
MODEL_ROUTE_RE: Final[re.Pattern[str]] = re.compile(
    r"^MODEL_ROUTE:\s*role=([a-z_]+);\s*requested_model=([A-Za-z0-9._-]+);"
    r"\s*actual_model=([A-Za-z0-9._-]+);\s*effort_policy=host_default;"
    r"\s*actual_effort=([A-Za-z0-9._-]+);\s*status=(applied|fallback|not_verified);"
    r"\s*evidence_ref=([^\s;]+)\s*$"
)
AC_ID_RE: Final[re.Pattern[str]] = re.compile(r"\bAC-\d{2,3}\b")
MAX_REPAIR_CYCLES: Final[int] = 3


@dataclass(frozen=True)
class LintViolation:
    rule_id: str
    message: str
    fix: str

    def format(self) -> str:
        msg = self.message.rstrip(".")
        fix = self.fix.rstrip(".")
        return f"ERROR [{self.rule_id}]: {msg}. Fix: {fix}."


@dataclass(frozen=True)
class ModelRouteDecision:
    subject: str
    kind: Literal["role", "worker_profile"]
    host: str
    requested_model: str
    host_model_id: str
    dispatch: str
    agent: str | None
    effort_policy: str
    fallback: str
    verification: str


@dataclass
class RootSnapshot:
    root_name: str
    branch: str | None
    head: str | None
    staged_diff: str
    unstaged_diff: str
    untracked_files: list[dict[str, str]] = field(default_factory=list)


@dataclass
class SnapshotPacket:
    schema_version: int
    roots: list[RootSnapshot]
    sha256: str


def is_sensitive_path(rel_path: Path) -> bool:
    parts = {part.lower() for part in rel_path.parts}
    return (bool(parts & SENSITIVE_PARTS) or rel_path.suffix.lower() in SENSITIVE_SUFFIXES
            or any(part.startswith(".env.") for part in parts))


def _safe_inside_root(root: Path, rel: Path) -> Path:
    resolved_root = root.resolve()
    if rel.is_absolute() or ".." in rel.parts:
        raise ValueError(
            LintViolation(
                "PATH_ESCAPE",
                f"Path '{rel}' escapes root '{resolved_root}'",
                "Pass a repository-relative path without '..'",
            ).format()
        )
    candidate = resolved_root / rel
    if candidate.exists() and candidate.is_symlink():
        raise ValueError(
            LintViolation(
                "SYMLINK_FORBIDDEN",
                f"Symlink path '{rel}' is not permitted",
                "Use a real directory or file inside the authorized root",
            ).format()
        )
    resolved = candidate.resolve()
    if resolved_root not in resolved.parents and resolved != resolved_root:
        raise ValueError(
            LintViolation(
                "PATH_ESCAPE",
                f"Resolved path '{resolved}' escapes '{resolved_root}'",
                "Keep all task records and artifacts inside the selected root",
            ).format()
        )
    return candidate


# --- 1. Route & Handoff Header Formatting / Linting ---

def format_route_header(task_type: str, mode: str) -> str:
    if task_type not in VALID_TASK_TYPES:
        raise ValueError(
            LintViolation(
                "INVALID_TASK_TYPE",
                f"Unsupported task_type '{task_type}'",
                f"Use one of {', '.join(VALID_TASK_TYPES)}",
            ).format()
        )
    if mode not in VALID_MODES:
        raise ValueError(
            LintViolation(
                "INVALID_MODE",
                f"Unsupported effective mode '{mode}'",
                f"Resolve auto first and output one of {', '.join(VALID_MODES)}",
            ).format()
        )
    return f"SDLC_ROUTE: task_type={task_type}; mode={mode}"


def lint_handoff_text(text: str, kind: Literal["route", "guardrail"] = "route") -> list[LintViolation]:
    violations: list[LintViolation] = []
    non_empty = [line.strip() for line in (text or "").splitlines() if line.strip()]
    first = non_empty[0] if non_empty else ""
    if kind == "route":
        if not SDLC_ROUTE_RE.match(first):
            violations.append(
                LintViolation(
                    "ROUTE_HEADER_LINE1",
                    f"First non-empty line '{first[:60]}' is not a valid SDLC_ROUTE receipt",
                    "Place 'SDLC_ROUTE: task_type=<feature|bug|spike>; mode=<quick|standard|extended>' on line 1 with no leading prose",
                )
            )
    elif kind == "guardrail":
        if not GUARDRAIL_PROOF_RE.match(first):
            violations.append(
                LintViolation(
                    "GUARDRAIL_HEADER_LINE1",
                    f"First non-empty line '{first[:60]}' is not a valid GUARDRAIL_PROOF receipt",
                    "Place 'GUARDRAIL_PROOF: status=<verified|blocked>; layer=<L1_arch|L2_types|L3_lint|L4_test|L5_scoped_rule>' on line 1",
                )
            )

    # Strip machine-receipt lines and code blocks before checking prose status vocabulary.
    stripped = re.sub(r"```.*?```", "", text or "", flags=re.DOTALL)
    for idx, line in enumerate(stripped.splitlines(), 1):
        if line.strip().startswith(("MODEL_ROUTE:", "SDLC_ROUTE:", "GUARDRAIL_PROOF:")):
            continue
        unquoted = re.sub(r"`[^`]*`", "", line)
        for bad, good in (("NOT_VERIFIED", "NOT VERIFIED"), ("NOT_RUN", "NOT RUN")):
            if bad in unquoted:
                violations.append(
                    LintViolation(
                        "STATUS_VOCAB",
                        f"Line {idx} uses underscore prose token '{bad}'",
                        f"Use '{good}' in prose and '{bad.lower()}' in machine state/receipts",
                    )
                )
    return violations


# --- 2. Model Routing Resolver & Receipt Generator ---

def resolve_model_route(
    policy_path: Path,
    subject: str,
    host: str,
    kind: Literal["role", "worker_profile"] = "role",
) -> ModelRouteDecision:
    policy = json.loads(Path(policy_path).read_text(encoding="utf-8"))
    if policy.get("schema_version") != 3:
        raise ValueError(
            LintViolation(
                "MODEL_POLICY_SCHEMA",
                f"Expected model-routing schema_version 3, got {policy.get('schema_version')!r}",
                "Validate config/model-routing.json against schema_version 3",
            ).format()
        )
    adapters = policy.get("host_adapters", {})
    if host not in adapters:
        raise ValueError(
            LintViolation(
                "UNSUPPORTED_HOST",
                f"Host '{host}' is not configured in model-routing.json",
                f"Use one of {', '.join(sorted(adapters))}",
            ).format()
        )
    defaults = policy.get("defaults", {})
    host_adapter = adapters[host]

    if kind == "role":
        entry = policy.get("roles", {}).get(subject)
        if entry is None:
            return ModelRouteDecision(
                subject=subject,
                kind="role",
                host=host,
                requested_model=defaults.get("model", "inherit_parent"),
                host_model_id=defaults.get("model", "inherit_parent"),
                dispatch=defaults.get("dispatch", "inline"),
                agent=None,
                effort_policy=defaults.get("effort_policy", "host_default"),
                fallback=defaults.get("fallback", "inherit_parent"),
                verification="inline_parent",
            )
        return ModelRouteDecision(
            subject=subject,
            kind="role",
            host=host,
            requested_model=entry["model"],
            host_model_id=host_adapter.get("model_id", entry["model"]),
            dispatch=entry.get("dispatch", "native_agent"),
            agent=entry.get("agent"),
            effort_policy=entry.get("effort_policy", "host_default"),
            fallback=defaults.get("fallback", "inherit_parent"),
            verification=host_adapter.get("verification", "host_trace_required"),
        )

    profiles = policy.get("worker_profiles", {})
    if subject not in profiles:
        raise ValueError(
            LintViolation(
                "UNKNOWN_WORKER_PROFILE",
                f"Unknown worker profile '{subject}'",
                f"Select one of {', '.join(sorted(profiles))}",
            ).format()
        )
    p_entry = profiles[subject]
    h_entry = host_adapter.get("worker_profiles", {}).get(subject, {})
    return ModelRouteDecision(
        subject=subject,
        kind="worker_profile",
        host=host,
        requested_model=p_entry["model"],
        host_model_id=h_entry.get("model_id", p_entry["model"]),
        dispatch=p_entry.get("dispatch", "native_subagent"),
        agent=None,
        effort_policy=p_entry.get("effort_policy", "host_default"),
        fallback=p_entry.get("fallback", "inherit_parent"),
        verification=h_entry.get("verification", "host_trace_required"),
    )


def format_model_route_receipt(
    role: str,
    requested_model: str,
    actual_model: str = "unknown",
    actual_effort: str = "unknown",
    status: str = "not_verified",
    evidence_ref: str = "unavailable",
) -> str:
    if status not in VALID_ROUTE_STATUSES:
        raise ValueError(
            LintViolation(
                "INVALID_ROUTE_STATUS",
                f"Invalid MODEL_ROUTE status '{status}'",
                f"Use one of {', '.join(VALID_ROUTE_STATUSES)}",
            ).format()
        )
    if status == "applied" and (actual_model in ("", "unknown") or evidence_ref in ("", "unavailable")):
        raise ValueError(
            LintViolation(
                "UNVERIFIED_MODEL_CLAIM",
                "Cannot mark MODEL_ROUTE status='applied' without host actual_model and evidence_ref",
                "Use status='not_verified' or status='fallback' when host trace evidence is absent",
            ).format()
        )
    line = (
        f"MODEL_ROUTE: role={role}; requested_model={requested_model}; "
        f"actual_model={actual_model}; effort_policy=host_default; "
        f"actual_effort={actual_effort}; status={status}; evidence_ref={evidence_ref}"
    )
    if not MODEL_ROUTE_RE.match(line):
        raise ValueError(
            LintViolation(
                "MALFORMED_MODEL_RECEIPT",
                f"Generated receipt failed syntax validation: {line}",
                "Ensure role, model IDs, and evidence_ref contain no whitespace or semicolons",
            ).format()
        )
    return line


# --- 3. Extended Durable State Machine (.sdlc/changes/<task-id>/state.json) ---

def _validate_task_id(task_id: str) -> None:
    if not TASK_ID_RE.match(task_id or ""):
        raise ValueError(
            LintViolation(
                "INVALID_TASK_ID",
                f"Task ID '{task_id}' is not a valid lowercase hyphenated slug",
                "Use lowercase letters and digits separated by single hyphens (e.g. 'customer-status')",
            ).format()
        )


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
    task_dir.mkdir(parents=True, exist_ok=False)
    route = STAGE_ARTIFACTS[task_type]
    first_stage, first_art = route[0]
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
    if greenfield:
        payload["greenfield"] = True
    state_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return state_path


def _stage_files(task_dir: Path, stage: str) -> dict[str, str]:
    """Pin the canonical artifact plus the entire optional stage evidence directory."""
    base = task_dir / "evidence"
    folder = base / stage
    artifact = task_dir / dict(STAGE_ARTIFACTS["feature"])[stage]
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


def _check_pins(task_dir: Path, stages: dict, names: list[str]) -> list[LintViolation]:
    for name in names:
        entry = stages[name]
        if entry["status"] not in ("awaiting_human_approval", "approved"):
            continue
        try:
            live = _stage_files(task_dir, name)
            pinned = entry.get("files_sha256") or {}
            if live == pinned:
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


def _table_rows(text: str, section: str) -> list[str]:
    marker = f"## {section}"
    if marker not in text:
        return []
    body = re.split(r"\n##\s+", text.split(marker, 1)[1], maxsplit=1)[0]
    rows = [line for line in body.splitlines() if line.strip().startswith("|")
            and not re.match(r"^\|\s*[-:]+", line.strip())]
    return rows[1:]


SCAFFOLD_MANIFEST = "evidence/plan/scaffold.json"


def _scaffold_files(task_dir: Path, pins: dict[str, str]) -> dict[str, str | None]:
    """An optional Plan attachment lists new paths and exact copies. Never execute its contents."""
    try:
        entries = json.loads((task_dir / SCAFFOLD_MANIFEST).read_text(encoding="utf-8"))
        if not isinstance(entries, list) or not entries:
            raise ValueError("Expected a nonempty array")
        plan = (task_dir / "03-plan.md").read_text(encoding="utf-8")
        tasks = "\n".join(_table_rows(plan, "Implementation tasks"))
        files = {}
        targets = set()
        for entry in entries:
            if not isinstance(entry, dict) or set(entry) not in ({"path"}, {"path", "from"}):
                raise ValueError("Each entry needs path and optionally from")
            dest = entry["path"]
            for name in entry.values():
                if (not isinstance(name, str) or not name or name.strip() != name
                        or any(c in name for c in "\\:\r\n\x00") or Path(name).is_absolute()
                        or Path(name).as_posix() != name or not Path(name).parts
                        or any(p.lower() in {"..", ".git", ".sdlc"} for p in Path(name).parts)
                        or is_sensitive_path(Path(name))):
                    raise ValueError(f"Invalid relative path {name!r}")
            folded = dest.casefold()
            if any(folded == p or folded.startswith(p + "/") or p.startswith(folded + "/") for p in targets):
                raise ValueError(f"Overlapping target {dest}")
            targets.add(folded)
            if not re.search(r"\bCREATE[ \t]+`?" + re.escape(dest) + r"`?(?=[ \t]*[,;|]|$)", tasks, re.M):
                raise ValueError(f"Missing CREATE {dest} in the Plan task table")
            source = None
            if "from" in entry:
                source = "evidence/plan/" + entry["from"]
                if source == SCAFFOLD_MANIFEST or source not in pins:
                    raise ValueError(f"Missing Plan attachment {source}")
            files[dest] = source
        return files
    except (OSError, ValueError) as exc:
        raise ValueError(LintViolation("SCAFFOLD_INVALID", str(exc),
                                       "Correct evidence/plan/scaffold.json and the Plan together").format()) from exc


def _inspect_scaffold(root: Path, task_dir: Path, pins: dict[str, str], verify: bool) -> list[dict]:
    files = _scaffold_files(task_dir, pins)
    report = []
    for dest, source in files.items():
        path = root / dest
        for parent in Path(dest).parents:
            folder = root / parent
            if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
                raise ValueError(f"ERROR [SCAFFOLD_COLLISION]: {dest}. Fix: Choose a real directory in the approved root.")
        if path.is_symlink() or (path.exists() and (not verify or not path.is_file())):
            raise ValueError(f"ERROR [SCAFFOLD_COLLISION]: {dest}. Fix: Preserve existing work and revise the Plan.")
        item = {"path": dest, "from": source, "expected_sha256": pins[source] if source else None}
        if verify:
            if not path.is_file():
                raise ValueError(f"ERROR [SCAFFOLD_MISSING]: {dest}. Fix: Complete the planned file before handoff.")
            item["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
            if source and item["sha256"] != pins[source]:
                raise ValueError(f"ERROR [SCAFFOLD_MISMATCH]: {dest}. Fix: Reconcile with the approved {source}.")
        report.append(item)
    return report


def check_scaffold(root: Path, task_id: str, verify: bool = False) -> dict:
    _validate_task_id(task_id)
    root = root.resolve()
    task_dir = _safe_inside_root(root, Path(".sdlc/changes") / task_id)
    if any(p.is_symlink() for p in (root / ".sdlc", task_dir.parent, task_dir / "state.json")):
        raise ValueError("ERROR [SCAFFOLD_GATE]: Linked task record. Fix: Use the original task home.")
    violations = validate_state_dir(task_dir)
    if violations:
        raise ValueError(violations[0].format())
    state = json.loads((task_dir / "state.json").read_text(encoding="utf-8"))
    plan = state["stages"].get("plan", {})
    pins = plan.get("files_sha256", {})
    implementing = state["current_stage"] == "implementation" and state["status"] == "in_progress"
    before = state["current_stage"] == "plan" and state["status"] == "approved"
    if (state.get("task_id") != task_id or state.get("greenfield") is not True
            or plan.get("status") != "approved" or SCAFFOLD_MANIFEST not in pins
            or not (implementing or (before and not verify))):
        raise ValueError("ERROR [SCAFFOLD_GATE]: Wrong task or stage. Fix: Preview an approved greenfield "
                         "scaffold Plan and verify during Implementation.")
    report = _inspect_scaffold(root, task_dir, pins, verify)
    return {"task_id": task_id, "plan_revision": plan["revision"],
            "mode": "verify" if verify else "preview", "files": report}


def _greenfield_submission(task_dir: Path, stage: str) -> dict[str, str]:
    try:
        hashes = _stage_files(task_dir, stage)
    except (ValueError, OSError) as exc:
        raise ValueError(LintViolation("INVALID_EVIDENCE", str(exc),
                                       "Use a regular stage file and safe local evidence").format()) from exc
    path = task_dir / dict(STAGE_ARTIFACTS["feature"])[stage]
    errors = lint_artifact(path, stage)
    if errors:
        raise ValueError(errors[0].format())
    if stage == "review":
        review = path.read_text(encoding="utf-8")
        verdicts = re.findall(r"^(?:Verdict: *)?(AI PASS|BLOCKED|CHANGES REQUESTED|REVIEW: PENDING) *$",
                              review, re.MULTILINE)
        independence = re.findall(r"^INDEPENDENCE: *(.*)$", review, re.MULTILINE)
        if verdicts != ["AI PASS"] or independence != ["VERIFIED"]:
            raise ValueError(LintViolation("REVIEW_GATE", "Review lacks one verified independent pass",
                                           "Keep blocked work open and request a fresh independent review").format())
    if stage in ("spec", "plan"):
        rows = _table_rows((task_dir / "02-spec.md").read_text(encoding="utf-8"), "Acceptance criteria")
        if not rows or any(not AC_ID_RE.search(row) or "PROPOSED" in row or "UNKNOWN" in row for row in rows):
            raise ValueError(LintViolation("AC_UNRESOLVED", "Spec contains unsettled rules",
                                           "Resolve each rule with the owner before submission").format())
        if stage == "plan":
            expected = {AC_ID_RE.findall(row)[0] for row in rows}
            plan = path.read_text(encoding="utf-8")
            for section in ("Implementation tasks", "Verification"):
                actual = set(AC_ID_RE.findall("\n".join(_table_rows(plan, section))))
                if actual != expected:
                    raise ValueError(LintViolation(
                        "AC_COVERAGE", f"{section} missing {sorted(expected-actual)}, unknown {sorted(actual-expected)}",
                        "Map every Spec AC ID in both Plan tables and remove unknown IDs").format())
            if SCAFFOLD_MANIFEST in hashes:
                _scaffold_files(task_dir, hashes)
    return hashes


def transition_stage(
    task_dir: Path,
    stage: str,
    new_status: str,
    bump_revision: bool = False,
    response_ref: str | None = None,
    premise_reset: str | None = None,
) -> dict:
    state_path = Path(task_dir) / "state.json"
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

    if state.get("greenfield"):
        # A revision bump must still work when the current files have already changed.
        errors = _check_pins(Path(task_dir), stages, route[:idx] if bump_revision else route[:idx + 1])
        if errors:
            raise ValueError(errors[0].format())
        prior = stages[stage]["status"]
        approving = new_status == "approved"
        sealed = prior in ("awaiting_human_approval", "approved")
        if ((approving and (prior != "awaiting_human_approval" or bump_revision))
                or (sealed and not approving and not bump_revision)):
            raise ValueError(LintViolation(
                "GREENFIELD_GATE", f"Cannot move {stage} from {prior} to {new_status}",
                "Submit the current revision before approving, or reopen with --bump-revision").format())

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
        for prev in route[:idx]:
            if stages[prev]["status"] not in ("approved", "not_applicable"):
                raise ValueError(
                    LintViolation(
                        "PREREQUISITE_GATE_UNMET",
                        f"Cannot transition '{stage}' while upstream stage '{prev}' is '{stages[prev]['status']}'",
                        f"Obtain human approval for '{prev}' first",
                    ).format()
                )
        entry = stages[stage]
        if entry["revision"] == 0:
            entry["revision"] = 1
        elif bump_revision or (state.get("greenfield") and entry["status"] == "invalidated"):
            entry["revision"] += 1
            entry["approval"] = None
            entry.pop("files_sha256", None)
            # Upstream revision bump invalidates any downstream approved/in-progress stages.
            for downstream in route[idx + 1:]:
                if (stages[downstream]["status"] in ("approved", "awaiting_human_approval", "in_progress")
                        or state.get("greenfield") and stages[downstream]["revision"] > 0):
                    stages[downstream]["status"] = "invalidated"
                    stages[downstream]["approval"] = None
                    stages[downstream].pop("files_sha256", None)

        if (state.get("greenfield") and stage in ("implementation", "review")
                and new_status in ("awaiting_human_approval", "approved")):
            pins = stages["plan"]["files_sha256"]
            if SCAFFOLD_MANIFEST in pins:
                record = Path(task_dir).resolve()
                if record.parts[-3:] != (".sdlc", "changes", state["task_id"]):
                    raise ValueError("ERROR [SCAFFOLD_GATE]: Unexpected record path. Fix: Use the original task home.")
                _inspect_scaffold(record.parents[2], record, pins, verify=True)

        if state.get("greenfield") and new_status == "awaiting_human_approval":
            entry["files_sha256"] = _greenfield_submission(Path(task_dir), stage)
        elif state.get("greenfield") and stage == "review" and new_status == "approved":
            # A review may have been submitted by an earlier plugin version.
            _greenfield_submission(Path(task_dir), stage)

        if new_status == "approved":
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

    if premise_reset is not None:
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


def validate_state_dir(task_dir: Path) -> list[LintViolation]:
    violations: list[LintViolation] = []
    task_dir = Path(task_dir)
    state_file = task_dir / "state.json"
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

    if state.get("schema_version") != 1:
        violations.append(LintViolation("STATE_SCHEMA_VERSION", "schema_version must be 1", "Set 'schema_version': 1"))
    task_type = state.get("task_type")
    if task_type not in STAGE_ARTIFACTS:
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
    if state.get("greenfield"):
        if (task_type, state.get("mode")) != ("feature", "extended"):
            violations.append(LintViolation("GREENFIELD_ROUTE", "Invalid greenfield route", "Use Extended Feature"))
        else:
            violations.extend(_check_pins(task_dir, stages, route))
    if current_stage not in route:
        violations.append(
            LintViolation("INVALID_CURRENT_STAGE", f"Unknown current_stage {current_stage!r}", f"Use one of {route}")
        )
    else:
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
        if st not in VALID_STAGE_STATUSES:
            violations.append(
                LintViolation("INVALID_STAGE_STATUS", f"Stage '{s_name}' has invalid status {st!r}", "Use canonical lower_snake status")
            )
        if st == "approved":
            app = meta.get("approval") or {}
            if app.get("revision") != meta.get("revision") or not app.get("response_ref"):
                violations.append(
                    LintViolation(
                        "STALE_OR_EMPTY_APPROVAL",
                        f"Approved stage '{s_name}' lacks matching revision or response_ref",
                        "Re-approve exact current revision with a non-empty response_ref",
                    )
                )
        if st in ("approved", "awaiting_human_approval", "in_progress", "blocked", "needs_decision"):
            expected_files.add(art_name)
        elif st == "not_applicable" and (task_dir / art_name).exists():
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

def _git_out(root: Path, args: list[str]) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        check=True,
        timeout=10,
    ).stdout


def capture_snapshot(roots: list[Path]) -> SnapshotPacket:
    snapshots: list[RootSnapshot] = []
    for raw_root in sorted((Path(r).resolve() for r in roots), key=lambda p: p.as_posix()):
        try:
            try:
                head = _git_out(raw_root, ["rev-parse", "--verify", "HEAD^{commit}"]).strip()
            except subprocess.CalledProcessError:
                ref = _git_out(raw_root, ["symbolic-ref", "--no-recurse", "HEAD"]).strip()
                _git_out(raw_root, ["check-ref-format", ref])
                # Only a missing local branch is unborn. Broken refs and object errors fail closed.
                lookup = subprocess.run(["git", "-C", str(raw_root), "show-ref", "--exists", ref],
                                        capture_output=True, timeout=10)
                if not ref.startswith("refs/heads/") or lookup.returncode != 2:
                    raise
                head, branch = "UNBORN", ref.removeprefix("refs/heads/")
            else:
                branch = _git_out(raw_root, ["rev-parse", "--abbrev-ref", "HEAD"]).strip()
            # Review must not expose a staged secret or quietly omit part of a tracked change.
            for flags in (["--cached"], []):
                changed = _git_out(raw_root, ["diff", *flags, "--no-ext-diff", "--no-renames",
                                             "--name-only", "-z", "--", ".", ":(exclude).sdlc"])
                if any(is_sensitive_path(Path(name)) for name in changed.split("\0") if name):
                    raise ValueError(LintViolation("SENSITIVE_DIFF", "Sensitive tracked path in review scope",
                                                   "Resolve sensitive changes separately before review").format())
            staged = _git_out(
                raw_root, ["diff", "--cached", "--no-ext-diff", "--", ".", ":(exclude).sdlc"]
            )
            unstaged = _git_out(
                raw_root, ["diff", "--no-ext-diff", "--", ".", ":(exclude).sdlc"]
            )
            untracked_raw = _git_out(
                raw_root, ["ls-files", "-z", "--others", "--exclude-standard"]
            ).split("\0")
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError(
                LintViolation(
                    "GIT_SNAPSHOT_FAILED",
                    f"Failed to inspect Git root '{raw_root}': {exc}",
                    "Ensure every selected root is an accessible Git worktree",
                ).format()
            ) from exc

        untracked_entries: list[dict[str, str]] = []
        for rel_str in sorted(untracked_raw):
            rel = Path(rel_str)
            if not rel_str or ".sdlc" in rel.parts or is_sensitive_path(rel):
                continue
            full = raw_root / rel
            if not full.is_file() or full.is_symlink():
                continue
            data = full.read_bytes()
            file_sha = hashlib.sha256(data).hexdigest()
            preview = "<binary>" if b"\x00" in data else data.decode("utf-8", errors="replace")
            untracked_entries.append({
                "path": rel.as_posix(),
                "sha256": file_sha,
                "content": preview,
            })

        snapshots.append(
            RootSnapshot(
                root_name=raw_root.name,
                branch=branch,
                head=head,
                staged_diff=staged,
                unstaged_diff=unstaged,
                untracked_files=untracked_entries,
            )
        )

    canonical_bytes = json.dumps(
        [asdict(s) for s in snapshots], sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    digest = hashlib.sha256(canonical_bytes).hexdigest()
    return SnapshotPacket(schema_version=1, roots=snapshots, sha256=digest)


def verify_snapshot(roots: list[Path], expected_sha256: str) -> list[LintViolation]:
    current = capture_snapshot(roots)
    if current.sha256 != expected_sha256.strip().lower():
        return [
            LintViolation(
                "SNAPSHOT_DRIFT",
                f"Live snapshot SHA-256 ({current.sha256[:12]}) differs from pinned review digest ({expected_sha256[:12]})",
                "Invalidate stale review, re-run Developer verification, and dispatch a fresh Reviewer on the new snapshot",
            )
        ]
    return []


# --- 5. Stage Artifact Linter ---

def lint_artifact(path: Path, kind: str) -> list[LintViolation]:
    text = Path(path).read_text(encoding="utf-8")
    violations: list[LintViolation] = []
    lower = text.lower()

    if kind == "intent":
        for heading in ("problem", "outcome", "scope"):
            if heading not in lower:
                violations.append(
                    LintViolation("INTENT_SECTION", f"Intent artifact missing '{heading}' coverage", "Include Problem, Target user, Outcome, and Scope/Non-goals")
                )

    elif kind == "spec":
        for section in ("## Outcome", "## Acceptance criteria", "## Scope"):
            if section not in text:
                violations.append(
                    LintViolation("SPEC_SECTION", f"Spec missing required section '{section}'", f"Add '{section}' heading")
                )
        data_rows = _table_rows(text, "Acceptance criteria")
        if not data_rows:
            violations.append(
                LintViolation("SPEC_AC_TABLE", "Spec has no Acceptance criteria table rows", "Add at least one '| **AC-01** | **Given** ... | **SOURCE_BACKED** — ... |' row")
            )
        seen_ids: set[str] = set()
        has_unaccepted = False
        for row in data_rows:
            ids = AC_ID_RE.findall(row)
            if not ids:
                violations.append(
                    LintViolation("SPEC_AC_ID", f"AC row lacks stable AC-NN identifier: {row[:60]}", "Prefix each AC row with '**AC-01**'")
                )
            else:
                ac_id = ids[0]
                if ac_id in seen_ids:
                    violations.append(
                        LintViolation("SPEC_DUPLICATE_AC", f"Duplicate AC ID '{ac_id}' in Acceptance criteria table", "Keep one authoritative row per AC ID")
                    )
                seen_ids.add(ac_id)
            for kw in ("Given", "When", "Then"):
                if kw not in row:
                    violations.append(
                        LintViolation("SPEC_GWT", f"AC row missing '{kw}' clause: {row[:60]}", "Write observable Given / When / Then behavior")
                    )
            if not any(basis in row for basis in VALID_AC_BASES):
                violations.append(
                    LintViolation(
                        "SPEC_AC_BASIS",
                        f"AC row missing provenance label: {row[:60]}",
                        f"Label basis with one of {', '.join(VALID_AC_BASES)}",
                    )
                )
            if "PROPOSED" in row or "UNKNOWN" in row:
                has_unaccepted = True
        if has_unaccepted and re.search(r"\bStatus:\s*accepted\b|\bREADY\b", text):
            violations.append(
                LintViolation(
                    "SPEC_UNRESOLVED_READY",
                    "Spec declares READY/accepted while PROPOSED or UNKNOWN ACs remain",
                    "Return NEEDS DECISION or resolve/remove unsupported rules before READY",
                )
            )

    elif kind == "plan":
        for section in ("## Summary", "## Implementation tasks", "## Verification"):
            if section not in text:
                violations.append(
                    LintViolation("PLAN_SECTION", f"Feature plan missing '{section}' section", f"Add '{section}' section")
                )
        if not re.search(r"\b(CREATE|UPDATE|UNKNOWN)\b", text):
            violations.append(
                LintViolation("PLAN_FILE_OPS", "Plan tasks lack CREATE, UPDATE, or UNKNOWN file operations", "Map every task row to CREATE/UPDATE <path> or UNKNOWN")
            )
        if not AC_ID_RE.search(text):
            violations.append(
                LintViolation("PLAN_AC_TRACE", "Plan does not reference any accepted AC-NN identifier", "Map implementation tasks and verification seams to AC IDs")
            )

    elif kind == "diagnosis":
        if not any(tok in text for tok in VALID_REPRODUCTION):
            violations.append(
                LintViolation(
                    "BUG_REPRODUCTION_STATUS",
                    "Diagnosis plan lacks canonical reproduction classification",
                    f"State one of {', '.join(VALID_REPRODUCTION)}",
                )
            )
        if "## Repair tasks" not in text:
            violations.append(
                LintViolation("BUG_REPAIR_TABLE", "Diagnosis plan missing '## Repair tasks' section", "Add '## Repair tasks' mapping repair and regression test seam")
            )

    elif kind == "implementation":
        if not any(tok in lower for tok in ("test", "unittest", "pytest", "not run")):
            violations.append(
                LintViolation("IMPL_VERIFICATION", "Implementation artifact lacks test command output or NOT RUN record", "Record exact test commands/results or explicit NOT RUN items")
            )

    elif kind == "review":
        indep_not_verified = bool(re.search(r"INDEPENDENCE:\s*NOT VERIFIED", text, re.IGNORECASE))
        claims_pass = bool(re.search(r"\bAI[_ ]PASS\b", text))
        has_blocking_sev = bool(re.search(r"(?:\*\*|##+\s*)(Critical|High)\b", text))
        if "independence" not in lower:
            violations.append(
                LintViolation("REVIEW_INDEPENDENCE_MISSING", "Review artifact omits INDEPENDENCE status", "Report Coordinator-supplied 'INDEPENDENCE: VERIFIED' or 'INDEPENDENCE: NOT VERIFIED'")
            )
        if indep_not_verified and claims_pass:
            violations.append(
                LintViolation("REVIEW_UNVERIFIED_PASS", "Review claims AI PASS while INDEPENDENCE is NOT VERIFIED", "Downgrade verdict to BLOCKED or REVIEW: PENDING")
            )
        if has_blocking_sev and claims_pass:
            violations.append(
                LintViolation("REVIEW_BLOCKING_FINDING_PASS", "Review claims AI PASS despite Critical or High findings", "Return CHANGES REQUESTED when Critical or High defects exist")
            )
    else:
        violations.append(
            LintViolation("UNKNOWN_ARTIFACT_KIND", f"Unknown artifact kind '{kind}'", "Use intent, spec, plan, diagnosis, implementation, or review")
        )

    return violations


# --- 6. Context Manifest Freshness & Workspace Doctor ---

def check_context_manifest(root: Path) -> dict[str, object]:
    root = Path(root).resolve()
    manifest_path = root / ".ai-sdlc/context/manifest.json"
    if not manifest_path.is_file():
        return {"status": "ABSENT", "reason": "no .ai-sdlc/context/manifest.json"}
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except ValueError:
        return {"status": "NOT VERIFIED", "reason": "malformed manifest.json"}

    recorded_rev = manifest.get("source_revision")
    if not recorded_rev:
        return {"status": "NOT VERIFIED", "reason": "missing source_revision"}
    try:
        head = _git_out(root, ["rev-parse", "HEAD"]).strip()
        dirty = _git_out(root, ["status", "--porcelain"]).strip().splitlines()
    except (OSError, subprocess.SubprocessError):
        return {"status": "NOT VERIFIED", "reason": "git unavailable"}

    if head != recorded_rev:
        return {"status": "STALE", "reason": f"HEAD {head[:10]} != manifest {str(recorded_rev)[:10]}"}

    source_blobs: dict[str, str] = manifest.get("source_blobs") or {}
    for rel_path, expected_blob in source_blobs.items():
        candidate = root / rel_path
        if not candidate.is_file():
            return {"status": "STALE", "reason": f"missing tracked source {rel_path}"}
        try:
            actual_blob = _git_out(root, ["hash-object", str(candidate)]).strip()
        except (OSError, subprocess.SubprocessError):
            return {"status": "NOT VERIFIED", "reason": f"cannot hash {rel_path}"}
        if actual_blob != expected_blob:
            return {"status": "STALE", "reason": f"modified blob {rel_path}"}

    if dirty and source_blobs:
        dirty_paths = {line[3:].strip() for line in dirty if len(line) > 3}
        if dirty_paths & set(source_blobs.keys()):
            return {"status": "STALE", "reason": "tracked manifest source files are dirty"}
    return {"status": "FRESH", "source_revision": head}


def run_doctor(plugin_dir: Path, workspace_root: Path) -> dict[str, object]:
    plugin_dir = Path(plugin_dir).resolve()
    workspace_root = Path(workspace_root).resolve()
    issues: list[str] = []

    for rel in (".claude-plugin/plugin.json", ".cursor-plugin/plugin.json", "agents/sdlc-reviewer.md"):
        if not (plugin_dir / rel).is_file():
            issues.append(f"missing_plugin_file:{rel}")

    rev_path = plugin_dir / "agents/sdlc-reviewer.md"
    if rev_path.is_file():
        rev_txt = rev_path.read_text(encoding="utf-8")
        if "tools: Read, Grep, Glob" not in rev_txt or "readonly: true" not in rev_txt:
            issues.append("reviewer_not_readonly")

    for legacy in (".claude/skills/sdlc-work", ".cursor/skills/sdlc-work"):
        if (workspace_root / legacy).exists():
            issues.append(f"legacy_project_skill_conflict:{legacy}")

    context_state = check_context_manifest(workspace_root)
    return {
        "plugin_dir": str(plugin_dir),
        "workspace_root": str(workspace_root),
        "plugin_ready": not any(i.startswith(("missing_plugin_file", "reviewer_not_readonly")) for i in issues),
        "context_manifest": context_state["status"],
        "issues": issues,
    }


# --- CLI Entrypoint ---

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_rh = sub.add_parser("route-header")
    p_rh.add_argument("--task-type", required=True)
    p_rh.add_argument("--mode", required=True)

    p_lh = sub.add_parser("lint-handoff")
    p_lh.add_argument("--kind", choices=("route", "guardrail"), default="route")
    p_lh.add_argument("--path", type=Path, required=True)

    p_mr = sub.add_parser("model-route")
    p_mr.add_argument("--policy", type=Path, required=True)
    p_mr.add_argument("--subject", required=True)
    p_mr.add_argument("--host", required=True)
    p_mr.add_argument("--kind", choices=("role", "worker_profile"), default="role")

    p_si = sub.add_parser("state-init")
    p_si.add_argument("--root", type=Path, default=Path("."))
    p_si.add_argument("--task-id", required=True)
    p_si.add_argument("--task-type", required=True)
    p_si.add_argument("--mode", default="extended")
    p_si.add_argument("--requested-mode", default="extended")
    p_si.add_argument("--greenfield", action="store_true",
                      help="pin stage evidence and require AC coverage for a new Extended Feature")

    p_st = sub.add_parser("state-transition")
    p_st.add_argument("--task-dir", type=Path, required=True)
    p_st.add_argument("--stage", required=True)
    p_st.add_argument("--status", required=True)
    p_st.add_argument("--bump-revision", action="store_true")
    p_st.add_argument("--response-ref")
    p_st.add_argument("--premise-reset")

    p_sv = sub.add_parser("state-validate")
    p_sv.add_argument("--task-dir", type=Path, required=True)

    scaffold = sub.add_parser("scaffold-check", help="read-only preview or verification of approved scaffold paths")
    scaffold.add_argument("--root", type=Path, required=True)
    scaffold.add_argument("--task-id", required=True)
    scaffold.add_argument("--verify", action="store_true")

    p_sc = sub.add_parser("snapshot-capture")
    p_sc.add_argument("--root", type=Path, action="append", required=True)
    p_sc.add_argument("--output", type=Path)

    p_sver = sub.add_parser("snapshot-verify")
    p_sver.add_argument("--root", type=Path, action="append", required=True)
    p_sver.add_argument("--sha256", required=True)

    p_la = sub.add_parser("lint-artifact")
    p_la.add_argument("--kind", required=True)
    p_la.add_argument("--path", type=Path, required=True)

    p_cm = sub.add_parser("check-manifest")
    p_cm.add_argument("--root", type=Path, default=Path("."))

    p_doc = sub.add_parser("doctor")
    p_doc.add_argument("--plugin-dir", type=Path, required=True)
    p_doc.add_argument("--root", type=Path, default=Path("."))

    args = parser.parse_args(argv)
    try:
        if args.cmd == "route-header":
            print(format_route_header(args.task_type, args.mode))
            return 0
        if args.cmd == "lint-handoff":
            errs = lint_handoff_text(args.path.read_text(encoding="utf-8"), args.kind)
        elif args.cmd == "model-route":
            print(json.dumps(asdict(resolve_model_route(args.policy, args.subject, args.host, args.kind)), indent=2))
            return 0
        elif args.cmd == "state-init":
            out = init_task_state(args.root, args.task_id, args.task_type, args.mode, args.requested_mode,
                                  greenfield=args.greenfield)
            print(out)
            return 0
        elif args.cmd == "state-transition":
            state = transition_stage(
                args.task_dir, args.stage, args.status, args.bump_revision, args.response_ref, args.premise_reset
            )
            print(json.dumps({"current_stage": state["current_stage"], "status": state["status"]}))
            return 0
        elif args.cmd == "state-validate":
            errs = validate_state_dir(args.task_dir)
        elif args.cmd == "scaffold-check":
            print(json.dumps(check_scaffold(args.root, args.task_id, args.verify), indent=2))
            return 0
        elif args.cmd == "snapshot-capture":
            pkt = capture_snapshot(args.root)
            if args.output:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_text(json.dumps(asdict(pkt), indent=2) + "\n", encoding="utf-8")
            print(pkt.sha256)
            return 0
        elif args.cmd == "snapshot-verify":
            errs = verify_snapshot(args.root, args.sha256)
        elif args.cmd == "lint-artifact":
            errs = lint_artifact(args.path, args.kind)
        elif args.cmd == "check-manifest":
            print(json.dumps(check_context_manifest(args.root), indent=2))
            return 0
        elif args.cmd == "doctor":
            print(json.dumps(run_doctor(args.plugin_dir, args.root), indent=2))
            return 0
        else:
            errs = []
    except (ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 1

    if errs:
        for err in errs:
            print(err.format(), file=sys.stderr)
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
