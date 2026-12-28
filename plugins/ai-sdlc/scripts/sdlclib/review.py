"""Correlate host dispatches without trusting statements inside agent messages."""
import hashlib
import json
import os
from pathlib import Path
import re

DISPATCH_TOOLS = {"task", "agent", "spawn_agent", "task_create", "invoke_subagent"}


def _extract_input(item):
    for key in ("input", "arguments", "args", "parameters", "tool_input"):
        val = item.get(key)
        if isinstance(val, dict):
            return val
        if isinstance(val, str):
            try:
                parsed = json.loads(val)
                if isinstance(parsed, dict):
                    return parsed
            except ValueError:
                pass
    return {}


def _extract_first_str(mapping, keys):
    for key in keys:
        val = mapping.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return None


def _extract_result_text(item):
    content = item.get("content") or item.get("output") or item.get("stdout") or ""
    if isinstance(content, list):
        content = "\n".join(
            str(block.get("text", "")) for block in content if isinstance(block, dict)
        )
    return content if isinstance(content, str) else ""


def _identity(item):
    name = _extract_first_str(item, ("subagent_type", "agent", "agent_name", "type_name", "TypeName", "name"))
    return (name or "").removeprefix("ai-sdlc:")


def _digest(item):
    value = item.get("snapshot_sha256") or item.get("digest")
    if value:
        if "digest" in item and item["digest"] != value:
            return None
        return value
    text = item.get("prompt") or _extract_result_text(item)
    matches = re.findall(r"(?i)(?:snapshot|sha-?256)[:= ]+([a-f0-9]{64})\b", str(text))
    return matches[0] if len(set(matches)) == 1 else None


def _children(events, expected_digest):
    """Only correlate host envelopes. Never treat nested tool arguments or results as events."""
    requests, children, unlinked = {}, {}, False
    for line, event in enumerate(events, 1):
        content = (event.get("message") or {}).get("content", []) if isinstance(event.get("message"), dict) else []
        for item in [event, *(content if isinstance(content, list) else [])]:
            if not isinstance(item, dict):
                continue
            typ = item.get("subtype") if item.get("type") == "system" else item.get("type")
            if item is not event and (event.get("type") != "assistant" or typ != "tool_use"):
                continue
            link = _extract_first_str(item, ("tool_use_id", "parent_tool_use_id", "call_id", "dispatch_id"))
            child = _extract_first_str(item, ("agent_id", "child_id", "task_id"))
            if typ in ("tool_use", "tool_call", "tool.execution_start"):
                if str(item.get("name") or item.get("tool_name")).lower() not in DISPATCH_TOOLS:
                    continue
                key = item.get("id") or link
                if not isinstance(key, str) or not key:
                    unlinked = True
                    continue
                inp = _extract_input(item)
                request = dict(subagent_type=_identity(inp), requested_model=inp.get("model"),
                               requested_digest=_digest(inp), requested_packet=inp.get("packet_sha256"))
                if key in requests and any(requests[key][k] != v for k, v in request.items()):
                    requests[key]["conflict"] = True
                requests.setdefault(key, dict(dispatch_id=key, **request, observed_model=None,
                                              trace_ref=f"line:{line}", completed=False, verified=False))
            elif typ in ("agent.started", "subagent.started", "task.started", "task_started"):
                key = link or item.get("id")
                child = child or item.get("id")
                if not isinstance(key, str) or key not in requests or not isinstance(child, str) or not child:
                    unlinked = True
                    continue
                row = requests[key]
                if ("readonly" in item and "read_only" in item and item["readonly"] != item["read_only"]):
                    row["conflict"] = True
                if child == key or row["completed"]:
                    row["conflict"] = True
                if child in children and children[child] != key:
                    requests[children[child]]["conflict"] = True
                    row["conflict"] = True
                children[child] = key
                identity = _identity(item)
                start = dict(child_id=child, actual_agent=identity, observed_model=item.get("model"),
                             readonly=item.get("readonly", item.get("read_only")) is True,
                             fresh=item.get("fresh_context") is True)
                if "child_id" in row and any(row.get(k) != v for k, v in start.items()):
                    row["conflict"] = True
                row.update(start)
            elif typ in ("agent.completed", "subagent.completed", "task.completed", "task_notification", "tool_result"):
                key = link or children.get(child) or item.get("id")
                if not isinstance(key, str) or key not in requests or "child_id" not in requests[key]:
                    if typ != "tool_result":
                        unlinked = True
                    continue
                row = requests[key]
                result = dict(reviewed_packet=item.get("packet_sha256"), verdict=item.get("verdict"),
                              result_child=child, result_status=item.get("status"), result_digest=_digest(item))
                if row["completed"] and any(row.get(k) != v for k, v in result.items()):
                    row["conflict"] = True
                row.update(result)
                if (child and child != row["child_id"]) or item.get("is_error") or item.get("error") or item.get("status") in (
                        "failed", "error", "stopped", "cancelled"):
                    row["conflict"] = True
                if item.get("model"):
                    if row["observed_model"] and item["model"] != row["observed_model"]:
                        row["conflict"] = True
                    row["observed_model"] = item["model"]
                digest = _digest(item)
                if digest:
                    if row.get("reviewed_digest", digest) != digest:
                        row["conflict"] = True
                    row["reviewed_digest"] = digest
                row["completed"] = True
    rows = list(requests.values())
    for row in rows:
        row["linked"] = bool(row["completed"] and not row.get("conflict") and row["subagent_type"]
                             and row.get("actual_agent") == row["subagent_type"])
        row["verified"] = bool(row["linked"] and row.get("readonly") and row.get("fresh")
                               and re.fullmatch("[a-f0-9]{64}", str(expected_digest))
                               and expected_digest == row["requested_digest"] == row.get("reviewed_digest"))
    return rows, unlinked


def packet(roots, snapshot, evidence, context):
    data = [list(map(str, roots)), snapshot, evidence, context]
    digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    return {"snapshot_sha256": snapshot, "packet_sha256": digest}


def require_review(dispatch, expected, roots):
    """Host supplies one immutable, filtered JSONL export per dispatch outside the worktrees."""
    store = os.getenv("SDLC_REVIEW_DIR")
    if not store or not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,127}", dispatch):
        raise ValueError("REVIEW_PENDING: supply a host dispatch ID and SDLC_REVIEW_DIR")
    path = Path(store) / (dispatch + ".jsonl")
    if (not path.is_absolute() or path.resolve() != path or not path.is_file()
            or any(path.is_relative_to(r.resolve()) for r in roots)):
        raise ValueError("REVIEW_PENDING: missing or unsafe host export")
    try:
        events = [json.loads(line) for line in path.read_text(encoding="utf8").splitlines() if line.strip()]
    except (OSError, ValueError) as exc:
        raise ValueError("REVIEW_PENDING: unreadable host export") from exc
    if not events or not all(isinstance(ev, dict) for ev in events):
        raise ValueError("REVIEW_PENDING: invalid host events")
    try:
        rows, unlinked = _children(events, expected["snapshot_sha256"])
    except (ValueError, TypeError, KeyError) as exc:
        raise ValueError("REVIEW_PENDING: malformed dispatch") from exc
    if unlinked or len(rows) != 1:
        raise ValueError("REVIEW_PENDING: expected one linked review dispatch")
    row = rows[0]
    if (not row["verified"] or row["subagent_type"] != "sdlc-reviewer" or row["dispatch_id"] != dispatch
            or row.get("result_child") != row.get("child_id") or row.get("result_status") != "completed"
            or row.get("verdict") != "AI PASS"
            or row.get("requested_packet") != expected["packet_sha256"]
            or row.get("reviewed_packet") != expected["packet_sha256"]):
        raise ValueError("REVIEW_PENDING: need matching fresh read-only reviewer, snapshot, packet and AI PASS")
