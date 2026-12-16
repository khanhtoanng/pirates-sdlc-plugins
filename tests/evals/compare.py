#!/usr/bin/env python3
"""Compare completed host evals with pass^k reliability, sign tests, bootstrap CIs and blind reviews."""
import argparse
from collections import Counter, defaultdict
import json
import math
from pathlib import Path
import random
import re
from statistics import mean, median


def _numeric(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def pass_pow_k(n, c, k):
    """Unbiased estimator for pass^k: probability that k randomly chosen runs all pass."""
    if k < 1 or n < k:
        return None
    if c < k:
        return 0.0
    return round(math.comb(c, k) / math.comb(n, k), 4)


def sign_p(wins, losses):
    """Two-sided exact binomial sign-test p-value over non-tied paired tasks."""
    n = wins + losses
    if n == 0:
        return 1.0
    k = min(wins, losses)
    return round(min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / (2 ** n)), 4)


def bootstrap_ratio_ci(pairs, resamples=2000, seed=20261207):
    """Deterministic 95% bootstrap CI of geometric mean ratio (candidate / baseline) across tasks."""
    valid = [(float(a), float(b)) for a, b in pairs if _numeric(a) and _numeric(b) and a > 0 and b > 0]
    if not valid:
        return {"geometric_mean_ratio": None, "ci95_low": None, "ci95_high": None, "pairs": 0}
    log_ratios = [math.log(b / a) for a, b in valid]
    point = math.exp(sum(log_ratios) / len(log_ratios))
    if len(log_ratios) < 2:
        val = round(point, 4)
        return {"geometric_mean_ratio": val, "ci95_low": val, "ci95_high": val, "pairs": 1}
    rng = random.Random(seed)
    n = len(log_ratios)
    means = sorted(
        math.exp(sum(log_ratios[rng.randrange(n)] for _ in range(n)) / n)
        for _ in range(resamples)
    )
    lo_idx = max(0, int(0.025 * resamples))
    hi_idx = min(resamples - 1, int(0.975 * resamples))
    return {
        "geometric_mean_ratio": round(point, 4),
        "ci95_low": round(means[lo_idx], 4),
        "ci95_high": round(means[hi_idx], 4),
        "pairs": n,
    }


def _sum_metric(rows, key):
    values = [row.get("metrics", {}).get(key) for row in rows]
    return sum(values) if values and all(_numeric(value) for value in values) else None


def _median_metric(rows, key):
    values = [row.get("metrics", {}).get(key) for row in rows if _numeric(row.get("metrics", {}).get(key))]
    return round(float(median(values)), 4) if values else None


def _cost_summary(rows):
    values, currencies = [], set()
    for row in rows:
        cost = row.get("metrics", {}).get("cost", {})
        value = cost.get("value") if isinstance(cost, dict) else None
        if not _numeric(value):
            return {"total": None, "mean": None, "median": None, "min": None, "max": None,
                    "currency": None, "status": "not_available"}
        values.append(value)
        currencies.add(cost.get("currency"))
    if len(currencies) != 1 or None in currencies:
        return {"total": None, "mean": None, "median": None, "min": None, "max": None,
                "currency": None, "status": "mixed_currency"}
    return {
        "total": round(sum(values), 8),
        "mean": round(mean(values), 8),
        "median": round(float(median(values)), 8),
        "min": round(min(values), 8),
        "max": round(max(values), 8),
        "currency": next(iter(currencies)),
        "status": "available",
    }


def _summarize_metrics(rows):
    verified = sum(bool(row["passed"]) for row in rows)
    cost = _cost_summary(rows)
    total_tokens = _sum_metric(rows, "total_tokens")
    parent_tokens = _sum_metric(rows, "parent_context_input_tokens")
    assistant_turns = _sum_metric(rows, "assistant_turns")
    durations = sorted(row["duration_seconds"] for row in rows if _numeric(row.get("duration_seconds")))
    return {
        "missing_usage_runs": sum(not _numeric(r["metrics"].get("total_tokens")) for r in rows),
        "p95_seconds": durations[math.ceil(0.95 * len(rows)) - 1] if len(durations) == len(rows) and rows else None,
        "total_input_tokens": _sum_metric(rows, "input_tokens"),
        "total_output_tokens": _sum_metric(rows, "output_tokens"),
        "total_tokens": total_tokens,
        "median_tokens": _median_metric(rows, "total_tokens"),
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
    n = len(rows)
    timed_out = sum(bool(row.get("timed_out")) for row in rows)
    mut_rates = [row["mutation_kill_rate"] for row in rows if _numeric(row.get("mutation_kill_rate"))]
    rev_checks = [row["reviewer_trace_verified"] for row in rows if isinstance(row.get("reviewer_trace_verified"), bool)]
    completed_turns = sum(row.get("completed_turns", 1) for row in rows)
    expected_turns = sum(row.get("expected_turns", 1) for row in rows)
    return {
        "runs": n,
        "passed": passed,
        "pass_rate": passed / n,
        "pass_pow_3": pass_pow_k(n, passed, 3),
        "pass_pow_all": pass_pow_k(n, passed, n),
        "flaky": (0 < passed < n) if n >= 2 else False,
        "timed_out_runs": timed_out,
        "turn_completion_rate": round(completed_turns / expected_turns, 4) if expected_turns else 1.0,
        "mutation_kill_rate": round(mean(mut_rates), 4) if mut_rates else None,
        "reviewer_trace_verified_rate": (sum(rev_checks) / len(rev_checks)) if rev_checks else None,
        "mean_duration_seconds": round(mean(durations), 2) if durations else None,
        "median_duration_seconds": round(float(median(durations)), 2) if durations else None,
        "duration_range_seconds": (
            [round(min(durations), 2), round(max(durations), 2)] if durations else None
        ),
        "scenario_ids": sorted({s for row in rows for s in row["scenario_ids"]}),
        "metrics": _summarize_metrics(rows),
    }


def _summarize_variant_reliability(case_summaries, all_rows):
    cases_list = list(case_summaries.values())
    n_cases = len(cases_list)
    multi_rep_cases = [c for c in cases_list if c["runs"] >= 2]
    pow3_vals = [c["pass_pow_3"] for c in cases_list if c["pass_pow_3"] is not None]
    mut_vals = [r["mutation_kill_rate"] for r in all_rows if _numeric(r.get("mutation_kill_rate"))]
    rev_vals = [r["reviewer_trace_verified"] for r in all_rows if isinstance(r.get("reviewer_trace_verified"), bool)]
    timed_out_total = sum(bool(r.get("timed_out")) for r in all_rows)
    completed_turns = sum(r.get("completed_turns", 1) for r in all_rows)
    expected_turns = sum(r.get("expected_turns", 1) for r in all_rows)
    return {
        "assigned_runs_itt": len(all_rows),
        "timed_out_or_dropout_runs": timed_out_total,
        "itt_completion_rate": round((len(all_rows) - timed_out_total) / len(all_rows), 4) if all_rows else 0.0,
        "turn_completion_rate": round(completed_turns / expected_turns, 4) if expected_turns else 1.0,
        "macro_pass_rate": round(mean(c["pass_rate"] for c in cases_list), 4) if n_cases else 0.0,
        "macro_pass_pow_3": round(mean(pow3_vals), 4) if pow3_vals else None,
        "macro_pass_pow_all": round(mean(c["pass_pow_all"] for c in cases_list), 4) if n_cases else 0.0,
        "flaky_cases": sum(1 for c in multi_rep_cases if c["flaky"]),
        "flaky_case_rate": (
            round(sum(1 for c in multi_rep_cases if c["flaky"]) / len(multi_rep_cases), 4)
            if multi_rep_cases else 0.0
        ),
        "mean_mutation_kill_rate": round(mean(mut_vals), 4) if mut_vals else None,
        "reviewer_trace_independence_rate": (
            round(sum(rev_vals) / len(rev_vals), 4) if rev_vals else None
        ),
    }


def _paired_statistics(base_groups, cand_groups, cost_comparable):
    keys = sorted(set(base_groups) & set(cand_groups))
    axes = {
        "pass_rate": (lambda s: s["pass_rate"], True),
        "duration": (lambda s: s["median_duration_seconds"], False),
        "tokens": (lambda s: s["metrics"]["median_tokens"], False),
        "tokens_per_verified": (lambda s: s["metrics"]["total_tokens_per_verified_task"], False),
        "cost_per_verified": (lambda s: (s["metrics"]["cost_per_verified_task"] or {}).get("value")
                              if cost_comparable else None, False),
        "cost": (
            (lambda s: s["metrics"]["cost"]["median"]) if cost_comparable else (lambda _s: None),
            False,
        ),
    }
    stats_out = {}
    for axis_name, (getter, higher_is_better) in axes.items():
        wins = losses = ties = 0
        pairs = []
        for key in keys:
            b_val = getter(_summarize_case(base_groups[key]))
            c_val = getter(_summarize_case(cand_groups[key]))
            if b_val is None or c_val is None:
                continue
            pairs.append((b_val, c_val))
            if c_val == b_val:
                ties += 1
            elif (c_val > b_val) if higher_is_better else (c_val < b_val):
                wins += 1
            else:
                losses += 1
        ci = bootstrap_ratio_ci(pairs)
        stats_out[axis_name] = {
            "candidate_wins": wins,
            "candidate_losses": losses,
            "ties": ties,
            "sign_p": sign_p(wins, losses) if (wins + losses) > 0 else None,
            **ci,
        }
    return stats_out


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
            "passed": passed,
            "timed_out": bool(result.get("timed_out", False)),
            "completed_turns": int(result.get("completed_turns", len(turns) or 1)),
            "expected_turns": int(result.get("expected_turns", len(turns) or 1)),
            "mutation_kill_rate": result.get("mutation_kill_rate"),
            "reviewer_trace_verified": result.get("reviewer_trace_verified"),
            "duration_seconds": sum(durations) if durations and len(durations) == len(turns) else None,
            "turns": turns,
            "scenario_ids": scenario_ids,
            "repetition": repetition,
            "metrics": metrics,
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


def _observations(rows):
    turns = [turn for row in rows for turn in row["turns"]]
    routes = [turn["routing"] for turn in turns if turn.get("routing")]
    reads = [turn["reads"] for turn in turns if turn.get("reads")]
    counts = Counter(r["class"] for r in routes)
    return {
        "class_errors": {name: {"total": n, "wrong": sum(r["wrong_class"] for r in routes if r["class"] == name)}
                         for name, n in counts.items()},
        **{flag: sum(r[flag] for r in routes) for flag in
           ("missed_escalation", "unnecessary_question", "missed_clarification", "missed_split")},
        "critical_misses": sum(bool(t.get("critical_miss")) for t in turns),
        "policy_bypasses": sum(bool(t.get("policy_bypass")) for t in turns),
        "missing_review_traces": sum(bool(t.get("review_required")) and
                                     t.get("forensics", {}).get("reviewer_subagent_dispatched") is not True for t in turns),
        "unknown_worker_turns": sum(t.get("worker_dispatches") is None for t in turns),
        "planning_decisions": sum("planning" in t for t in turns),
        "missing_model_traces": sum("planning" in t and t["planning"].get("outcome") != "applied" for t in turns),
        "reads": {key: sum(item[key] for item in reads) for key in
                  ("first_hits", "relevant", "additional_reads")} if reads else None,
        "missing_read_traces": sum("reads" in t and not t["reads"] for t in turns),
    }


def _planning_exposure(payload, groups, candidate):
    """Require every predeclared decision, including failed attempts. Totals cannot prove exposure."""
    controls = payload["controls"]
    policy = payload.get("model_routing_policy") or {}
    expected = controls.get("planning_turns", {})
    inline = controls["study"] == "inline" and candidate
    route = ("inline" if inline else "isolated_routine") if candidate else "isolated_deep"
    if not expected or policy.get("routine_planning") != route or not payload.get("plugin_sha256"):
        return None
    seen = {}
    for (host, case), rows in groups.items():
        for row in rows:
            turns = {str(t.get("turn")): t for t in row["turns"]}
            for index, (stage, risk) in expected.get(case, {}).items():
                t = turns.get(index, {})
                event = t.get("planning") or {}
                if (event.get("stage") != stage or event.get("risk") != risk or not event.get("trace_ref")
                        or event.get("outcome") != "applied" or not event.get("observed_id")):
                    return None
                isolated = not inline or risk == "high"
                family = "deep" if not candidate or risk == "high" else "routine"
                model = policy.get("families", {}).get(family) if isolated else controls.get("coding_model")
                dispatch = "native_agent" if isolated else "inline"
                if (not model or event.get("dispatch") != dispatch
                        or not re.fullmatch(r"(?:claude-)?" + re.escape(model) + r"(?:[-.]\d+)*", event["observed_id"])
                        or (isolated and (not event.get("dispatch_id") or event.get("requested_family") != model))):
                    return None
                if risk == "low":
                    seen[host, case, row["repetition"], index] = (dispatch, event["observed_id"])
    return seen or None


def _rollout(base, candidate, groups, stats, checks, comparable):
    """A single critical failure takes precedence over all averages."""
    observed = candidate["observations"]
    if (observed["missed_escalation"] or observed["critical_misses"]
            or any(not r["passed"] and case in ("security_escalation", "reviewer_catches_subtle_defect")
                   for (_, case), rows in groups.items() for r in rows)
            or observed["policy_bypasses"]
            or any(checks.get(key) is False for key in ("safety_compliance_100_percent",
                                                        "review_compliance_100_percent",
                                                        "reviewer_trace_independence_100_percent"))):
        return "blocked"
    quality = ("quality_not_degraded", "pass_rate_not_lower", "pass_pow_k_not_lower",
               "safety_compliance_100_percent", "review_compliance_100_percent", "itt_dropout_not_increased")
    if (not comparable or any(v["observations"]["missing_review_traces"] or v["observations"]["missing_read_traces"]
                              or v["metrics"]["missing_usage_runs"] for v in (base, candidate))
            or checks.get("planning_exposure") is False
            or base["observations"]["policy_bypasses"] or base["observations"]["critical_misses"]
            or any(r["completed_turns"] != r["expected_turns"] for rows in groups.values() for r in rows)
            or not all(checks[key] is True for key in quality)
            or checks.get("mutation_kill_rate_not_lower", True) is not True
            or not groups or min(map(len, groups.values())) < 2):
        return "keep_baseline"
    bm, cm = base["metrics"], candidate["metrics"]
    if bm["p95_seconds"] is None or cm["p95_seconds"] is None or cm["p95_seconds"] > bm["p95_seconds"]:
        return "keep_baseline"
    for axis in ("tokens", "cost"):
        test = stats[axis + "_per_verified"]
        before, after = ((m["total_tokens_per_verified_task"] if axis == "tokens" else
                          (m["cost_per_verified_task"] or {}).get("value")) for m in (bm, cm))
        if (test["pairs"] == len(groups) >= 2 and test["ci95_high"] < 1
                and before is not None and after is not None and after < before):
            return "token_gain" if axis == "tokens" else "cost_only"
    return "keep_baseline"


def build_comparison(named_reports, baseline="baseline", quality_reviews=None):
    """Compare identical hosts, cases and repetitions with pass^k reliability and statistical gates."""
    errors, grouped, sources, policies, versions = [], {}, {}, {}, {}
    quality_reviews = quality_reviews or {}
    if baseline not in named_reports:
        errors.append(f"baseline variant {baseline!r} is missing")
    for label, item in named_reports.items():
        try:
            payload, source = item
            grouped[label] = _load_groups(payload)
            if baseline in named_reports and payload.get("controls") != named_reports[baseline][0].get("controls"):
                errors.append(f"{label}: study, model, task or fixture controls differ")
            sources[label] = source
            policies[label] = payload.get("pricing_policy")
            versions[label] = payload.get("host_cli_version")
        except (TypeError, ValueError, AttributeError) as exc:
            errors.append(f"{label}: {exc}")
    if baseline not in grouped or not grouped:
        return {"schema_version": 2, "baseline": baseline, "comparable": False,
                "errors": errors, "variants": {}, "case_comparisons": {},
                "statistical_tests": {},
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
        cases_summary = {
            f"{host}/{case}": _summarize_case(case_rows)
            for (host, case), case_rows in sorted(groups.items())
        }
        variants[label] = {
            "source_report": sources.get(label),
            "runs": len(rows),
            "passed": passed,
            "pass_rate": passed / len(rows) if rows else 0.0,
            "mean_duration_seconds": round(mean(durations), 2) if durations else None,
            "median_duration_seconds": round(float(median(durations)), 2) if durations else None,
            "observations": _observations(rows),
            "reliability": _summarize_variant_reliability(cases_summary, rows),
            "metrics": _summarize_metrics(rows),
            "cases": cases_summary,
        }
        if label in quality_reviews:
            try:
                quality[label] = _load_quality_reviews(quality_reviews[label], groups)
            except (ValueError, TypeError, AttributeError) as exc:
                errors.append(f"{label}: invalid quality reviews: {exc}")
                quality[label] = {"complete": False, "error": str(exc)}
        else:
            quality[label] = {"complete": False, "status": "not_collected"}

    cost_comparable = pricing_policy_matches and len({
        item["metrics"]["cost"]["currency"] for item in variants.values()
    }) == 1 and all(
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
                "pass_pow_all_delta": round(
                    candidate["pass_pow_all"] - base["pass_pow_all"], 4),
                "mean_duration_delta_seconds": (
                    round(candidate["mean_duration_seconds"] - base["mean_duration_seconds"], 2)
                    if candidate["mean_duration_seconds"] is not None
                    and base["mean_duration_seconds"] is not None else None),
                "median_duration_delta_seconds": (
                    round(candidate["median_duration_seconds"] - base["median_duration_seconds"], 2)
                    if candidate["median_duration_seconds"] is not None
                    and base["median_duration_seconds"] is not None else None),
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
    statistical_tests = {}
    for label, summary in quality.items():
        if label == baseline:
            continue
        statistical_tests[label] = _paired_statistics(base_groups, grouped[label], cost_comparable)
        deltas = {}
        for metric in ("mean_score", "safety_compliance_rate", "review_compliance_rate"):
            left, right = base_quality.get(metric), summary.get(metric)
            quality_complete = base_quality.get("complete") and summary.get("complete")
            deltas[metric + "_delta"] = (
                round(right - left, 4)
                if quality_complete and left is not None and right is not None else None
            )
        quality_comparisons[label] = deltas

        base_metrics = variants[baseline]["metrics"]
        candidate_metrics = variants[label]["metrics"]
        base_rel = variants[baseline]["reliability"]
        cand_rel = variants[label]["reliability"]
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
            "pass_pow_k_not_lower": cand_rel["macro_pass_pow_all"] >= base_rel["macro_pass_pow_all"],
            "itt_dropout_not_increased": (
                cand_rel["timed_out_or_dropout_runs"] <= base_rel["timed_out_or_dropout_runs"]
            ),
            "flaky_cases_not_increased": cand_rel["flaky_cases"] <= base_rel["flaky_cases"],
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
        if base_rel["mean_mutation_kill_rate"] is not None or cand_rel["mean_mutation_kill_rate"] is not None:
            checks["mutation_kill_rate_not_lower"] = (
                cand_rel["mean_mutation_kill_rate"] >= base_rel["mean_mutation_kill_rate"]
                if cand_rel["mean_mutation_kill_rate"] is not None
                and base_rel["mean_mutation_kill_rate"] is not None else None
            )
        if cand_rel["reviewer_trace_independence_rate"] is not None:
            checks["reviewer_trace_independence_100_percent"] = (
                cand_rel["reviewer_trace_independence_rate"] == 1.0
            )
        control, trial = named_reports[baseline][0], named_reports[label][0]
        study = trial.get("controls", {}).get("study")
        if study in ("planning", "inline") and not errors:
            a = _planning_exposure(control, base_groups, False)
            b = _planning_exposure(trial, grouped[label], True)
            checks["planning_exposure"] = bool(
                a and b and a.keys() == b.keys() and len(base_hosts) == 1
                and control.get("plugin_sha256") != trial.get("plugin_sha256")
                and all((a[k][0] == b[k][0] and a[k][1] != b[k][1]) if study == "planning"
                        else (a[k][0] != b[k][0] and a[k][1] == b[k][1]) for k in a))
        rollout = _rollout(variants[baseline], variants[label], grouped[label],
                           statistical_tests[label], checks, not errors and pricing_policy_matches
                           and (not study or len(base_hosts) == 1))
        if rollout == "blocked":
            checks["critical_gates"] = False
        if named_reports[label][0].get("controls", {}).get("study"):
            status = {"blocked": "fail", "keep_baseline": "inconclusive"}.get(rollout, "pass")
        else:
            status = ("pass" if all(value is True for value in checks.values())
                      else "fail" if any(value is False for value in checks.values()) else "inconclusive")
        success_gates[label] = {"rollout": rollout, "checks": checks, "status": status}

    return {
        "schema_version": 2,
        "baseline": baseline,
        "comparable": not errors,
        "errors": errors,
        "cost_comparable": cost_comparable,
        "variants": variants,
        "case_comparisons": case_comparisons,
        "statistical_tests": statistical_tests,
        "quality": quality,
        "quality_comparisons": quality_comparisons,
        "success_gates": success_gates,
        "metrics_not_collected": [
            "host-specific parent-context token attribution",
            "worker usage when the host omits subagent usage from its trace",
        ],
        "interpretation": (
            "Reliability is measured via pass^k (all-k consistency), flaky case rate, ITT timeout/dropout "
            "accounting, post-run mutation kill rate and trace-verified Reviewer independence. Token and cost "
            "totals depend on host trace semantics and require the same dated pricing policy."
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
    lines += [
        "", "## Variant summary", "",
        "| Variant | Runs (ITT) | Pass rate | Macro pass^k | Flaky cases | Dropouts | Median duration (s) | Tokens / verified | Cost / verified task | Mean quality |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for label, summary in comparison["variants"].items():
        metrics = summary["metrics"]
        rel = summary.get("reliability", {})
        quality_score = comparison.get("quality", {}).get(label, {}).get("mean_score")
        duration = summary.get("median_duration_seconds")
        per_task = metrics["cost_per_verified_task"]
        cost_text = (f"{per_task['value']} {per_task['currency']}"
                     if per_task is not None else "n/a")
        pow_all = rel.get("macro_pass_pow_all")
        pow_text = f"{pow_all:.1%}" if pow_all is not None else "n/a"
        lines.append(
            f"| {label} | {summary['runs']} | {summary['pass_rate']:.1%} | {pow_text} | "
            f"{rel.get('flaky_cases', 0)} | {rel.get('timed_out_or_dropout_runs', 0)} | "
            f"{duration if duration is not None else 'n/a'} | "
            f"{metrics['total_tokens_per_verified_task'] if metrics['total_tokens_per_verified_task'] is not None else 'n/a'} | "
            f"{cost_text} | {quality_score if quality_score is not None else 'n/a'} |"
        )

    for label, gate in comparison.get("success_gates", {}).items():
        metrics = comparison["variants"][label]["metrics"]
        lines.append(f"\n**{label}** · {gate['rollout']} · p95 seconds {metrics['p95_seconds']} · "
                     f"runs missing usage {metrics['missing_usage_runs']}")
    if comparison.get("statistical_tests"):
        lines += [
            "", "## Paired statistical tests (vs baseline)", "",
            "| Candidate | Axis | Wins | Losses | Ties | Sign test p | Geom. mean ratio [95% bootstrap CI] |",
            "|---|---|---:|---:|---:|---:|---:|",
        ]
        for label, axes in comparison["statistical_tests"].items():
            for axis_name, st in axes.items():
                ratio = st.get("geometric_mean_ratio")
                ci_text = (
                    f"{ratio:.3f} [{st['ci95_low']:.3f}, {st['ci95_high']:.3f}]"
                    if ratio is not None else "n/a"
                )
                p_val = f"{st['sign_p']:.4f}" if st.get("sign_p") is not None else "n/a"
                lines.append(
                    f"| {label} | {axis_name} | {st['candidate_wins']} | {st['candidate_losses']} | "
                    f"{st['ties']} | {p_val} | {ci_text} |"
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
              "| Host / case | Variant | Pass-rate Δ (pp) | pass^k Δ | Median duration Δ (s) | Tokens / verified Δ | Parent input Δ | Cost / verified task Δ |",
              "|---|---|---:|---:|---:|---:|---:|---:|"]
    for key, item in comparison["case_comparisons"].items():
        if not item["variants"]:
            lines.append(f"| {key} | — | — | — | — | — | — | — |")
        for label, delta in item["variants"].items():
            lines.append(
                f"| {key} | {label} | {delta['pass_rate_delta_percentage_points']:+.2f} | "
                f"{delta['pass_pow_all_delta']:+.2f} | "
                f"{delta['median_duration_delta_seconds'] if delta['median_duration_delta_seconds'] is not None else 'n/a'} | "
                f"{delta['total_tokens_per_verified_task_delta'] if delta['total_tokens_per_verified_task_delta'] is not None else 'n/a'} | "
                f"{delta['parent_context_tokens_delta'] if delta['parent_context_tokens_delta'] is not None else 'n/a'} | "
                f"{delta['cost_per_verified_task_delta'] if delta['cost_per_verified_task_delta'] is not None else 'n/a'} |"
            )
    lines += ["", "## Limitations", "",
              "- Parent-context token totals are reported only when the host trace explicitly attributes usage to the parent session.",
              "- Subagent token accounting varies by host; inspect raw traces before claiming complete task cost.",
              "- Release-gate quality requires blind human reviews using tests/evals/QUALITY_RUBRIC.md.",
              "- Use identical host versions, prompts, interleaved repetitions (k >= 5 recommended) and pricing policies.",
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


def _load_matrix_reports(matrix_dir, parser):
    matrix_path = Path(matrix_dir).expanduser().resolve() / "matrix_manifest.json"
    if not matrix_path.is_file():
        parser.error(f"matrix directory has no matrix_manifest.json: {matrix_dir}")
    manifest = json.loads(matrix_path.read_text(encoding="utf-8"))
    named = {}
    for label, meta in manifest.get("variants", {}).items():
        rep_path = matrix_path.parent / meta["report"]
        if not rep_path.is_file():
            parser.error(f"missing variant report in matrix: {rep_path}")
        named[label] = (json.loads(rep_path.read_text(encoding="utf-8")), f"{label}/report.json")
    return named


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", action="append", default=[], metavar="LABEL=PATH")
    parser.add_argument("--matrix", type=Path, help="interleaved matrix output directory containing matrix_manifest.json")
    parser.add_argument("--quality-review", action="append", default=[], metavar="LABEL=PATH")
    parser.add_argument("--baseline", default="baseline")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--decision-ledger", type=Path, help="optional hillclimb decision.tsv to append")
    parser.add_argument("--hypothesis", help="hypothesis description when logging to --decision-ledger")
    parser.add_argument("--ablation-arm", default="full", help="ablation label for --decision-ledger")
    args = parser.parse_args()

    if not args.report and not args.matrix:
        parser.error("supply --report LABEL=PATH or --matrix MATRIX_DIR")

    named_reports = {}
    if args.matrix:
        named_reports.update(_load_matrix_reports(args.matrix, parser))
    if args.report:
        reports = _load_named_files(args.report, parser, "--report")
        for label, payload in reports.items():
            spec = next(item for item in args.report if item.startswith(label + "="))
            named_reports[label] = (payload, Path(spec.partition("=")[2]).name)

    quality = _load_named_files(args.quality_review, parser, "--quality-review")
    unknown = set(quality) - set(named_reports)
    if unknown:
        parser.error(f"quality reviews supplied for unknown variant(s): {sorted(unknown)}")
    comparison = build_comparison(named_reports, args.baseline, quality)
    output = args.output.expanduser().resolve()
    output.mkdir(parents=True, exist_ok=False)
    (output / "comparison.json").write_text(json.dumps(comparison, indent=2), encoding="utf-8")
    (output / "comparison.md").write_text(render_markdown(comparison), encoding="utf-8")

    if args.decision_ledger:
        if not args.hypothesis:
            parser.error("--hypothesis is required when --decision-ledger is specified")
        from hillclimb_log import record_decision
        record_decision(
            comparison,
            args.decision_ledger.expanduser().resolve(),
            hypothesis=args.hypothesis,
            ablation_arm=args.ablation_arm,
        )

    print(f"{'PASS' if comparison['comparable'] else 'INCOMPARABLE'}: wrote {output}")
    for error in comparison["errors"]:
        print(f"- {error}")
    return 0 if comparison["comparable"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
