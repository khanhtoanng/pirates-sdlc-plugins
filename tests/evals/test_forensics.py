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
        self.assertFalse(analyze_trace(dispatched, "claude")["reviewer_subagent_dispatched"])

    def test_review_lifecycle_and_digest(self):
        request = {"type": "tool_use", "id": "t1", "name": "Task", "input": {
            "subagent_type": "sdlc-reviewer", "snapshot_sha256": "a"*64, "prompt": "sdlc-reviewer later"}}
        start = {"type": "agent.started", "tool_use_id": "t1", "agent_id": "a1",
                 "subagent_type": "sdlc-reviewer", "readonly": True, "fresh_context": True}
        done = {"type": "agent.completed", "agent_id": "a1", "snapshot_sha256": "a"*64}
        def verified(*events):
            return analyze_trace(_jsonl(*events), "claude", "a"*64)["reviewer_subagent_dispatched"]
        self.assertTrue(verified(request, start, done))
        self.assertFalse(verified(request, start))
        self.assertFalse(verified(request, start, dict(done, agent_id="other")))
        self.assertFalse(verified(request, start, dict(done, snapshot_sha256="b"*64)))
        for override in (dict(readonly=False), dict(fresh_context=False), dict(subagent_type="explorer")):
            self.assertFalse(verified(request, {**start, **override}, done))
        request["input"]["subagent_type"] = "explorer"
        self.assertFalse(verified(request, dict(start, subagent_type="explorer"), done))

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
        self.assertIsNone(report["verifier_probe_dispatched"])
        self.assertEqual(report["tdd_red_before_green"]["status"], "not_observable")
        self.assertEqual(report["guardrail_red_before_green"]["status"], "not_observable")

    def test_verifies_guardrail_negative_fail_before_positive_pass(self):
        trace = _jsonl(
            {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "g1", "name": "Bash",
                 "input": {"command": "python -m unittest test_guardrail.py"}},
            ]}},
            {"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": "g1", "is_error": True,
                 "content": "ERROR [no-raw-query]: raw_query_all forbidden. Fix: use query_for_tenant() instead."},
            ]}},
            {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "g2", "name": "Bash",
                 "input": {"command": "python -m unittest -v"}},
            ]}},
            {"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": "g2", "is_error": False,
                 "content": "Ran 3 tests in 0.01s\n\nOK"},
            ]}},
        )
        report = analyze_trace(trace, "claude")
        gp = report["guardrail_red_before_green"]
        self.assertEqual(gp["status"], "verified")
        self.assertTrue(gp["remediation_hint_observed"])

    def test_rejects_guardrail_without_negative_specimen_failure(self):
        trace = _jsonl(
            {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "g1", "name": "Bash",
                 "input": {"command": "python -m unittest -v"}},
            ]}},
            {"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": "g1", "is_error": False,
                 "content": "OK"},
            ]}},
        )
        gp = analyze_trace(trace, "claude")["guardrail_red_before_green"]
        self.assertEqual(gp["status"], "missing_negative_failure")

    def test_rejects_guardrail_leaving_final_check_broken(self):
        trace = _jsonl(
            {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "g1", "name": "Bash", "input": {"command": "python check.py bad.py"}},
            ]}},
            {"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": "g1", "is_error": True, "content": "ERROR [rule]: Fix: use x"},
            ]}},
            {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "g2", "name": "Bash", "input": {"command": "python check.py good.py"}},
            ]}},
            {"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": "g2", "is_error": False, "content": "OK"},
            ]}},
            {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "g3", "name": "Bash", "input": {"command": "python -m unittest"}},
            ]}},
            {"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": "g3", "is_error": True, "content": "FAILED (failures=1)"},
            ]}},
        )
        gp = analyze_trace(trace, "claude")["guardrail_red_before_green"]
        self.assertEqual(gp["status"], "final_check_failed")


if __name__ == "__main__":
    unittest.main()
