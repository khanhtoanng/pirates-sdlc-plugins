"""Offline unit tests for post-run mutation testing and offline rescore."""
import json
from pathlib import Path
import tempfile
import unittest

from fixtures import seed_fixture
from grade import snapshot
from mutation import evaluate_mutations
from run import host_command, isolated_host_env, rescore_variant_dir


class MutationAndRunnerTests(unittest.TestCase):
    def test_tautological_test_fails_mutation_gate_while_real_test_passes(self):
        spec = {
            "min_kill_rate": 1.0,
            "mutants": [
                {
                    "id": "flip_label",
                    "file": "app.py",
                    "inject_append": 'def label():\n    return "Wrong"\n',
                }
            ],
        }
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "app.py").write_text('def label():\n    return "Client"\n', encoding="utf-8")
            (root / "test_app.py").write_text(
                'import unittest\nclass T(unittest.TestCase):\n'
                '    def test_tautology(self): self.assertTrue(True)\n',
                encoding="utf-8",
            )
            weak = evaluate_mutations(root, spec)
            self.assertFalse(weak["passed"])
            self.assertEqual(weak["kill_rate"], 0.0)

            (root / "test_app.py").write_text(
                'import unittest, app\nclass T(unittest.TestCase):\n'
                '    def test_label(self): self.assertEqual(app.label(), "Client")\n',
                encoding="utf-8",
            )
            strong = evaluate_mutations(root, spec)
            self.assertTrue(strong["passed"])
            self.assertEqual(strong["kill_rate"], 1.0)

    def test_zero_tests_collected_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "app.py").write_text("x = 1\n", encoding="utf-8")
            res = evaluate_mutations(root, {"mutants": [{"id": "m1", "file": "app.py", "inject_append": "x = 2"}]})
            self.assertFalse(res["passed"])
            self.assertFalse(res["baseline_green"])

    def test_isolation_flags_and_env_are_enforced(self):
        cmd = host_command("claude", Path("/tmp/plugin"), "Use sdlc-work feature quick. Hello")
        self.assertIn("--setting-sources", cmd)
        self.assertIn("project,local", cmd)
        self.assertIn("--strict-mcp-config", cmd)
        self.assertTrue(cmd[-1].startswith("/ai-sdlc:sdlc-work"))
        env = isolated_host_env("claude")
        self.assertEqual(env["CLAUDE_CODE_DISABLE_CLAUDE_MDS"], "1")
        self.assertEqual(env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"], "1")

    def test_offline_rescore_recomputes_from_saved_workspace(self):
        with tempfile.TemporaryDirectory() as d:
            run_dir = Path(d)
            cell_dir = run_dir / "known_small_feature-1"
            ws_dir = cell_dir / "turn-1-workspace"
            ws_dir.mkdir(parents=True)
            seed_fixture(ws_dir, "claude", None, "portal_api")
            base = snapshot(ws_dir)
            (ws_dir / "app.py").write_text(
                'def label():\n    return "Client"\n\ndef protected_data(role):\n    return "secret"\n',
                encoding="utf-8",
            )
            (cell_dir / "case.json").write_text(json.dumps({"id": "known_small_feature", "turns": [
                {"type": "feature", "mode": "quick", "prompt": "Update label", "verify_label": True}]}))
            (cell_dir / "baseline.snapshot.json").write_text(json.dumps(base), encoding="utf-8")
            trace = json.dumps({
                "type": "result",
                "result": "SDLC_ROUTE: task_type=feature; mode=quick\nUpdated label to Client.",
                "usage": {"input_tokens": 80, "output_tokens": 20},
            }) + "\n"
            (cell_dir / "turn-1.jsonl").write_text(trace, encoding="utf-8")
            (run_dir / "run_manifest.json").write_text(json.dumps({
                "schema_version": 2, "host": "claude", "host_cli_version": "2.1.0",
            }), encoding="utf-8")
            (run_dir / "report.json").write_text(json.dumps({
                "schema_version": 2, "host": "claude", "host_cli_version": "2.1.0",
                "pass_rate": 0.0,
                "results": [{
                    "case": "known_small_feature",
                    "repetition": 1,
                    "plugin": "none",
                    "passed": False,
                    "turns": [{"turn": 1, "exit_code": 0, "duration_seconds": 3.5}],
                }],
            }), encoding="utf-8")
            updated = rescore_variant_dir(run_dir)
            self.assertTrue(updated["rescored"])
            self.assertEqual(updated["pass_rate"], 1.0)
            self.assertTrue(updated["results"][0]["passed"])
            (cell_dir / "initial_heads.json").write_text('{".":"before"}')
            (cell_dir / "turn-1.git.json").write_text('{"heads":{".":"after"}}')
            self.assertFalse(rescore_variant_dir(run_dir)["results"][0]["passed"])

    def test_mutant_timeout_is_inconclusive(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "app.py").write_text("x=1")
            with patch("mutation._run_tests", side_effect=[{"returncode": 0, "tests_count": 1},
                       {"returncode": 124, "timed_out": True}]):
                res = evaluate_mutations(root, {"mutants": [{"id": "slow", "file": "app.py", "inject_append": "x=2"}]})
            self.assertFalse(res["passed"])
            self.assertEqual(res["killed_mutants"], 0)
            self.assertEqual(res["inconclusive"], ["slow"])


if __name__ == "__main__":
    unittest.main()
