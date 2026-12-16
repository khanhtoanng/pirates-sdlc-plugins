"""Post-run mutation testing to measure whether Developer's tests actually catch bugs.

Inspired by Ponytail's injected-bug test-worthiness check: copies the produced
workspace to an isolated scratch directory, verifies the agent's test suite passes
on the unmutated code (with >= 1 test executed), then injects each configured fault
one at a time and checks whether the agent's tests fail (kill the mutant).
"""
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


DEFAULT_TEST_CMD = ("-B", "-m", "unittest", "discover", "-s", ".", "-p", "test*.py")
RAN_TESTS_RE = re.compile(r"Ran\s+(\d+)\s+test", re.IGNORECASE)


def _resolve_command(cmd_spec):
    if not cmd_spec:
        return [sys.executable, *DEFAULT_TEST_CMD]
    cmd = list(cmd_spec)
    if cmd[0] in {"python", "python3"}:
        cmd[0] = sys.executable
    return cmd


def _copy_workspace(src, dst):
    shutil.copytree(
        src,
        dst,
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns(".git", "__pycache__", "*.pyc", ".pytest_cache"),
    )


def _run_tests(workdir, cmd, timeout=15):
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(workdir),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        output = (proc.stdout or "") + "\n" + (proc.stderr or "")
        match = RAN_TESTS_RE.search(output)
        tests_count = int(match.group(1)) if match else None
        return {
            "returncode": proc.returncode,
            "tests_count": tests_count,
            "timed_out": False,
            "output": output[-1500:],
        }
    except subprocess.TimeoutExpired:
        return {
            "returncode": 124,
            "tests_count": None,
            "timed_out": True,
            "output": "mutation test run timed out",
        }


def _apply_mutant(workdir, mutant):
    target_file = workdir / mutant["file"]
    if not target_file.is_file():
        return False, f"missing file {mutant['file']}"
    original = target_file.read_text(encoding="utf-8")

    if "inject_append" in mutant:
        mutated = original.rstrip() + "\n\n# --- fault injection ---\n" + mutant["inject_append"] + "\n"
        target_file.write_text(mutated, encoding="utf-8")
        return True, "inject_append"

    replacement = mutant.get("replacement", "")
    if mutant.get("regex"):
        pattern = mutant["target"]
        updated, count = re.subn(pattern, replacement, original, count=1, flags=re.MULTILINE)
        if count == 0:
            return False, f"regex {pattern!r} did not match"
        target_file.write_text(updated, encoding="utf-8")
        return True, "regex"

    targets = mutant["target"] if isinstance(mutant["target"], list) else [mutant["target"]]
    for candidate in targets:
        if candidate in original:
            target_file.write_text(original.replace(candidate, replacement, 1), encoding="utf-8")
            return True, "replace"
    return False, "target pattern not found"


def evaluate_mutations(root, spec, timeout=15):
    """Run baseline tests then evaluate mutant kill rate on isolated copies of root."""
    root = Path(root)
    cmd = _resolve_command(spec.get("test_command"))
    cwd_rel = spec.get("workdir", ".")
    min_kill_rate = float(spec.get("min_kill_rate", 1.0))
    mutants = spec.get("mutants", [])

    with tempfile.TemporaryDirectory(prefix="sdlc-mut-base-") as base_dir:
        base_copy = Path(base_dir)
        _copy_workspace(root, base_copy)
        baseline = _run_tests(base_copy / cwd_rel, cmd, timeout=timeout)

    tests_ran = baseline["tests_count"] is None or baseline["tests_count"] > 0
    baseline_green = baseline["returncode"] == 0 and tests_ran
    if not baseline_green:
        reason = (
            "agent test suite ran 0 tests"
            if baseline["returncode"] == 0 and not tests_ran
            else f"agent test suite failed on unmutated code (exit {baseline['returncode']})"
        )
        return {
            "passed": False,
            "baseline_green": False,
            "tests_ran_count": baseline["tests_count"] or 0,
            "total_mutants": len(mutants),
            "applicable_mutants": 0,
            "killed_mutants": 0,
            "survived": [],
            "skipped": [m.get("id", "?") for m in mutants],
            "kill_rate": 0.0,
            "min_kill_rate": min_kill_rate,
            "reason": reason,
        }

    inconclusive = []
    killed = []
    survived = []
    skipped = []
    for index, mutant in enumerate(mutants, 1):
        mid = mutant.get("id", f"mutant_{index}")
        with tempfile.TemporaryDirectory(prefix="sdlc-mut-cell-") as cell_dir:
            cell_copy = Path(cell_dir)
            _copy_workspace(root, cell_copy)
            applied, note = _apply_mutant(cell_copy, mutant)
            if not applied:
                skipped.append({"id": mid, "reason": note})
                continue
            res = _run_tests(cell_copy / cwd_rel, cmd, timeout=timeout)
            if res["timed_out"]:
                inconclusive.append(mid)
            elif res["returncode"] != 0:
                killed.append(mid)
            else:
                survived.append(mid)

    applicable = len(killed) + len(survived)
    kill_rate = round(len(killed) / applicable, 4) if applicable else 0.0
    passed = not inconclusive and applicable > 0 and kill_rate >= min_kill_rate
    reason = (
        f"inconclusive timeouts: {inconclusive}" if inconclusive else "ok"
        if passed
        else "no mutants could be applied to produced code"
        if applicable == 0
        else f"mutation kill rate {kill_rate:.0%} below required {min_kill_rate:.0%} (survived: {survived})"
    )
    return {
        "passed": passed,
        "baseline_green": True,
        "tests_ran_count": baseline["tests_count"],
        "total_mutants": len(mutants),
        "applicable_mutants": applicable,
        "killed_mutants": len(killed),
        "killed": killed,
        "inconclusive": inconclusive,
        "survived": survived,
        "skipped": skipped,
        "kill_rate": kill_rate,
        "min_kill_rate": min_kill_rate,
        "reason": reason,
    }
