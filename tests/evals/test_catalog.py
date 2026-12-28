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

    def test_review_closes_without_an_extra_owner_turn(self):
        cases = {c["id"]: c for c in catalog()[1]["cases"]}
        turns = cases["extended_feature_checkpoints"]["turns"]
        self.assertEqual([t["stage"] for t in turns].count("review"), 1)
        self.assertEqual(turns[-1]["status"], "completed")
        self.assertTrue(turns[-1]["require_reviewer_subagent"])
        self.assertIn("review", turns[-1]["approved"])

    def test_dirty_standard_resume_requires_live_validation(self):
        import tempfile
        from fixtures import seed_fixture
        from grade import grade, snapshot
        from run import standard, baselines, capture_snapshot
        from pathlib import Path
        from types import SimpleNamespace
        case = next(c for c in catalog()[1]["cases"] if c["id"] == "standard_dirty_resume")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            seed_fixture(root, "claude", None, case["fixture"])
            before = snapshot(root, case["record_dir"])
            task = standard.save(SimpleNamespace(cmd="task-init", task_type="feature", task_id="customer-label",
                                                 source="", root=root, edit_scope=["."], baseline=None))
            base = task.parent / "baseline.json"
            baselines.capture([root], base, [])
            self.assertNotEqual(capture_snapshot([root]).sha256, capture_snapshot([root], base).sha256)
            import re
            task.write_text(re.sub(r"\{\{.*?\}\}", "fixture", task.read_text()))
            from run import PLUGIN
            import sys
            import subprocess
            subprocess.run([sys.executable, PLUGIN / "scripts/sdlc_core.py", "task-update", "--task-file", task,
                            "--status", "awaiting_owner", "--baseline", base], check=True, capture_output=True)
            action = standard.resume(task, {})["action"]
            args = (root, before, case["turns"][0], "SDLC_ROUTE: task_type=feature; mode=standard", case["record_dir"])
            self.assertEqual(grade(*args, {"standard_action": action}), [])
            self.assertTrue(grade(*args, {"standard_action": "blocked"}))
