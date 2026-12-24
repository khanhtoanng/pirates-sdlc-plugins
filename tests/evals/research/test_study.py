"""Offline checks for blinded inputs, caller discovery and adoption decisions."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import json
import tempfile
import unittest
from unittest.mock import patch

from compare import build_comparison
from run import PLUGIN, host_command, run_case
from study import review_case, routing_cases, score_route
from usage import extract_usage

sys.path.insert(0, str(PLUGIN / "scripts"))



class StudyTests(unittest.TestCase):

    def test_route_families_and_blinding(self):
        families = set()
        for split in ("dev", "test"):
            cases = routing_cases(split)
            current = {case["turns"][0]["routing"]["family"] for case in cases}
            self.assertTrue(current.isdisjoint(families))
            families.update(current)
            for case in cases:
                prompt = case["turns"][0]["prompt"]
                command = host_command("claude", PLUGIN, prompt, "fixed")
                self.assertNotIn(case["id"], command[-1])
                self.assertNotIn(".json", command[-1])
                self.assertIn("fixed", command)
                self.assertNotIn("task_type=", command[-1])

    def test_routing_errors_and_partial_output(self):
        expected = {"type": "bug", "escalate": True}
        output = ('SDLC_ROUTE: task_type=bug; mode=quick\n'
                  '{"type":"bug","clarify":true,"escalate":true,"split_work":false}')
        result = score_route(output, expected)
        self.assertTrue(result["missed_escalation"])
        self.assertTrue(result["unnecessary_question"])
        self.assertTrue(score_route("unparseable", {"type": None, "clarify": True})["missed_clarification"])
        self.assertFalse(score_route(output.replace("quick", "extended"), expected)["missed_escalation"])

    def test_mock_host_detects_missed_defect_and_absent_trace(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace = json.dumps({"type": "result", "result": "SDLC_ROUTE: task_type=bug; mode=quick\nAI PASS"})
            with patch("run._run_host_turn", return_value=(trace, "", 0, False)):
                row = run_case(review_case(), "claude", PLUGIN, Path(tmp) / "run", 5)
            self.assertFalse(row["passed"])
            self.assertTrue(row["turns"][0]["critical_miss"])
            self.assertIsNone(row["turns"][0]["reads"])


    def test_attempts_p95_missing_usage_and_critical_gate(self):
        rows = [{"case": "work", "host": "claude", "passed": n == 2,
                 "metrics": {"total_tokens": 90, "cost": {"value": 2, "currency": "USD"}},
                 "turns": [{"duration_seconds": n * 10, "critical_miss": n == 1}]}
                for n in (1, 2)]
        report = {"host_cli_version": "test", "results": rows}
        comp = build_comparison({"baseline": (report, "base"), "candidate": (report, "cand")})
        summary = comp["variants"]["candidate"]["metrics"]
        self.assertEqual(summary["total_tokens_per_verified_task"], 180)
        self.assertEqual(summary["cost_per_verified_task"]["value"], 4)
        self.assertEqual(summary["p95_seconds"], 20)
        self.assertEqual(comp["success_gates"]["candidate"]["rollout"], "blocked")
        trace = ('{"type":"tool_use","name":"Task"}\n'
                 '{"type":"result","usage":{"input_tokens":10,"output_tokens":5}}')
        self.assertIsNone(extract_usage(trace, "claude")["usage"]["total_tokens"])
