import unittest

from compare import build_comparison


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
                 "cost": {"value": 0.02, "currency": "USD"}}
        reports = {
            "baseline": ({"host_cli_version": "1.0", "pricing_policy": {"effective_date": "2026-12-04"},
                          "results": [result("feature", True, 10, metrics=usage)]}, "baseline.json"),
            "candidate": ({"host_cli_version": "1.0", "pricing_policy": {"effective_date": "2026-12-04"},
                           "results": [result("feature", True, 8, metrics={
                               **usage, "total_tokens": 120,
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

    def test_different_case_coverage_is_not_comparable(self):
        reports = {
            "baseline": ({"results": [result("feature", True, 10)]}, "baseline.json"),
            "candidate": ({"results": [result("bug", True, 8)]}, "candidate.json"),
        }
        self.assertFalse(build_comparison(reports)["comparable"])

    def test_different_repetition_counts_are_not_comparable(self):
        reports = {
            "baseline": ({"results": [result("feature", True, 10), result("feature", True, 11, repetition=2)]}, "baseline.json"),
            "candidate": ({"results": [result("feature", True, 8)]}, "candidate.json"),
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
            "baseline": ({"pricing_policy": {"effective_date": "2026-12-01"},
                          "results": [result("feature", True, 10)]}, "baseline.json"),
            "candidate": ({"pricing_policy": {"effective_date": "2026-12-04"},
                           "results": [result("feature", True, 8)]}, "candidate.json"),
        }
        comparison = build_comparison(reports)
        self.assertFalse(comparison["cost_comparable"])
        delta = comparison["case_comparisons"]["claude/feature"]["variants"]["candidate"]
        self.assertIsNone(delta["total_cost_delta"])

    def test_missing_quality_reviews_are_explicit(self):
        reports = {
            "baseline": ({"results": [result("feature", True, 10)]}, "baseline.json"),
            "candidate": ({"results": [result("feature", True, 8)]}, "candidate.json"),
        }
        comparison = build_comparison(reports)
        self.assertFalse(comparison["quality"]["candidate"]["complete"])
        self.assertEqual(comparison["quality"]["candidate"]["status"], "not_collected")


if __name__ == "__main__":
    unittest.main()
