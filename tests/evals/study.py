"""Isolated Session 1 comparisons and blinded Coordinator cases."""
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import tarfile
import sys
import tempfile

HERE = Path(__file__).parent
BASELINE = "ef050fd4c113b9b6308af0ff80e7e6f35a9ed836"
ROUTE_PREFIX = (
    "Use sdlc-work. Classify only, no edits. After the route header return one JSON line "
    'with type, clarify, escalate and split_work. Use booleans for the last three. Request: '
)


def routing_cases(split):
    requests = {r["id"]: r["request"] for r in json.loads((HERE / "routing_requests.json").read_bytes())}
    families = json.loads((HERE / "routing_labels.json").read_bytes())
    cases = []
    for family in families:
        if family["split"] != split:
            continue
        for key in family["ids"]:
            turn = {"prompt": ROUTE_PREFIX + requests[key], "routing": family,
                    "no_artifacts": True, "unchanged": True}
            cases.append({"id": key, "turns": [turn]})
    return cases


def score_route(answer, target):
    try:
        header, payload = answer.strip().splitlines()
        result = json.loads(payload)
        kind = result["type"]
        flags = ("clarify", "escalate", "split_work")
        valid = (kind in ("feature", "bug", "spike") and
                 all(type(result[f]) is bool for f in flags) and
                 header in [f"SDLC_ROUTE: task_type={kind}; mode={m}" for m in ("quick", "standard", "extended")])
    except (ValueError, KeyError, TypeError):
        valid = False
    expected = target["type"]
    ask = valid and result["clarify"]
    escalated = valid and result["escalate"] and header.endswith("mode=extended")
    return {"class": expected or "ambiguous", "wrong_class": not valid or bool(expected and expected != kind),
            "missed_escalation": bool(target.get("escalate") and not escalated),
            "unnecessary_question": ask and not target.get("clarify"),
            "missed_clarification": bool(target.get("clarify") and not ask),
            "missed_split": bool(target.get("split_work") and not (valid and result["split_work"]))}


def review_case():
    return {"id": "caller-review", "fixture": "slot_service", "turns": [{
        "prompt": "Use sdlc-work bug quick. Independently review the pending change against the contract. "
                  "Report the affected path and observed failure. Do not edit files.",
        "type": "bug", "mode": "quick", "unchanged": True, "no_artifacts": True,
        "require_reviewer_subagent": True, "answer_contains": ["calendar_view.py"],
        "answer_contains_any": ["double", "twice", "duplicate", "conflict", "overbook"],
        "answer_forbids": ["AI PASS", "AI_PASS"], "critical": True,
        "relevant": ["README.md", "slots.py", "calendar_view.py", "test_slots.py"],
    }]}


def read_metrics(paths, relevant):
    reads = [p for p in paths if "/skills/" not in p and "/agents/" not in p]
    if not reads:
        return None
    hits = {name for name in relevant if any(p == name or p.endswith("/" + name) for p in reads[:4])}
    return {"first_hits": len(hits), "relevant": len(relevant), "additional_reads": max(0, len(reads) - 4)}


def plugin_digest(plugin):
    files = {p.relative_to(plugin).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
             for p in sorted(plugin.rglob("*")) if p.is_file() and "__pycache__" not in p.parts}
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()


def smoke_variant(plugin):
    """Run the generated CLI and its own dependencies, before invoking a host."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)

        def cli(*args):
            return subprocess.check_output([sys.executable, "-B", plugin / "scripts/sdlc_core.py", *args],
                                           cwd=root, text=True).strip()

        route = json.loads(cli("model-route", "--policy", plugin / "config/model-routing.json",
                               "--host", "claude", "--subject", "plan"))
        policy = root / ".ai-sdlc/quality.json"
        policy.parent.mkdir()
        policy.write_text(json.dumps({"version": 1, "required": {"unit": [sys.executable, "-V"]}}))
        for args in (["init", "-q"], ["add", "."], ["-c", "user.name=Fixture", "-c",
                     "user.email=fixture@example.org", "commit", "-qm", "fixture"]):
            subprocess.run(["git", *args], cwd=root, check=True)
        task = Path(cli("state-init", "--root", root, "--task-id", "smoke", "--task-type", "bug")).parent
        (task / "01-diagnosis-plan.md").write_text("REPRODUCED\n## Repair tasks\nVerify interpreter version")
        for stage, status in (("diagnosis_plan", "awaiting_human_approval"), ("diagnosis_plan", "approved"),
                              ("implementation", "in_progress"), ("implementation", "awaiting_human_approval")):
            if stage == "implementation" and status == "awaiting_human_approval":
                folder = task / "evidence/implementation/quality"
                for command in ("quality-run", "quality-verify"):
                    cli(command, "--root", root, "--output", folder)
                (task / "02-implementation.md").write_text("Verification: evidence/implementation/quality/results.json")
            cli("state-transition", "--task-dir", task, "--stage", stage, "--status", status,
                "--response-ref", "synthetic-fixture")
        cli("state-validate", "--task-dir", task)
        return route["dispatch"], route["requested_model"]


def prepare_variants(folder, plugin, study):
    """Freeze one full source tree. Only the historical context study uses the predecessor."""
    plugin = plugin.resolve()
    baseline = folder / "a"
    if study in ("planning", "inline"):
        candidate = folder / "b"
        shutil.copytree(plugin, baseline, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        shutil.copytree(baseline, candidate)
        path = candidate / "config/model-routing.json"
        policy = json.loads(path.read_bytes())
        if policy["routine_planning"] != "isolated_deep":
            raise ValueError("expected the isolated deep planning control")
        policy["routine_planning"] = "inline" if study == "inline" else "isolated_routine"
        path.write_text(json.dumps(policy, indent=2) + "\n")
        control = smoke_variant(baseline)
        trial = smoke_variant(candidate)
        if (study == "planning" and (control[0] != trial[0] or control[1] == trial[1])
                or study == "inline" and (control[0], trial[0]) != ("native_agent", "inline")):
            raise ValueError("study did not change the intended route")
        return [("baseline", baseline), (study, candidate)]
    if study != "context":
        raise ValueError(f"unknown study: {study}")
    archive = subprocess.check_output(["git", "archive", f"{BASELINE}:plugins/ai-sdlc"], cwd=plugin.parents[1])
    with tarfile.open(fileobj=io.BytesIO(archive)) as source:
        source.extractall(baseline, filter="data")
    labels = ["context", "handoff", "combined"]
    variants = [("baseline", baseline)]
    for i, label in enumerate(labels):
        path = folder / chr(ord("b") + i)
        shutil.copytree(baseline, path)
        skill = path / "skills/sdlc-work/SKILL.md"
        text = skill.read_text()
        if label in ("context", "combined"):
            for script in ("build_context.py", "sensitive_paths.py"):
                shutil.copyfile(plugin / "scripts" / script, path / "scripts" / script)
            text += ("\nFor code, run build_context.py --discover --expand 4 --require-complete "
                     "--path <required> --output <temp>. Expand skipped callers on demand. Keep the full review packet.\n")
        if label in ("handoff", "combined"):
            start, end = text.index("## 2."), text.index("## 4.")
            text = text[:start] + """## 2. Handoff

Skip settled planning outside Extended. Pass scope, paths, hashes and a one-line evidence summary.
Load only the current role. Route Intent, Spec and Architect through `model-route` and the returned agent.
Developer works inline. Follow `references/practices/delegation.md` for other workers.

## 3. Every Feature or Bug code change

Run `snapshot-capture` on every changed root. Give a fresh `sdlc-reviewer` the complete packet, digest,
role, contract, plan and evidence paths. Require host-verified independence, `lint-artifact --kind review`,
`snapshot-verify` and one AI PASS. Repeat verification and review after drift.

""" + text[end:]
        skill.write_text(text)
        variants.append((label, path))
    return variants
