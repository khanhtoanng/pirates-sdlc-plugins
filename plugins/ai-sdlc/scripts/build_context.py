#!/usr/bin/env python3
"""Build a bounded, deterministic context packet from explicitly selected files."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import subprocess
import sys

SENSITIVE_PARTS = {
    ".env", ".aws", ".ssh", ".gnupg", "secrets", "secret", "credentials",
    "credential", "private", "certs",
}
SENSITIVE_SUFFIXES = {".pem", ".key", ".p12", ".pfx", ".keystore"}


def is_sensitive(path):
    parts = {part.lower() for part in path.parts}
    return (bool(parts & SENSITIVE_PARTS) or path.suffix.lower() in SENSITIVE_SUFFIXES
            or any(part.startswith(".env.") for part in parts))


def git_info(root, paths):
    try:
        revision = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            capture_output=True, text=True, check=True, timeout=5,
        ).stdout.strip()
        if not paths:
            return {"revision": revision, "selected_paths_dirty": False, "selected_paths_status": []}
        status = subprocess.run(
            ["git", "-C", str(root), "--literal-pathspecs", "status", "--short", "--no-renames", "--", *paths],
            capture_output=True, text=True, check=True, timeout=5,
        ).stdout.strip().splitlines()
        return {"revision": revision, "selected_paths_dirty": bool(status),
                "selected_paths_status": status}
    except (OSError, subprocess.SubprocessError):
        return {"revision": None, "selected_paths_dirty": None,
                "selected_paths_status": None}


def _imports(path, relative):
    """Resolve static Python imports without importing project code."""
    if path.suffix != ".py" or path.stat().st_size > 256_000:
        return set()
    try:
        tree = ast.parse(path.read_bytes())
    except (SyntaxError, ValueError, RecursionError):
        return set()
    modules = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(item.name for item in node.names)
        elif isinstance(node, ast.ImportFrom):
            prefix = list(relative.parts[:-node.level]) if node.level else []
            if node.module:
                prefix.append(node.module)
                modules.add(".".join(prefix))
            modules.update(".".join([*prefix, item.name]) for item in node.names)
    return modules


def discover(root, required, limit=120):
    """Rank optional Git files. Never expand the approved root or scan task records."""
    def names(*args):
        cmd = ["git", "-C", str(root), *args, "-z", "--", "."]
        return set(subprocess.check_output(cmd, text=True, timeout=10).split("\0")) - {""}

    tracked = names("ls-files", "--cached")
    new = names("ls-files", "--others", "--exclude-standard")
    staged = names("diff", "--relative", "--cached", "--name-only", "--no-renames")
    dirty = names("diff", "--relative", "--name-only", "--no-renames")
    changed = new | staged | dirty
    available, omitted = {}, {}
    for name in sorted(tracked | changed, key=lambda n: (n not in required, n not in changed, n)):
        rel = Path(name)
        path = root / rel
        if is_sensitive(rel) or ".sdlc" in rel.parts or ".git" in rel.parts:
            reason = "excluded"
        elif len(available) >= limit:
            reason = "index_limit"
        elif path.is_symlink() or path.resolve() != path:
            reason = "linked"
        else:
            available[name] = path
            continue
        omitted[reason] = omitted.get(reason, 0) + 1

    modules = {}
    for name in available:
        rel = Path(name)
        if rel.suffix == ".py":
            parts = rel.with_suffix("").parts
            modules[name] = ".".join(parts[:-1] if parts[-1] == "__init__" else parts)
    imports = {n: _imports(available[n], Path(n)) for n in modules if available[n].is_file()}
    seeds = (set(required) | changed) & available.keys()
    targets = {modules[n] for n in seeds if n in modules}
    dependencies = {dep for n in seeds for dep in imports.get(n, ())}
    stems = {Path(n).stem for n in seeds}
    index = []
    for name, path in available.items():
        tags = []
        if name in required:
            tags.append("required")
        if name in changed:
            if not path.exists():
                tags.append("deleted")
            else:
                tags.extend(tag for group, tag in ((new, "new"), (staged, "staged"), (dirty, "modified"))
                            if name in group)
        if imports.get(name, set()) & targets:
            tags.append("caller")
        if modules.get(name) in dependencies:
            tags.append("import")
        if path.stem.startswith("test_") or path.stem.endswith("_test"):
            if "caller" in tags or path.stem.removeprefix("test_").removesuffix("_test") in stems:
                tags.append("test")
        index.append({"path": name, "tags": tags})
    rank = ["required", "modified", "staged", "new", "caller", "test", "import"]
    index.sort(key=lambda row: (min((rank.index(t) for t in row["tags"] if t in rank),
                                   default=len(rank)), row["path"]))
    return {"index": index, "omitted": omitted}


def collect_context(root, paths, max_bytes=24000, *, require_complete=False, index_limit=0, expand=0):
    root = Path(root).resolve()
    if max_bytes < 1:
        raise ValueError("max_bytes must be positive")
    if not paths:
        raise ValueError("at least one explicit --path is required")

    if index_limit < 0 or expand < 0 or (expand and not index_limit):
        raise ValueError("expansion requires a positive index limit")
    required = list(dict.fromkeys(Path(p).as_posix() for p in paths))
    if any(Path(p).is_absolute() or ".." in Path(p).parts for p in required):
        raise ValueError("paths must stay inside the selected root")
    discovery = discover(root, required, index_limit) if index_limit else {}
    candidates = [row["path"] for row in discovery.get("index", [])
                  if row["tags"] and "deleted" not in row["tags"] and row["path"] not in required]
    files = []
    skipped = []
    remaining = max_bytes
    for raw_path in required + candidates[:expand]:
        relative = Path(raw_path)
        candidate = root / relative
        if candidate.is_symlink() or candidate.resolve() != candidate:
            skipped.append({"path": relative.as_posix(), "reason": "symlink"})
            continue
        if is_sensitive(relative) or ".git" in relative.parts:
            skipped.append({"path": relative.as_posix(), "reason": "sensitive_path"})
            continue
        if not candidate.is_file():
            skipped.append({"path": relative.as_posix(), "reason": "missing_or_not_file"})
            continue

        if not remaining:
            skipped.append({"path": raw_path, "reason": "budget"})
            continue
        data = candidate.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if b"\x00" in data:
            skipped.append({"path": relative.as_posix(), "reason": "binary"})
            continue
        try:
            decoded = data.decode("utf-8")
        except UnicodeDecodeError:
            skipped.append({"path": relative.as_posix(), "reason": "not_utf8"})
            continue

        included = data[:remaining]
        content = included.decode("utf-8", errors="ignore")
        truncated = len(included) < len(data)
        files.append({
            "path": relative.as_posix(),
            "sha256": digest,
            "bytes": len(data),
            "included_bytes": len(content.encode("utf-8")),
            "line_count": decoded.count("\n") + (1 if decoded else 0),
            "truncated": truncated,
            "content": content,
        })
        remaining -= len(content.encode("utf-8"))
        if truncated:
            skipped.append({"path": raw_path, "reason": "truncated", "omitted_bytes": len(data) - files[-1]["included_bytes"]})
    skipped.extend({"path": name, "reason": "on_demand"} for name in candidates[expand:])

    included_paths = [item["path"] for item in files]
    if require_complete:
        complete = {item["path"] for item in files if not item["truncated"]}
        missing = sorted(set(required) - complete)
        if missing:
            raise ValueError(f"incomplete context: {missing}. Check skipped paths or split the task.")
    return {
        "schema_version": 1,
        **discovery,
        "root_name": root.name,
        "source": git_info(root, included_paths),
        "max_content_bytes": max_bytes,
        "included_content_bytes": max_bytes - remaining,
        "files": files,
        "skipped": skipped,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--path", action="append", required=True,
                        help="explicit repository-relative file path; repeat as needed")
    parser.add_argument("--discover", action="store_true", help="index changed files and Python dependencies")
    parser.add_argument("--index-limit", type=int, default=120)
    parser.add_argument("--expand", type=int, default=0, help="include up to N related files after required inputs")
    parser.add_argument("--handoff", action="store_true", help="print a compact packet reference")
    parser.add_argument("--max-bytes", type=int, default=24000,
                        help="total UTF-8 file content budget (default: 24000)")
    parser.add_argument("--require-complete", action="store_true",
                        help="fail before writing if any requested file is absent, skipped or truncated")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        packet = collect_context(args.root, args.path, args.max_bytes, require_complete=args.require_complete,
                                 index_limit=args.index_limit if args.discover else 0, expand=args.expand)
        output = args.output.expanduser().resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(packet, indent=2, ensure_ascii=False) + "\n",
                          encoding="utf-8")
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))
    if args.handoff:
        print(json.dumps({"packet": str(output), "sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
                          "revision": packet["source"]["revision"], "paths": [f["path"] for f in packet["files"]],
                          "skipped": len(packet["skipped"]), "omitted": packet.get("omitted", {})}))
        return
    print(f"Wrote {output} ({packet['included_content_bytes']} content bytes, "
          f"{len(packet['files'])} files)")


if __name__ == "__main__":
    main()
