"""Offline validation for the central role-based model-routing policy and executable resolver."""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "plugins/ai-sdlc/config/model-routing.json"
CLAUDE_AGENT = ROOT / "plugins/ai-sdlc/agents/sdlc-opus-stage.md"
sys.path.insert(0, str(ROOT / "plugins/ai-sdlc/scripts"))

import sdlc_core  # noqa: E402


class ModelRoutingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = json.loads(CONFIG.read_text(encoding="utf-8"))

    def test_policy_schema_and_stage_assignments(self):
        self.assertEqual(self.config["schema_version"], 3)
        self.assertEqual(self.config["defaults"]["model"], "inherit_parent")
        self.assertEqual(self.config["defaults"]["effort_policy"], "host_default")
        for role in ("intent", "spec", "architect"):
            with self.subTest(role=role):
                policy = self.config["roles"][role]
                self.assertEqual(policy["model"], "claude-opus-5-5")
                self.assertEqual(policy["effort_policy"], "host_default")
                self.assertEqual(policy["dispatch"], "native_agent")
                self.assertEqual(policy["agent"], "sdlc-opus-stage")
                self.assertIn(policy["model"], self.config["models"])

    def test_worker_profiles_are_defined_and_host_mapped(self):
        profiles = self.config.get("worker_profiles", {})
        expected = {"explorer", "researcher", "implementer", "verifier"}
        self.assertEqual(set(profiles), expected)
        for name, profile in profiles.items():
            with self.subTest(profile=name):
                self.assertEqual(profile["model"], "claude-sonnet-5-5")
                self.assertEqual(profile["dispatch"], "native_subagent")
                self.assertEqual(profile["fallback"], "inherit_parent")
                self.assertEqual(profile["effort_policy"], "host_default")
        for host, adapter in self.config["host_adapters"].items():
            with self.subTest(host=host):
                self.assertEqual(set(adapter["worker_profiles"]), expected)
                for name, mapping in adapter["worker_profiles"].items():
                    self.assertIn(mapping["verification"], {
                        "host_trace_required", "live_smoke_required", "fallback_only"
                    })
                if host == "cursor":
                    self.assertEqual(adapter["worker_profiles"]["explorer"]["selection"], "native_subagent_model")

    def test_unconfigured_roles_use_parent_model_fallback(self):
        defaults = self.config["defaults"]
        self.assertEqual(defaults["fallback"], "inherit_parent")
        self.assertEqual(defaults["dispatch"], "inline")
        decision = sdlc_core.resolve_model_route(CONFIG, "developer", "claude", "role")
        self.assertEqual(decision.dispatch, "inline")
        self.assertEqual(decision.fallback, "inherit_parent")

    def test_adapters_do_not_force_effort_and_declare_verification(self):
        for host, adapter in self.config["host_adapters"].items():
            with self.subTest(host=host):
                self.assertEqual(adapter["effort"], "omit")
                self.assertTrue(adapter.get("verification"))
        self.assertEqual(self.config["host_adapters"]["cursor"]["verification"],
                         "live_smoke_required")
        self.assertEqual(self.config["host_adapters"]["claude"]["verification"],
                         "host_trace_required")
        self.assertEqual(set(self.config["host_adapters"]), {"claude", "cursor"})

    def test_claude_agent_frontmatter_when_present(self):
        if CLAUDE_AGENT.is_file():
            text = CLAUDE_AGENT.read_text(encoding="utf-8")
            front = text.split("---", 2)[1] if text.startswith("---") else ""
            self.assertIn("model: claude-opus-5-5", front)
            self.assertNotIn("effort:", front)

    def test_executable_receipt_blocks_unverified_applied_claims(self):
        with self.assertRaises(ValueError):
            sdlc_core.format_model_route_receipt("architect", "claude-opus-5-5", status="applied")
        receipt = sdlc_core.format_model_route_receipt("architect", "claude-opus-5-5", status="not_verified")
        self.assertIn("status=not_verified; evidence_ref=unavailable", receipt)

    def test_cursor_routing_resolves_to_live_smoke_discovery(self):
        decision = sdlc_core.resolve_model_route(CONFIG, "architect", "cursor", "role")
        self.assertEqual(decision.host_model_id, "discover")
        self.assertEqual(decision.verification, "live_smoke_required")


if __name__ == "__main__":
    unittest.main()
