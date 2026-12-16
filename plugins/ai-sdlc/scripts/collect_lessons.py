#!/usr/bin/env python3
"""Deterministically aggregate recurring review and verification lessons from local .sdlc/changes records."""
import argparse
import json
from pathlib import Path
import re
import sys

SENSITIVE_PARTS = {
    ".env", ".aws", ".ssh", ".gnupg", "secrets", "secret", "credentials",
    "credential", "private", "certs",
}
SENSITIVE_SUFFIXES = {".pem", ".key", ".p12", ".pfx", ".keystore"}

SEVERITY_RE = re.compile(
    r"(?:\*\*|##+\s*)(Critical|High|Medium|Low)(?:\*\*)?[:\s—–-]*([^\n]+)",
    re.IGNORECASE,
)
CODE_TOKEN_RE = re.compile(r"`([A-Za-z_][A-Za-z0-9_./:-]{2,60})`")
STOP_TOKENS = {
    "true", "false", "none", "null", "ai_pass", "changes_requested", "blocked",
    "ready", "ready_for_review", "needs_decision", "not_verified", "not_run",
    "verified_fix", "unverified", "partial",
}


def is_sensitive(path):
    parts = {part.lower() for part in path.parts}
    return (bool(parts & SENSITIVE_PARTS) or path.suffix.lower() in SENSITIVE_SUFFIXES
            or any(part.startswith(".env.") for part in parts))


def _resolve_inside_root(root, rel_path):
    root = Path(root).resolve()
    rel = Path(rel_path)
    if rel.is_absolute() or ".." in rel.parts:
        raise ValueError(f"path must stay inside selected root: {rel_path}")
    candidate = root / rel
    if candidate.is_symlink():
        raise ValueError(f"symlinked changes directory is not allowed: {rel_path}")
    resolved = candidate.resolve()
    if root not in resolved.parents and resolved != root:
        raise ValueError(f"path escapes selected root: {rel_path}")
    return root, resolved


def _extract_tokens(text):
    tokens = []
    for raw in CODE_TOKEN_RE.findall(text):
        cleaned = raw.strip("() ")
        if "/" in cleaned or "." in cleaned:
            # Keep symbol or basename cues while filtering line numbers
            cleaned = cleaned.split(":", 1)[0]
        lower = cleaned.lower()
        if len(lower) >= 3 and lower not in STOP_TOKENS:
            tokens.append(cleaned)
    return tokens


def _scan_task_dir(root, task_dir):
    task_id = task_dir.name
    findings = []
    verdicts = set()
    revision_churn_stages = []

    state_file = task_dir / "state.json"
    if state_file.is_file() and not state_file.is_symlink():
        try:
            state = json.loads(state_file.read_text(encoding="utf-8"))
            for stage_name, meta in (state.get("stages") or {}).items():
                if isinstance(meta, dict) and int(meta.get("revision") or 0) >= 2:
                    revision_churn_stages.append(stage_name)
        except (OSError, ValueError, TypeError):
            pass

    folder = task_dir / "evidence/implementation/quality"
    if folder.resolve() == folder:
        for failure in sorted(folder.glob("failed-*.json")):
            if failure.is_symlink() or not failure.is_file():
                continue
            try:
                item = json.loads(failure.read_bytes())
                name, policy = item["command_id"], item["policy_sha256"]
                if (item["exit_code"] == 0 or not re.fullmatch(r"[a-z][a-z0-9_-]*", name)
                        or not re.fullmatch(r"[0-9a-f]{64}", policy)):
                    continue
            except (ValueError, KeyError, OSError, TypeError):
                continue
            findings.append({"task_id": task_id, "artifact": failure.relative_to(root).as_posix(),
                             "signature": f"quality/{policy[:12]}/{name}", "severity": "Medium",
                             "symbols": [name], "summary": f"Investigate failed {name} check"})

    for md_path in sorted(task_dir.glob("*.md")):
        if md_path.is_symlink():
            continue
        rel = md_path.relative_to(root)
        if is_sensitive(rel):
            continue
        try:
            text = md_path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue

        upper = text.upper()
        for label in ("CHANGES_REQUESTED", "CHANGES REQUESTED", "AI_PASS", "AI PASS", "BLOCKED"):
            if label in upper:
                verdicts.add(label.replace(" ", "_"))

        for match in SEVERITY_RE.finditer(text):
            severity = match.group(1).capitalize()
            summary = match.group(2).strip()
            window_start = match.start()
            window = text[window_start:window_start + 360]
            symbols = [
                tok for tok in _extract_tokens(window)
                if not tok.endswith((".py", ".ts", ".tsx", ".js", ".md", ".json"))
            ]
            signature = (
                symbols[0].lower()
                if symbols
                else re.sub(r"[^a-z0-9]+", "_", summary.lower()).strip("_")[:48]
            )
            if not signature:
                continue
            findings.append({
                "task_id": task_id,
                "artifact": rel.as_posix(),
                "severity": severity,
                "signature": signature,
                "symbols": sorted(set(symbols)),
                "summary": summary[:200],
            })

    return {
        "task_id": task_id,
        "verdicts": sorted(verdicts),
        "revision_churn_stages": sorted(revision_churn_stages),
        "finding_count": len(findings),
        "findings": findings,
    }


def collect_lessons(root, changes_dir=".sdlc/changes", task_ids=None):
    """Aggregate task-record findings strictly within root/.sdlc/changes."""
    resolved_root, resolved_changes = _resolve_inside_root(root, changes_dir)
    selected_ids = set(task_ids) if task_ids else None

    if not resolved_changes.is_dir():
        return {
            "schema_version": 1,
            "root": str(resolved_root),
            "changes_dir": Path(changes_dir).as_posix(),
            "tasks_scanned": [],
            "immediate_escalations": [],
            "recurring_candidates": [],
            "single_occurrence_observations": [],
        }

    task_summaries = []
    by_signature = {}

    for entry in sorted(resolved_changes.iterdir()):
        if not entry.is_dir() or entry.is_symlink():
            continue
        if selected_ids is not None and entry.name not in selected_ids:
            continue
        summary = _scan_task_dir(resolved_root, entry)
        task_summaries.append({
            "task_id": summary["task_id"],
            "verdicts": summary["verdicts"],
            "revision_churn_stages": summary["revision_churn_stages"],
            "finding_count": summary["finding_count"],
        })
        for finding in summary["findings"]:
            sig = finding["signature"]
            bucket = by_signature.setdefault(sig, {"tasks": {}, "severities": set(), "symbols": set()})
            bucket["severities"].add(finding["severity"])
            bucket["symbols"].update(finding["symbols"])
            # Deduplicate multiple mentions inside the same task record into one independent occurrence.
            bucket["tasks"].setdefault(finding["task_id"], {
                "task_id": finding["task_id"],
                "artifact": finding["artifact"],
                "severity": finding["severity"],
                "summary": finding["summary"],
            })

    severity_rank = {"Critical": 4, "High": 3, "Medium": 2, "Low": 1}
    immediate_escalations = []
    recurring_candidates = []
    single_occurrences = []

    for sig in sorted(by_signature):
        bucket = by_signature[sig]
        occurrences = [bucket["tasks"][tid] for tid in sorted(bucket["tasks"])]
        highest_sev = max(bucket["severities"], key=lambda s: severity_rank.get(s, 0))
        record = {
            "signature": sig,
            "highest_severity": highest_sev,
            "independent_task_count": len(occurrences),
            "symbols": sorted(bucket["symbols"]),
            "occurrences": occurrences,
        }
        if highest_sev == "Critical":
            immediate_escalations.append(record)
        if len(occurrences) >= 2:
            recurring_candidates.append(record)
        elif highest_sev != "Critical":
            single_occurrences.append(record)

    return {
        "schema_version": 1,
        "root": str(resolved_root),
        "changes_dir": Path(changes_dir).as_posix(),
        "tasks_scanned": task_summaries,
        "immediate_escalations": immediate_escalations,
        "recurring_candidates": recurring_candidates,
        "single_occurrence_observations": single_occurrences,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".", help="Authorized task-home root")
    parser.add_argument("--changes-dir", default=".sdlc/changes",
                        help="Relative path to canonical task records inside root")
    parser.add_argument("--task-id", action="append", dest="task_ids",
                        help="Optional specific task ID(s) to inspect")
    args = parser.parse_args(argv)
    try:
        report = collect_lessons(args.root, args.changes_dir, args.task_ids)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    json.dump(report, sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
