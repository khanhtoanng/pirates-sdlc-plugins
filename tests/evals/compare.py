#!/usr/bin/env python3
"""Compare completed eval reports without launching additional model-backed runs."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import re
from statistics import mean


def _summarize_case(rows):
    durations = [row["duration_seconds"] for row in rows if row["duration_seconds"] is not None]
    scenario_ids = sorted({scenario for row in rows for scenario in row["scenario_ids"]})
    passed = sum(row["passed"] for row in rows)
    return {
        "runs": len(rows),
        "passed": passed,
        "pass_rate": passed / len(rows),
        "mean_duration_seconds": round(mean(durations), 2) if durations else None,
        "scenario_ids": scenario_ids,
    }


def _load_groups(payload):
    results = payload.get("results")
    if not isinstance(results, list) or not results:
        raise ValueError("report must contain a non-empty results list")
    groups = defaultdict(list)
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
        turns = result.get("turns", [])
        if not isinstance(turns, list):
            raise ValueError(f"result {index} turns must be a list")
        durations = []
        for turn in turns:
            value = turn.get("duration_seconds") if isinstance(turn, dict) else None
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                durations.append(float(value))
        duration = sum(durations) if durations else None
        scenario_ids = result.get("scenario_ids", [])
        if not isinstance(scenario_ids, list) or any(not isinstance(x, str) for x in scenario_ids):
            raise ValueError(f"result {index} scenario_ids must be a list of strings")
        groups[(host, case_id)].append({
            "passed": passed,
            "duration_seconds": duration,
            "scenario_ids": scenario_ids,
        })
    return groups


def build_comparison(named_reports, baseline="baseline"):
    """Build comparable summaries and explicit coverage errors from named report payloads."""
    errors = []
    if baseline not in named_reports:
        errors.append(f"baseline variant {baseline!r} is missing")
    grouped = {}
    sources = {}
    for label, item in named_reports.items():
        try:
            payload, source = item
            grouped[label] = _load_groups(payload)
            sources[label] = source
        except (TypeError, ValueError, AttributeError) as exc:
            errors.append(f"{label}: {exc}")
    if baseline not in grouped or not grouped:
        return {
            "schema_version": 1,
            "baseline": baseline,
            "comparable": False,
            "errors": errors,
            "variants": {},
            "case_comparisons": {},
            "metrics_not_collected": ["token_usage", "model_cost", "host_cli_version"],
        }

    baseline_groups = grouped[baseline]
    baseline_keys = set(baseline_groups)
    baseline_hosts = {host for host, _ in baseline_keys}
    for label, groups in grouped.items():
        keys = set(groups)
        if keys != baseline_keys:
            missing = sorted(f"{host}/{case}" for host, case in baseline_keys - keys)
            extra = sorted(f"{host}/{case}" for host, case in keys - baseline_keys)
            errors.append(f"{label}: coverage differs from baseline (missing={missing}, extra={extra})")
        hosts = {host for host, _ in keys}
        if hosts != baseline_hosts:
            errors.append(f"{label}: host set differs from baseline")
        for key in baseline_keys & keys:
            if len(groups[key]) != len(baseline_groups[key]):
                errors.append(
                    f"{label}: repetition count differs for {key[0]}/{key[1]} "
                    f"({len(groups[key])} vs {len(baseline_groups[key])})"
                )

    variants = {}
    for label, groups in grouped.items():
        rows = [row for group in groups.values() for row in group]
        passed = sum(row["passed"] for row in rows)
        durations = [row["duration_seconds"] for row in rows if row["duration_seconds"] is not None]
        variants[label] = {
            "source_report": sources.get(label),
            "runs": len(rows),
            "passed": passed,
            "pass_rate": passed / len(rows) if rows else 0.0,
            "mean_duration_seconds": round(mean(durations), 2) if durations else None,
            "cases": {
                f"{host}/{case}": _summarize_case(case_rows)
                for (host, case), case_rows in sorted(groups.items())
            },
        }

    case_comparisons = {}
    for host, case in sorted(baseline_keys):
        key = f"{host}/{case}"
        baseline_summary = _summarize_case(baseline_groups[(host, case)])
        comparisons = {}
        for label, groups in grouped.items():
            if label == baseline or (host, case) not in groups:
                continue
            candidate_summary = _summarize_case(groups[(host, case)])
            comparisons[label] = {
                "pass_rate_delta_percentage_points": round(
                    (candidate_summary["pass_rate"] - baseline_summary["pass_rate"]) * 100, 2
                ),
                "mean_duration_delta_seconds": (
                    round(candidate_summary["mean_duration_seconds"] - baseline_summary["mean_duration_seconds"], 2)
                    if candidate_summary["mean_duration_seconds"] is not None
                    and baseline_summary["mean_duration_seconds"] is not None else None
                ),
            }
        case_comparisons[key] = {
            "baseline": baseline_summary,
            "variants": comparisons,
        }

    return {
        "schema_version": 1,
        "baseline": baseline,
        "comparable": not errors,
        "errors": errors,
        "variants": variants,
        "case_comparisons": case_comparisons,
        "metrics_not_collected": ["token_usage", "model_cost", "host_cli_version"],
        "interpretation": (
            "Pass rate and observed duration only. Compare identical host, cases and repetitions; "
            "this report does not establish causation or measure output quality."
        ),
    }


def render_markdown(comparison):
    lines = [
        "# Evaluation comparison",
        "",
        f"- Baseline: {comparison['baseline']}",
        f"- Comparable: **{'yes' if comparison['comparable'] else 'no'}**",
    ]
    if comparison["errors"]:
        lines += ["", "## Comparison errors", ""] + [f"- {error}" for error in comparison["errors"]]
    lines += [
        "",
        "## Variant summary",
        "",
        "| Variant | Runs | Pass rate | Mean duration (s) |",
        "|---|---:|---:|---:|",
    ]
    for label, summary in comparison["variants"].items():
        duration = summary["mean_duration_seconds"]
        lines.append(
            f"| {label} | {summary['runs']} | {summary['pass_rate']:.1%} | "
            f"{duration if duration is not None else 'n/a'} |"
        )
    lines += [
        "",
        "## Per-case comparison against baseline",
        "",
        "| Host / case | Baseline pass rate | Variant | Pass-rate delta (pp) | Duration delta (s) |",
        "|---|---:|---|---:|---:|",
    ]
    for key, item in comparison["case_comparisons"].items():
        if not item["variants"]:
            lines.append(f"| {key} | {item['baseline']['pass_rate']:.1%} | — | — | — |")
        for label, delta in item["variants"].items():
            duration = delta["mean_duration_delta_seconds"]
            lines.append(
                f"| {key} | {item['baseline']['pass_rate']:.1%} | {label} | "
                f"{delta['pass_rate_delta_percentage_points']:+.2f} | "
                f"{duration if duration is not None else 'n/a'} |"
            )
    lines += [
        "",
        "## Limitations",
        "",
        "- Token usage, model cost and host CLI version are not collected by this report.",
        "- Pass rate reflects the harness assertions in the input reports; it is not a quality score.",
        "- A no-plugin run is only a valid baseline when the host profile is isolated from other SDLC plugins.",
        "- Review the run manifests and raw traces before drawing conclusions.",
        "",
    ]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--report", action="append", required=True, metavar="LABEL=PATH",
        help="completed run report; repeat for baseline, previous and candidate",
    )
    parser.add_argument("--baseline", default="baseline", help="variant label used as the baseline")
    parser.add_argument("--output", type=Path, required=True, help="new directory for comparison.json and comparison.md")
    args = parser.parse_args()

    named_reports = {}
    for spec in args.report:
        label, separator, filename = spec.partition("=")
        if not separator or not re.fullmatch(r"[A-Za-z0-9_-]+", label) or not filename:
            parser.error(f"invalid --report {spec!r}; expected LABEL=PATH")
        if label in named_reports:
            parser.error(f"duplicate report label: {label}")
        path = Path(filename).expanduser().resolve()
        if not path.is_file():
            parser.error(f"report does not exist: {path}")
        try:
            named_reports[label] = (json.loads(path.read_text(encoding="utf-8")), path.name)
        except (OSError, json.JSONDecodeError) as exc:
            parser.error(f"cannot read {path}: {exc}")

    comparison = build_comparison(named_reports, args.baseline)
    output = args.output.expanduser().resolve()
    output.mkdir(parents=True, exist_ok=False)
    (output / "comparison.json").write_text(json.dumps(comparison, indent=2), encoding="utf-8")
    (output / "comparison.md").write_text(render_markdown(comparison), encoding="utf-8")
    print(f"{'PASS' if comparison['comparable'] else 'INCOMPARABLE'}: wrote {output}")
    if comparison["errors"]:
        for error in comparison["errors"]:
            print(f"- {error}")
    return 0 if comparison["comparable"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
