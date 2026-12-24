"""Capture dirty file identities without storing file contents."""
from pathlib import Path
import hashlib
import json
import re
import subprocess

from .snapshot import _git_out
from sensitive_paths import is_sensitive


def arguments(sub):
    parser = sub.add_parser("baseline-capture")
    parser.add_argument("--root", type=Path, action="append", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--failures", type=Path, action="append", default=[])


def dirty(root):
    status = _git_out(root, ["status", "--porcelain=v1", "-z", "--no-renames", "-uall",
                             "--", ".", ":(exclude).sdlc"])
    result = {}
    for entry in status.split("\0"):
        if not entry:
            continue
        name = entry[3:]
        path = root / name
        if is_sensitive(Path(name)) or path.is_symlink() or path.is_dir():
            continue
        content = hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None
        index = _git_out(root, ["--literal-pathspecs", "ls-files", "--stage", "--", name])
        result[name] = dict(sha256=content, index=index, status=entry[:2])
    return result


def failures(text):
    return sorted(set(re.findall(r"^(?:FAILED|ERROR) ([^\r\n]+?)(?: - .*)?$", text, re.M)
                      + re.findall(r"^(?:FAIL|ERROR): (.+)$", text, re.M)))


def capture(roots, output, logs):
    if logs and len(logs) != len(roots):
        raise ValueError("Supply one --failures log per root, in order")
    records = {}
    for i, root in enumerate(roots):
        root = root.resolve()
        try:
            head = _git_out(root, ["rev-parse", "--verify", "HEAD"]).strip()
        except subprocess.CalledProcessError:
            _git_out(root, ["symbolic-ref", "HEAD"])
            head = "UNBORN"
        records[str(root)] = dict(head=head, dirty=dirty(root),
                                  failures=failures(logs[i].read_text(encoding="utf8")) if logs else [])
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf8") as stream:
        json.dump(records, stream, indent=2)
    return output


def exclusions(root, head, baseline):
    record = json.loads(baseline.read_bytes()).get(str(root))
    if not isinstance(record, dict) or not isinstance(record.get("dirty"), dict):
        raise ValueError("BASELINE_ROOT: missing baseline for " + str(root))
    if record.get("head") != head:
        return set()
    return {name for name, value in dirty(root).items() if record["dirty"].get(name) == value}
