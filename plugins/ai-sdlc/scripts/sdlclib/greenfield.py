from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re

from sensitive_paths import is_sensitive as is_sensitive_path

from .contracts import LintViolation, _safe_inside_root, _validate_task_id
from .lint import _table

QUALITY_REPORT = "evidence/implementation/quality/results.json"
SCAFFOLD_MANIFEST = "evidence/plan/scaffold.json"
TEMPLATE = "python-sqlite"
TEMPLATE_DIR = Path(__file__).resolve().parents[2] / "templates" / TEMPLATE
TEMPLATE_PATHS = (".gitignore", ".ai-sdlc/quality.json", ".github/workflows/quality.yml", "booking.py", "checks.py")


def template_manifest() -> dict:
    """Print a reviewable, closed set of copies. Never execute template instructions."""
    return {"template": TEMPLATE, "files": {
        name: hashlib.sha256((TEMPLATE_DIR / name).read_bytes()).hexdigest() for name in TEMPLATE_PATHS
    }}


def _scaffold_files(task_dir: Path, pins: dict[str, str]) -> dict[str, tuple[str | None, str | None]]:
    """An optional Plan attachment lists new paths and exact copies. Never execute its contents."""
    try:
        entries = json.loads((task_dir / SCAFFOLD_MANIFEST).read_text(encoding="utf-8"))
        template = isinstance(entries, dict)
        if template:
            if entries != template_manifest():
                raise ValueError("Unknown or changed template. Review and pin the new manifest")
            digests = entries["files"]
            entries = [{"path": name} for name in TEMPLATE_PATHS]
        if not isinstance(entries, list) or not entries:
            raise ValueError("Expected a nonempty array")
        plan = (task_dir / "03-plan.md").read_text(encoding="utf-8")
        tasks = "\n".join("|".join(row) for row in _table(plan, "Implementation tasks")[1:])
        files = {}
        targets = set()
        for entry in entries:
            if not isinstance(entry, dict) or set(entry) not in ({"path"}, {"path", "from"}):
                raise ValueError("Each entry needs path and optionally from")
            dest = entry["path"]
            for name in entry.values():
                if (not isinstance(name, str) or not name or name.strip() != name
                        or any(c in name for c in "\\:\r\n\x00") or Path(name).is_absolute()
                        or Path(name).as_posix() != name or not Path(name).parts
                        or any(p.lower() in {"..", ".git", ".sdlc"} for p in Path(name).parts)
                        or is_sensitive_path(Path(name))):
                    raise ValueError(f"Invalid relative path {name!r}")
            folded = dest.casefold()
            if any(folded == p or folded.startswith(p + "/") or p.startswith(folded + "/") for p in targets):
                raise ValueError(f"Overlapping target {dest}")
            targets.add(folded)
            if not re.search(r"\bCREATE[ \t]+`?" + re.escape(dest) + r"`?(?=[ \t]*[,;|]|$)", tasks, re.M):
                raise ValueError(f"Missing CREATE {dest} in the Plan task table")
            source = f"template/{dest}" if template else None
            if "from" in entry:
                source = "evidence/plan/" + entry["from"]
                if source == SCAFFOLD_MANIFEST or source not in pins:
                    raise ValueError(f"Missing Plan attachment {source}")
            files[dest] = (source, digests[dest] if template else pins.get(source))
        return files
    except (OSError, ValueError) as exc:
        raise ValueError(LintViolation("SCAFFOLD_INVALID", str(exc),
                                       "Correct evidence/plan/scaffold.json and the Plan together").format()) from exc


def _inspect_scaffold(root: Path, task_dir: Path, pins: dict[str, str], verify: bool) -> list[dict]:
    files = _scaffold_files(task_dir, pins)
    report = []
    for dest, (source, expected) in files.items():
        path = root / dest
        for parent in Path(dest).parents:
            folder = root / parent
            if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
                raise ValueError(f"ERROR [SCAFFOLD_COLLISION]: {dest}. Fix: Choose a real directory in the approved root.")
        if path.is_symlink() or (path.exists() and (not verify or not path.is_file())):
            raise ValueError(f"ERROR [SCAFFOLD_COLLISION]: {dest}. Fix: Preserve existing work and revise the Plan.")
        item = {"path": dest, "from": source, "expected_sha256": expected}
        if verify:
            if not path.is_file():
                raise ValueError(f"ERROR [SCAFFOLD_MISSING]: {dest}. Fix: Complete the planned file before handoff.")
            item["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
            if source and item["sha256"] != expected:
                raise ValueError(f"ERROR [SCAFFOLD_MISMATCH]: {dest}. Fix: Reconcile with the approved {source}.")
        report.append(item)
    return report


def check_scaffold(root: Path, task_id: str, verify: bool = False, *, edit_root: Path | None = None) -> dict:
    from .state import validate_state_dir
    _validate_task_id(task_id)
    root = root.resolve()
    task_dir = _safe_inside_root(root, Path(".sdlc/changes") / task_id)
    if any(p.is_symlink() for p in (root / ".sdlc", task_dir.parent, task_dir / "state.json")):
        raise ValueError("ERROR [SCAFFOLD_GATE]: Linked task record. Fix: Use the original task home.")
    violations = validate_state_dir(task_dir)
    if violations:
        raise ValueError(violations[0].format())
    state = json.loads((task_dir / "state.json").read_text(encoding="utf-8"))
    plan = state["stages"].get("plan", {})
    pins = plan.get("files_sha256", {})
    implementing = state["current_stage"] == "implementation" and state["status"] == "in_progress"
    before = state["current_stage"] == "plan" and state["status"] == "approved"
    if (state.get("task_id") != task_id or state.get("greenfield") is not True
            or plan.get("status") != "approved" or SCAFFOLD_MANIFEST not in pins
            or not (implementing or (before and not verify))):
        raise ValueError("ERROR [SCAFFOLD_GATE]: Wrong task or stage. Fix: Preview an approved greenfield "
                         "scaffold Plan and verify during Implementation.")
    report = _inspect_scaffold(root, task_dir, pins, verify)
    mode = "verify" if verify else "preview"
    if edit_root is not None:
        saved = state.get("edit_scope", [])
        if (verify or not implementing or edit_root.resolve() != root
                or (saved and root.name not in saved and str(root) not in saved)
                or not all(row["from"] == "template/" + row["path"] for row in report)):
            raise ValueError("SCAFFOLD_GATE: require Implementation, approved template and current root grant")
        for row in report:
            path = root / row["path"]
            data = (TEMPLATE_DIR / row["path"]).read_bytes()
            if hashlib.sha256(data).hexdigest() != row["expected_sha256"]:
                raise ValueError("SCAFFOLD_MISMATCH: template changed during apply")
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                stream.write(data)
        report = _inspect_scaffold(root, task_dir, pins, verify=True)
        mode = "apply"
    return {"task_id": task_id, "plan_revision": plan["revision"], "mode": mode, "files": report}
