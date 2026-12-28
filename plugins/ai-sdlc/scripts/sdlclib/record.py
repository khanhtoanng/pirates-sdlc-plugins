"""Standard task lifecycle. Saved scope never grants permission by itself."""
import hashlib
import json
from pathlib import Path
import re
from .storage import replace_record
from .review import packet, require_review

from . import yamlish
from .baseline import verified_roots
from .contracts import LintViolation, VALID_TASK_TYPES, _validate_task_id, MAX_REPAIR_CYCLES
from .lint import lint_part, _plan_ids, _table
from .snapshot import capture_snapshot
from .workflow import next_action
from .verification import checks

PARTS = {"feature": ["Spec", "Plan", "Implementation"], "bug": ["Diagnosis", "Implementation"],
         "spike": ["Scope", "Research", "Decision", "Next"]}
DEFAULT = dict(task_id="", task_type="", source="", stage="", status="in_progress", design_revision=1,
               approval="pending", approval_ref="", edit_scope=[], repair_cycles=0, premise_resets=[], owner_rework=0,
               baseline="", baseline_hash="", submitted_revision=0, submitted_design_hash="",
               evidence_hash="", review_snapshot="", verdict="PENDING", independence="", design_hash="",
               public_contract=False, open_decision=False)
STATUSES = ("in_progress", "awaiting_owner", "blocked", "needs_decision", "done")


def arguments(sub):
    init = sub.add_parser("task-init")
    init.add_argument("--root", type=Path, default=Path("."))
    init.add_argument("--task-id", required=True)
    init.add_argument("--task-type", required=True, choices=VALID_TASK_TYPES)
    init.add_argument("--source", default="")
    update = sub.add_parser("task-update")
    update.add_argument("--task-file", type=Path, required=True)
    for cmd in (init, update):
        cmd.add_argument("--edit-scope", action="append")
        cmd.add_argument("--baseline", type=Path)
    update.add_argument("--status", choices=STATUSES)
    update.add_argument("--stage")
    update.add_argument("--premise-reset")
    update.add_argument("--approval", choices=("approved", "not_required", "pending"))
    update.add_argument("--approval-ref")
    update.add_argument("--review-snapshot")
    update.add_argument("--independence", help="host evidence reference")
    update.add_argument("--verdict", choices=("AI PASS", "CHANGES REQUESTED", "BLOCKED", "STALE", "PENDING"))
    update.add_argument("--bump-revision", action="store_true")
    for flag in ("public-contract", "open-decision"):
        update.add_argument("--" + flag, choices=("yes", "no"))


def parse(text):
    match = re.match(r"\A---\n(.*?)\n---\n(.*)", text, re.S)
    if not match:
        raise ValueError("TASK_FRONTMATTER: start with task-init")
    data = yamlish.load(match[1])
    for key in ("premise_resets", "evidence_hash", "baseline_hash", "submitted_revision", "submitted_design_hash"):
        data.setdefault(key, DEFAULT[key])
    if set(data) != set(DEFAULT) or any(type(data[k]) != type(v) for k, v in DEFAULT.items()):
        raise ValueError("TASK_FRONTMATTER: invalid fields or types")
    _validate_task_id(data["task_id"])
    if (data["task_type"] not in PARTS or data["status"] not in STATUSES
            or data["approval"] not in ("pending", "approved", "not_required")
            or data["verdict"] not in ("AI PASS", "CHANGES REQUESTED", "BLOCKED", "STALE", "PENDING")
            or data["design_revision"] < 1 or data["owner_rework"] < 0
            or not 0 <= data["repair_cycles"] <= MAX_REPAIR_CYCLES
            or not all(isinstance(x, str) and x.strip() for x in data["edit_scope"])):
        raise ValueError("TASK_FRONTMATTER: invalid state")
    kind = data["task_type"]
    if data["stage"] not in [x.lower() for x in PARTS[kind]] + (["review"] if kind != "spike" else []):
        raise ValueError("TASK_STAGE: invalid stage")
    return data, match[2]


def parts(body):
    chunks = re.split(r"^# (.+?)\s*$", body, flags=re.M)
    if len(set(chunks[1::2])) != len(chunks[1::2]):
        raise ValueError("TASK_SECTION: duplicate heading")
    return dict(zip(chunks[1::2], chunks[2::2]))


def design(d, sections):
    keys = {"feature": ["Spec", "Plan"], "bug": ["Diagnosis"], "spike": ["Scope"]}[d["task_type"]]
    values = [sections.get(k, "").strip() for k in keys]
    values.extend([d["design_revision"], d["edit_scope"], d["public_contract"], d["open_decision"]])
    return hashlib.sha256(json.dumps(values).encode()).hexdigest()


def check_parts(path, d, sections, full):
    errors = []
    for title in PARTS[d["task_type"]]:
        if not full and title in ("Implementation", "Research", "Decision", "Next"):
            continue
        value = sections.get(title, "").strip()
        if not value or "{{" in value:
            errors.append(LintViolation("TASK_PLACEHOLDER", title, "Complete the section"))
        elif title != "Next":
            errors.extend(lint_part(path, title.lower(), value))
    if d["task_type"] == "feature":
        ids = {r[0] for r in _table(sections.get("Spec", ""), "Acceptance criteria")[1:]}
        if ids != _plan_ids(sections.get("Plan", ""), "Implementation tasks"):
            errors.append(LintViolation("AC_COVERAGE", "Spec and Plan differ", "Map all ACs"))
    return errors


def task_roots(path, d):
    return verified_roots(path.resolve().parents[3], d["edit_scope"], path.parent / d["baseline"], d["baseline_hash"])


def current(path, d):
    return capture_snapshot(task_roots(path, d), path.parent / d["baseline"]).sha256


def verification_hash(path, d, sections):
    return checks(path.parent, task_roots(path, d), sections.get("Implementation", ""))


def check_submission(d, sections):
    if d["submitted_revision"] != d["design_revision"] or d["submitted_design_hash"] != design(d, sections):
        raise ValueError("TASK_SUBMISSION: design changed, bump revision and resubmit")


def accept_submission(old, d, sections):
    check_submission(old, sections)
    revisions = re.findall(r"\br(\d+)\b", d["approval_ref"], re.I)
    if any(int(value) != d["design_revision"] for value in revisions):
        raise ValueError("TASK_SUBMISSION: owner response references another revision")
    if d["approval"] != "approved" or design(dict(d, open_decision=old["open_decision"]), sections) != old["submitted_design_hash"]:
        raise ValueError("TASK_SUBMISSION: approve the submitted design or bump revision")
    if old["open_decision"]:
        decisions = sections.get("Spec", sections.get("Diagnosis", sections.get("Scope", "")))
        choices = re.findall(r"^(D[0-9]+)=([A-Za-z0-9_-]+): .+$", decisions, re.M)
        selected = re.findall(r"\b(D[0-9]+)=([A-Za-z0-9_-]+)\b", d["approval_ref"])
        if (not choices or d["open_decision"] or not set(selected) <= set(choices)
                or len(selected) != len(dict(selected)) or set(dict(selected)) != set(dict(choices))):
            raise ValueError("TASK_SUBMISSION: resolve each listed choice exactly once")


def review_packet(path, d, body):
    evidence = verification_hash(path, d, parts(body))
    return packet(task_roots(path, d), current(path, d), evidence,
                  ["standard", d["task_id"], d["design_hash"], d["approval_ref"], d["baseline_hash"],
                   d["repair_cycles"], d["owner_rework"]])


def gate(path, d, body):
    sections = parts(body)
    if d["baseline"]:
        task_roots(path, d)
    if d["status"] == "awaiting_owner":
        check_submission(d, sections)
    spike = d["task_type"] == "spike"
    approved = d["approval"] != "pending"
    closing = d["status"] == "done"
    if approved or d["status"] == "awaiting_owner" or closing:
        errors = check_parts(path, d, sections, closing or d["verdict"] == "AI PASS")
        if errors:
            raise ValueError(errors[0].format())
    if d["status"] == "awaiting_owner" and approved:
        raise ValueError("TASK_APPROVAL: reopen design before another checkpoint")
    if d["verdict"] == "CHANGES REQUESTED" and d["stage"] != "review":
        raise ValueError("TASK_STAGE: record review findings at review")
    if approved:
        if not d["approval_ref"].strip() or d["design_hash"] != design(d, sections):
            raise ValueError("TASK_APPROVAL: record a reason or renew approval for this revision")
        if d["approval"] == "not_required" and (d["public_contract"] or d["open_decision"]
                or re.search(r"\b(PROPOSED|UNKNOWN)\b", sections.get("Spec", ""))
                or (not spike and not d["edit_scope"])):
            raise ValueError("TASK_CHECKPOINT: owner approval required")
    if closing or d["stage"] in ("implementation", "review") or d["verdict"] == "AI PASS":
        if not approved or d["open_decision"] or (not spike and not d["edit_scope"]):
            raise ValueError("TASK_APPROVAL: settle design and scope first")
        if not spike and not (d["baseline"] and (path.parent / d["baseline"]).is_file()):
            raise ValueError("TASK_BASELINE: capture before editing")
    if not spike and (closing or d["verdict"] == "AI PASS"):
        if verification_hash(path, d, sections) != d["evidence_hash"]:
            raise ValueError("TASK_STALE: implementation evidence changed, repeat review")
        if (d["stage"] != "review" or d["verdict"] != "AI PASS" or not d["independence"].strip()
                or d["independence"].strip().upper() in ("UNKNOWN", "NOT VERIFIED", "FALSE")
                or current(path, d) != d["review_snapshot"]):
            raise ValueError("TASK_STALE: obtain a fresh independent AI PASS")
        require_review(d["independence"], review_packet(path, d, body), task_roots(path, d))


def lint_task(path, text):
    try:
        d, body = parse(text)
        gate(path, d, body)
        return check_parts(path, d, parts(body), True)
    except (ValueError, OSError) as exc:
        return [LintViolation(str(exc).split(":")[0], str(exc), "Check task-init and task-update")]


def save(args):
    new = args.cmd == "task-init"
    if new:
        _validate_task_id(args.task_id)
        path = args.root.resolve() / ".sdlc/changes" / args.task_id / "task.md"
        if path.resolve() != path or (path.parent / "state.json").exists():
            raise ValueError("TASK_PATH: use a separate task directory")
        d = dict(DEFAULT, task_id=args.task_id, task_type=args.task_type, source=args.source,
                 stage=PARTS[args.task_type][0].lower())
        template = Path(__file__).resolve().parents[2] / "skills/sdlc-work/references/templates"
        body = (template / (args.task_type + ".md")).read_text(encoding="utf8")
        if args.task_type == "feature" and args.source.endswith(".md"):
            prior, content = parse(Path(args.source).read_text(encoding="utf8"))
            if prior["task_type"] != "spike":
                raise ValueError("TASK_SOURCE: expected Spike")
            body += "\n# Spike input\n" + parts(content).get("Next", "").strip() + "\n"
    else:
        path = args.task_file.absolute()
        previous = path.read_bytes()
        d, body = parse(previous.decode("utf8").replace("\r\n", "\n"))
        if path.resolve() != path or path.parts[-4:] != (".sdlc", "changes", d["task_id"], "task.md"):
            raise ValueError("TASK_PATH: unexpected record location")
        old = d.copy()
        if args.bump_revision:
            if args.approval in ("approved", "not_required"):
                raise ValueError("TASK_SUBMISSION: submit the new revision before approval")
            d.update(submitted_revision=0, submitted_design_hash="", verdict="PENDING", independence="", review_snapshot="")
            d.update(design_revision=d["design_revision"]+1, approval="pending", approval_ref="",
                     stage=PARTS[d["task_type"]][0].lower(), status="in_progress", design_hash="")
        for key in ("public_contract", "open_decision"):
            if getattr(args, key):
                d[key] = getattr(args, key) == "yes"
        for key in ("stage", "status", "approval", "approval_ref", "review_snapshot", "verdict", "independence"):
            if getattr(args, key) is not None:
                d[key] = getattr(args, key)
        if old["verdict"] == "AI PASS" and (args.bump_revision or args.verdict == "STALE"):
            d.update(owner_rework=d["owner_rework"]+1, verdict="STALE", review_snapshot="",
                     independence="", status="in_progress")
        elif old["verdict"] == "AI PASS" and (args.verdict or args.review_snapshot or args.independence):
            raise ValueError("TASK_STALE: mark STALE before rework")
        if args.verdict == "CHANGES REQUESTED":
            d.update(review_snapshot="", independence="")
        if old["verdict"] == "CHANGES REQUESTED" and not args.bump_revision:
            if d["verdict"] == "PENDING" and d["stage"] == "implementation":
                if old["repair_cycles"] >= MAX_REPAIR_CYCLES:
                    raise ValueError("REPAIR_CAP_EXCEEDED: ask the owner")
                if old["repair_cycles"] and not (args.premise_reset or "").strip():
                    raise ValueError("PREMISE_RESET_REQUIRED: state the shared assumption and live test")
                d["repair_cycles"] += 1
                if args.premise_reset:
                    d["premise_resets"] = [*d["premise_resets"], args.premise_reset]
            elif d["verdict"] != "CHANGES REQUESTED":
                raise ValueError("REPAIR_STAGE: start implementation with PENDING")
        if args.approval and not args.approval_ref and args.approval != "pending":
            raise ValueError("TASK_APPROVAL: include --approval-ref")
    if args.edit_scope:
        d["edit_scope"] = args.edit_scope
    if args.baseline:
        if d["baseline"] or not args.baseline.is_file():
            raise ValueError("TASK_BASELINE: expected first capture")
        d["baseline"] = str(args.baseline.resolve())
        d["baseline_hash"] = hashlib.sha256(args.baseline.read_bytes()).hexdigest()
    if not new and old["status"] == "awaiting_owner" and not args.bump_revision:
        if args.approval:
            accept_submission(old, d, parts(body))
        else:
            check_submission(d, parts(body))
            if d["status"] != "awaiting_owner":
                raise ValueError("TASK_SUBMISSION: approve or bump revision")
    elif d["status"] == "awaiting_owner":
        d["submitted_revision"] = d["design_revision"]
        d["submitted_design_hash"] = design(d, parts(body))
    if not new and args.approval and args.approval != "pending":
        if old["design_hash"] and not args.bump_revision and old["design_hash"] != design(d, parts(body)):
            raise ValueError("TASK_APPROVAL: bump revision for new rules")
        d["design_hash"] = design(d, parts(body))
        if d["status"] == "awaiting_owner":
            d["status"] = "in_progress"
    if d["verdict"] not in ("PENDING", "AI PASS") or d["stage"] != "review":
        d["evidence_hash"] = ""
    elif not new and not d["evidence_hash"] and old["verdict"] != "AI PASS" and d["baseline"]:
        d["evidence_hash"] = verification_hash(path, d, parts(body))
    text = "---\n" + yamlish.dump(d) + "\n---\n" + body
    parse(text)
    gate(path, d, body)
    path.parent.mkdir(parents=True, exist_ok=True)
    if new:
        with path.open("x", encoding="utf8") as stream:
            stream.write(text)
    else:
        replace_record(path, previous, text)
    return path


def resume(path, inputs):
    if inputs.get("task_dir"):
        raise ValueError("Choose one record")
    d, body = parse(path.read_text(encoding="utf8"))
    kind = d["task_type"]
    inputs.update(task_type=kind, stage=d["stage"], repair_cycles=d["repair_cycles"])
    if inputs.get("mixed") or inputs.get("missing_rule") or inputs.get("risk") or inputs.get("mode") == "extended":
        return next_action(**inputs)
    inputs["mode"] = "standard"
    result = dict(stage=d["stage"], repair_cycles=d["repair_cycles"], event={"applied": [kind, "standard"]})
    try:
        gate(path, d, body)
    except (OSError, ValueError) as exc:
        return dict(result, action="blocked", reason=str(exc))
    if d["status"] != "in_progress":
        return dict(result, action={"done": "complete", "awaiting_owner": "await_owner"}.get(d["status"], d["status"]))
    if d["approval"] == "pending":
        return dict(result, action="plan")
    if kind == "spike" and d["stage"] == "next":
        inputs["stage"] = "decision"
    if kind != "spike":
        home = path.resolve().parents[3]
        allowed = {(home / item).resolve() for item in d["edit_scope"]}
        inputs["edit_scope"] = [item for item in inputs.get("edit_scope") or [] if (home / item).resolve() in allowed]
        if d["verdict"] == "BLOCKED":
            return dict(result, action="blocked")
        if d["verdict"] == "STALE":
            inputs["stage"] = "implementation"
        if d["verdict"] == "CHANGES REQUESTED":
            if d["repair_cycles"] >= MAX_REPAIR_CYCLES:
                return dict(result, action="needs_decision", reason="repair_cap")
            inputs.update(stage="review", repair=True)
            action = next_action(**inputs)
            action["repair_cycles"] = d["repair_cycles"]
            return action
        elif d["verdict"] == "AI PASS":
            return dict(result, action="report")
        elif d["stage"] != "review":
            if not d["baseline"]:
                return dict(result, action="capture_baseline")
            inputs["stage"] = "implementation"
    return next_action(**inputs)


def open_records(root):
    records = []
    for path in sorted((root / ".sdlc/changes").glob("*/*")):
        try:
            if path.name == "task.md":
                state = parse(path.read_text(encoding="utf8"))[0]
            elif path.name == "state.json":
                state = json.loads(path.read_bytes())
            else:
                continue
            if state["status"] not in ("done", "completed", "cancelled"):
                records.append(path)
        except (OSError, ValueError, KeyError):
            continue
    return records
