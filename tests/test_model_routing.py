"""Offline routing contracts across roles, stages and worker profiles."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

KIT = Path(__file__).resolve().parents[1] / "plugins/ai-sdlc"
CONFIG = KIT / "config/model-routing.json"
sys.path.insert(0, str(KIT / "scripts"))

from sdlc_core import STAGE_ARTIFACTS, format_model_route_receipt, resolve_model_route


class ModelRoutingTests(unittest.TestCase):
    def test_all_stages_have_roles(self):
        for route in STAGE_ARTIFACTS.values():
            for stage, _ in route:
                result = resolve_model_route(CONFIG, stage, "claude")
                self.assertTrue((KIT / "skills/sdlc-work/references/roles" / (result.role + ".md")).is_file())
                if result.agent:
                    self.assertTrue((KIT / "agents" / (result.agent + ".md")).is_file())
        for stage in ("plan", "diagnosis_plan"):
            self.assertEqual(resolve_model_route(CONFIG, stage, "claude").role, "architect")
        self.assertEqual(resolve_model_route(CONFIG, "diagnosis_plan", "claude", mode="quick").role, "developer")

    def test_unknown_or_unsafe_route_is_rejected(self):
        for subject, options in [("reveiwer", {}), ("developer", {"action": "dispatch_review"}),
                                 ("reviewer", {"kind": "worker_profile"}), ("plan", {"action": "await_owner"}),
                                 ("developer", {"stage": "review"})]:
            with self.assertRaises(ValueError):
                resolve_model_route(CONFIG, subject, "claude", **options)

    def test_review_is_always_separate(self):
        for host in ("claude", "cursor"):
            for role in ("review", "reviewer"):
                result = resolve_model_route(CONFIG, role, host, planning_risk="low")
                self.assertEqual((result.agent, result.permission, result.fallback),
                                 ("sdlc-reviewer", "read_only", "blocked"))

    def test_worker_permissions_and_inline_roles(self):
        for role in ("developer", "researcher"):
            self.assertEqual(resolve_model_route(CONFIG, role, "claude").dispatch, "inline")
        for worker in ("explorer", "researcher", "implementer", "verifier"):
            result = resolve_model_route(CONFIG, worker, "claude", "worker_profile")
            self.assertEqual(result.permission, "approved_slice" if worker == "implementer" else "read_only")
            self.assertEqual(result.dispatch, "native_subagent")

    def test_policy_controls_model_and_dispatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            policy = Path(tmp) / "test.json"
            data = json.loads(CONFIG.read_bytes())
            data["families"]["deep"] = "trial"
            data["routine_planning"] = "inline"
            policy.write_text(json.dumps(data))
            self.assertEqual(resolve_model_route(policy, "spec", "claude").dispatch, "inline")
            deep = resolve_model_route(policy, "spec", "claude", risk="high", reason="shared invariant")
            self.assertEqual((deep.agent, deep.host_model_id, deep.reason), ("sdlc-planner", "trial", "shared invariant"))
            cursor = resolve_model_route(policy, "plan", "cursor", risk="high")
            self.assertEqual(cursor.host_model_id, "inherit_parent")

    def test_receipts_require_matching_evidence(self):
        for actual in ("unknown", "mixed", "sonnet"):
            with self.assertRaises(ValueError):
                format_model_route_receipt("architect", "opus", actual, status="applied", evidence_ref="t1")
        for actual, status in (("claude-opus-5-5", "applied"), ("sonnet", "fallback")):
            receipt = format_model_route_receipt("architect", "opus", actual, status=status, evidence_ref="t1")
            self.assertIn(f"status={status}", receipt)
