"""Offline checks for a first delivery with a fresh session at each stage."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import runpy
import sqlite3
import subprocess
import sys
import tempfile
from threading import Barrier
import unittest
from host_fixture import export

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/ai-sdlc/scripts"
sys.path.insert(0, str(SCRIPTS))
import sdlc_core as core  # noqa: E402

INTENT = "## Problem\nDouble booking\n## Outcome\nReserve one slot\n## Scope\nOne room"
SPEC = """## Outcome
A confirmed reservation
## Acceptance criteria
| ID | Behavior | Basis |
|---|---|---|
| **AC-01** | Given a free slot When booked Then it survives reload | OWNER_ACCEPTED |
| **AC-02** | Given concurrent requests When both submit Then one wins | SOURCE_BACKED |
## Scope
A single room
"""
PLAN = """## Summary
Single service and one local store
## Implementation tasks
| Task | Change | AC IDs |
|---|---|---|
| T1 | CREATE booking.py | AC-01, AC-02 |
## Verification
| AC ID | Test |
|---|---|
| AC-01 | Read after restart |
| AC-02 | Race two writes and count records |
## Risks and boundaries
AC-02 depends on atomic writes
"""


class GreenfieldTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.task = self.root / ".sdlc/changes/booking"

    def cli(self, *args, error=None):
        run = subprocess.run([sys.executable, SCRIPTS / "sdlc_core.py", *args],
                             capture_output=True, text=True)
        if error:
            self.assertNotEqual(run.returncode, 0)
            self.assertIn(error, run.stderr)
        else:
            self.assertEqual(run.returncode, 0, run.stderr)

    def start(self):
        self.cli("state-init", "--root", self.root, "--task-id", "booking",
                 "--task-type", "feature", "--greenfield")
        (self.task / "01-intent.md").write_text(INTENT)
        self.submit("intent")
        self.approve("intent")
        core.transition_stage(self.task, "spec", "in_progress")
        (self.task / "02-spec.md").write_text(SPEC)

    def submit(self, stage):
        return core.transition_stage(self.task, stage, "awaiting_human_approval")

    def approve(self, stage):
        self.cli("state-transition", "--task-dir", self.task, "--stage", stage,
                 "--status", "approved", "--response-ref", f"approve {stage} r1")

    def plan_scaffold(self, files=None):
        self.start()
        self.submit("spec")
        self.approve("spec")
        core.transition_stage(self.task, "plan", "in_progress")
        (self.task / "03-plan.md").write_text(PLAN.replace(
            "CREATE booking.py", "CREATE booking.py, CREATE contracts/api.json"))
        evidence = self.task / "evidence/plan"
        evidence.mkdir(parents=True)
        (evidence / "api.json").write_bytes(b'{"operation":"reserve"}')
        manifest = [{"path": "booking.py"}, {"path": "contracts/api.json", "from": "api.json"}]
        (evidence / "scaffold.json").write_text(json.dumps(manifest if files is None else files))
        return evidence

    def template_plan(self):
        self.start()
        self.submit("spec")
        self.approve("spec")
        core.transition_stage(self.task, "plan", "in_progress")
        manifest = core.template_manifest()
        path = self.task / core.SCAFFOLD_MANIFEST
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(manifest))
        operations = ", ".join(f"CREATE {name}" for name in manifest["files"])
        (self.task / "03-plan.md").write_text(PLAN.replace("CREATE booking.py", operations))
        return path

    def test_template_requires_exact_approved_manifest_and_current_grant(self):
        path = self.template_plan()
        original = path.read_bytes()
        manifest = json.loads(original)
        manifest["files"]["booking.py"] = "a" * 64
        path.write_text(json.dumps(manifest))
        with self.assertRaisesRegex(ValueError, "SCAFFOLD_INVALID"):
            self.submit("plan")
        path.write_bytes(original)
        self.submit("plan")
        args = ["scaffold-apply", "--root", self.root, "--task-id", "booking", "--edit-root"]
        self.cli(*args, self.root, error="SCAFFOLD_GATE")
        self.approve("plan")
        self.cli(*args, self.root, error="SCAFFOLD_GATE")
        self.assertEqual(len(core.check_scaffold(self.root, "booking")["files"]), 5)
        core.transition_stage(self.task, "implementation", "in_progress")
        self.cli(*args, self.task, error="SCAFFOLD_GATE")
        (self.root / "checks.py").write_text("user content")
        self.cli(*args, self.root, error="SCAFFOLD_COLLISION")
        self.assertFalse((self.root / ".gitignore").exists())
        self.assertEqual((self.root / "checks.py").read_text(), "user content")

    def test_generated_project_before_first_commit(self):
        self.template_plan()
        self.submit("plan")
        self.approve("plan")
        core.transition_stage(self.task, "implementation", "in_progress")
        subprocess.run(["git", "init", "-q", self.root], check=True)
        args = ["--root", self.root, "--task-id", "booking"]
        self.cli("scaffold-apply", *args, "--edit-root", self.root)
        self.cli("scaffold-check", *args, "--verify")
        self.cli("quality-run", *args)
        self.cli("quality-verify", *args)
        results = json.loads((self.task / core.QUALITY_REPORT).read_bytes())
        self.assertEqual(results["commit"], "UNBORN")
        self.assertEqual([r["command_id"] for r in results["results"]],
                         ["build", "format", "types", "architecture", "unit", "integration"])
        (self.task / "04-implementation.md").write_text(f"Verification: {core.QUALITY_REPORT}")
        policy = self.root / ".ai-sdlc/quality.json"
        original = policy.read_bytes()
        policy.write_text("{}")
        self.cli("quality-run", *args, error="SCAFFOLD_MISMATCH")
        policy.write_bytes(original)
        self.submit("implementation")
        self.approve("implementation")
        self.assertEqual(core.next_action(task_dir=self.task)["stage"], "review")
        with self.assertRaisesRegex(ValueError, "GREENFIELD_GATE"):
            core.transition_stage(self.task, "review", "approved", response_ref="skip")

    def test_booking_against_disk_and_fresh_process(self):
        evidence = self.plan_scaffold()
        (evidence / "api.json").write_bytes(b'{"outcomes":["confirmed","conflict"]}')
        self.submit("plan")
        self.approve("plan")
        preview = core.check_scaffold(self.root, "booking")
        self.assertEqual([f["path"] for f in preview["files"]], ["booking.py", "contracts/api.json"])
        core.transition_stage(self.task, "implementation", "in_progress")
        (self.task / "04-implementation.md").write_text("Storage tests pending")
        api = self.root / "contracts/api.json"
        api.parent.mkdir()
        api.write_bytes((evidence / "api.json").read_bytes())
        module = self.root / "booking.py"
        module.write_bytes((SCRIPTS.parent / "templates/python-sqlite/booking.py").read_bytes())
        self.assertEqual(core.check_scaffold(self.root, "booking", verify=True)["mode"], "verify")

        reserve = runpy.run_path(str(module))["reserve"]
        with tempfile.TemporaryDirectory() as work:
            database = Path(work) / "store.db"
            with closing(sqlite3.connect(database)) as db:
                db.execute("CREATE TABLE bookings(slot TEXT PRIMARY KEY, visitor TEXT NOT NULL)")
            start = Barrier(2, timeout=10)

            def submit(visitor):
                start.wait()
                return reserve(database, "nine", visitor), visitor

            with ThreadPoolExecutor(max_workers=2) as pool:
                results = dict(pool.map(submit, ["An", "Binh"]))
            self.assertCountEqual(results.keys(), json.loads(api.read_text())["outcomes"])
            with closing(sqlite3.connect(database)) as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM bookings").fetchone(), (1,))
            reload = subprocess.run([sys.executable, module, database, "nine"], check=True,
                                    capture_output=True, text=True)
            self.assertEqual(reload.stdout.strip(), results["confirmed"])

    def test_scaffold_preview_and_verify(self):
        evidence = self.plan_scaffold()
        self.submit("plan")
        self.cli("scaffold-check", "--root", self.root, "--task-id", "booking", error="SCAFFOLD_GATE")
        self.approve("plan")
        state = (self.task / "state.json").read_bytes()
        self.cli("scaffold-check", "--root", self.root, "--task-id", "booking")
        self.assertEqual(state, (self.task / "state.json").read_bytes())
        self.assertEqual(list(self.root.iterdir()), [self.root / ".sdlc"])
        self.cli("scaffold-check", "--root", self.root, "--task-id", "booking", "--verify",
                 error="SCAFFOLD_GATE")
        core.transition_stage(self.task, "implementation", "in_progress")
        (self.task / "04-implementation.md").write_text("NOT RUN: scaffold-only fixture")
        with self.assertRaisesRegex(ValueError, "SCAFFOLD_MISSING"):
            self.submit("implementation")
        (self.root / "booking.py").write_text("print('starter')")
        (self.root / "contracts").mkdir()
        api = self.root / "contracts/api.json"
        api.write_bytes((evidence / "api.json").read_bytes())
        self.cli("scaffold-check", "--root", self.root, "--task-id", "booking", "--verify")
        self.submit("implementation")
        api.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "SCAFFOLD_MISMATCH"):
            core.transition_stage(self.task, "implementation", "approved", response_ref="okay")

    def test_starter_collision_and_evidence_change(self):
        evidence = self.plan_scaffold()
        self.submit("plan")
        self.approve("plan")
        path = self.root / "booking.py"
        path.write_text("original user content")
        self.cli("scaffold-check", "--root", self.root, "--task-id", "booking", error="SCAFFOLD_COLLISION")
        self.assertEqual(path.read_text(), "original user content")
        (evidence / "api.json").write_text("edited")
        self.cli("scaffold-check", "--root", self.root, "--task-id", "booking", error="EVIDENCE_DRIFT")

    def test_invalid_manifest(self):
        evidence = self.plan_scaffold()
        for invalid in ([], {}, [{"path":"../escape"}], [{"path":".git/config"}],
                        [{"path":".sdlc/state.json"}], [{"path":".env.local"}],
                        [{"path":"booking.py","run":"install"}], [{"path":"unplanned.py"}],
                        [{"path":"booking.py","from":"missing"}], [{"path":"booking.py","from":"../outside"}],
                        [{"path":"booking.py"}, {"path":"booking.py"}]):
            with self.subTest(invalid=invalid):
                (evidence / "scaffold.json").write_text(json.dumps(invalid))
                with self.assertRaisesRegex(ValueError, "SCAFFOLD_INVALID"):
                    self.submit("plan")

    def test_scaffold_refuses_directory_symlink(self):
        self.plan_scaffold()
        self.submit("plan")
        self.approve("plan")
        try:
            (self.root / "contracts").symlink_to(self.task, target_is_directory=True)
        except OSError:
            self.skipTest("Symlinks unavailable")
        self.cli("scaffold-check", "--root", self.root, "--task-id", "booking", error="SCAFFOLD_COLLISION")

    def test_review_requires_explicit_independent_pass(self):
        self.start()
        self.submit("spec")
        self.approve("spec")
        for stage, text in (("plan", PLAN), ("implementation", "NOT RUN: no checks configured for this fixture")):
            core.transition_stage(self.task, stage, "in_progress")
            (self.task / dict(core.STAGE_ARTIFACTS["feature"])[stage]).write_text(text)
            if stage == "review":
                export(self, "greenfield", "--task-dir", self.task)
            self.submit(stage)
            self.approve(stage)
        core.transition_stage(self.task, "review", "in_progress")
        for review in ("INDEPENDENCE: VERIFIED\nBLOCKED", "Independence unknown\nAI PASS",
                       "INDEPENDENCE: VERIFIED\nCHANGES REQUESTED\nPrevious AI PASS withdrawn"):
            (self.task / "05-review.md").write_text(review)
            with self.assertRaisesRegex(ValueError, "REVIEW_GATE"):
                self.submit("review")

    def test_booking_resume_and_reopen(self):
        self.start()
        gui = self.task / "evidence/spec/mobile.html"
        gui.parent.mkdir(parents=True)
        gui.write_text("<button>Book</button>")
        self.submit("spec")
        self.approve("spec")
        core.transition_stage(self.task, "plan", "in_progress")
        (self.task / "03-plan.md").write_text(PLAN)
        contract = self.task / "evidence/plan/api.yaml"
        contract.parent.mkdir()
        contract.write_text("operationId: book")
        self.submit("plan")
        self.approve("plan")
        self.cli("state-validate", "--task-dir", self.task)
        contract.write_text("operationId: reserve")
        self.cli("state-validate", "--task-dir", self.task, error="EVIDENCE_DRIFT")
        with self.assertRaisesRegex(ValueError, "EVIDENCE_DRIFT"):
            core.transition_stage(self.task, "implementation", "in_progress")
        contract.write_text("operationId: book")
        core.transition_stage(self.task, "implementation", "in_progress")
        gui.unlink()
        with self.assertRaisesRegex(ValueError, "EVIDENCE_DRIFT"):
            self.submit("implementation")
        state = core.transition_stage(self.task, "spec", "in_progress", bump_revision=True)
        self.assertEqual(state["stages"]["spec"]["revision"], 2)
        for name in ("plan", "implementation"):
            self.assertEqual(state["stages"][name]["status"], "invalidated")
            self.assertIsNone(state["stages"][name]["approval"])
        self.assertEqual(core.validate_state_dir(self.task), [])

    def test_complete_headless_feature(self):
        subprocess.run(["git", "init", "-q", self.root], check=True)
        self.start()
        self.submit("spec")
        self.approve("spec")
        log = self.task / "evidence/implementation/tests.log"
        log.parent.mkdir(parents=True)
        log.write_text("ok")
        for stage, text in (("plan", PLAN), ("implementation", "Command: python -m unittest\nOutcome: PASS\nEvidence: evidence/implementation/tests.log"),
                            ("review", "Dispatch: greenfield\nINDEPENDENCE: VERIFIED\nVerdict: AI PASS\nSnapshot: " +
                             core.capture_snapshot([self.root]).sha256)):
            core.transition_stage(self.task, stage, "in_progress")
            (self.task / dict(core.STAGE_ARTIFACTS["feature"])[stage]).write_text(text)
            if stage == "review":
                export(self, "greenfield", "--task-dir", self.task)
            self.submit(stage)
            self.approve(stage)
        self.cli("state-validate", "--task-dir", self.task)
        state = json.loads((self.task / "state.json").read_text())
        self.assertEqual(state["status"], "completed")
        (self.task / "05-review.md").write_text("edited")
        self.cli("state-validate", "--task-dir", self.task, error="EVIDENCE_DRIFT")

    def test_no_silent_reseal_or_direct_approval(self):
        self.start()
        with self.assertRaisesRegex(ValueError, "GREENFIELD_GATE"):
            core.transition_stage(self.task, "spec", "approved", response_ref="yes")
        self.submit("spec")
        path = self.task / "02-spec.md"
        path.write_text(SPEC + "\nChanged\n")
        before = (self.task / "state.json").read_bytes()
        for status in ("approved", "awaiting_human_approval", "in_progress"):
            with self.assertRaisesRegex(ValueError, "EVIDENCE_DRIFT"):
                core.transition_stage(self.task, "spec", status, response_ref="yes")
        self.assertEqual((self.task / "state.json").read_bytes(), before)
        path.write_text(SPEC)
        extra = self.task / "evidence/spec/new.md"
        extra.parent.mkdir(parents=True)
        extra.write_text("unseen")
        self.cli("state-validate", "--task-dir", self.task, error="EVIDENCE_DRIFT")

    def test_invalidated_plan_gets_a_distinct_revision(self):
        self.start()
        self.submit("spec")
        self.approve("spec")
        core.transition_stage(self.task, "plan", "in_progress")
        (self.task / "03-plan.md").write_text(PLAN)
        self.submit("plan")
        core.transition_stage(self.task, "spec", "in_progress", bump_revision=True)
        self.submit("spec")
        core.transition_stage(self.task, "spec", "approved", response_ref="approve spec r2")
        state = core.transition_stage(self.task, "plan", "in_progress")
        self.assertEqual(state["stages"]["plan"]["revision"], 2)
        self.assertNotIn("files_sha256", state["stages"]["plan"])

    def test_unresolved_and_missing_coverage(self):
        self.start()
        spec = self.task / "02-spec.md"
        spec.write_text(SPEC.replace("OWNER_ACCEPTED", "PROPOSED"))
        with self.assertRaisesRegex(ValueError, "AC_UNRESOLVED"):
            self.submit("spec")
        spec.write_text(SPEC)
        self.submit("spec")
        self.approve("spec")
        core.transition_stage(self.task, "plan", "in_progress")
        for wrong in (PLAN.replace("AC-01, AC-02", "AC-01"),
                      PLAN.replace("AC-02 | Race", "AC-03 | Race"),
                      PLAN.replace("AC-01 | Read", "AC-01, AC-99 | Read")):
            (self.task / "03-plan.md").write_text(wrong)
            with self.assertRaisesRegex(ValueError, "AC_COVERAGE"):
                self.submit("plan")

    def test_rejects_other_routes_and_sensitive_evidence(self):
        for task_type, mode in (("bug", "extended"), ("feature", "quick")):
            self.cli("state-init", "--root", self.root, "--task-id", "booking",
                     "--task-type", task_type, "--mode", mode, "--greenfield",
                     error="GREENFIELD_ROUTE")
        self.start()
        bad = self.task / "evidence/spec/.env"
        bad.parent.mkdir(parents=True)
        bad.write_text("ignored")
        with self.assertRaisesRegex(ValueError, "INVALID_EVIDENCE"):
            self.submit("spec")

    def test_symlinked_evidence_directory(self):
        self.start()
        (self.task / "evidence").mkdir()
        try:
            (self.task / "evidence/spec").symlink_to(self.root, target_is_directory=True)
        except OSError:
            self.skipTest("Symlinks unavailable")
        with self.assertRaisesRegex(ValueError, "INVALID_EVIDENCE"):
            self.submit("spec")


class FirstReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def git(self, *args):
        subprocess.run(["git", "-C", self.root, *args], check=True, capture_output=True)

    def test_unborn_to_first_commit_and_detached(self):
        self.git("init", "-q", "-b", "pilot")
        f = self.root / "app.py"
        f.write_text("staged")
        self.git("add", "app.py")
        f.write_text("unstaged")
        (self.root / "tests.py").write_text("test")
        (self.root / ".env").write_text("omit")
        (self.root / ".sdlc").mkdir()
        (self.root / ".sdlc/note").write_text("omit")
        packet = core.capture_snapshot([self.root])
        snap = packet.roots[0]
        self.assertEqual((snap.branch, snap.head), ("pilot", "UNBORN"))
        self.assertIn("+staged", snap.staged_diff)
        self.assertIn("+unstaged", snap.unstaged_diff)
        self.assertEqual([x["path"] for x in snap.untracked_files], ["tests.py"])
        self.assertFalse(core.verify_snapshot([self.root], packet.sha256))
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", "first")
        self.assertTrue(core.verify_snapshot([self.root], packet.sha256))
        self.git("checkout", "--detach", "-q")
        self.assertEqual(core.capture_snapshot([self.root]).roots[0].branch, "HEAD")

    def test_changed_untracked_unicode_filename(self):
        self.git("init", "-q", "-b", "pilot")
        path = self.root / "đặt chỗ.txt"
        path.write_bytes(b"before")
        snapshot = core.capture_snapshot([self.root])
        path.write_bytes(b"after")
        self.assertTrue(core.verify_snapshot([self.root], snapshot.sha256))

    def test_sensitive_staged_files_block_review_packet(self):
        self.git("init", "-q", "-b", "pilot")
        (self.root / ".env.local").write_text("omit")
        self.git("add", "-f", ".env.local")
        with self.assertRaisesRegex(ValueError, "SENSITIVE_DIFF"):
            core.capture_snapshot([self.root])

    def test_non_repo_and_invalid_head(self):
        with self.assertRaisesRegex(ValueError, "GIT_SNAPSHOT_FAILED"):
            core.capture_snapshot([self.root])
        self.git("init", "-q", "-b", "pilot")
        (self.root / ".git/refs/heads/pilot").write_text("f" * 40 + "\n")
        with self.assertRaisesRegex(ValueError, "GIT_SNAPSHOT_FAILED"):
            core.capture_snapshot([self.root])
