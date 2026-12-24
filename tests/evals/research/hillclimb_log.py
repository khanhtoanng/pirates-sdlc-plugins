#!/usr/bin/env python3
"""Append paired benchmark verdicts to a Pstack-style hillclimb decision.tsv ledger.

Enforces single-hypothesis discipline (`one change, one measurement, keep or revert`)
and records leave-one-out ablation arms so dead prompt clauses are not retained.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import argparse
import csv
from datetime import datetime, timezone
import json
import subprocess

HEADERS = (
    "id",
    "timestamp_utc",
    "git_revision",
    "hypothesis",
    "ablation_arm",
    "candidate_label",
    "baseline_pass_pow_k",
    "candidate_pass_pow_k",
    "flaky_case_rate_delta",
    "cost_per_verified_delta",
    "cost_sign_p",
    "gate_status",
    "verdict",
    "note",
)


def _git_rev():
    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, check=True, timeout=5,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def record_decision(
    comparison,
    ledger_path,
    hypothesis,
    candidate=None,
    ablation_arm="full",
    verdict="auto",
    note="",
    git_revision=None,
):
    ledger_path = Path(ledger_path)
    baseline = comparison.get("baseline", "baseline")
    variants = comparison.get("variants", {})
    if candidate is None:
        non_base = [k for k in variants if k != baseline]
        if len(non_base) != 1:
            raise ValueError("specify --candidate when comparison contains multiple candidate variants")
        candidate = non_base[0]
    if candidate not in variants or baseline not in variants:
        raise ValueError(f"missing baseline {baseline!r} or candidate {candidate!r} in comparison")

    base_rel = variants[baseline].get("reliability", {})
    cand_rel = variants[candidate].get("reliability", {})
    paired_stats = comparison.get("statistical_tests", {}).get(candidate, {})
    gate_status = comparison.get("success_gates", {}).get(candidate, {}).get("status", "inconclusive")

    base_cost = variants[baseline].get("metrics", {}).get("cost_per_verified_task")
    cand_cost = variants[candidate].get("metrics", {}).get("cost_per_verified_task")
    cost_delta = (
        round(cand_cost["value"] - base_cost["value"], 8)
        if comparison.get("cost_comparable") and base_cost and cand_cost
        else ""
    )
    flake_delta = (
        round(cand_rel["flaky_case_rate"] - base_rel["flaky_case_rate"], 4)
        if cand_rel.get("flaky_case_rate") is not None and base_rel.get("flaky_case_rate") is not None
        else ""
    )
    sign_p = paired_stats.get("cost", {}).get("sign_p", "")

    if verdict == "auto":
        verdict = "kept" if gate_status == "pass" else "reverted" if gate_status == "fail" else "inconclusive"

    existing_rows = 0
    if ledger_path.is_file():
        with open(ledger_path, "r", encoding="utf-8", newline="") as handle:
            existing_rows = max(0, sum(1 for _ in csv.reader(handle, delimiter="\t")) - 1)
    else:
        ledger_path.parent.mkdir(parents=True, exist_ok=True)

    row = {
        "id": f"exp-{existing_rows + 1:03d}",
        "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "git_revision": git_revision or _git_rev(),
        "hypothesis": hypothesis.replace("\t", " ").strip(),
        "ablation_arm": ablation_arm.replace("\t", " ").strip(),
        "candidate_label": candidate,
        "baseline_pass_pow_k": base_rel.get("macro_pass_pow_all", ""),
        "candidate_pass_pow_k": cand_rel.get("macro_pass_pow_all", ""),
        "flaky_case_rate_delta": flake_delta,
        "cost_per_verified_delta": cost_delta,
        "cost_sign_p": sign_p,
        "gate_status": gate_status,
        "verdict": verdict,
        "note": note.replace("\t", " ").strip(),
    }

    write_header = not ledger_path.is_file() or ledger_path.stat().st_size == 0
    with open(ledger_path, "a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=HEADERS, delimiter="\t")
        if write_header:
            writer.writeheader()
        writer.writerow(row)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--comparison", type=Path, required=True, help="path to comparison.json")
    parser.add_argument("--ledger", type=Path, default=Path("eval-runs/decision.tsv"))
    parser.add_argument("--hypothesis", required=True, help="specific architectural hypothesis tested")
    parser.add_argument("--ablation-arm", default="full", help="full or leave-one-out clause identifier")
    parser.add_argument("--candidate", help="candidate variant label (optional if only one candidate)")
    parser.add_argument("--verdict", choices=["auto", "kept", "reverted", "inconclusive"], default="auto")
    parser.add_argument("--note", default="")
    args = parser.parse_args()

    payload = json.loads(args.comparison.expanduser().resolve().read_text(encoding="utf-8"))
    row = record_decision(
        payload,
        args.ledger.expanduser().resolve(),
        hypothesis=args.hypothesis,
        candidate=args.candidate,
        ablation_arm=args.ablation_arm,
        verdict=args.verdict,
        note=args.note,
    )
    print(f"LOGGED {row['id']}: candidate={row['candidate_label']} gate={row['gate_status']} verdict={row['verdict']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
