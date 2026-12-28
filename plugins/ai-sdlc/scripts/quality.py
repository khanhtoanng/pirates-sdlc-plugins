"""Run the project's committed quality policy and verify its local evidence."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import time
import sys

POLICY = ".ai-sdlc/quality.json"
REPORT = "results.json"


def policy(root: Path, *, approved_sha: str | None = None, workspace: Path | None = None) -> dict | None:
    """Deletion, local overrides and uncommitted policies cannot relax a check."""
    if workspace:
        from sdlclib.workspace import commands
        return validate_policy(commands(root, workspace))
    path = root / POLICY
    tracked = subprocess.run(["git", "ls-tree", "HEAD", "--", POLICY], cwd=root,
                             capture_output=True, text=True)
    if not tracked.stdout and not path.exists():
        if tracked.returncode and (root / ".git").exists():
            # Unborn greenfield projects have no committed policy yet.
            head = subprocess.run(["git", "rev-parse", "--verify", "--quiet", "HEAD"],
                                  cwd=root, capture_output=True)
            if head.returncode != 1:
                raise ValueError("QUALITY_POLICY: cannot inspect HEAD")
        return None
    if path.is_symlink() or path.parent.is_symlink() or not path.is_file():
        raise ValueError(f"QUALITY_POLICY: expected a regular {POLICY}")
    bootstrap = (approved_sha and not tracked.stdout and
                 hashlib.sha256(path.read_bytes()).hexdigest() == approved_sha)
    if not bootstrap and (tracked.returncode or not tracked.stdout
            or subprocess.run(["git", "diff", "--quiet", "HEAD", "--", POLICY], cwd=root).returncode):
        raise ValueError(f"QUALITY_POLICY: restore the reviewed {POLICY} from HEAD")
    return validate_policy(json.loads(path.read_bytes()))


def validate_policy(data):
    if (not isinstance(data, dict) or set(data) != {"version", "required"}
            or type(data["version"]) is not int or data["version"] < 1
            or not isinstance(data["required"], dict) or not data["required"]):
        raise ValueError("QUALITY_POLICY: expected a positive version and required commands")
    for name, argv in data["required"].items():
        if (not re.fullmatch(r"[a-z][a-z0-9_-]*", name) or not isinstance(argv, list)
                or not argv or not all(isinstance(a, str) and a and "\0" not in a for a in argv)):
            raise ValueError(f"QUALITY_POLICY: invalid command {name}")
    return data


def identity(policy: dict, snapshot) -> dict:
    return {"commit": snapshot.roots[0].head, "snapshot_sha256": snapshot.sha256,
            "policy_version": policy["version"],
            "policy_sha256": hashlib.sha256(json.dumps(policy, sort_keys=True).encode()).hexdigest()}


def run(root: Path, folder: Path, snapshot, *, approved_sha: str | None = None, workspace: Path | None = None) -> dict:
    config = policy(root, approved_sha=approved_sha, workspace=workspace)
    if not config:
        raise ValueError(f"QUALITY_POLICY: no committed {POLICY}")
    if any(p.is_symlink() for p in (folder, *folder.parents)):
        raise ValueError("QUALITY_PATH: use a real output directory")
    folder.mkdir(parents=True, exist_ok=True)
    report = folder / REPORT
    # A cancelled rerun cannot leave a previous pass in place.
    report.unlink(missing_ok=True)
    results = []
    for name, argv in config["required"].items():
        log = folder / f"{name}.log"
        log.unlink(missing_ok=True)
        start = time.monotonic()
        with log.open("xb") as stream:
            try:
                command = [sys.executable, *argv[1:]] if sys.platform == "win32" and argv[0] == "python3" else argv
                code = subprocess.run(command, cwd=root, stdout=stream, stderr=subprocess.STDOUT,
                                      stdin=subprocess.DEVNULL, timeout=600).returncode
            except (OSError, subprocess.TimeoutExpired) as exc:
                stream.write(str(exc).encode())
                code = None
        results.append({"command_id": name, "exit_code": code, "result_ref": log.name,
                        "sha256": hashlib.sha256(log.read_bytes()).hexdigest(),
                        "duration_ms": round((time.monotonic() - start) * 1000)})
    record = {**identity(config, snapshot), "results": results}
    # Keep compact failures across retries so reflection can find recurring checks.
    for item in results:
        if item["exit_code"] != 0:
            finding = folder / f"failed-{item['command_id']}.json"
            finding.unlink(missing_ok=True)
            with finding.open("x", encoding="utf-8") as stream:
                json.dump({**identity(config, snapshot), **item}, stream, indent=2)
    with report.open("x", encoding="utf-8") as stream:
        json.dump(record, stream, indent=2)
    return record


def verify(root: Path, folder: Path, snapshot, *, config: dict | None = None) -> None:
    config = config or policy(root)
    if not config:
        raise ValueError(f"QUALITY_POLICY: no committed {POLICY}")
    report = folder / REPORT
    if report.is_symlink() or not report.is_file():
        raise ValueError(f"QUALITY_MISSING: run quality-run to produce {report}")
    record = json.loads(report.read_bytes())
    if not isinstance(record, dict) or any(record.get(k) != v for k, v in identity(config, snapshot).items()):
        raise ValueError("QUALITY_STALE: rerun checks on this revision and policy")
    results = record.get("results")
    if (not isinstance(results, list) or not all(isinstance(r, dict) for r in results)
            or [r.get("command_id") for r in results] != list(config["required"])):
        raise ValueError("QUALITY_MISSING: expected one result per required command")
    failed = []
    incomplete = []
    for item in results:
        name = item["command_id"]
        log = folder / f"{name}.log"
        if (type(item.get("exit_code")) is not int or item["exit_code"] != 0
                or item.get("result_ref") != log.name or log.is_symlink() or not log.is_file()
                or item.get("sha256") != hashlib.sha256(log.read_bytes()).hexdigest()):
            code = item.get("exit_code")
            errors = failed if type(code) is int and code else incomplete
            errors.append(f"{name} (exit {code}, {log.name})")
    if failed or incomplete:
        reason = "QUALITY_FAILED" if failed else "QUALITY_INCONCLUSIVE"
        raise ValueError(f"{reason}: {', '.join(failed + incomplete)} in {folder}")
