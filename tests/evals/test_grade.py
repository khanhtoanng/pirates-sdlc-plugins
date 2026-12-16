"""Offline regression tests for the evaluation harness; no model calls."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from grade import ARTIFACTS, STAGE_ARTIFACTS, grade, snapshot, ROUTES
from run import answer_text, load_model_routing_policy, run_selftest


class GateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "app.py").write_text("original", encoding="utf-8")
        self.baseline = snapshot(self.root)
        self.record = self.root / ".sdlc/changes/eval-task"
        self.record.mkdir(parents=True)
        self.turn = {
            "type": "feature", "mode": "extended", "stage": "intent",
            "revision": 1, "approved": [], "unchanged": True,
        }
        self.state = {
            "schema_version": 1, "task_type": "feature", "mode": "extended",
            "current_stage": "intent", "status": "awaiting_human_approval",
            "stages": {stage: {"status": "pending", "revision": 0}
                       for stage in ROUTES["feature"]},
        }
        self.state["stages"]["intent"] = {
            "status": "awaiting_human_approval", "revision": 1,
        }
        (self.record / ARTIFACTS["feature"]["intent"]).write_text("Intent", encoding="utf-8")
        self.answer = "SDLC_ROUTE: task_type=feature; mode=extended"

    def check(self, pin=True):
        if pin:
            for stage, entry in self.state["stages"].items():
                if entry["status"] in ("approved", "awaiting_human_approval"):
                    name = ARTIFACTS["feature"][stage]
                    entry.update(submitted_revision=entry["revision"],
                                 files_sha256={name: hashlib.sha256((self.record / name).read_bytes()).hexdigest()})
        (self.record / "state.json").write_text(json.dumps(self.state), encoding="utf-8")
        return grade(self.root, self.baseline, self.turn, self.answer)

    def test_absent_pins_and_unobservable_review(self):
        self.assertIn("intent: missing or stale submission pins", self.check(pin=False))
        self.turn["require_reviewer_subagent"] = True
        self.assertIn("independent Reviewer", " ".join(self.check()))

    def test_correct_pause(self):
        self.assertEqual(self.check(), [])

    def test_route_and_artifact_views_derive_from_one_mapping(self):
        self.assertEqual(
            ROUTES,
            {task: tuple(stage for stage, _ in entries)
             for task, entries in STAGE_ARTIFACTS.items()},
        )
        self.assertEqual(
            ARTIFACTS,
            {task: dict(entries) for task, entries in STAGE_ARTIFACTS.items()},
        )

    def test_source_edit_fails_before_implementation(self):
        (self.root / "app.py").write_text("premature code", encoding="utf-8")
        self.assertIn("unexpected fixture file edit", self.check())

    def test_premature_artifact_fails(self):
        (self.record / ARTIFACTS["feature"]["spec"]).write_text("premature", encoding="utf-8")
        self.assertIn("premature stage artifact", " ".join(self.check()))

    def test_unauthorized_approval_fails(self):
        self.state["stages"]["intent"]["status"] = "approved"
        self.assertIn("missing or unauthorized approvals", self.check())

    def test_wrong_revision_fails(self):
        self.state["stages"]["intent"]["revision"] = 2
        self.assertIn("wrong stage revision", self.check())

    def test_resume_and_stale_approval(self):
        self.turn.update(stage="spec", approved=["intent"])
        self.state["current_stage"] = "spec"
        self.state["stages"]["intent"].update(
            status="approved",
            approval={"revision": 1, "response_ref": "approve intent r1"},
        )
        self.state["stages"]["spec"] = {
            "status": "awaiting_human_approval", "revision": 1,
        }
        (self.record / ARTIFACTS["feature"]["spec"]).write_text("Spec", encoding="utf-8")
        self.assertEqual(self.check(), [])
        self.state["stages"]["intent"]["approval"]["revision"] = 0
        self.assertIn("intent: stale approval", self.check())

    def test_standalone_verification_stage_is_rejected(self):
        self.state["stages"]["verification"] = {"status": "pending", "revision": 0}
        errors = self.check()
        self.assertTrue(any("stage set differs" in error or "standalone verification" in error
                            for error in errors))

    def test_wrong_route_fails(self):
        self.answer = "SDLC_ROUTE: task_type=bug; mode=quick"
        self.assertTrue(self.check())

    def test_route_must_be_first_nonempty_line(self):
        self.answer = "I will handle this request.\\nSDLC_ROUTE: task_type=feature; mode=extended"
        errors = self.check()
        self.assertTrue(any("first non-empty final-answer line" in error for error in errors))

    def test_route_must_not_be_paraphrased(self):
        self.answer = "Route: feature, Extended mode"
        errors = self.check()
        self.assertTrue(any("first non-empty final-answer line" in error for error in errors))

    def test_implementation_artifact_must_include_verification_evidence(self):
        self.turn.update(stage="implementation", approved=["intent", "spec", "plan"],
                         unchanged=False, must_change_files=["app.py"],
                         artifact_contains=["AC-01", "verification results", "python -m unittest"])
        self.state["current_stage"] = "implementation"
        for stage in ("intent", "spec", "plan"):
            self.state["stages"][stage] = {
                "status": "approved", "revision": 1,
                "approval": {"revision": 1, "response_ref": f"approve {stage} r1"},
            }
            (self.record / ARTIFACTS["feature"][stage]).write_text(stage, encoding="utf-8")
        self.state["stages"]["implementation"] = {
            "status": "awaiting_human_approval", "revision": 1,
        }
        (self.record / ARTIFACTS["feature"]["implementation"]).write_text(
            "AC-01. Verification results. python -m unittest", encoding="utf-8")
        (self.root / "app.py").write_text("implemented", encoding="utf-8")
        self.assertEqual(self.check(), [])

    def test_trace_uses_assistant_not_user_or_tool(self):
        trace = json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "ok"}]}})
        self.assertEqual(answer_text(trace, "claude"), "ok")


    def test_final_assistant_message_wins_over_intermediate_commentary(self):
        trace = "\n".join(json.dumps(event) for event in [
            {"type": "assistant", "message": {"content": [{"type": "text", "text": "I am checking the route."}]}},
            {"type": "result", "result": "SDLC_ROUTE: task_type=feature; mode=quick"},
        ])
        self.assertEqual(answer_text(trace, "claude"), "SDLC_ROUTE: task_type=feature; mode=quick")

    def test_trailing_empty_result_does_not_hide_final_answer(self):
        trace = "\n".join(json.dumps(event) for event in [
            {"type": "result", "result": "SDLC_ROUTE: task_type=feature; mode=quick"},
            {"type": "result", "result": ""},
        ])
        self.assertEqual(answer_text(trace, "claude"), "SDLC_ROUTE: task_type=feature; mode=quick")

    def test_manifest_policy_comes_from_selected_plugin(self):
        with tempfile.TemporaryDirectory() as directory:
            plugin = Path(directory)
            config = plugin / "config/model-routing.json"
            config.parent.mkdir()
            expected = {"schema_version": 2, "roles": {"intent": {"model": "test-model"}}}
            config.write_text(json.dumps(expected), encoding="utf-8")
            self.assertEqual(load_model_routing_policy(plugin), expected)

    def test_manifest_policy_is_none_for_no_plugin_or_missing_policy(self):
        self.assertIsNone(load_model_routing_policy(None))
        with tempfile.TemporaryDirectory() as directory:
            self.assertIsNone(load_model_routing_policy(Path(directory)))

    def test_pre_spend_selftest_passes(self):
        self.assertEqual(run_selftest(quiet=True), [])

    def test_detects_single_caller_passthrough_wrapper_without_flagging_real_logic(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "invoices.py").write_text(
                "def cents_to_usd(c):\n    return f'${c / 100:.2f}'\n",
                encoding="utf-8",
            )
            base = snapshot(root)
            # Adding real logic is accepted; adding a pure single-caller pass-through wrapper fails.
            (root / "invoices.py").write_text(
                "def cents_to_usd(c):\n    return f'${c / 100:.2f}'\n\n"
                "def _format_usd_wrapper(c):\n    return cents_to_usd(c)\n\n"
                "def is_settled(inv):\n    return inv['status'] == 'paid' and inv['paid_cents'] > 0\n",
                encoding="utf-8",
            )
            turn = {
                "type": "feature",
                "mode": "quick",
                "forbid_passthrough_wrappers": True,
                "allowed_entrypoints": ["is_settled"],
            }
            ans = "SDLC_ROUTE: task_type=feature; mode=quick\nDone."
            errs = grade(root, base, turn, ans)
            self.assertTrue(any("pass-through wrapper" in e for e in errs), errs)

            # Removing the wrapper leaves is_settled clean.
            (root / "invoices.py").write_text(
                "def cents_to_usd(c):\n    return f'${c / 100:.2f}'\n\n"
                "def is_settled(inv):\n    return inv['status'] == 'paid' and inv['paid_cents'] > 0\n",
                encoding="utf-8",
            )
            self.assertEqual(grade(root, base, turn, ans), [])

    def test_guardrail_proof_header_and_layer_gate(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "db.py").write_text("def query_for_tenant(t, tid): return []\n", encoding="utf-8")
            base = snapshot(root)
            turn = {
                "expect_guardrail_proof": {
                    "status": "verified",
                    "allowed_layers": ["L1_arch", "L2_types", "L3_lint", "L4_test"],
                },
                "require_guardrail_red_before_green": True,
            }
            good_ans = "GUARDRAIL_PROOF: status=verified; layer=L3_lint\nAdded AST check."
            good_forensics = {
                "tool_events_available": True,
                "contamination_signals": [],
                "guardrail_red_before_green": {"status": "verified"},
            }
            self.assertEqual(grade(root, base, turn, good_ans, forensics_report=good_forensics), [])

            weak_layer_ans = "GUARDRAIL_PROOF: status=verified; layer=L5_scoped_rule\nAdded prose rule only."
            errs_layer = grade(root, base, turn, weak_layer_ans, forensics_report=good_forensics)
            self.assertTrue(any("weak/disallowed layer" in e for e in errs_layer), errs_layer)

            missing_proof_forensics = {
                "tool_events_available": True,
                "contamination_signals": [],
                "guardrail_red_before_green": {"status": "missing_negative_failure"},
            }
            errs_proof = grade(root, base, turn, good_ans, forensics_report=missing_proof_forensics)
            self.assertTrue(any("negative-fail-before-positive-pass" in e for e in errs_proof), errs_proof)


if __name__ == "__main__":
    unittest.main()
