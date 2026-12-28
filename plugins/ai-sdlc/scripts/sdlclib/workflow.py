from __future__ import annotations

import json
from pathlib import Path
import re


from .contracts import MAX_REPAIR_CYCLES, OPTIONAL_STAGES, STAGE_ARTIFACTS
from .routing import stage_role
from .state import _submission, validate_state_dir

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
                if str(exc).startswith("REVIEW_PENDING:"):
                    return decide("blocked", "review_pending")
                if code.startswith("QUALITY_"):
                    return decide("run_checks", "required_evidence")
            else:
                evidence.append("validated_artifact")
                if stage == "review":
                    return decide("approve_review", "verified_independent_pass")
                return decide("submit", "ready_for_owner")
    if stage == "review":
        return decide("dispatch_review", "independent_review_required")
    if stage == "experiment":
        return decide("scratch_experiment", "explicit_experiment_grant")
    if stage == "implementation":
        return decide("implement", "scoped_grant")
    return decide("research" if kind == "spike" else "plan", "read_only_stage")
