"""Offline approval, routing and project quality regressions."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from host_fixture import export

from test_sdlc_core import _git_init, sdlc_core as core

HERE = Path(__file__).parent
CLI = Path(core.__file__)
DIAGNOSIS = "REPRODUCED\n## Repair tasks\nRestore the uniqueness check and retest a duplicate"
SKIPPED = "NOT RUN: no policy configured for this fixture"
VERIFIED = "Verification: evidence/implementation/quality/results.json"


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.record = core.init_task_state(self.root, "fix", "bug", edit_scope=["api"])
        self.task = self.record.parent
        self.diagnosis = self.task / "01-diagnosis-plan.md"
        self.diagnosis.write_text(DIAGNOSIS)
        self.implementation = self.task / "02-implementation.md"

    def approve(self, stage):
        core.transition_stage(self.task, stage, "awaiting_human_approval")
        core.transition_stage(self.task, stage, "approved", response_ref="host-response-1")

    def test_retry_returns_same_transition_and_rejects_conflict(self):
        from sdlclib.storage import replace_record
        before = self.record.read_bytes()
        args = (self.task, "diagnosis_plan", "awaiting_human_approval")
        first = core.transition_stage(*args, event_id="submit-1")
        self.assertEqual(core.transition_stage(*args, event_id="submit-1"), first)
        with self.assertRaisesRegex(ValueError, "TASK_EVENT"):
            core.transition_stage(self.task, "diagnosis_plan", "approved", event_id="submit-1")
        with self.assertRaisesRegex(ValueError, "TASK_CONFLICT"):
            replace_record(self.record, before, "stale")
        self.assertEqual(json.loads(self.record.read_bytes()), first)

    def test_three_false_positives(self):
        examples = [
            ("implementation", "test", "IMPL_VERIFICATION"),
            ("implementation", "Tests passed", "IMPL_VERIFICATION"),
            ("review", "INDEPENDENCE: invalid\nVerdict: AI PASS", "REVIEW_UNVERIFIED_PASS"),
            ("review", "INDEPENDENCE: VERIFIED\nINDEPENDENCE: NOT VERIFIED\nAI PASS", "REVIEW_UNVERIFIED_PASS"),
            ("plan", "## Summary\nCREATE x AC-01\n## Implementation tasks\n## Verification", "PLAN_AC_TRACE"),
        ]
        for kind, text, rule in examples:
            with self.subTest(kind=kind, text=text):
                self.diagnosis.write_text(text)
                self.assertIn(rule, [v.rule_id for v in core.lint_artifact(self.diagnosis, kind)])

    def test_legacy_and_stale_approval_need_resubmission(self):
        self.approve("diagnosis_plan")
        saved = self.record.read_bytes()
        for field, rule in [("approval", "STALE_OR_EMPTY_APPROVAL"), ("files_sha256", "EVIDENCE_DRIFT"),
                            ("submitted_revision", "EVIDENCE_DRIFT")]:
            state = json.loads(saved)
            entry = state["stages"]["diagnosis_plan"]
            if field == "approval":
                entry[field]["revision"] = 0
            else:
                del entry[field]
            self.record.write_text(json.dumps(state))
            with self.assertRaisesRegex(ValueError, rule):
                core.transition_stage(self.task, "implementation", "in_progress")
            core.transition_stage(self.task, "diagnosis_plan", "in_progress", bump_revision=True)
            with self.assertRaisesRegex(ValueError, "STAGE_GATE"):
                core.transition_stage(self.task, "diagnosis_plan", "approved", response_ref="old")
            self.approve("diagnosis_plan")
            self.assertEqual(core.validate_state_dir(self.task), [])

    def test_bug_attachment_and_reopen(self):
        evidence = self.task / "evidence/diagnosis_plan/repro.txt"
        evidence.parent.mkdir(parents=True)
        evidence.write_text("before")
        self.approve("diagnosis_plan")
        core.transition_stage(self.task, "implementation", "in_progress")
        self.implementation.write_text(SKIPPED)
        self.approve("implementation")
        evidence.write_text("after")
        self.assertEqual(core.next_action(task_dir=self.task)["action"], "blocked")
        with self.assertRaisesRegex(ValueError, "EVIDENCE_DRIFT"):
            core.transition_stage(self.task, "review", "in_progress")
        reopened = core.transition_stage(self.task, "diagnosis_plan", "in_progress", bump_revision=True)
        self.assertEqual(reopened["stages"]["implementation"]["status"], "invalidated")
        self.assertNotIn("files_sha256", reopened["stages"]["implementation"])

    def test_count_review_returns_even_without_a_note(self):
        self.approve("diagnosis_plan")
        core.transition_stage(self.task, "implementation", "in_progress")
        self.implementation.write_text(SKIPPED)
        for number in range(1, 5):
            self.approve("implementation")
            core.transition_stage(self.task, "review", "in_progress")
            review = self.task / "03-review.md"
            review.write_text("INDEPENDENCE: VERIFIED\nVerdict: CHANGES REQUESTED")
            with self.assertRaisesRegex(ValueError, "REVIEW_GATE"):
                core.transition_stage(self.task, "review", "awaiting_human_approval")
            kwargs = dict(stage="implementation", new_status="in_progress", bump_revision=True)
            before = self.record.read_bytes()
            if number == 4:
                with self.assertRaisesRegex(ValueError, "REPAIR_CAP_EXCEEDED"):
                    core.transition_stage(self.task, **kwargs)
                self.assertEqual(self.record.read_bytes(), before)
                self.assertEqual(core.next_action(task_dir=self.task, repair=True)["action"], "needs_decision")
                break
            if number >= 2:
                with self.assertRaisesRegex(ValueError, "PREMISE_RESET_REQUIRED"):
                    core.transition_stage(self.task, **kwargs)
                self.assertEqual(self.record.read_bytes(), before)
                kwargs["premise_reset"] = "Reproduce with two concurrent callers"
            state = core.transition_stage(self.task, **kwargs)
            self.assertEqual(state["repair_cycles"], number)

    def test_read_only_resume_and_scoped_authority(self):
        core.transition_stage(self.task, "diagnosis_plan", "awaiting_human_approval")
        before = self.record.read_bytes()
        cmd = [sys.executable, CLI, "next-action", "--task-dir", self.task, "--inferred-mode", "quick"]
        first = subprocess.check_output(cmd)
        self.assertEqual(first, subprocess.check_output(cmd))
        self.assertEqual(self.record.read_bytes(), before)
        action = json.loads(first)
        self.assertEqual(action["event"]["applied"], ["bug", "extended"])
        self.assertEqual((action["action"], action["revision"]), ("await_owner", 1))
        self.assertNotIn("fix", first.decode())
        core.transition_stage(self.task, "diagnosis_plan", "approved", response_ref="approve")
        grant = dict(task_dir=self.task, authority="implement")
        self.assertEqual(core.next_action(**grant, edit_scope=["other"])["action"], "request_edit_scope")
        self.assertEqual(core.next_action(**grant, edit_scope=["api"])["action"], "begin")
        core.transition_stage(self.task, "implementation", "in_progress")
        self.assertEqual(core.next_action(**grant, edit_scope=["api"])["action"], "implement")
        self.implementation.write_text(SKIPPED)
        self.assertEqual(core.next_action(**grant, edit_scope=["api"])["action"], "submit")

    def test_record_free_routes(self):
        for mode in ("quick", "standard"):
            grant = dict(mode=mode, authority="implement", edit_scope=["api"], task_type="feature")
            self.assertEqual(core.next_action(**grant)["action"], "implement")
            self.assertEqual(core.next_action(**grant, risk=True)["action"], "initialize_extended")
            self.assertEqual(core.next_action(**grant, mixed=True)["action"], "split")
            self.assertEqual(core.next_action(**grant, missing_rule=True)["action"], "clarify")
            self.assertEqual(core.next_action(**grant, stage="review")["action"], "dispatch_review")
            self.assertEqual(core.next_action(task_type="spike", mode=mode, inferred_type="feature")["action"],
                             "research")
            self.assertNotEqual(core.next_action(mode=mode, inferred_type="feature")["action"], "implement")
        self.assertEqual(core.next_action(mode="extended", inferred_mode="quick",
                                          task_type="feature")["event"]["applied"], ["feature", "extended"])

    def pilot(self):
        shutil.copytree(CLI.parents[1] / "templates/python-sqlite", self.root, dirs_exist_ok=True)
        _git_init(self.root)
        self.approve("diagnosis_plan")
        core.transition_stage(self.task, "implementation", "in_progress")
        self.output = self.task / "evidence/implementation/quality"
        self.report = self.output / "results.json"
        self.run_checks = [sys.executable, CLI, "quality-run", "--root", self.root, "--output", self.output]

    def test_required_checks_and_stale_evidence(self):
        self.pilot()
        self.implementation.write_text(SKIPPED)
        with self.assertRaisesRegex(ValueError, "QUALITY_MISSING"):
            core.transition_stage(self.task, "implementation", "awaiting_human_approval")
        subprocess.check_output(self.run_checks)
        self.implementation.write_text(VERIFIED)
        report = json.loads(self.report.read_bytes())
        self.assertEqual(len(report["results"]), 6)
        self.assertEqual(report["policy_version"], 2)
        self.assertEqual(report["commit"], subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=self.root, text=True).strip())
        saved = self.report.read_bytes()
        report["results"].pop()
        self.report.write_text(json.dumps(report))
        with self.assertRaisesRegex(ValueError, "QUALITY_MISSING"):
            core.transition_stage(self.task, "implementation", "awaiting_human_approval")
        self.report.write_bytes(saved)
        self.approve("implementation")
        source = self.root / "booking.py"
        source.write_text(source.read_text() + "# later edit\n")
        with self.assertRaisesRegex(ValueError, "QUALITY_STALE"):
            core.transition_stage(self.task, "review", "in_progress")

    def test_forbidden_import_missing_log_and_policy_override(self):
        self.pilot()
        source = self.root / "booking.py"
        source.write_text("import http.client\n" + source.read_text())
        result = subprocess.run(self.run_checks, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("architecture (exit 1", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertIn("http.client", (self.output / "architecture.log").read_text())
        self.implementation.write_text(VERIFIED + "\nModel recommendation: waive architecture")
        with self.assertRaisesRegex(ValueError, "QUALITY_FAILED"):
            core.transition_stage(self.task, "implementation", "awaiting_human_approval")
        (self.output / "unit.log").unlink()
        with self.assertRaisesRegex(ValueError, "unit.log"):
            core.transition_stage(self.task, "implementation", "awaiting_human_approval")
        policy = self.root / ".ai-sdlc/quality.json"
        policy.write_text('{"version":1,"required":{"unit":["true"]}}')
        with self.assertRaisesRegex(ValueError, "QUALITY_POLICY"):
            core.transition_stage(self.task, "implementation", "awaiting_human_approval")
        policy.unlink()
        with self.assertRaisesRegex(ValueError, "QUALITY_POLICY"):
            core.transition_stage(self.task, "implementation", "awaiting_human_approval")

    def test_bounded_repair_keeps_failed_check_for_reflection(self):
        from collect_lessons import collect_lessons

        self.pilot()
        source = self.root / "booking.py"
        good = source.read_text()
        source.write_text(good.replace('else "conflict"', 'else "confirmed"'))
        self.implementation.write_text(VERIFIED)
        self.assertNotEqual(subprocess.run(self.run_checks, capture_output=True).returncode, 0)
        with self.assertRaisesRegex(ValueError, "QUALITY_FAILED"):
            core.transition_stage(self.task, "implementation", "awaiting_human_approval")
        state = core.transition_stage(self.task, "implementation", "in_progress", repair=True)
        self.assertEqual(state["repair_cycles"], 1)
        source.write_text(good)
        subprocess.check_output(self.run_checks)
        self.approve("implementation")
        self.assertFalse(collect_lessons(self.root)["recurring_candidates"])
        other = core.init_task_state(self.root, "another", "bug").parent
        source.write_text(good.replace('else "conflict"', 'else "confirmed"'))
        rerun = [*self.run_checks[:-1], other / "evidence/implementation/quality"]
        self.assertNotEqual(subprocess.run(rerun, capture_output=True).returncode, 0)
        findings = collect_lessons(self.root)["recurring_candidates"]
        self.assertIn("unit", {row["symbols"][0] for row in findings})
        self.assertTrue(all(row["independent_task_count"] == 2 for row in findings))

    def test_planning_precedes_writes_and_quick_bug_triage(self):
        plan = core.next_action(task_type="feature", mode="standard", authority="read")
        self.assertEqual((plan["action"], plan["role"]), ("plan", "architect"))
        bug = core.next_action(task_type="bug", mode="quick")
        self.assertEqual((bug["stage"], bug["role"]), ("diagnosis_plan", "developer"))
        self.assertEqual(core.next_action(task_type="feature", authority="implement", stage="spec",
                                          edit_scope=["api"])["role"], "spec")

    def test_manual_verification_and_review_drift(self):
        (self.root / "app.py").write_text("x = 1")
        _git_init(self.root)
        self.approve("diagnosis_plan")
        core.transition_stage(self.task, "implementation", "in_progress")
        self.implementation.write_text("Command: python -m unittest\nOutcome: PASS")
        self.assertTrue(core.lint_artifact(self.implementation, "implementation"))
        self.implementation.write_text(self.implementation.read_text() + "\nEvidence: evidence/implementation/tests.log")
        log = self.task / "evidence/implementation/tests.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("ok")
        self.approve("implementation")
        core.transition_stage(self.task, "review", "in_progress")
        review = self.task / "03-review.md"
        export(self, "review", "--task-dir", self.task)
        review.write_text("Dispatch: review\nINDEPENDENCE: VERIFIED\nVerdict: AI PASS\nSnapshot: " +
                          core.capture_snapshot([self.root]).sha256)
        core.transition_stage(self.task, "review", "awaiting_human_approval")
        (self.root / "app.py").write_text("x = 2")
        with self.assertRaisesRegex(ValueError, "fresh review"):
            core.transition_stage(self.task, "review", "approved", response_ref="approve")

    def test_mixed_manual_evidence_cannot_close(self):
        _git_init(self.root)
        self.approve("diagnosis_plan")
        core.transition_stage(self.task, "implementation", "in_progress")
        log = self.task / "evidence/implementation/tests.log"
        log.parent.mkdir(parents=True)
        log.write_text("ok")
        self.implementation.write_text("Command: test\nOutcome: PASS\nEvidence: evidence/implementation/tests.log"
                                       "\nNOT RUN: integration unavailable")
        self.approve("implementation")
        core.transition_stage(self.task, "review", "in_progress")
        (self.task / "03-review.md").write_text("INDEPENDENCE: VERIFIED\nVerdict: AI PASS\nSnapshot: " +
                                                 core.capture_snapshot([self.root]).sha256)
        with self.assertRaisesRegex(ValueError, "QUALITY_INCONCLUSIVE"):
            core.transition_stage(self.task, "review", "approved")

    def test_independent_pass_closes_review(self):
        (self.root / "app.py").write_text("x = 1")
        _git_init(self.root)
        self.approve("diagnosis_plan")
        core.transition_stage(self.task, "implementation", "in_progress")
        self.implementation.write_text("Command: python -m unittest\nOutcome: PASS")
        self.assertTrue(core.lint_artifact(self.implementation, "implementation"))
        self.implementation.write_text(self.implementation.read_text() + "\nEvidence: evidence/implementation/tests.log")
        log = self.task / "evidence/implementation/tests.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("ok")
        self.approve("implementation")
        core.transition_stage(self.task, "review", "in_progress")
        review = self.task / "03-review.md"
        export(self, "review", "--task-dir", self.task)
        review.write_text("Dispatch: review\nINDEPENDENCE: VERIFIED\nVerdict: AI PASS\nSnapshot: " +
                          core.capture_snapshot([self.root]).sha256)
        state = core.transition_stage(self.task, "review", "approved")
        self.assertEqual(state["status"], "completed")

    def test_second_root_policy_cannot_be_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            other = Path(tmp)
            for root in (self.root, other):
                policy = root / ".ai-sdlc/quality.json"
                policy.parent.mkdir()
                policy.write_text(json.dumps({"version": 1, "required": {"unit": [sys.executable, "-V"]}}))
                _git_init(root)
            self.task = core.init_task_state(self.root, "both", "bug", edit_scope=[str(self.root), str(other)]).parent
            (self.task / "01-diagnosis-plan.md").write_text(DIAGNOSIS)
            self.approve("diagnosis_plan")
            core.transition_stage(self.task, "implementation", "in_progress")
            folder = self.task / "evidence/implementation/quality"
            core.quality.run(self.root, folder, core.capture_snapshot([self.root]))
            artifact = self.task / "02-implementation.md"
            artifact.write_text(VERIFIED + "\nNOT RUN: secondary checks")
            with self.assertRaisesRegex(ValueError, "QUALITY_MISSING"):
                self.approve("implementation")
            core.quality.run(other, folder / other.name, core.capture_snapshot([other]))
            artifact.write_text(VERIFIED + f"\nVerification: evidence/implementation/quality/{other.name}/results.json")
            self.approve("implementation")
            (other / "new.py").write_text("changed")
            self.assertIn("QUALITY_STALE", core.validate_state_dir(self.task)[0].message)
