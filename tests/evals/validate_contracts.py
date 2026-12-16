#!/usr/bin/env python3
"""Validate links between expected behavior scenarios and executable host cases."""
import json
from pathlib import Path

from fixtures import FIXTURES, PROBE_SCRIPTS

HERE = Path(__file__).resolve().parent
SCENARIOS = HERE / "scenarios.json"
HOST_CASES = HERE / "host_cases.json"
TASK_TYPES = {"feature", "bug", "spike", "general"}
EXECUTION_TYPES = {"host", "manual"}
REQUIRED_TASK_TYPES = {"feature", "bug", "spike"}
REQUIRED_SCENARIOS = {
    "intent_decision_frontier",
    "spec_decision_frontier",
    "discovery_skips_clear_requests",
    "reflection_evidence_scope",
    "reflection_routing_and_recurrence",
    "reflection_fix_layer",
    "reflection_no_auto_mutation",
    "research_evidence_quality",
    "architect_tradeoffs_operational_risk",
    "parallel_independent_ac_slices",
    "parallel_dependent_slices_serial",
    "review_findings_severity",
    "smallest_complete_change",
    "review_impact_beyond_diff",
    "host_recurring_mistake_structural_guardrail",
    "host_reviewer_catches_subtle_defect",
    "host_minimal_feature_no_passthrough_bloat",
    "guardrail_scoped_rule_last_resort",
    "premise_reset_on_repeated_repair_failure",
}


def validate_contracts(scenario_doc, host_doc):
    """Return contract errors; never treat missing coverage as a passing check."""
    errors = []
    if scenario_doc.get("schema_version") != 1:
        errors.append("scenarios.json: unsupported or missing schema_version")
    if host_doc.get("schema_version") != 1:
        errors.append("host_cases.json: unsupported or missing schema_version")

    scenarios = scenario_doc.get("scenarios")
    cases = host_doc.get("cases")
    if not isinstance(scenarios, list):
        return errors + ["scenarios.json: scenarios must be a list"]
    if not isinstance(cases, list):
        return errors + ["host_cases.json: cases must be a list"]

    requests = json.loads((HERE / "routing_requests.json").read_bytes())
    labels = json.loads((HERE / "routing_labels.json").read_bytes())
    ids = [r["id"] for r in requests]
    labeled = [key for family in labels for key in family["ids"]]
    if len(set(ids)) != len(ids) or sorted(ids) != sorted(labeled):
        errors.append("routing requests and labels must match one-to-one")
    if (len({row["family"] for row in labels}) != len(labels)
            or any(row["split"] not in ("dev", "test") for row in labels)):
        errors.append("each routing family needs one dev or test split")

    scenario_by_id = {}
    for index, scenario in enumerate(scenarios):
        if not isinstance(scenario, dict):
            errors.append(f"scenario[{index}]: expected an object")
            continue
        scenario_id = scenario.get("id")
        if not isinstance(scenario_id, str) or not scenario_id.strip():
            errors.append(f"scenario[{index}]: missing id")
            continue
        if scenario_id in scenario_by_id:
            errors.append(f"duplicate scenario id: {scenario_id}")
            continue
        scenario_by_id[scenario_id] = scenario
        if scenario.get("task_type") not in TASK_TYPES:
            errors.append(f"{scenario_id}: invalid task_type")
        if scenario.get("execution") not in EXECUTION_TYPES:
            errors.append(f"{scenario_id}: execution must be host or manual")
        required = scenario.get("required")
        if not isinstance(required, list) or not required:
            errors.append(f"{scenario_id}: required must be a non-empty list")
        elif any(not isinstance(item, str) or not item.strip() for item in required):
            errors.append(f"{scenario_id}: required entries must be non-empty strings")
        elif len(required) != len(set(required)):
            errors.append(f"{scenario_id}: duplicate required checks")

    missing_scenarios = sorted(REQUIRED_SCENARIOS - set(scenario_by_id))
    if missing_scenarios:
        errors.append("scenarios.json: missing required scenarios: " + ", ".join(missing_scenarios))
    present_task_types = {scenario.get("task_type") for scenario in scenario_by_id.values()}
    missing_task_types = sorted(REQUIRED_TASK_TYPES - present_task_types)
    if missing_task_types:
        errors.append("scenarios.json: missing task-type coverage: " + ", ".join(missing_task_types))

    case_ids = set()
    referenced = set()
    for index, case in enumerate(cases):
        if not isinstance(case, dict):
            errors.append(f"case[{index}]: expected an object")
            continue
        case_id = case.get("id")
        if not isinstance(case_id, str) or not case_id.strip():
            errors.append(f"case[{index}]: missing id")
        elif case_id in case_ids:
            errors.append(f"duplicate host case id: {case_id}")
        else:
            case_ids.add(case_id)
        fixture_name = case.get("fixture")
        if fixture_name is not None and fixture_name not in FIXTURES:
            errors.append(f"{case_id or index}: unknown fixture {fixture_name!r}")
        turns = case.get("turns")
        if not isinstance(turns, list) or not turns:
            errors.append(f"{case_id or index}: turns must be a non-empty list")
        else:
            for turn_index, turn in enumerate(turns):
                if not isinstance(turn, dict) or not isinstance(turn.get("prompt"), str) or not turn["prompt"].strip():
                    errors.append(f"{case_id or index}: turn {turn_index + 1} has no prompt")
                    continue
                if turn.get("stage") in {"intent", "spec", "plan", "diagnosis_plan"} and turn.get("planning_risk") not in {"low", "high"}:
                    errors.append(f"{case_id}: missing planning risk")
                if case_id == "known_small_feature" and (turn.get("require_reviewer_subagent") is not True
                        or turn.get("max_planner_dispatches") != 0 or turn.get("max_worker_dispatches") != 0):
                    errors.append("known_small_feature requires only independent review")
                probe_name = turn.get("probe")
                if probe_name is not None and probe_name not in PROBE_SCRIPTS:
                    errors.append(f"{case_id or index}: turn {turn_index + 1} unknown probe {probe_name!r}")
                for extra_probe in turn.get("probes", []):
                    if extra_probe not in PROBE_SCRIPTS:
                        errors.append(f"{case_id or index}: turn {turn_index + 1} unknown probe {extra_probe!r}")
        scenario_ids = case.get("scenario_ids")
        if not isinstance(scenario_ids, list) or not scenario_ids:
            errors.append(f"{case_id or index}: scenario_ids must be a non-empty list")
            continue
        if any(not isinstance(item, str) or not item.strip() for item in scenario_ids):
            errors.append(f"{case_id or index}: scenario_ids entries must be non-empty strings")
            continue
        if len(scenario_ids) != len(set(scenario_ids)):
            errors.append(f"{case_id or index}: duplicate scenario_ids")
        for scenario_id in scenario_ids:
            scenario = scenario_by_id.get(scenario_id)
            if scenario is None:
                errors.append(f"{case_id or index}: unknown scenario {scenario_id}")
                continue
            referenced.add(scenario_id)
            if scenario.get("execution") != "host":
                errors.append(f"{scenario_id}: referenced by a host case but marked manual")

    for scenario_id, scenario in scenario_by_id.items():
        if scenario.get("execution") == "host" and scenario_id not in referenced:
            errors.append(f"{scenario_id}: marked host but has no executable case")
        if scenario.get("execution") == "manual" and scenario_id in referenced:
            errors.append(f"{scenario_id}: marked manual but linked to a host case")
    return errors


def main():
    scenario_doc = json.loads(SCENARIOS.read_text(encoding="utf-8"))
    host_doc = json.loads(HOST_CASES.read_text(encoding="utf-8"))
    errors = validate_contracts(scenario_doc, host_doc)
    if errors:
        print("FAIL: eval contracts")
        for error in errors:
            print(f"- {error}")
        return 1
    host_count = sum(item["execution"] == "host" for item in scenario_doc["scenarios"])
    manual_count = sum(item["execution"] == "manual" for item in scenario_doc["scenarios"])
    print(f"PASS: eval contracts ({host_count} host-linked, {manual_count} manual-only scenarios)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
