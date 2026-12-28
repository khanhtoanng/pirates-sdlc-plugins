"""Offline Standard lifecycle and advisory hooks."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from host_fixture import export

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
        self.update("--stage", "review")
        export(self, "trace", "--task-file", self.path)
        self.passed()
        self.log.write_text("different")
        self.assertIn("STALE", self.update("--status", "done", fail=True))
        self.log.write_text("ok")
        self.path.write_text(self.path.read_text().replace("Command: example", "Command: other"))
        self.assertEqual(record.resume(self.path, {})["action"], "blocked")

    def test_approval_binds_the_submitted_design(self):
        self.init()
        self.git()
        self.fill()
        self.update("--baseline", self.base, "--status", "awaiting_owner")
        self.path.write_text(self.path.read_text().replace("Then example", "Then different"))
        for args in (("--approval", "approved", "--approval-ref", "approve r1"),
                     ("--status", "awaiting_owner"), ("--status", "in_progress")):
            self.assertIn("TASK_SUBMISSION", self.update(*args, fail=True))
        self.update("--bump-revision", "--status", "awaiting_owner")
        self.assertIn("TASK_SUBMISSION", self.update("--approval", "approved", "--approval-ref", "approve r1", fail=True))
        self.update("--approval", "approved", "--approval-ref", "approve r2")

    def test_owner_choice_is_part_of_submission(self):
        self.init()
        self.fill()
        self.path.write_text(self.path.read_text().replace("## Decisions", "## Decisions\nD1=A: red\nD1=B: blue"))
        self.update("--open-decision", "yes", "--status", "awaiting_owner")
        args = ("--open-decision", "no", "--approval", "approved", "--approval-ref")
        self.assertIn("TASK_SUBMISSION", self.update(*args, "D1=C", fail=True))
        self.update(*args, "approve design r1, D1=A")
        self.assertEqual(record.parse(self.path.read_text())[0]["approval"], "approved")

    def test_every_approved_root_and_original_baseline_required(self):
        with tempfile.TemporaryDirectory() as tmp:
            api = Path(tmp).resolve()
            subprocess.run(["git", "init", "-q", api], check=True)
            self.init("feature", "--edit-scope", str(api / "src"), "--edit-scope", "src")
            self.git()
            self.fill()
            self.assertIn("BASELINE_ROOT", self.update("--baseline", self.base, fail=True))
            all_roots = self.base.with_name("both.json")
            self.cli("baseline-capture", "--root", self.root, "--root", api, "--output", all_roots)
            self.update("--baseline", all_roots, "--approval", "approved", "--approval-ref", "approve r1")
            all_roots.write_text(all_roots.read_text() + " ")
            result = record.resume(self.path, dict(authority="implement", edit_scope=["."]))
            self.assertEqual(result["action"], "blocked")
            self.assertIn("BASELINE_STALE", result["reason"])

    def test_three_started_repairs_and_retry(self):
        self.prepared()
        grants = dict(authority="implement", edit_scope=["."])
        for n, action in enumerate(("repair", "premise_reset", "premise_reset", "needs_decision")):
            self.update("--stage", "review", "--verdict", "CHANGES REQUESTED")
            self.update("--verdict", "CHANGES REQUESTED")
            result = record.resume(self.path, grants)
            self.assertEqual((result["action"], result["repair_cycles"]), (action, n))
            start = ("--stage", "implementation", "--verdict", "PENDING")
            if n == 3:
                self.assertIn("REPAIR_CAP_EXCEEDED", self.update(*start, fail=True))
                break
            if n:
                self.assertIn("PREMISE_RESET_REQUIRED", self.update(*start, fail=True))
                start += ("--premise-reset", "test with concurrent clients")
            self.update(*start)
            self.update(*start)

    def test_next_is_spike_decision_handoff(self):
        self.init("spike")
        self.fill()
        self.update("--approval", "not_required", "--approval-ref", "research", "--stage", "next")
        result = record.resume(self.path, {"authority": "research"})
        self.assertEqual((result["action"], result["stage"]), ("research", "decision"))

    def test_missing_host_receipt_blocks_standard(self):
        self.prepared()
        self.assertIn("REVIEW_PENDING", self.passed(fail=True))
        self.update("--stage", "review")
        target, events = export(self, "trace", "--task-file", self.path)
        self.passed()
        target.unlink()
        self.assertIn("REVIEW_PENDING", self.update("--status", "done", fail=True))

    def test_quick_requires_real_dispatch_and_unchanged_evidence(self):
        self.git()
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "implementation.md"
            file.write_text("Command: check\nOutcome: PASS\nEvidence: evidence/implementation/check.log")
            log = file.parent / "evidence/implementation/check.log"
            log.parent.mkdir(parents=True)
            log.write_text("ok")
            args = ["--quick", file, "--root", self.root]
            target, events = export(self, "quick", *args, cursor=True)
            def finish(fail=False):
                return self.cli("review-packet", *args, "--dispatch", "quick", fail=fail)
            self.assertEqual(json.loads(finish())["verdict"], "AI PASS")
            req, start, done = events
            for bad in ([req, start], [req, dict(start, fresh_context=False), done],
                        [req, dict(start, readonly=False), done], [req, start, dict(done, status="failed")],
                        [req, start, dict(done, packet_sha256="a"*64)], [req, start, dict(done, snapshot_sha256="b"*64)],
                        [req, start, done, dict(done, verdict="BLOCKED")], [req, start, dict(done, agent_id="other")],
                        [req, start, dict(done, verdict="CHANGES REQUESTED")],
                        [req, {"type": "assistant", "message": {"content": [start, done]}}]):
                target.write_text("\n".join(json.dumps(e) for e in bad))
                self.assertIn("REVIEW_PENDING", finish(True))
            target.write_text("\n".join(json.dumps(e) for e in events))
            log.write_text("other")
            self.assertIn("REVIEW_PENDING", finish(True))
            log.write_text("ok")
            (self.root / "app.py").write_text("other")
            self.assertIn("REVIEW_PENDING", finish(True))
            self.assertFalse((self.path.parent / "task.md").exists())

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
        self.update("--stage", "review")
        export(self, "trace-1", "--task-file", self.path)
        self.update("--stage", "review", "--review-snapshot", digest, "--independence", "trace-1", "--verdict", "AI PASS")
        file.write_text("x=4\n")
        self.assertIn("STALE", self.update("--status", "done", fail=True))
        self.assertIn("STALE", hooks.handle(dict(cwd=self.root, hook_event_name="Stop"))["systemMessage"])
        self.update("--verdict", "STALE")
        state = record.parse(self.path.read_text())[0]
        self.assertEqual((state["repair_cycles"], state["owner_rework"]), (0, 1))
        digest = capture_snapshot([self.root], self.base).sha256
        self.update("--verdict", "PENDING")
        export(self, "trace-2", "--task-file", self.path)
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
