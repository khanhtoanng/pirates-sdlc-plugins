from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Literal


from .contracts import (
    GUARDRAIL_PROOF_RE,
    LintViolation,
    MODEL_ROUTE_RE,
    ModelRouteDecision,
    SDLC_ROUTE_RE,
    STAGE_ARTIFACTS,
    VALID_MODES,
    VALID_ROUTE_STATUSES,
    VALID_TASK_TYPES,
)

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
    for line in re.sub(r"`[^`]*`", "", text).splitlines():
        if re.search(r"\b(AI_PASS|CHANGES_REQUESTED|NEEDS_DECISION|READY_FOR_REVIEW)\b", line):
            violations.append(LintViolation("STATUS_SPELLING", line, "Use spaces in status labels"))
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
    policy_path: Path, subject: str, host: str, kind: str = "role",
    *, action: str | None = None, stage: str | None = None, risk: str = "low",
    reason: str = "", mode: str = "standard",
) -> ModelRouteDecision:
    policy = json.loads(Path(policy_path).read_bytes())
    families = policy.get("families", {})
    if (policy.get("schema_version") != 5 or not isinstance(families, dict) or set(families) != {"deep"} or set(policy) != {"schema_version","families","host_adapters"}
            or not all(isinstance(families.get(k), str) and families[k] not in ("", "discover", "inherit_parent")
                       for k in ("deep",))):
        raise ValueError("MODEL_POLICY_SCHEMA: expected version 5")
    adapter = policy.get("host_adapters", {}).get(host)
    if not adapter or adapter.get("selection") not in ("inherit", "alias") or not adapter.get("verification"):
        raise ValueError(f"UNSUPPORTED_HOST: {host}")
    if risk not in ("low", "high"):
        raise ValueError("MODEL_RISK: use low or high")
    if stage and stage not in STAGE_ROLES:
        raise ValueError(f"UNKNOWN_STAGE: {stage}")
    if action and action not in ("plan", "research", "scratch_experiment", "implement",
                                 "dispatch_review", "repair", "premise_reset", "run_checks"):
        raise ValueError("MODEL_ACTION: resolve workflow gates before selecting execution")
    dispatch, agent, family, permission = "inline", None, None, "current_grant"
    if kind == "role":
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
