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

import quality
from sensitive_paths import is_sensitive as is_sensitive_path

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
    stage: str | None
    action: str | None
    risk: str
    reason: str
    role: str
    permission: str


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

STAGE_ROLES = {
    "intent": "intent", "spec": "spec", "plan": "architect", "diagnosis_plan": "architect",
    "implementation": "developer", "review": "reviewer",
    **{stage: "researcher" for stage, _ in STAGE_ARTIFACTS["spike"]},
}


def stage_role(stage: str, mode: str) -> str:
    if stage == "diagnosis_plan" and mode == "quick":
        return "developer"
    return STAGE_ROLES[stage]


def model_family(model: str) -> str:
    match = re.fullmatch(r"(?:claude-)?(opus|sonnet|haiku)(?:[-.]\d+)*", model.lower())
    return match[1] if match else model


def resolve_model_route(
    policy_path: Path, subject: str, host: str, kind: str = "role", planning_risk: str | None = None,
    *, action: str | None = None, stage: str | None = None, risk: str = "low",
    reason: str = "", mode: str = "standard",
) -> ModelRouteDecision:
    policy = json.loads(Path(policy_path).read_bytes())
    families = policy.get("families", {})
    if (policy.get("schema_version") != 4 or not isinstance(families, dict)
            or not all(isinstance(families.get(k), str) and families[k] not in ("", "discover", "inherit_parent")
                       for k in ("deep", "routine"))):
        raise ValueError("MODEL_POLICY_SCHEMA: expected version 4")
    adapter = policy.get("host_adapters", {}).get(host)
    if not adapter or adapter.get("selection") not in ("inherit", "alias") or not adapter.get("verification"):
        raise ValueError(f"UNSUPPORTED_HOST: {host}")
    if planning_risk not in (None, "low", "high") or risk not in ("low", "high"):
        raise ValueError("MODEL_RISK: use low or high")
    risk = "high" if "high" in (risk, planning_risk) else "low"
    if stage and stage not in STAGE_ROLES:
        raise ValueError(f"UNKNOWN_STAGE: {stage}")
    if action and action not in ("plan", "research", "scratch_experiment", "implement",
                                 "dispatch_review", "repair", "premise_reset", "run_checks"):
        raise ValueError("MODEL_ACTION: resolve workflow gates before selecting execution")
    dispatch, agent, family, permission = "inline", None, None, "current_grant"
    if kind == "worker_profile":
        if (subject not in policy.get("worker_profiles", {}) or subject in ("review", "reviewer")
                or action == "dispatch_review" or stage == "review"):
            raise ValueError(f"UNKNOWN_WORKER_PROFILE: {subject} cannot perform this action")
        role, permission = subject, policy["worker_profiles"][subject]
        dispatch, family = "native_subagent", "routine"
    elif kind == "role":
        stage = stage or (subject if subject in STAGE_ROLES else None)
        role = stage_role(stage, "extended" if risk == "high" else mode) if stage else subject
        if action in ("repair", "premise_reset") and stage == "review":
            role = "developer"
        if (role not in STAGE_ROLES.values() or subject not in (stage, role)
                or (action == "dispatch_review" and role != "reviewer")):
            raise ValueError(f"UNKNOWN_ROLE: invalid subject {subject!r} for {stage or action}")
        if stage == "diagnosis_plan" and role == "developer":
            permission = "read_only"
        if role == "reviewer":
            dispatch, agent, permission = "native_agent", "sdlc-reviewer", "read_only"
            family = "deep" if risk == "high" else None
        elif role in ("intent", "spec", "architect"):
            permission = "read_only"
            route = policy["routine_planning"]
            if risk == "high":
                route = "isolated_deep"
            elif planning_risk == "low":  # legacy opt-in
                route = "isolated_routine"
            if route != "inline":
                if route not in ("isolated_deep", "isolated_routine"):
                    raise ValueError("MODEL_POLICY_SCHEMA: unknown planning dispatch")
                dispatch, agent, family = "native_agent", "sdlc-planner", route.removeprefix("isolated_")
    else:
        raise ValueError(f"UNKNOWN_KIND: {kind}")
    requested = families[family] if family else "inherit_parent"
    return ModelRouteDecision(
        subject=subject, kind=kind, host=host, requested_model=requested,
        host_model_id=requested if adapter["selection"] == "alias" else "inherit_parent",
        dispatch=dispatch, agent=agent, effort_policy="host_default",
        fallback="blocked" if agent == "sdlc-reviewer" else "inherit_parent",
        verification="inline_parent" if dispatch == "inline" else adapter["verification"],
        stage=stage, action=action, risk=risk, reason=reason, role=role, permission=permission,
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
    if status != "not_verified" and (actual_model in ("", "unknown", "mixed", "inherit_parent")
                                     or evidence_ref in ("", "unavailable", "unknown")):
        raise ValueError(
            LintViolation(
                "UNVERIFIED_MODEL_CLAIM",
                "Cannot mark MODEL_ROUTE status='applied' without host actual_model and evidence_ref",
                "Use status='not_verified' or status='fallback' when host trace evidence is absent",
            ).format()
        )
    if status != "not_verified":
        expected = "applied" if requested_model in (actual_model, model_family(actual_model)) else "fallback"
        if status != expected:
            raise ValueError(f"MODEL_MISMATCH: use status={expected} for the observed model")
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


def _section(text: str, section: str) -> str:
    match = re.search(r"^##[ \t]+" + re.escape(section) + r"[ \t]*$", text, re.M)
    return re.split(r"^##[ \t]+", text[match.end():], 1, flags=re.M)[0].strip() if match else ""


def _table(text: str, section: str) -> list[list[str]]:
    rows = [[cell.strip().strip("*`") for cell in line.strip().strip("|").split("|")]
            for line in _section(text, section).splitlines() if line.strip().startswith("|")]
    if len(rows) < 3 or not all(re.fullmatch(r":?-+:?", cell) for cell in rows[1]):
        return []
    if any(len(row) != len(rows[0]) for row in rows):
        return []
    return [rows[0], *rows[2:]]


def _plan_ids(text: str, section: str) -> set[str]:
    table = _table(text, section)
    if not table:
        return set()
    columns = [i for i, label in enumerate(table[0]) if re.match(r"AC\b|ACs\b", label, re.I)]
    if len(columns) != 1 or len(table[0]) < 2:
        return set()
    index = columns[0]
    ids = set()
    for row in table[1:]:
        cell = row.pop(index)
        if not re.fullmatch(r"AC-\d{2,3}(?:\s*[,/]\s*AC-\d{2,3})*", cell) or not any(row):
            return set()
        if section == "Implementation tasks" and not re.search(r"\b(?:CREATE|UPDATE|UNKNOWN)\s+\S+", " ".join(row)):
            return set()
        ids.update(AC_ID_RE.findall(cell))
    return ids


QUALITY_REPORT = "evidence/implementation/quality/results.json"
SCAFFOLD_MANIFEST = "evidence/plan/scaffold.json"
TEMPLATE = "python-sqlite"
TEMPLATE_DIR = Path(__file__).resolve().parents[1] / "templates" / TEMPLATE
TEMPLATE_PATHS = (".gitignore", ".ai-sdlc/quality.json", ".github/workflows/quality.yml", "booking.py", "checks.py")


def template_manifest() -> dict:
    """Print a reviewable, closed set of copies. Never execute template instructions."""
    return {"template": TEMPLATE, "files": {
        name: hashlib.sha256((TEMPLATE_DIR / name).read_bytes()).hexdigest() for name in TEMPLATE_PATHS
    }}


def _scaffold_files(task_dir: Path, pins: dict[str, str]) -> dict[str, tuple[str | None, str | None]]:
    """An optional Plan attachment lists new paths and exact copies. Never execute its contents."""
    try:
        entries = json.loads((task_dir / SCAFFOLD_MANIFEST).read_text(encoding="utf-8"))
        template = isinstance(entries, dict)
        if template:
            if entries != template_manifest():
                raise ValueError("Unknown or changed template. Review and pin the new manifest")
            digests = entries["files"]
            entries = [{"path": name} for name in TEMPLATE_PATHS]
        if not isinstance(entries, list) or not entries:
            raise ValueError("Expected a nonempty array")
        plan = (task_dir / "03-plan.md").read_text(encoding="utf-8")
        tasks = "\n".join("|".join(row) for row in _table(plan, "Implementation tasks")[1:])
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
            source = f"template/{dest}" if template else None
            if "from" in entry:
                source = "evidence/plan/" + entry["from"]
                if source == SCAFFOLD_MANIFEST or source not in pins:
                    raise ValueError(f"Missing Plan attachment {source}")
            files[dest] = (source, digests[dest] if template else pins.get(source))
        return files
    except (OSError, ValueError) as exc:
        raise ValueError(LintViolation("SCAFFOLD_INVALID", str(exc),
                                       "Correct evidence/plan/scaffold.json and the Plan together").format()) from exc


def _inspect_scaffold(root: Path, task_dir: Path, pins: dict[str, str], verify: bool) -> list[dict]:
    files = _scaffold_files(task_dir, pins)
    report = []
    for dest, (source, expected) in files.items():
        path = root / dest
        for parent in Path(dest).parents:
            folder = root / parent
            if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
                raise ValueError(f"ERROR [SCAFFOLD_COLLISION]: {dest}. Fix: Choose a real directory in the approved root.")
        if path.is_symlink() or (path.exists() and (not verify or not path.is_file())):
            raise ValueError(f"ERROR [SCAFFOLD_COLLISION]: {dest}. Fix: Preserve existing work and revise the Plan.")
        item = {"path": dest, "from": source, "expected_sha256": expected}
        if verify:
            if not path.is_file():
                raise ValueError(f"ERROR [SCAFFOLD_MISSING]: {dest}. Fix: Complete the planned file before handoff.")
            item["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
            if source and item["sha256"] != expected:
                raise ValueError(f"ERROR [SCAFFOLD_MISMATCH]: {dest}. Fix: Reconcile with the approved {source}.")
        report.append(item)
    return report


def check_scaffold(root: Path, task_id: str, verify: bool = False, *, edit_root: Path | None = None) -> dict:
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
    mode = "verify" if verify else "preview"
    if edit_root is not None:
        saved = state.get("edit_scope", [])
        if (verify or not implementing or edit_root.resolve() != root
                or (saved and root.name not in saved and str(root) not in saved)
                or not all(row["from"] == "template/" + row["path"] for row in report)):
            raise ValueError("SCAFFOLD_GATE: require Implementation, approved template and current root grant")
        for row in report:
            path = root / row["path"]
            data = (TEMPLATE_DIR / row["path"]).read_bytes()
            if hashlib.sha256(data).hexdigest() != row["expected_sha256"]:
                raise ValueError("SCAFFOLD_MISMATCH: template changed during apply")
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                stream.write(data)
        report = _inspect_scaffold(root, task_dir, pins, verify=True)
        mode = "apply"
    return {"task_id": task_id, "plan_revision": plan["revision"], "mode": mode, "files": report}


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


def next_action(*, task_dir: Path | None = None, task_type: str | None = None,
                mode: str = "auto", inferred_type: str | None = None, inferred_mode: str | None = None,
                authority: str = "read", edit_scope: list[str] | None = None, risk: bool = False,
                mixed: bool = False, missing_rule: bool = False, stage: str | None = None,
                repair_cycles: int = 0, repair: bool = False) -> dict:
    """Resolve accepted inputs only. The host owns grants and records the returned event."""
    state = {}
    evidence = []
    event = {"requested": [task_type, mode], "inferred": [inferred_type, inferred_mode],
             "applied": None, "evidence": evidence}
    if task_dir:
        errors = validate_state_dir(task_dir)
        if errors:
            evidence.append(errors[0].rule_id)
            event["reason"] = "invalid_record"
            return {"action": "blocked", "event": event}
        state = json.loads((task_dir / "state.json").read_bytes())
        repair_cycles = state["repair_cycles"]
        evidence.append("validated_record")

    kind = state.get("task_type") or task_type or inferred_type
    requested = state.get("mode") or (mode if mode != "auto" else inferred_mode or "standard")
    effective = "extended" if risk or mode == "extended" else requested
    event["applied"] = [kind, effective]
    result = {"event": event, "repair_cycles": repair_cycles}

    def decide(action, reason):
        event["reason"] = reason
        if "stage" in result:
            result["role"] = "developer" if action in ("repair", "premise_reset") else stage_role(result["stage"], effective)
        return {**result, "action": action}

    if authority == "research" and not state:
        event["applied"] = ["spike", effective]
        kind = "spike"
        evidence.append("research_only")
    if mixed:
        return decide("split", "mixed_request")
    if not kind or (task_type and task_type != kind) or (authority == "research" and kind != "spike"):
        return decide("clarify", "ambiguous_route")
    if missing_rule:
        return decide("clarify", "missing_business_rule")
    if effective == "extended" and state.get("mode") != "extended":
        return decide("initialize_extended", "new_risk" if risk else "owner_checkpoints")
    if not 0 <= repair_cycles <= MAX_REPAIR_CYCLES:
        return decide("needs_decision", "invalid_repair_count")

    route = dict(STAGE_ARTIFACTS[kind])
    if state:
        if state["status"] == "completed":
            return decide("complete", "all_stages_approved")
        stage = next(name for name in route if state["stages"][name]["status"] not in ("approved", "not_applicable"))
        entry = state["stages"][stage]
        status = entry["status"]
        result.update(stage=stage, revision=entry["revision"] + int(status in ("pending", "invalidated")))
        if status == "awaiting_human_approval":
            evidence.append("pinned_submission")
            return decide("await_owner", "approval_required")
        if status in ("needs_decision", "cancelled"):
            return decide(status, "owner_checkpoint")
        if status == "blocked" and not (stage == "review" and repair):
            return decide("blocked", "resolve_blocker")
    else:
        direct = authority == "implement" and any(s.strip() for s in edit_scope or [])
        defaults = {"spike": "research", "bug": "diagnosis_plan", "feature": "implementation" if direct else "plan"}
        stage = stage or defaults[kind]
        if stage not in route:
            return decide("clarify", "stage_mismatch")
        result["stage"] = stage

    if repair and (stage != "review" or repair_cycles >= MAX_REPAIR_CYCLES):
        return decide("needs_decision", "repair_cap" if repair_cycles >= MAX_REPAIR_CYCLES else "repair_stage")
    if stage == "implementation" or repair:
        scope = sorted({item for item in edit_scope or [] if item.strip()})
        saved = state.get("edit_scope")
        if saved:
            scope = sorted(set(scope).intersection(saved))
        if authority != "implement" or not scope:
            return decide("request_edit_scope", "no_edit_grant")
        evidence.append("scoped_grant")
        result["edit_scope"] = scope
        if repair:
            return decide("premise_reset" if repair_cycles else "repair", "review_changes_requested")
    if stage in OPTIONAL_STAGES[kind]:
        skipped = state and state["stages"]["experiment_plan"]["status"] == "not_applicable"
        if skipped or authority != "experiment":
            if stage == "experiment" and state and not skipped:
                return decide("request_experiment_grant", "no_experiment_grant")
            return decide("skip_experiment", "experiment_not_authorized")
    if state:
        if status in ("pending", "invalidated"):
            return decide("begin", "previous_approved")
        if (task_dir / route[stage]).is_file():
            try:
                _submission(task_dir, state, stage)
            except (ValueError, OSError) as exc:
                rule = re.search(r"\[([A-Z_]+)\]|^(QUALITY_[A-Z_]+):", str(exc))
                code = (rule.group(1) or rule.group(2)) if rule else "incomplete_draft"
                evidence.append(code)
                if code.startswith("QUALITY_"):
                    return decide("run_checks", "required_evidence")
            else:
                evidence.append("validated_artifact")
                return decide("submit", "ready_for_owner")
    if stage == "review":
        return decide("dispatch_review", "independent_review_required")
    if stage == "experiment":
        return decide("scratch_experiment", "explicit_experiment_grant")
    if stage == "implementation":
        return decide("implement", "scoped_grant")
    return decide("research" if kind == "spike" else "plan", "read_only_stage")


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
    sealed = prior in ("awaiting_human_approval", "approved")
    if ((new_status == "approved" and (prior != "awaiting_human_approval" or bump_revision))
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

        if new_status == "awaiting_human_approval":
            entry["files_sha256"] = _submission(task_dir, state, stage)
            entry["submitted_revision"] = entry["revision"]
            if stage == "implementation":
                roots = _review_roots(task_dir, state)
                if all((root / ".git").exists() for root in roots):
                    entry["verified_snapshot"] = capture_snapshot(roots).sha256
            if stage == "review":
                entry["snapshot_bound"] = True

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
                raw_root, ["diff", "--binary", "--cached", "--no-ext-diff", "--", ".", ":(exclude).sdlc"]
            )
            unstaged = _git_out(
                raw_root, ["diff", "--binary", "--no-ext-diff", "--", ".", ":(exclude).sdlc"]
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

def _review_fields(text: str) -> tuple[list[str], list[str]]:
    independence = re.findall(r"^INDEPENDENCE:[ \t]*(.*)$", text, re.M)
    if len(re.findall(r"^\s*independence\s*:", text, re.M | re.I)) != len(independence):
        independence = []
    verdicts = re.findall(r"^(?:Verdict:[ \t]*)?(AI PASS|BLOCKED|CHANGES REQUESTED|REVIEW: PENDING)[ \t]*$", text, re.M)
    return independence, verdicts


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
        data_rows = _table(text, "Acceptance criteria")[1:]
        if not data_rows:
            violations.append(
                LintViolation("SPEC_AC_TABLE", "Spec has no Acceptance criteria table rows", "Add at least one '| **AC-01** | **Given** ... | **SOURCE_BACKED** — ... |' row")
            )
        seen_ids: set[str] = set()
        has_unaccepted = False
        for cells in data_rows:
            row = " ".join(cells)
            if not AC_ID_RE.fullmatch(cells[0]):
                violations.append(
                    LintViolation("SPEC_AC_ID", f"AC row lacks stable AC-NN identifier: {row[:60]}", "Prefix each AC row with '**AC-01**'")
                )
            else:
                ac_id = cells[0]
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
            if not any(re.search(r"\b" + basis + r"\b", row) for basis in VALID_AC_BASES):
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
        if not _section(text, "Summary"):
            violations.append(LintViolation("PLAN_SECTION", "Missing summary", "Describe the implementation"))
        tasks = _plan_ids(text, "Implementation tasks")
        tests = _plan_ids(text, "Verification")
        if not tasks or not tests:
            violations.append(LintViolation("PLAN_AC_TRACE", "Missing task or verification mapping",
                                            "Use AC ID columns, file operations and concrete test seams"))
        elif tasks != tests:
            violations.append(LintViolation("AC_COVERAGE", "Task and verification IDs differ",
                                            "Map the same AC IDs in both tables"))

    elif kind in ("diagnosis", "diagnosis_plan"):
        if not any(re.search(r"\b" + tok + r"\b", text) for tok in VALID_REPRODUCTION):
            violations.append(
                LintViolation(
                    "BUG_REPRODUCTION_STATUS",
                    "Diagnosis plan lacks canonical reproduction classification",
                    f"State one of {', '.join(VALID_REPRODUCTION)}",
                )
            )
        if not _section(text, "Repair tasks"):
            violations.append(
                LintViolation("BUG_REPAIR_TABLE", "Diagnosis plan missing '## Repair tasks' section", "Add '## Repair tasks' mapping repair and regression test seam")
            )

    elif kind == "implementation":
        refs = re.findall(r"^Verification: (evidence/implementation/quality/(?:[\w.-]+/)?results.json)$", text, re.M)
        recorded = re.search(r"^NOT RUN:[ \t]*\S.*$", text, re.M)
        for ref in refs:
            if ".." in Path(ref).parts or not (path.parent / ref).is_file():
                violations.append(LintViolation("QUALITY_MISSING", "Missing runner report", "Run quality-run"))
        if not (refs or recorded or MANUAL_CHECK.search(text)):
            violations.append(LintViolation("IMPL_VERIFICATION", "No verification evidence",
                                            "Supply a quality report, Command/Outcome/Evidence lines or NOT RUN: <reason>"))

    elif kind == "review":
        independence, verdicts = _review_fields(text)
        claims_pass = bool(re.search(r"\bAI[_ ]PASS\b", text))
        indep_not_verified = independence != ["VERIFIED"]
        has_blocking_sev = bool(re.search(r"(?:\*\*|##+\s*|^[-*] +|^)(Critical|High)\b", text, re.M))
        if independence not in (["VERIFIED"], ["NOT VERIFIED"]):
            violations.append(LintViolation("REVIEW_INDEPENDENCE_MISSING", "Invalid independence field",
                                            "Report exactly one INDEPENDENCE: VERIFIED or INDEPENDENCE: NOT VERIFIED"))
        if len(verdicts) != 1 or (claims_pass and verdicts != ["AI PASS"]):
            violations.append(LintViolation("REVIEW_VERDICT", "Missing or conflicting verdict",
                                            "Report exactly one verdict"))
        if indep_not_verified and claims_pass:
            violations.append(
                LintViolation("REVIEW_UNVERIFIED_PASS", "Review claims AI PASS while INDEPENDENCE is NOT VERIFIED", "Downgrade verdict to BLOCKED or REVIEW: PENDING")
            )
        if has_blocking_sev and claims_pass:
            violations.append(
                LintViolation("REVIEW_BLOCKING_FINDING_PASS", "Review claims AI PASS despite Critical or High findings", "Return CHANGES REQUESTED when Critical or High defects exist")
            )
    elif kind in dict(STAGE_ARTIFACTS["spike"]):
        if not any(line.strip() and not line.startswith("#") for line in text.splitlines()):
            violations.append(LintViolation("SPIKE_EMPTY", f"Empty {kind}", "Record the findings or decision"))
        if kind == "decision" and not re.search(r"\b(PROCEED|CLARIFY|STOP)\b", text):
            violations.append(LintViolation("SPIKE_DECISION", "Missing decision", "Choose PROCEED, CLARIFY or STOP"))
    else:
        violations.append(
            LintViolation("UNKNOWN_ARTIFACT_KIND", f"Unknown artifact kind '{kind}'", "Use a canonical stage name")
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

    for rel in (".claude-plugin/plugin.json", ".cursor-plugin/plugin.json", "agents/sdlc-reviewer.md",
                "agents/sdlc-planner.md", "skills/sdlc-work/SKILL.md", "config/model-routing.json"):
        if not (plugin_dir / rel).is_file():
            issues.append(f"missing_plugin_file:{rel}")

    for name in ("planner", "reviewer"):
        path = plugin_dir / f"agents/sdlc-{name}.md"
        if path.is_file():
            front = path.read_text(encoding="utf-8").split("---", 2)
            if len(front) != 3 or not {"tools: Read, Grep, Glob", "readonly: true"} <= set(front[1].splitlines()):
                issues.append(f"{name}_not_readonly")

    for legacy in (".claude/skills/sdlc-work", ".cursor/skills/sdlc-work"):
        if (workspace_root / legacy).exists():
            issues.append(f"legacy_project_skill_conflict:{legacy}")

    context_state = check_context_manifest(workspace_root)
    return {
        "plugin_dir": str(plugin_dir),
        "workspace_root": str(workspace_root),
        "live_discovery": "not_verified",
        "reviewer_dispatch": "not_verified",
        "plugin_ready": not any(i.startswith(("missing_plugin_file", "reviewer_not_readonly", "planner_not_readonly")) for i in issues),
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
    p_mr.add_argument("--planning-risk", choices=["low", "high"], help="opt-in planning experiment")
    p_mr.add_argument("--action")
    p_mr.add_argument("--stage")
    p_mr.add_argument("--mode", choices=VALID_MODES, default="standard")
    p_mr.add_argument("--risk", choices=["low", "high"], default="low")
    p_mr.add_argument("--reason", default="")
    p_mr.add_argument("--kind", choices=("role", "worker_profile"), default="role")

    action = sub.add_parser("next-action", help="resolve a route or resume without writing files")
    action.add_argument("--task-dir", type=Path)
    action.add_argument("--task-type", choices=VALID_TASK_TYPES)
    action.add_argument("--mode", choices=VALID_REQUESTED_MODES, default="auto")
    action.add_argument("--inferred-type", choices=VALID_TASK_TYPES)
    action.add_argument("--inferred-mode", choices=VALID_MODES)
    action.add_argument("--authority", choices=("read", "research", "implement", "experiment"), default="read")
    action.add_argument("--edit-scope", action="append")
    action.add_argument("--stage", choices=sorted({s for route in STAGE_ARTIFACTS.values() for s, _ in route}))
    action.add_argument("--repair-cycles", type=int, default=0)
    for flag in ("risk", "mixed", "missing-rule", "repair"):
        action.add_argument("--" + flag, action="store_true")

    p_si = sub.add_parser("state-init")
    p_si.add_argument("--root", type=Path, default=Path("."))
    p_si.add_argument("--task-id", required=True)
    p_si.add_argument("--task-type", required=True)
    p_si.add_argument("--mode", default="extended")
    p_si.add_argument("--requested-mode", default="extended")
    p_si.add_argument("--edit-scope", action="append", help="approved root, repeat for multiple roots")
    p_si.add_argument("--greenfield", action="store_true",
                      help="pin stage evidence and require AC coverage for a new Extended Feature")

    p_st = sub.add_parser("state-transition")
    p_st.add_argument("--task-dir", type=Path, required=True)
    p_st.add_argument("--stage", required=True)
    p_st.add_argument("--status", required=True)
    p_st.add_argument("--bump-revision", action="store_true")
    p_st.add_argument("--response-ref")
    p_st.add_argument("--premise-reset")
    p_st.add_argument("--repair", action="store_true", help="start a developer repair cycle")

    p_sv = sub.add_parser("state-validate")
    p_sv.add_argument("--task-dir", type=Path, required=True)

    template = sub.add_parser("template-manifest", help="print a template manifest for Plan approval")
    template.add_argument("--template", choices=[TEMPLATE], required=True)
    for command in ("scaffold-check", "scaffold-apply"):
        scaffold = sub.add_parser(command)
        scaffold.add_argument("--root", type=Path, required=True)
        scaffold.add_argument("--task-id", required=True)
        if command == "scaffold-check":
            scaffold.add_argument("--verify", action="store_true")
        else:
            scaffold.add_argument("--edit-root", type=Path, required=True, help="current owner-authorized root")

    for command in ("quality-run", "quality-verify"):
        checks = sub.add_parser(command, help="run or verify the committed project quality policy")
        checks.add_argument("--root", type=Path, default=Path("."))
        destination = checks.add_mutually_exclusive_group(required=True)
        destination.add_argument("--output", type=Path, help="temporary directory or evidence/implementation/quality")
        destination.add_argument("--task-id", help="approved template before first commit")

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
        if args.cmd == "next-action":
            inputs = vars(args).copy()
            del inputs["cmd"]
            print(json.dumps(next_action(**inputs), sort_keys=True))
            return 0
        if args.cmd == "route-header":
            print(format_route_header(args.task_type, args.mode))
            return 0
        if args.cmd == "lint-handoff":
            errs = lint_handoff_text(args.path.read_text(encoding="utf-8"), args.kind)
        elif args.cmd == "model-route":
            route = resolve_model_route(args.policy, args.subject, args.host, args.kind, args.planning_risk,
                                        stage=args.stage, action=args.action, risk=args.risk,
                                        reason=args.reason, mode=args.mode)
            print(json.dumps(asdict(route), indent=2))
            return 0
        elif args.cmd == "state-init":
            out = init_task_state(args.root, args.task_id, args.task_type, args.mode, args.requested_mode,
                                  greenfield=args.greenfield, edit_scope=args.edit_scope)
            print(out)
            return 0
        elif args.cmd == "state-transition":
            state = transition_stage(
                args.task_dir, args.stage, args.status, args.bump_revision, args.response_ref, args.premise_reset, args.repair
            )
            print(json.dumps({"current_stage": state["current_stage"], "status": state["status"]}))
            return 0
        elif args.cmd == "state-validate":
            errs = validate_state_dir(args.task_dir)
        elif args.cmd == "template-manifest":
            print(json.dumps(template_manifest(), indent=2))
            return 0
        elif args.cmd in ("scaffold-check", "scaffold-apply"):
            print(json.dumps(check_scaffold(args.root, args.task_id, getattr(args, "verify", False),
                                            edit_root=getattr(args, "edit_root", None)), indent=2))
            return 0
        elif args.cmd in ("quality-run", "quality-verify"):
            root = args.root.resolve()
            approved_sha = None
            if args.task_id:
                check_scaffold(root, args.task_id, verify=True)
                task = root / ".sdlc/changes" / args.task_id
                approved_sha = _template_policy(task, json.loads((task / "state.json").read_bytes()))
                args.output = task / "evidence/implementation/quality"
            if args.cmd == "quality-run":
                quality.run(root, args.output, capture_snapshot([root]), approved_sha=approved_sha)
            config = quality.policy(root, approved_sha=approved_sha)
            quality.verify(root, args.output, capture_snapshot([root]), config=config)
            print(f"OK {args.output / quality.REPORT}")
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
