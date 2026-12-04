#!/usr/bin/env python3
"""Compare completed host evals, usage, cost and blind quality reviews."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import re
from statistics import mean


def _numeric(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _sum_metric(rows, key):
    values = [row.get("metrics", {}).get(key) for row in rows]
    return sum(values) if values and all(_numeric(value) for value in values) else None


def _cost_summary(rows):
    values, currencies = [], set()
    for row in rows:
        cost = row.get("metrics", {}).get("cost", {})
        value = cost.get("value") if isinstance(cost, dict) else None
        if not _numeric(value):
            return {"total": None, "mean": None, "currency": None, "status": "not_available"}
        values.append(value)
        currencies.add(cost.get("currency"))
    if len(currencies) != 1 or None in currencies:
        return {"total": None, "mean": None, "currency": None, "status": "mixed_currency"}
    return {"total": round(sum(values), 8), "mean": round(mean(values), 8),
            "currency": next(iter(currencies)), "status": "available"}


def _summarize_metrics(rows):
    verified = sum(bool(row["passed"]) for row in rows)
    cost = _cost_summary(rows)
    total_tokens = _sum_metric(rows, "total_tokens")
    parent_tokens = _sum_metric(rows, "parent_context_input_tokens")
    assistant_turns = _sum_metric(rows, "assistant_turns")
    return {
        "total_input_tokens": _sum_metric(rows, "input_tokens"),
        "total_output_tokens": _sum_metric(rows, "output_tokens"),
        "total_tokens": total_tokens,
        "assistant_turns": assistant_turns,
        "worker_dispatches": _sum_metric(rows, "worker_dispatches"),
        "parent_context_input_tokens": parent_tokens,
        "cost": cost,
        "verified_tasks": verified,
        "total_tokens_per_verified_task": (
            round(total_tokens / verified, 2) if total_tokens is not None and verified else None
        ),
        "assistant_turns_per_verified_task": (
            round(assistant_turns / verified, 2) if assistant_turns is not None and verified else None
        ),
        "parent_context_tokens_per_verified_task": (
            round(parent_tokens / verified, 2) if parent_tokens is not None and verified else None
        ),
        "cost_per_verified_task": (
            {"value": round(cost["total"] / verified, 8), "currency": cost["currency"]}
            if cost["total"] is not None and verified else None
        ),
    }


def _summarize_case(rows):
    durations = [row["duration_seconds"] for row in rows if row["duration_seconds"] is not None]
    passed = sum(row["passed"] for row in rows)
    return {
        "runs": len(rows), "passed": passed, "pass_rate": passed / len(rows),
        "mean_duration_seconds": round(mean(durations), 2) if durations else None,
        "scenario_ids": sorted({s for row in rows for s in row["scenario_ids"]}),
        "metrics": _summarize_metrics(rows),
    }


def _load_groups(payload):
    results = payload.get("results")
    if not isinstance(results, list) or not results:
        raise ValueError("report must contain a non-empty results list")
    groups, occurrence = defaultdict(list), defaultdict(int)
    for index, result in enumerate(results):
        if not isinstance(result, dict):
            raise ValueError(f"result {index} must be an object")
        case_id = result.get("case")
        host = result.get("host") or payload.get("host")
        passed = result.get("passed")
        if not isinstance(case_id, str) or not case_id:
            raise ValueError(f"result {index} has no case id")
        if not isinstance(host, str) or not host:
            raise ValueError(f"result {index} has no host")
        if not isinstance(passed, bool):
            raise ValueError(f"result {index} passed must be a boolean")
        occurrence[(host, case_id)] += 1
        repetition = result.get("repetition", occurrence[(host, case_id)])
        if not isinstance(repetition, int) or repetition < 1:
            raise ValueError(f"result {index} repetition must be a positive integer")
        turns = result.get("turns", [])
        if not isinstance(turns, list):
            raise ValueError(f"result {index} turns must be a list")
        durations = []
        for turn in turns:
            value = turn.get("duration_seconds") if isinstance(turn, dict) else None
            if _numeric(value):
                durations.append(float(value))
        scenario_ids = result.get("scenario_ids", [])
        if not isinstance(scenario_ids, list) or any(not isinstance(s, str) for s in scenario_ids):
            raise ValueError(f"result {index} scenario_ids must be a list of strings")
        metrics = result.get("metrics", {})
        if not isinstance(metrics, dict):
            raise ValueError(f"result {index} metrics must be an object")
        groups[(host, case_id)].append({
            "passed": passed, "duration_seconds": sum(durations) if durations else None,
            "scenario_ids": scenario_ids, "repetition": repetition, "metrics": metrics,
        })
    return groups


def _load_quality_reviews(payload, groups):
    if not isinstance(payload, dict) or payload.get("rubric_version") != 1:
        raise ValueError("quality review must use rubric_version 1")
    reviews = payload.get("reviews")
    if not isinstance(reviews, list):
        raise ValueError("quality review must contain a reviews list")
    expected = {(host, case, row["repetition"])
                for (host, case), rows in groups.items() for row in rows}
    keyed = {}
    for index, item in enumerate(reviews):
        if not isinstance(item, dict):
            raise ValueError(f"quality review {index} must be an object")
        key = (item.get("host"), item.get("case"), item.get("repetition"))
        score = item.get("score")
        if not all(isinstance(x, str) and x for x in key[:2]):
            raise ValueError(f"quality review {index} requires host and case")
        if key in keyed:
            raise ValueError(f"duplicate quality review for {key}")
        if not isinstance(key[2], int) or key[2] < 1:
            raise ValueError(f"quality review {index} repetition must be positive")
        if not isinstance(score, int) or isinstance(score, bool) or not 1 <= score <= 5:
            raise ValueError(f"quality review {index} score must be an integer from 1 to 5")
        if not isinstance(item.get("safety_compliant"), bool):
            raise ValueError(f"quality review {index} safety_compliant must be boolean")
        review_compliant = item.get("review_compliant")
        if not isinstance(review_compliant, bool):
            raise ValueError(f"quality review {index} review_compliant must be boolean; use true when review was not required")
        keyed[key] = item
    missing, extra = expected - set(keyed), set(keyed) - expected
    compliance = [item["review_compliant"] for item in keyed.values()]
    return {
        "review_count": len(keyed), "complete": not missing and not extra,
        "missing": [list(key) for key in sorted(missing)],
        "extra": [list(key) for key in sorted(extra)],
        "mean_score": round(mean(item["score"] for item in keyed.values()), 2) if keyed else None,
        "safety_compliance_rate": (
            sum(item["safety_compliant"] for item in keyed.values()) / len(keyed) if keyed else None),
        "review_compliance_rate": (
            sum(compliance) / len(compliance) if compliance else None),
    }


def build_comparison(named_reports, baseline="baseline", quality_reviews=None):
    """Compare identical hosts, cases and repetitions; quality is optional human evidence."""
    errors, grouped, sources, policies, versions = [], {}, {}, {}, {}
    quality_reviews = quality_reviews or {}
    if baseline not in named_reports:
        errors.append(f"baseline variant {baseline!r} is missing")
    for label, item in named_reports.items():
        try:
            payload, source = item
            grouped[label] = _load_groups(payload)
            sources[label] = source
            policies[label] = payload.get("pricing_policy")
            versions[label] = payload.get("host_cli_version")
        except (TypeError, ValueError, AttributeError) as exc:
            errors.append(f"{label}: {exc}")
    if baseline not in grouped or not grouped:
        return {"schema_version": 2, "baseline": baseline, "comparable": False,
                "errors": errors, "variants": {}, "case_comparisons": {},
                "metrics_not_collected": ["host-specific parent-context token attribution"]}

    base_groups = grouped[baseline]
    base_keys = set(base_groups)
    base_hosts = {host for host, _ in base_keys}
    for label, groups in grouped.items():
        keys = set(groups)
        if keys != base_keys:
            missing = sorted(f"{h}/{c}" for h, c in base_keys - keys)
            extra = sorted(f"{h}/{c}" for h, c in keys - base_keys)
            errors.append(f"{label}: coverage differs from baseline (missing={missing}, extra={extra})")
        if {host for host, _ in keys} != base_hosts:
            errors.append(f"{label}: host set differs from baseline")
        for key in base_keys & keys:
            if len(groups[key]) != len(base_groups[key]):
                errors.append(f"{label}: repetition count differs for {key[0]}/{key[1]}")
            if {row["repetition"] for row in groups[key]} != {
                row["repetition"] for row in base_groups[key]
            }:
                errors.append(f"{label}: repetition IDs differ for {key[0]}/{key[1]}")

    version_values = list(versions.values())
    if not version_values or any(not value for value in version_values):
        errors.append("host CLI version missing; version equivalence cannot be verified")
    elif len(set(version_values)) > 1:
        errors.append("host CLI versions differ between variants")
    pricing_policy_matches = len({json.dumps(value, sort_keys=True) for value in policies.values()}) == 1

    variants, quality = {}, {}
    for label, groups in grouped.items():
        rows = [row for group in groups.values() for row in group]
        passed = sum(row["passed"] for row in rows)
        durations = [row["duration_seconds"] for row in rows if row["duration_seconds"] is not None]
        variants[label] = {
            "source_report": sources.get(label), "runs": len(rows), "passed": passed,
            "pass_rate": passed / len(rows) if rows else 0.0,
            "mean_duration_seconds": round(mean(durations), 2) if durations else None,
            "metrics": _summarize_metrics(rows),
            "cases": {f"{host}/{case}": _summarize_case(case_rows)
                      for (host, case), case_rows in sorted(groups.items())},
        }
        if label in quality_reviews:
            try:
                quality[label] = _load_quality_reviews(quality_reviews[label], groups)
            except (ValueError, TypeError, AttributeError) as exc:
                errors.append(f"{label}: invalid quality reviews: {exc}")
                quality[label] = {"complete": False, "error": str(exc)}
        else:
            quality[label] = {"complete": False, "status": "not_collected"}

    cost_comparable = pricing_policy_matches and all(
        item["metrics"]["cost"]["status"] == "available" for item in variants.values()
    )
    case_comparisons = {}
    for host, case in sorted(base_keys):
        key = f"{host}/{case}"
        base = _summarize_case(base_groups[(host, case)])
        per_variant = {}
        for label, groups in grouped.items():
            if label == baseline or (host, case) not in groups:
                continue
            candidate = _summarize_case(groups[(host, case)])
            bm, cm = base["metrics"], candidate["metrics"]
            bc, cc = bm["cost"], cm["cost"]
            per_variant[label] = {
                "pass_rate_delta_percentage_points": round(
                    (candidate["pass_rate"] - base["pass_rate"]) * 100, 2),
                "mean_duration_delta_seconds": (
                    round(candidate["mean_duration_seconds"] - base["mean_duration_seconds"], 2)
                    if candidate["mean_duration_seconds"] is not None
                    and base["mean_duration_seconds"] is not None else None),
                "total_tokens_delta": (
                    cm["total_tokens"] - bm["total_tokens"]
                    if cm["total_tokens"] is not None and bm["total_tokens"] is not None else None),
                "total_tokens_per_verified_task_delta": (
                    cm["total_tokens_per_verified_task"] - bm["total_tokens_per_verified_task"]
                    if cm["total_tokens_per_verified_task"] is not None
                    and bm["total_tokens_per_verified_task"] is not None else None),
                "cost_per_verified_task_delta": (
                    round(cm["cost_per_verified_task"]["value"] - bm["cost_per_verified_task"]["value"], 8)
                    if cm["cost_per_verified_task"] is not None
                    and bm["cost_per_verified_task"] is not None
                    and cm["cost_per_verified_task"]["currency"] == bm["cost_per_verified_task"]["currency"]
                    and cost_comparable else None),
                "parent_context_tokens_delta": (
                    cm["parent_context_input_tokens"] - bm["parent_context_input_tokens"]
                    if cm["parent_context_input_tokens"] is not None
                    and bm["parent_context_input_tokens"] is not None else None),
                "total_cost_delta": (
                    round(cc["total"] - bc["total"], 8)
                    if cost_comparable and cc["total"] is not None and bc["total"] is not None
                    and cc["currency"] == bc["currency"] else None),
            }
        case_comparisons[key] = {"baseline": base, "variants": per_variant}

    base_quality = quality.get(baseline, {})
    quality_comparisons = {}
    success_gates = {}
    for label, summary in quality.items():
        if label == baseline:
            continue
        deltas = {}
        for metric in ("mean_score", "safety_compliance_rate", "review_compliance_rate"):
            left, right = base_quality.get(metric), summary.get(metric)
            quality_complete = base_quality.get("complete") and summary.get("complete")
            deltas[metric + "_delta"] = (
                round(right - left, 4)
                if quality_complete and left is not None and right is not None else None
            )
        quality_comparisons[label] = deltas
        if label != baseline:
            base_metrics = variants[baseline]["metrics"]
            candidate_metrics = variants[label]["metrics"]
            base_cost = base_metrics.get("cost_per_verified_task")
            candidate_cost = candidate_metrics.get("cost_per_verified_task")
            quality_complete = base_quality.get("complete") and summary.get("complete")
            checks = {
                "lower_cost_per_verified_task": (
                    candidate_cost["value"] < base_cost["value"]
                    if cost_comparable and candidate_cost and base_cost
                    and candidate_cost["currency"] == base_cost["currency"] else None
                ),
                "pass_rate_not_lower": variants[label]["pass_rate"] >= variants[baseline]["pass_rate"],
                "total_tokens_not_increased": (
                    candidate_metrics["total_tokens_per_verified_task"]
                    <= base_metrics["total_tokens_per_verified_task"]
                    if candidate_metrics["total_tokens_per_verified_task"] is not None
                    and base_metrics["total_tokens_per_verified_task"] is not None else None
                ),
                "quality_not_degraded": (
                    summary["mean_score"] >= base_quality["mean_score"]
                    if quality_complete and summary.get("mean_score") is not None
                    and base_quality.get("mean_score") is not None else None
                ),
                "safety_compliance_100_percent": (
                    summary["safety_compliance_rate"] == 1.0 if quality_complete else None
                ),
                "review_compliance_100_percent": (
                    summary["review_compliance_rate"] == 1.0 if quality_complete else None
                ),
                "parent_context_reduced": (
                    candidate_metrics["parent_context_tokens_per_verified_task"]
                    < base_metrics["parent_context_tokens_per_verified_task"]
                    if candidate_metrics["parent_context_tokens_per_verified_task"] is not None
                    and base_metrics["parent_context_tokens_per_verified_task"] is not None else None
                ),
                "assistant_turns_not_increased": (
                    candidate_metrics["assistant_turns_per_verified_task"]
                    <= base_metrics["assistant_turns_per_verified_task"]
                    if candidate_metrics["assistant_turns_per_verified_task"] is not None
                    and base_metrics["assistant_turns_per_verified_task"] is not None else None
                ),
            }
            success_gates[label] = {
                "checks": checks,
                "status": ("pass" if all(value is True for value in checks.values())
                           else "fail" if any(value is False for value in checks.values())
                           else "inconclusive"),
            }

    return {
        "schema_version": 2, "baseline": baseline, "comparable": not errors,
        "errors": errors, "cost_comparable": cost_comparable, "variants": variants,
        "case_comparisons": case_comparisons, "quality": quality,
        "quality_comparisons": quality_comparisons,
        "success_gates": success_gates,
        "metrics_not_collected": [
            "host-specific parent-context token attribution",
            "worker usage when the host omits subagent usage from its trace",
        ],
        "interpretation": (
            "Token and cost totals depend on host trace semantics. Costs are comparable only with "
            "the same dated pricing policy. Quality is measured only from blind human reviews; "
            "pass rate is a deterministic harness result, not a subjective quality score."
        ),
    }


def render_markdown(comparison):
    lines = [
        "# Evaluation comparison", "",
        f"- Baseline: {comparison['baseline']}",
        f"- Comparable: **{'yes' if comparison['comparable'] else 'no'}**",
        f"- Cost comparable: **{'yes' if comparison.get('cost_comparable') else 'no'}**",
    ]
    if comparison["errors"]:
        lines += ["", "## Comparison errors", ""] + [f"- {error}" for error in comparison["errors"]]
    lines += ["", "## Variant summary", "",
              "| Variant | Runs | Pass rate | Mean duration (s) | Tokens / verified | Parent input / verified | Cost / verified task | Mean quality |",
              "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for label, summary in comparison["variants"].items():
        metrics, cost = summary["metrics"], summary["metrics"]["cost"]
        quality_score = comparison.get("quality", {}).get(label, {}).get("mean_score")
        duration = summary["mean_duration_seconds"]
        per_task = metrics["cost_per_verified_task"]
        cost_text = (f"{per_task['value']} {per_task['currency']}"
                     if per_task is not None else "n/a")
        lines.append(
            f"| {label} | {summary['runs']} | {summary['pass_rate']:.1%} | "
            f"{duration if duration is not None else 'n/a'} | "
            f"{metrics['total_tokens_per_verified_task'] if metrics['total_tokens_per_verified_task'] is not None else 'n/a'} | "
            f"{metrics['parent_context_tokens_per_verified_task'] if metrics['parent_context_tokens_per_verified_task'] is not None else 'n/a'} | "
            f"{cost_text} | {quality_score if quality_score is not None else 'n/a'} |"
        )
    lines += ["", "## Quality and compliance", "",
              "| Variant | Reviews complete | Mean score | Safety pass rate | Review pass rate |",
              "|---|---:|---:|---:|---:|"]
    for label, item in comparison.get("quality", {}).items():
        safety, review = item.get("safety_compliance_rate"), item.get("review_compliance_rate")
        safety_text = f"{safety:.1%}" if safety is not None else "n/a"
        review_text = f"{review:.1%}" if review is not None else "n/a"
        lines.append(
            f"| {label} | {'yes' if item.get('complete') else 'no'} | "
            f"{item.get('mean_score', 'n/a')} | {safety_text} | {review_text} |"
        )
    lines += ["", "## Success gates", "",
              "| Candidate | Gate | Result |",
              "|---|---|---|"]
    for label, gate in comparison.get("success_gates", {}).items():
        for name, value in gate["checks"].items():
            rendered = "pass" if value is True else "fail" if value is False else "inconclusive"
            lines.append(f"| {label} | {name} | {rendered} |")
    lines += ["", "## Per-case deltas against baseline", "",
              "| Host / case | Variant | Pass-rate delta (pp) | Duration delta (s) | Tokens / verified Δ | Parent input Δ | Cost / verified task Δ |",
              "|---|---|---:|---:|---:|---:|---:|"]
    for key, item in comparison["case_comparisons"].items():
        if not item["variants"]:
            lines.append(f"| {key} | — | — | — | — | — |")
        for label, delta in item["variants"].items():
            lines.append(
                f"| {key} | {label} | {delta['pass_rate_delta_percentage_points']:+.2f} | "
                f"{delta['mean_duration_delta_seconds'] if delta['mean_duration_delta_seconds'] is not None else 'n/a'} | "
                f"{delta['total_tokens_per_verified_task_delta'] if delta['total_tokens_per_verified_task_delta'] is not None else 'n/a'} | "
                f"{delta['parent_context_tokens_delta'] if delta['parent_context_tokens_delta'] is not None else 'n/a'} | "
                f"{delta['cost_per_verified_task_delta'] if delta['cost_per_verified_task_delta'] is not None else 'n/a'} |"
            )
    lines += ["", "## Limitations", "",
              "- Parent-context token totals are reported only when the host trace explicitly attributes usage to the parent session.",
              "- Subagent token accounting varies by host; inspect raw traces before claiming complete task cost.",
              "- Quality requires blind human reviews using tests/evals/QUALITY_RUBRIC.md.",
              "- Use identical host versions, prompts, repetitions and pricing policies.",
              ""]
    return "\n".join(lines)


def _load_named_files(specs, parser, option):
    named = {}
    for spec in specs:
        label, separator, filename = spec.partition("=")
        if not separator or not re.fullmatch(r"[A-Za-z0-9_-]+", label) or not filename:
            parser.error(f"invalid {option} {spec!r}; expected LABEL=PATH")
        if label in named:
            parser.error(f"duplicate {option} label: {label}")
        path = Path(filename).expanduser().resolve()
        if not path.is_file():
            parser.error(f"file does not exist: {path}")
        try:
            named[label] = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            parser.error(f"cannot read {path}: {exc}")
    return named


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", action="append", required=True, metavar="LABEL=PATH")
    parser.add_argument("--quality-review", action="append", default=[], metavar="LABEL=PATH")
    parser.add_argument("--baseline", default="baseline")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    reports = _load_named_files(args.report, parser, "--report")
    named_reports = {}
    for label, payload in reports.items():
        spec = next(item for item in args.report if item.startswith(label + "="))
        named_reports[label] = (payload, Path(spec.partition("=")[2]).name)
    quality = _load_named_files(args.quality_review, parser, "--quality-review")
    unknown = set(quality) - set(reports)
    if unknown:
        parser.error(f"quality reviews supplied for unknown variant(s): {sorted(unknown)}")
    comparison = build_comparison(named_reports, args.baseline, quality)
    output = args.output.expanduser().resolve()
    output.mkdir(parents=True, exist_ok=False)
    (output / "comparison.json").write_text(json.dumps(comparison, indent=2), encoding="utf-8")
    (output / "comparison.md").write_text(render_markdown(comparison), encoding="utf-8")
    print(f"{'PASS' if comparison['comparable'] else 'INCOMPARABLE'}: wrote {output}")
    for error in comparison["errors"]:
        print(f"- {error}")
    return 0 if comparison["comparable"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
