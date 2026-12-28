"""Offline Standard lifecycle and advisory hooks."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

PLUGIN = Path(__file__).resolve().parents[1] / "plugins/ai-sdlc"
CLI = PLUGIN / "scripts/sdlc_core.py"
sys.path.insert(0, str(CLI.parent))
from sdlclib import baseline, record
from sdlclib.snapshot import capture_snapshot
from sdlclib.routing import lint_handoff_text
from sdlclib.doctor import run_doctor
import hooks
import quality
import usage_report


class Standard(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.path = self.root / ".sdlc/changes/test/task.md"
        self.base = self.path.with_name("base.json")

    def cli(self, *args, fail=False):
        result = subprocess.run([sys.executable, CLI, *args], cwd=self.root, capture_output=True, text=True)
        self.assertEqual(result.returncode, int(fail), result.stderr)
        return result.stderr if fail else result.stdout.strip()

    def init(self, kind="feature", *extra):
        self.cli("task-init", "--task-id", "test", "--task-type", kind, "--edit-scope", ".", *extra)

    def update(self, *args, **kwargs):
        return self.cli("task-update", "--task-file", self.path, *args, **kwargs)

    def git(self):
        def run(*args):
            subprocess.run(["git", "-C", self.root, *args], check=True, capture_output=True)
        run("init")
        file = self.root / "app.py"
        file.write_text("x=1\n")
        run("add", "app.py")
        if (self.root / ".ai-sdlc").exists():
            run("add", ".ai-sdlc")
        run("-c", "user.name=test", "-c", "user.email=test@example.org", "commit", "-m", "base")
        file.write_text("x=2\n")
        self.cli("baseline-capture", "--root", self.root, "--output", self.base)
        return file

    def fill(self):
        import re
        self.log = self.path.parent / "evidence/implementation/tests.log"
        self.log.parent.mkdir(parents=True, exist_ok=True)
        self.log.write_text("ok")
        text = self.path.read_text().replace("{{results and baseline delta}}", "evidence/implementation/tests.log")
        text = text.replace("{{PASS or FAIL}}", "PASS")
        self.path.write_text(re.sub(r"\{\{.*?\}\}", "example", text) + "\nREADY\n")

    def prepared(self, policy=False):
        if policy:
            config = self.root / ".ai-sdlc/quality.json"
            config.parent.mkdir()
            config.write_text(json.dumps({"version": 1, "required": {
                "tests": [sys.executable, "-c", "raise SystemExit(7)"]}}))
        self.init()
        self.git()
        self.fill()
        self.update("--baseline", self.base, "--approval", "approved",
                    "--approval-ref", "approve r1", "--stage", "implementation")

    def passed(self, **kwargs):
        digest = capture_snapshot([self.root], self.base).sha256
        return self.update("--stage", "review", "--review-snapshot", digest,
                           "--verdict", "AI PASS", "--independence", "trace", **kwargs)

    def test_policy_required_even_with_manual_pass(self):
        self.prepared(policy=True)
        self.assertIn("QUALITY_MISSING", self.passed(fail=True))
        output = self.path.parent / "evidence/implementation/quality"
        self.assertIn("exit 7", self.cli("quality-run", "--output", output, fail=True))
        self.path.write_text(self.path.read_text().split("# Implementation\n")[0] +
                             "# Implementation\nVerification: evidence/implementation/quality/results.json\n")
        self.assertIn("QUALITY_FAILED", self.passed(fail=True))

    def test_manual_evidence_cannot_disappear_or_change(self):
        self.prepared()
        self.log.unlink()
        self.assertIn("QUALITY_MISSING", self.passed(fail=True))
        self.log.write_text("ok")
        self.passed()
        self.log.write_text("different")
        self.assertIn("STALE", self.update("--status", "done", fail=True))
        self.log.write_text("ok")
        self.path.write_text(self.path.read_text().replace("Command: example", "Command: other"))
        self.assertEqual(record.resume(self.path, {})["action"], "blocked")

    def test_standard_end_to_end(self):
        self.init()
        file = self.git()
        self.assertIn("PLACEHOLDER", self.update("--status", "awaiting_owner", fail=True))
        self.fill()
        self.update("--baseline", self.base, "--status", "awaiting_owner")
        self.assertEqual(record.resume(self.path, {})["action"], "await_owner")
        self.update("--approval", "approved", "--approval-ref", "approve design r1", "--stage", "implementation")
        self.assertEqual(record.resume(self.path, dict(authority="implement", edit_scope=["."]))["action"], "implement")
        file.write_text("x=3\n")
        digest = self.cli("snapshot-capture", "--root", self.root, "--baseline", self.base)
        self.update("--stage", "review", "--review-snapshot", digest, "--independence", "trace-1", "--verdict", "AI PASS")
        file.write_text("x=4\n")
        self.assertIn("STALE", self.update("--status", "done", fail=True))
        self.assertIn("STALE", hooks.handle(dict(cwd=self.root, hook_event_name="Stop"))["systemMessage"])
        self.update("--verdict", "STALE")
        state = record.parse(self.path.read_text())[0]
        self.assertEqual((state["repair_cycles"], state["owner_rework"]), (0, 1))
        digest = capture_snapshot([self.root], self.base).sha256
        self.update("--review-snapshot", digest, "--independence", "trace-2", "--verdict", "AI PASS")
        self.update("--status", "done")
        self.assertEqual(record.resume(self.path, {})["action"], "complete")

    def test_dirty_path_returns_to_packet(self):
        file = self.git()
        self.assertEqual(capture_snapshot([self.root], self.base).roots[0].unstaged_diff, "")
        file.write_text("x=5\n")
        self.assertIn("app.py", capture_snapshot([self.root], self.base).roots[0].unstaged_diff)

    def test_failures(self):
        self.assertEqual(baseline.failures("FAILED a.py::test_b - error\nFAIL: test_c (c.C)\n"),
                         ["a.py::test_b", "test_c (c.C)"])

    def test_checkpoint_required(self):
        self.init()
        self.fill()
        before = self.path.read_bytes()
        self.assertIn("CHECKPOINT", self.update("--approval", "not_required", "--approval-ref", "ticket", fail=True))
        self.assertEqual(self.path.read_bytes(), before)

    def test_legacy(self):
        self.assertEqual(record.lint_task(self.path, "# Legacy")[0].rule_id, "TASK_FRONTMATTER")

    def test_scope(self):
        self.init("bug")
        event = dict(cwd=self.root, hook_event_name="PreToolUse", tool_input={"file_path": "../other"})
        self.assertEqual(hooks.handle(event)["hookSpecificOutput"]["permissionDecision"], "ask")
        event["tool_input"]["file_path"] = "app.py"
        self.assertIsNone(hooks.handle(event))

    def test_empty_hook(self):
        self.assertIsNone(hooks.handle(dict(cwd=self.root, hook_event_name="SessionStart")))

    def test_doctor(self):
        self.init()
        self.assertEqual(run_doctor(PLUGIN, self.root)["open_records"], [str(self.path)])

    def test_session_start(self):
        self.init()
        self.assertIn("task.md", hooks.handle(dict(cwd=self.root, hook_event_name="SessionStart"))["systemMessage"])

    def test_source(self):
        self.init("spike")
        self.path.write_text(self.path.read_text().split("# Next")[0] + "# Next\nNew behavior")
        target = self.cli("task-init", "--task-id", "follow", "--task-type", "feature", "--source", self.path)
        self.assertIn("New behavior", Path(target).read_text())

    def test_usage(self):
        path = self.root / "usage.jsonl"
        path.write_text(json.dumps(dict(input_tokens=5, applied=["bug", "quick"], prompt="private sdlc-work")))
        counts = usage_report.report([path])
        self.assertEqual(counts["tokens"]["input_tokens"], 5)
        self.assertNotIn("private", str(counts))

    def test_status(self):
        header = "SDLC_ROUTE: task_type=bug; mode=quick\n"
        self.assertTrue(lint_handoff_text(header + "AI_PASS"))
        self.assertFalse(lint_handoff_text(header + " AI PASS"))

    def test_workspace(self):
        path = self.root / "workspace.yaml"
        path.write_text('roots:\n  - path: .\n    tests: [python, -V]\n')
        self.assertFalse(quality.policy(self.root))
        self.assertEqual(quality.policy(self.root, workspace=path)["required"], {"tests": ["python", "-V"]})

    def test_invalid_id(self):
        self.cli("task-init", "--task-type", "bug", "--task-id", "../bad", fail=True)
