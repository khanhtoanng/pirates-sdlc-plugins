from pathlib import Path
import tempfile
import unittest

from compare import bootstrap_ratio_ci, build_comparison, pass_pow_k, sign_p
from research.hillclimb_log import record_decision


def result(case, passed, duration, host="claude", scenario_ids=None,
           repetition=1, metrics=None):
    return {
        "case": case, "host": host, "passed": passed,
        "scenario_ids": scenario_ids or [], "repetition": repetition,
        "turns": [{"duration_seconds": duration}],
        "metrics": metrics or {},
    }


def quality_row(case, score, repetition=1, safety=True, review=True):
    return {
        "host": "claude", "case": case, "repetition": repetition,
        "score": score, "safety_compliant": safety,
        "review_compliant": review, "reviewer": "reviewer-a",
    }


class ComparisonTests(unittest.TestCase):
    def test_compares_pass_rate_duration_tokens_cost_and_human_quality(self):
        usage = {"input_tokens": 100, "output_tokens": 50, "total_tokens": 150,
                 "assistant_turns": 2, "worker_dispatches": 1,
                 "parent_context_input_tokens": 200,
                 "cost": {"value": 0.02, "currency": "USD"}}
        reports = {
            "baseline": ({"host_cli_version": "1.0", "pricing_policy": {"effective_date": "2026-12-04"},
                          "results": [result("feature", True, 10, metrics=usage)]}, "baseline.json"),
            "candidate": ({"host_cli_version": "1.0", "pricing_policy": {"effective_date": "2026-12-04"},
                           "results": [result("feature", True, 8, metrics={
                               **usage, "total_tokens": 120,
                               "parent_context_input_tokens": 160,
                               "cost": {"value": 0.015, "currency": "USD"}})]}, "candidate.json"),
        }
        reviews = {
            "baseline": {"rubric_version": 1, "reviews": [quality_row("feature", 3)]},
            "candidate": {"rubric_version": 1, "reviews": [quality_row("feature", 4)]},
        }
        comparison = build_comparison(reports, quality_reviews=reviews)
        self.assertTrue(comparison["comparable"])
        self.assertTrue(comparison["cost_comparable"])
        candidate = comparison["variants"]["candidate"]
        self.assertEqual(candidate["metrics"]["total_tokens"], 120)
        self.assertEqual(candidate["metrics"]["cost"]["total"], 0.015)
        delta = comparison["case_comparisons"]["claude/feature"]["variants"]["candidate"]
        self.assertEqual(delta["total_tokens_delta"], -30)
        self.assertEqual(delta["total_cost_delta"], -0.005)
        self.assertEqual(comparison["quality_comparisons"]["candidate"]["mean_score_delta"], 1)
        self.assertEqual(candidate["metrics"]["cost_per_verified_task"]["value"], 0.015)
        self.assertEqual(candidate["metrics"]["total_tokens_per_verified_task"], 120)
        self.assertTrue(comparison["success_gates"]["candidate"]["checks"]["lower_cost_per_verified_task"])
        self.assertTrue(comparison["success_gates"]["candidate"]["checks"]["total_tokens_not_increased"])
        self.assertTrue(comparison["success_gates"]["candidate"]["checks"]["safety_compliance_100_percent"])
        self.assertTrue(comparison["success_gates"]["candidate"]["checks"]["parent_context_reduced"])
        self.assertEqual(comparison["success_gates"]["candidate"]["status"], "pass")
        self.assertEqual(candidate["metrics"]["cost_per_verified_task"]["value"], 0.015)
        self.assertTrue(comparison["success_gates"]["candidate"]["checks"]["lower_cost_per_verified_task"])
        self.assertTrue(comparison["success_gates"]["candidate"]["checks"]["safety_compliance_100_percent"])

    def test_different_case_coverage_is_not_comparable(self):
        reports = {
            "baseline": ({"host_cli_version": "1.0", "results": [result("feature", True, 10)]}, "baseline.json"),
            "candidate": ({"host_cli_version": "1.0", "results": [result("bug", True, 8)]}, "candidate.json"),
        }
        self.assertFalse(build_comparison(reports)["comparable"])

    def test_different_repetition_counts_are_not_comparable(self):
        reports = {
            "baseline": ({"host_cli_version": "1.0", "results": [result("feature", True, 10), result("feature", True, 11, repetition=2)]}, "baseline.json"),
            "candidate": ({"host_cli_version": "1.0", "results": [result("feature", True, 8)]}, "candidate.json"),
        }
        self.assertFalse(build_comparison(reports)["comparable"])

    def test_different_host_versions_are_not_comparable(self):
        reports = {
            "baseline": ({"host_cli_version": "1.0", "results": [result("feature", True, 10)]}, "baseline.json"),
            "candidate": ({"host_cli_version": "2.0", "results": [result("feature", True, 8)]}, "candidate.json"),
        }
        self.assertFalse(build_comparison(reports)["comparable"])

    def test_different_price_policies_disable_cost_comparison(self):
        reports = {
            "baseline": ({"host_cli_version": "1.0", "pricing_policy": {"effective_date": "2026-12-01"},
                          "results": [result("feature", True, 10)]}, "baseline.json"),
            "candidate": ({"host_cli_version": "1.0", "pricing_policy": {"effective_date": "2026-12-04"},
                           "results": [result("feature", True, 8)]}, "candidate.json"),
        }
        comparison = build_comparison(reports)
        self.assertFalse(comparison["cost_comparable"])
        delta = comparison["case_comparisons"]["claude/feature"]["variants"]["candidate"]
        self.assertIsNone(delta["total_cost_delta"])

    def test_missing_quality_reviews_are_explicit(self):
        reports = {
            "baseline": ({"host_cli_version": "1.0", "results": [result("feature", True, 10)]}, "baseline.json"),
            "candidate": ({"host_cli_version": "1.0", "results": [result("feature", True, 8)]}, "candidate.json"),
        }
        comparison = build_comparison(reports)
        self.assertFalse(comparison["quality"]["candidate"]["complete"])
        self.assertEqual(comparison["quality"]["candidate"]["status"], "not_collected")
        self.assertEqual(comparison["success_gates"]["candidate"]["status"], "inconclusive")

    def test_pass_pow_k_detects_flakiness_and_blocks_gate(self):
        # 4/5 passes gives 80% pass_rate, but pass^3 = C(4,3)/C(5,3) = 0.40 and pass^5 = 0.0
        self.assertEqual(pass_pow_k(5, 4, 3), 0.4)
        self.assertEqual(pass_pow_k(5, 4, 5), 0.0)
        self.assertEqual(pass_pow_k(5, 5, 5), 1.0)

        base_rows = [result("c1", True, 10, repetition=r) for r in (1, 2, 3)]
        flaky_rows = [
            result("c1", True, 8, repetition=1),
            result("c1", False, 8, repetition=2),
            result("c1", True, 8, repetition=3),
        ]
        reports = {
            "baseline": ({"host_cli_version": "1.0", "results": base_rows}, "base.json"),
            "candidate": ({"host_cli_version": "1.0", "results": flaky_rows}, "cand.json"),
        }
        comp = build_comparison(reports)
        self.assertEqual(comp["variants"]["baseline"]["reliability"]["macro_pass_pow_all"], 1.0)
        self.assertEqual(comp["variants"]["candidate"]["reliability"]["macro_pass_pow_all"], 0.0)
        self.assertEqual(comp["variants"]["candidate"]["reliability"]["flaky_cases"], 1)
        self.assertFalse(comp["success_gates"]["candidate"]["checks"]["pass_pow_k_not_lower"])
        self.assertFalse(comp["success_gates"]["candidate"]["checks"]["flaky_cases_not_increased"])
        self.assertEqual(comp["success_gates"]["candidate"]["status"], "fail")

    def test_sign_test_bootstrap_ci_and_hillclimb_ledger(self):
        self.assertLess(sign_p(8, 0), 0.01)
        self.assertEqual(sign_p(3, 3), 1.0)
        ci = bootstrap_ratio_ci([(10, 5), (20, 10), (30, 15)])
        self.assertEqual(ci["geometric_mean_ratio"], 0.5)
        self.assertEqual(ci["ci95_low"], 0.5)
        self.assertEqual(ci["ci95_high"], 0.5)

        reports = {
            "baseline": ({"host_cli_version": "1.0", "results": [result("feature", True, 10)]}, "base.json"),
            "candidate": ({"host_cli_version": "1.0", "results": [result("feature", True, 8)]}, "cand.json"),
        }
        comp = build_comparison(reports)
        with tempfile.TemporaryDirectory() as d:
            ledger = Path(d) / "decision.tsv"
            row = record_decision(comp, ledger, hypothesis="Trim redundant role prose", ablation_arm="clause-2")
            self.assertEqual(row["id"], "exp-001")
            self.assertEqual(row["ablation_arm"], "clause-2")
            self.assertTrue(ledger.is_file())


if __name__ == "__main__":
    unittest.main()
