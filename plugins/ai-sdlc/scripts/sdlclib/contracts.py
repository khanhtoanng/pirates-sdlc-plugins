from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re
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
    kind: Literal["role"]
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

def _validate_task_id(task_id: str) -> None:
    if not TASK_ID_RE.match(task_id or ""):
        raise ValueError(
            LintViolation(
                "INVALID_TASK_ID",
                f"Task ID '{task_id}' is not a valid lowercase hyphenated slug",
                "Use lowercase letters and digits separated by single hyphens (e.g. 'customer-status')",
            ).format()
        )
