"""Offline validation for the role-based model-routing policy."""
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "plugins/ai-sdlc/config/model-routing.json"
CLAUDE_AGENT = ROOT / "plugins/ai-sdlc/agents/sdlc-opus-stage.md"
COPILOT_AGENT = ROOT / "plugins/ai-sdlc/com.github.copilot/agents/sdlc-opus-stage.agent.md"
RUNTIME = ROOT / "plugins/ai-sdlc/skills/sdlc-work/references/core/model-routing.md"
SKILL = ROOT / "plugins/ai-sdlc/skills/sdlc-work/SKILL.md"
CURSOR = ROOT / "plugins/ai-sdlc/skills/sdlc-work/references/hosts/cursor.md"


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
                if host == "codex":
                    self.assertEqual(adapter["worker_profiles"]["explorer"]["selection"], "unsupported")
                if host == "cursor":
                    self.assertEqual(adapter["worker_profiles"]["explorer"]["selection"], "native_subagent_model")

    def test_unconfigured_roles_use_parent_model_fallback(self):
        defaults = self.config["defaults"]
        self.assertEqual(defaults["fallback"], "inherit_parent")
        self.assertEqual(defaults["dispatch"], "inline")

    def test_adapters_do_not_force_effort_and_declare_verification(self):
        for host, adapter in self.config["host_adapters"].items():
            with self.subTest(host=host):
                self.assertEqual(adapter["effort"], "omit")
                self.assertTrue(adapter.get("verification"))
        self.assertEqual(self.config["host_adapters"]["cursor"]["verification"],
                         "live_smoke_required")
        self.assertEqual(self.config["host_adapters"]["codex"]["verification"],
                         "fallback_only")

    def test_claude_agent_pins_model_but_does_not_pin_effort_or_self_certify(self):
        text = CLAUDE_AGENT.read_text(encoding="utf-8")
        self.assertIn("model: claude-opus-5-5", text)
        self.assertNotIn("effort:", text)
        self.assertIn("Do not author or self-certify the `MODEL_ROUTE` receipt", text)

    def test_copilot_agent_uses_opus_and_does_not_self_certify(self):
        text = COPILOT_AGENT.read_text(encoding="utf-8")
        self.assertIn("model: claude-opus-5.5", text)
        self.assertNotIn("effort:", text)
        self.assertIn("Do not author or self-certify the `MODEL_ROUTE` receipt", text)

    def test_coordinator_owns_host_evidence_receipt(self):
        text = RUNTIME.read_text(encoding="utf-8")
        self.assertIn("Coordinator", text)
        self.assertIn("host-generated evidence", text)
        self.assertIn("evidence_ref", text)
        self.assertIn("not_verified", text)
        self.assertIn("agent's self-report", text)
        skill = SKILL.read_text(encoding="utf-8")
        self.assertIn("Coordinator creates the `MODEL_ROUTE` receipt", skill)
        self.assertIn("not_verified", skill)

    def test_cursor_routing_requires_a_real_smoke_test(self):
        text = CURSOR.read_text(encoding="utf-8")
        self.assertIn("not verified until", text.lower())
        self.assertIn("live dispatch smoke test", text.lower())

    def test_no_stage_agent_is_allowed_to_certify_its_model(self):
        for path in (CLAUDE_AGENT, COPILOT_AGENT):
            text = path.read_text(encoding="utf-8")
            self.assertIn("Do not author or self-certify the `MODEL_ROUTE` receipt", text)


if __name__ == "__main__":
    unittest.main()
