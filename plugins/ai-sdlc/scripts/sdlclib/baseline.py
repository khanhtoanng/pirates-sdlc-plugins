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


def scoped_roots(home, scope):
    """Resolve only granted paths. Preserve their original edit boundaries separately."""
    roots = [home]
    for item in scope:
        selected = (home / item).resolve()
        parent = next((p for p in (selected, *selected.parents) if p.is_dir()), None)
        try:
            root = Path(_git_out(parent, ["rev-parse", "--show-toplevel"]).strip()).resolve()
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError(f"BASELINE_ROOT: cannot identify repository for {selected}") from exc
        if not selected.is_relative_to(root):
            raise ValueError(f"BASELINE_ROOT: {selected} outside {root}")
        if root not in roots:
            roots.append(root)
    if len({r.name for r in roots}) != len(roots):
        raise ValueError("BASELINE_ROOT: ambiguous repository names")
    return roots


def verified_roots(home, scope, path, digest):
    raw = path.read_bytes()
    if not digest or hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("BASELINE_STALE: recover original baseline or start a fresh task")
    data = json.loads(raw)
    if not isinstance(data, dict) or not all(
            isinstance(v, dict) and isinstance(v.get("dirty"), dict) and v.get("head") for v in data.values()):
        raise ValueError("BASELINE_ROOT: malformed capture")
    roots = scoped_roots(home, scope)
    expected = set(map(str, roots))
    if expected != set(data):
        raise ValueError(f"BASELINE_ROOT: missing {sorted(expected-set(data))}, extra {sorted(set(data)-expected)}")
    return roots
