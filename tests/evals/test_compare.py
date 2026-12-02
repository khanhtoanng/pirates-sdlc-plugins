"""Offline tests for evaluation report comparison; no agent or model calls."""
import unittest

from compare import build_comparison


def result(case, passed, duration, host="claude", scenario_ids=None):
    return {
        "case": case,
        "host": host,
        "passed": passed,
        "scenario_ids": scenario_ids or [],
        "turns": [{"duration_seconds": duration}],
    }


class ComparisonTests(unittest.TestCase):
    def test_reports_compare_pass_rate_and_duration(self):
        reports = {
            "baseline": ({"results": [
                result("feature", True, 10, scenario_ids=["feature_case"]),
                result("feature", False, 12, scenario_ids=["feature_case"]),
            ]}, "baseline.json"),
            "candidate": ({"results": [
                result("feature", True, 8, scenario_ids=["feature_case"]),
                result("feature", True, 9, scenario_ids=["feature_case"]),
            ]}, "candidate.json"),
        }
        comparison = build_comparison(reports)
        self.assertTrue(comparison["comparable"])
        self.assertEqual(comparison["variants"]["baseline"]["pass_rate"], 0.5)
        self.assertEqual(comparison["variants"]["candidate"]["pass_rate"], 1.0)
        delta = comparison["case_comparisons"]["claude/feature"]["variants"]["candidate"]
        self.assertEqual(delta["pass_rate_delta_percentage_points"], 50.0)
        self.assertEqual(delta["mean_duration_delta_seconds"], -2.5)
        self.assertIn("token_usage", comparison["metrics_not_collected"])

    def test_different_case_coverage_is_not_comparable(self):
        reports = {
            "baseline": ({"results": [result("feature", True, 10)]}, "baseline.json"),
            "candidate": ({"results": [result("bug", True, 8)]}, "candidate.json"),
        }
        comparison = build_comparison(reports)
        self.assertFalse(comparison["comparable"])
        self.assertTrue(any("coverage differs" in error for error in comparison["errors"]))

    def test_different_repetition_counts_are_not_comparable(self):
        reports = {
            "baseline": ({"results": [result("feature", True, 10), result("feature", True, 11)]}, "baseline.json"),
            "candidate": ({"results": [result("feature", True, 8)]}, "candidate.json"),
        }
        comparison = build_comparison(reports)
        self.assertFalse(comparison["comparable"])
        self.assertTrue(any("repetition count differs" in error for error in comparison["errors"]))

    def test_different_hosts_are_not_comparable(self):
        reports = {
            "baseline": ({"results": [result("feature", True, 10, host="claude")]}, "baseline.json"),
            "candidate": ({"results": [result("feature", True, 8, host="codex")]}, "candidate.json"),
        }
        comparison = build_comparison(reports)
        self.assertFalse(comparison["comparable"])
        self.assertTrue(any("coverage differs" in error for error in comparison["errors"]))


if __name__ == "__main__":
    unittest.main()
