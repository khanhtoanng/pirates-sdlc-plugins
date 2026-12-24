"""Blinded Coordinator cases and usage metrics."""
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).parent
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
