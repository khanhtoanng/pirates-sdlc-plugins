"""Read-only verification shared by task records and session-only checks."""
import hashlib
import json
from pathlib import Path
import re

import quality
from sensitive_paths import is_sensitive
from .lint import _section
from .snapshot import capture_snapshot

MANUAL_CHECK = re.compile(r"^Command: (\S[^\n]*)\nOutcome: (PASS|FAIL)\nEvidence: (\S[^\n]*)$", re.M)


def checks(directory, roots, text, *, bootstrap=None, final=True):
    """Return the identity of exactly the implementation evidence presented for review."""
    directory = directory.resolve()
    pins = {}
    expected = []
    for index, root in enumerate(roots):
        folder = directory / "evidence/implementation/quality"
        if index:
            folder /= root.name
        if folder.resolve() != folder:
            raise ValueError("QUALITY_PATH: linked evidence directory")
        report = folder / quality.REPORT
        policy = quality.policy(root, approved_sha=None if index else bootstrap)
        if policy or report.exists():
            quality.verify(root, folder, capture_snapshot([root]), config=policy)
            ref = report.relative_to(directory).as_posix()
            expected.append(ref)
            pins[ref] = hashlib.sha256(report.read_bytes()).hexdigest()
        else:
            section = _section(text, root.name) if len(roots) > 1 else text
            if not MANUAL_CHECK.search(section) and (final or not re.search(r"^NOT RUN: \S", section, re.M)):
                raise ValueError(f"QUALITY_MISSING: add manual evidence for {root.name}")

    refs = re.findall(r"^Verification: (.*)$", text, re.M)
    if sorted(refs) != sorted(expected):
        raise ValueError("QUALITY_MISSING: cite exactly the required runner reports")
    manual = list(MANUAL_CHECK.finditer(text))
    fields = re.findall(r"^[ \t]*(?:Command|Outcome|Evidence|Verification)[ \t]*:", text, re.I | re.M)
    if len(fields) != 3 * len(manual) + len(refs):
        raise ValueError("QUALITY_INCONCLUSIVE: malformed verification fields")
    if final and re.search(r"^[ \t]*NOT RUN[ \t]*:", text, re.M | re.I):
        raise ValueError("QUALITY_INCONCLUSIVE: unresolved NOT RUN")
    for check in manual:
        if final and check[2] != "PASS":
            raise ValueError(f"QUALITY_FAILED: {check[1]}")
        rel = Path(check[3])
        log = directory / rel
        if (not rel.is_relative_to("evidence/implementation") or ".." in rel.parts
                or is_sensitive(rel) or log.resolve() != log or not log.is_file() or not log.stat().st_size):
            raise ValueError(f"QUALITY_MISSING: expected a nonempty local log under evidence/implementation: {rel}")
        pins[rel.as_posix()] = hashlib.sha256(log.read_bytes()).hexdigest()
    return hashlib.sha256(json.dumps([text, pins], sort_keys=True).encode()).hexdigest()
