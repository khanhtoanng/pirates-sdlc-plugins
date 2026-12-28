from __future__ import annotations

from pathlib import Path
import re


from .contracts import AC_ID_RE, LintViolation, STAGE_ARTIFACTS, VALID_AC_BASES, VALID_REPRODUCTION

def _section(text: str, section: str) -> str:
    match = re.search(r"^##[ \t]+" + re.escape(section) + r"[ \t]*$", text, re.M)
    return re.split(r"^##[ \t]+", text[match.end():], 1, flags=re.M)[0].strip() if match else ""


def _table(text: str, section: str) -> list[list[str]]:
    rows = [[cell.strip().strip("*`") for cell in line.strip().strip("|").split("|")]
            for line in _section(text, section).splitlines() if line.strip().startswith("|")]
    if len(rows) < 3 or not all(re.fullmatch(r":?-+:?", cell) for cell in rows[1]):
        return []
    if any(len(row) != len(rows[0]) for row in rows):
        return []
    return [rows[0], *rows[2:]]


def _plan_ids(text: str, section: str) -> set[str]:
    table = _table(text, section)
    if not table:
        return set()
    columns = [i for i, label in enumerate(table[0]) if re.match(r"AC\b|ACs\b", label, re.I)]
    if len(columns) != 1 or len(table[0]) < 2:
        return set()
    index = columns[0]
    ids = set()
    for row in table[1:]:
        cell = row.pop(index)
        if not re.fullmatch(r"AC-\d{2,3}(?:\s*[,/]\s*AC-\d{2,3})*", cell) or not any(row):
            return set()
        if section == "Implementation tasks" and not re.search(r"\b(?:CREATE|UPDATE|UNKNOWN)\s+\S+", " ".join(row)):
            return set()
        ids.update(AC_ID_RE.findall(cell))
    return ids


def _review_fields(text: str) -> tuple[list[str], list[str]]:
    independence = re.findall(r"^INDEPENDENCE:[ \t]*(.*)$", text, re.M)
    if len(re.findall(r"^\s*independence\s*:", text, re.M | re.I)) != len(independence):
        independence = []
    verdicts = re.findall(r"^(?:Verdict:[ \t]*)?(AI PASS|BLOCKED|CHANGES REQUESTED|REVIEW: PENDING)[ \t]*$", text, re.M)
    return independence, verdicts


def lint_artifact(path: Path, kind: str) -> list[LintViolation]:
    text = Path(path).read_text(encoding="utf-8")
    if kind == "task":
        from .record import lint_task
        return lint_task(path, text)
    return lint_part(path, kind, text)


def lint_part(path, kind, text):
    from .verification import MANUAL_CHECK
    violations: list[LintViolation] = []
    lower = text.lower()

    if kind == "intent":
        for heading in ("problem", "outcome", "scope"):
            if heading not in lower:
                violations.append(
                    LintViolation("INTENT_SECTION", f"Intent artifact missing '{heading}' coverage", "Include Problem, Target user, Outcome, and Scope/Non-goals")
                )

    elif kind == "spec":
        for section in ("## Outcome", "## Acceptance criteria", "## Scope"):
            if section not in text:
                violations.append(
                    LintViolation("SPEC_SECTION", f"Spec missing required section '{section}'", f"Add '{section}' heading")
                )
        data_rows = _table(text, "Acceptance criteria")[1:]
        if not data_rows:
            violations.append(
                LintViolation("SPEC_AC_TABLE", "Spec has no Acceptance criteria table rows", "Add at least one '| **AC-01** | **Given** ... | **SOURCE_BACKED** — ... |' row")
            )
        seen_ids: set[str] = set()
        has_unaccepted = False
        for cells in data_rows:
            row = " ".join(cells)
            if not AC_ID_RE.fullmatch(cells[0]):
                violations.append(
                    LintViolation("SPEC_AC_ID", f"AC row lacks stable AC-NN identifier: {row[:60]}", "Prefix each AC row with '**AC-01**'")
                )
            else:
                ac_id = cells[0]
                if ac_id in seen_ids:
                    violations.append(
                        LintViolation("SPEC_DUPLICATE_AC", f"Duplicate AC ID '{ac_id}' in Acceptance criteria table", "Keep one authoritative row per AC ID")
                    )
                seen_ids.add(ac_id)
            for kw in ("Given", "When", "Then"):
                if kw not in row:
                    violations.append(
                        LintViolation("SPEC_GWT", f"AC row missing '{kw}' clause: {row[:60]}", "Write observable Given / When / Then behavior")
                    )
            if not any(re.search(r"\b" + basis + r"\b", row) for basis in VALID_AC_BASES):
                violations.append(
                    LintViolation(
                        "SPEC_AC_BASIS",
                        f"AC row missing provenance label: {row[:60]}",
                        f"Label basis with one of {', '.join(VALID_AC_BASES)}",
                    )
                )
            if "PROPOSED" in row or "UNKNOWN" in row:
                has_unaccepted = True
        if has_unaccepted and re.search(r"\bStatus:\s*accepted\b|\bREADY\b", text):
            violations.append(
                LintViolation(
                    "SPEC_UNRESOLVED_READY",
                    "Spec declares READY/accepted while PROPOSED or UNKNOWN ACs remain",
                    "Return NEEDS DECISION or resolve/remove unsupported rules before READY",
                )
            )

    elif kind == "plan":
        if not _section(text, "Summary"):
            violations.append(LintViolation("PLAN_SECTION", "Missing summary", "Describe the implementation"))
        tasks = _plan_ids(text, "Implementation tasks")
        tests = _plan_ids(text, "Verification")
        if not tasks or not tests:
            violations.append(LintViolation("PLAN_AC_TRACE", "Missing task or verification mapping",
                                            "Use AC ID columns, file operations and concrete test seams"))
        elif tasks != tests:
            violations.append(LintViolation("AC_COVERAGE", "Task and verification IDs differ",
                                            "Map the same AC IDs in both tables"))

    elif kind in ("diagnosis", "diagnosis_plan"):
        if not any(re.search(r"\b" + tok + r"\b", text) for tok in VALID_REPRODUCTION):
            violations.append(
                LintViolation(
                    "BUG_REPRODUCTION_STATUS",
                    "Diagnosis plan lacks canonical reproduction classification",
                    f"State one of {', '.join(VALID_REPRODUCTION)}",
                )
            )
        if not _section(text, "Repair tasks"):
            violations.append(
                LintViolation("BUG_REPAIR_TABLE", "Diagnosis plan missing '## Repair tasks' section", "Add '## Repair tasks' mapping repair and regression test seam")
            )

    elif kind == "implementation":
        refs = re.findall(r"^Verification: (evidence/implementation/quality/(?:[\w.-]+/)?results.json)$", text, re.M)
        recorded = re.search(r"^NOT RUN:[ \t]*\S.*$", text, re.M)
        for ref in refs:
            if ".." in Path(ref).parts or not (path.parent / ref).is_file():
                violations.append(LintViolation("QUALITY_MISSING", "Missing runner report", "Run quality-run"))
        if not (refs or recorded or MANUAL_CHECK.search(text)):
            violations.append(LintViolation("IMPL_VERIFICATION", "No verification evidence",
                                            "Supply a quality report, Command/Outcome/Evidence lines or NOT RUN: <reason>"))

    elif kind == "review":
        independence, verdicts = _review_fields(text)
        claims_pass = bool(re.search(r"\bAI[_ ]PASS\b", text))
        indep_not_verified = independence != ["VERIFIED"]
        has_blocking_sev = bool(re.search(r"(?:\*\*|##+\s*|^[-*] +|^)(Critical|High)\b", text, re.M))
        if independence not in (["VERIFIED"], ["NOT VERIFIED"]):
            violations.append(LintViolation("REVIEW_INDEPENDENCE_MISSING", "Invalid independence field",
                                            "Report exactly one INDEPENDENCE: VERIFIED or INDEPENDENCE: NOT VERIFIED"))
        if len(verdicts) != 1 or (claims_pass and verdicts != ["AI PASS"]):
            violations.append(LintViolation("REVIEW_VERDICT", "Missing or conflicting verdict",
                                            "Report exactly one verdict"))
        if indep_not_verified and claims_pass:
            violations.append(
                LintViolation("REVIEW_UNVERIFIED_PASS", "Review claims AI PASS while INDEPENDENCE is NOT VERIFIED", "Downgrade verdict to BLOCKED or REVIEW: PENDING")
            )
        if has_blocking_sev and claims_pass:
            violations.append(
                LintViolation("REVIEW_BLOCKING_FINDING_PASS", "Review claims AI PASS despite Critical or High findings", "Return CHANGES REQUESTED when Critical or High defects exist")
            )
    elif kind in dict(STAGE_ARTIFACTS["spike"]):
        if not any(line.strip() and not line.startswith("#") for line in text.splitlines()):
            violations.append(LintViolation("SPIKE_EMPTY", f"Empty {kind}", "Record the findings or decision"))
        if kind == "decision" and not re.search(r"\b(PROCEED|CLARIFY|STOP)\b", text):
            violations.append(LintViolation("SPIKE_DECISION", "Missing decision", "Choose PROCEED, CLARIFY or STOP"))
    else:
        violations.append(
            LintViolation("UNKNOWN_ARTIFACT_KIND", f"Unknown artifact kind '{kind}'", "Use a canonical stage name")
        )

    return violations


# --- 6. Context Manifest Freshness & Workspace Doctor ---
