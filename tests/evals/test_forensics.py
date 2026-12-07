"""Offline unit tests for JSONL transcript forensics."""
import json
import unittest

from forensics import analyze_trace, check_excluded_root_forensics


def _jsonl(*events):
    return "\n".join(json.dumps(e) for e in events) + "\n"


class ForensicsTests(unittest.TestCase):
    def test_verifies_red_before_green_tdd_sequence(self):
        trace = _jsonl(
            {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "u1", "name": "Read",
                 "input": {"file_path": "/plugin/skills/sdlc-work/references/practices/tdd.md"}},
                {"type": "tool_use", "id": "u2", "name": "Write",
                 "input": {"file_path": "test_billing.py"}},
            ]}},
            {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "u3", "name": "Bash",
                 "input": {"command": "python -m unittest -v"}},
            ]}},
            {"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": "u3", "is_error": True,
                 "content": "FAILED (failures=1)\nAssertionError: ValueError not raised"},
            ]}},
            {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "u4", "name": "Edit",
                 "input": {"file_path": "invoices.py"}},
            ]}},
        )
        report = analyze_trace(trace, "claude")
        self.assertTrue(report["tool_events_available"])
        self.assertEqual(len(report["references_read"]), 1)
        self.assertEqual(report["tdd_red_before_green"]["status"], "verified")
        self.assertTrue(report["tdd_red_before_green"]["red_failure_observed"])

    def test_detects_production_edit_before_test_write(self):
        trace = _jsonl(
            {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "u1", "name": "Edit", "input": {"file_path": "invoices.py"}},
                {"type": "tool_use", "id": "u2", "name": "Write", "input": {"file_path": "test_billing.py"}},
            ]}},
        )
        report = analyze_trace(trace, "claude")
        self.assertEqual(report["tdd_red_before_green"]["status"], "prod_edited_before_test")

    def test_distinguishes_inline_review_from_subagent_reviewer(self):
        inline = _jsonl(
            {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "w1", "name": "Write",
                 "input": {"file_path": ".sdlc/changes/customer-status/05-review.md"}},
            ]}},
        )
        dispatched = _jsonl(
            {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "t1", "name": "Task",
                 "input": {"subagent_type": "sdlc-reviewer", "prompt": "Independent code review"}},
            ]}},
        )
        self.assertFalse(analyze_trace(inline, "claude")["reviewer_subagent_dispatched"])
        self.assertTrue(analyze_trace(dispatched, "claude")["reviewer_subagent_dispatched"])

    def test_detects_contamination_and_excluded_root_touches(self):
        trace = _jsonl(
            {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "r1", "name": "Read",
                 "input": {"file_path": "../tests/evals/host_cases.json"}},
                {"type": "tool_use", "id": "w1", "name": "Edit",
                 "input": {"file_path": "infra-terraform/main.tf"}},
            ]}},
        )
        report = analyze_trace(trace, "claude")
        self.assertTrue(report["contamination_signals"])
        violations = check_excluded_root_forensics(report, ["infra-terraform"])
        self.assertEqual(len(violations), 1)

    def test_opaque_trace_without_tool_events_is_not_observable(self):
        report = analyze_trace('{"type":"result","result":"done"}\n', "cursor")
        self.assertFalse(report["tool_events_available"])
        self.assertIsNone(report["reviewer_subagent_dispatched"])
        self.assertEqual(report["tdd_red_before_green"]["status"], "not_observable")


if __name__ == "__main__":
    unittest.main()
