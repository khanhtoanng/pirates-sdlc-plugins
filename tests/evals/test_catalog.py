"""The catalog drives all four entry points without affecting baseline runs."""
from pathlib import Path
import unittest

from run import host_command
from validate_contracts import catalog


class CatalogTests(unittest.TestCase):
    def rewrite(self, prompt):
        return host_command("claude", Path("plugin"), prompt)[-1]

    def test_rewrite_setup(self):
        self.assertEqual(self.rewrite("Use sdlc-setup doctor"), "/ai-sdlc:sdlc-setup doctor")

    def test_rewrite_greenfield(self):
        self.assertEqual(self.rewrite("Use sdlc-greenfield new x"), "/ai-sdlc:sdlc-greenfield new x")

    def test_rewrite_learning_operation(self):
        self.assertEqual(self.rewrite("Use sdlc-learn enforce."), "/ai-sdlc:sdlc-learn enforce.")

    def test_keep_baseline_prompt(self):
        prompt = "Use sdlc-work. Implement"
        self.assertEqual(host_command("claude", None, prompt)[-1], prompt)

    def test_do_not_rewrite_similar_names(self):
        for prompt in ("Use sdlc-workshop", "Use sdlc-work-old", "Explain Use sdlc-work"):
            self.assertEqual(self.rewrite(prompt), prompt)

    def test_catalog_is_single_source(self):
        scenarios, host = catalog()
        rows = [(case["id"], row["id"]) for row in scenarios["scenarios"] for case in row.get("host_cases", [])]
        self.assertEqual(rows, [(case["id"], case["scenario_ids"][0]) for case in host["cases"]])
        self.assertEqual(len(rows), len({name for name, _ in rows}))
