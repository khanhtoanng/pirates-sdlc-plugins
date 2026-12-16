"""Isolated Session 1 comparisons and blinded Coordinator cases."""
import io
import json
from pathlib import Path
import shutil
import subprocess
import tarfile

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


def prepare_variants(folder, plugin, study):
    """Use the exact tested plugin for baseline. Change one independent variable at a time."""
    archive = subprocess.check_output(["git", "archive", f"{BASELINE}:plugins/ai-sdlc"], cwd=plugin.parents[1])
    baseline = folder / "a"
    with tarfile.open(fileobj=io.BytesIO(archive)) as source:
        source.extractall(baseline, filter="data")
    if study == "planning":
        # Both planning arms use identical routing code and adapters.
        for file in ("scripts/sdlc_core.py", "config/model-routing.json", "agents/sdlc-light-stage.md"):
            shutil.copyfile(plugin / file, baseline / file)
    labels = ["context", "handoff", "combined"] if study == "context" else ["risk"]
    variants = [("baseline", baseline)]
    for i, label in enumerate(labels):
        path = folder / chr(ord("b") + i)
        shutil.copytree(baseline, path)
        skill = path / "skills/sdlc-work/SKILL.md"
        text = skill.read_text()
        if label in ("context", "combined"):
            shutil.copyfile(plugin / "scripts/build_context.py", path / "scripts/build_context.py")
            text += ("\nFor code, run build_context.py --discover --expand 4 --require-complete "
                     "--path <required> --output <temp>. Expand skipped callers on demand. Keep the full review packet.\n")
        if label in ("handoff", "combined"):
            start, end = text.index("## 2."), text.index("## 4.")
            text = text[:start] + """## 2. Handoff

Skip settled planning outside Extended. Pass scope, paths, hashes and a one-line evidence summary.
Load only the current role. Route Intent, Spec and Architect through `model-route` and `sdlc-opus-stage`.
Developer works inline. Follow `references/practices/delegation.md` for other workers.

## 3. Every Feature or Bug code change

Run `snapshot-capture` on every changed root. Give a fresh `sdlc-reviewer` the complete packet, digest,
role, contract, plan and evidence paths. Require host-verified independence, `lint-artifact --kind review`,
`snapshot-verify` and one AI PASS. Repeat verification and review after drift.

""" + text[end:]
        if label == "risk":
            text = text.replace("run in the `sdlc-opus-stage` agent", "use the agent returned by model-route")
            text += "\nPass --planning-risk low only for settled, low-risk planning. Preserve host trace evidence.\n"
        skill.write_text(text)
        variants.append((label, path))
    return variants
