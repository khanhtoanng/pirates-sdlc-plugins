"""Offline validation for the role-based model-routing policy."""
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "plugins/ai-sdlc/config/model-routing.json"
CLAUDE_AGENT = ROOT / "plugins/ai-sdlc/agents/sdlc-opus-stage.md"
COPILOT_AGENT = ROOT / "plugins/ai-sdlc/com.github.copilot/agents/sdlc-opus-stage.agent.md"
RUNTIME = ROOT / "plugins/ai-sdlc/skills/sdlc-work/references/core/model-routing.md"


class ModelRoutingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = json.loads(CONFIG.read_text(encoding="utf-8"))

    def test_intent_spec_and_architect_use_opus_with_inherited_effort(self):
        for role in ("intent", "spec", "architect"):
            with self.subTest(role=role):
                policy = self.config["roles"][role]
                self.assertEqual(policy["model"], "claude-opus-5-5")
                self.assertEqual(policy["effort"], "inherit")
                self.assertEqual(policy["dispatch"], "native_agent")
                self.assertEqual(policy["agent"], "sdlc-opus-stage")

    def test_unconfigured_roles_inherit_parent_model_and_effort(self):
        defaults = self.config["defaults"]
        self.assertEqual(defaults["model"], "inherit_parent")
        self.assertEqual(defaults["effort"], "inherit")
        self.assertEqual(defaults["fallback"], "inherit_parent")

    def test_host_adapters_do_not_force_effort(self):
        for host, adapter in self.config["host_adapters"].items():
            with self.subTest(host=host):
                self.assertEqual(adapter["effort"], "omit")

    def test_claude_agent_pins_model_but_does_not_pin_effort(self):
        text = CLAUDE_AGENT.read_text(encoding="utf-8")
        self.assertIn("model: claude-opus-5-5", text)
        self.assertNotIn("effort:", text)

    def test_copilot_agent_uses_opus_and_omits_effort(self):
        text = COPILOT_AGENT.read_text(encoding="utf-8")
        self.assertIn("model: claude-opus-5.5", text)
        self.assertNotIn("effort:", text)

    def test_runtime_documents_truthful_fallback_and_effort_semantics(self):
        text = RUNTIME.read_text(encoding="utf-8")
        for phrase in ("effort: inherit", "MODEL_ROUTE:", "not_verified",
                       "parent-model fallback", "Plan"):
            self.assertIn(phrase, text)


if __name__ == "__main__":
    unittest.main()
