"""Public CLI behavior probes. All mutations happen in disposable project copies."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from host_fixture import CLI, export


def initialize(root):
    for args in (["init", "-q"], ["add", "."],
                 ["-c", "user.name=Fixture", "-c", "user.email=dev@example.org", "commit", "-qm", "base"]):
        subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


def run(root, *args, fail=None, cli=CLI):
    result = subprocess.run([sys.executable, "-B", cli, *args], cwd=root, text=True,
                            capture_output=True, timeout=60)
    if result.returncode != int(bool(fail)) or (fail and fail not in result.stderr):
        raise AssertionError(f"{args[0]} exited {result.returncode}: {result.stderr} {result.stdout}")
    return result.stdout.strip()


class BehaviorReplay(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def test_risk_escalation_replay(self):
        scripts = self.root / "scripts"
        shutil.copytree(CLI.parent, scripts, ignore=shutil.ignore_patterns("__pycache__"))
        route = scripts / "sdlclib/workflow.py"
        original = route.read_text()
        mutant = original.replace('if risk or mode == "extended"', 'if mode == "extended"')
        self.assertNotEqual(original, mutant, "refresh the risk mutation")
        args = ("next-action", "--task-type", "feature", "--mode", "quick",
                "--authority", "implement", "--edit-scope", ".")
        observed = []
        for code in (original, mutant, original):
            route.write_text(code)
            normal = json.loads(run(self.root, *args, cli=scripts / CLI.name))
            risky = json.loads(run(self.root, *args, "--risk", cli=scripts / CLI.name))
            self.assertEqual(normal["action"], "implement")
            observed.append(risky["action"])
        self.assertEqual(observed, ["initialize_extended", "implement", "initialize_extended"])

    def test_booking_and_standard_across_two_repos(self):
        service = self.root / "booking"
        client = self.root / "client"
        shutil.copytree(CLI.parents[1] / "templates/python-sqlite", service,
                        ignore=shutil.ignore_patterns("__pycache__"))
        client.mkdir()
        notes = client / "README.md"
        notes.write_text("Client")
        initialize(client)
        initialize(service)
        notes.write_text("User work in progress")
        scope = ("--edit-scope", client, "--edit-scope", service)
        task = Path(run(client, "task-init", "--task-id", "conflict", "--task-type", "feature", *scope))
        base = task.parent / "baseline.json"
        roots = ("--root", client, "--root", service)
        run(client, "baseline-capture", *roots, "--output", base)
        task.write_text(task.read_text().split("# Spec\n")[0] + """# Spec
## Outcome
One confirmed reservation per slot.
## Acceptance criteria
| ID | Behavior | Basis |
|---|---|---|
| AC-01 | Given a booked slot When another user books Then return conflict | SOURCE_BACKED |
## Scope
Client and booking
## Decisions
D1=A: conflict
D1=B: unavailable
# Plan
## Summary
Verify the client-visible conflict response.
## Implementation tasks
| AC | Operation |
|---|---|
| AC-01 | CREATE verify.py |
## Verification
| AC | Test |
|---|---|
| AC-01 | Run client and server duplicate checks |
# Implementation
## client
Command: python -B verify.py
Outcome: PASS
Evidence: evidence/implementation/client.log
## booking
Verification: evidence/implementation/quality/booking/results.json
""")
        update = ("task-update", "--task-file", task)
        resume = ("next-action", "--task-file", task)
        run(client, *update, "--baseline", base, "--open-decision", "yes", "--status", "awaiting_owner")
        self.assertEqual(json.loads(run(client, *resume))["action"], "await_owner")
        run(client, *update, "--approval", "approved", "--approval-ref", "approve r1, D1=A",
            "--open-decision", "no", "--stage", "implementation")
        self.assertEqual(json.loads(run(client, *resume))["action"], "request_edit_scope")
        self.assertEqual(json.loads(run(client, *resume, "--authority", "implement", *scope))["action"], "implement")
        (client / "verify.py").write_text("""import sys
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path.cwd().parent / 'booking'))
from booking import reserve
with tempfile.TemporaryDirectory() as tmp:
    db = str(Path(tmp) / 'test.db')
    assert reserve(db, 'nine', 'A') == 'confirmed'
    print(reserve(db, 'nine', 'B'))
""")
        folder = task.parent / "evidence/implementation"
        out = folder / "quality/booking"
        source = service / "booking.py"
        original = source.read_text()
        mutant = original.replace('else "conflict"', 'else "confirmed"')
        self.assertNotEqual(original, mutant)
        for version, bad in ((original, False), (mutant, True), (original, False)):
            source.write_text(version)
            run(service, "quality-run", "--output", out, fail="QUALITY_FAILED" if bad else None)
            report = json.loads((out / "results.json").read_bytes())
            failed = {r["command_id"] for r in report["results"] if r["exit_code"] != 0}
            self.assertEqual(failed, {"unit", "integration"} if bad else set())
            response = subprocess.check_output([sys.executable, "-B", "verify.py"], cwd=client, text=True)
            self.assertEqual(response.strip(), "confirmed" if bad else "conflict")
            (folder / "client.log").write_text(response)
            if bad:
                run(client, *update, "--stage", "review", fail="QUALITY_FAILED")
        run(client, *update, "--stage", "review")
        export(self, "booking-check", "--task-file", task)
        digest = run(client, "snapshot-capture", *roots, "--baseline", base)
        run(client, *update, "--verdict", "AI PASS", "--independence", "booking-check", "--review-snapshot", digest)
        run(client, *update, "--status", "done")
        self.assertEqual(json.loads(run(client, *resume))["action"], "complete")
        self.assertEqual(notes.read_text(), "User work in progress")
        source.write_text(mutant)
        result = json.loads(run(client, *resume))
        self.assertEqual(result["action"], "blocked")
        self.assertIn("QUALITY_STALE", result["reason"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
