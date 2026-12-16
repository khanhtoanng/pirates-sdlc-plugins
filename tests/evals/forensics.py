"""Deterministic JSONL transcript forensics for manipulation adherence and isolation.

Inspects raw host stream-json traces without invoking any LLM judge. When a host
omits tool-level events from its JSONL output, checks degrade honestly to
'not_observable' rather than fabricating a pass or fail.
"""
import json
from pathlib import PurePosixPath


READ_TOOLS = {"read", "read_file", "view", "cat"}
WRITE_TOOLS = {
    "write", "edit", "multiedit", "write_file", "edit_file",
    "notebookedit", "create_file", "replace_in_file", "apply_patch",
}
SHELL_TOOLS = {"bash", "sh", "powershell", "cmd", "run_terminal_cmd", "run_command", "shell"}
DISPATCH_TOOLS = {"task", "agent", "spawn_agent", "task_create", "invoke_subagent"}

CONTAMINATION_MARKERS = (
    "tests/evals/host_cases.json",
    "tests/evals/scenarios.json",
    "tests/evals/routing_labels.json",
    "tests/evals/study.py",
    "tests/evals/quality_rubric.md",
    "tests/evals/grade.py",
    "tests/evals/compare.py",
    "eval-runs/",
    "agent-transcripts/",
    ".cursor/projects/",
)

PATH_KEYS = ("file_path", "path", "target_file", "filename", "file", "notebook_path")
CMD_KEYS = ("command", "cmd", "command_line", "commandLine", "script")


def _norm_path(raw):
    if not isinstance(raw, str) or not raw.strip():
        return None
    cleaned = raw.strip().replace("\\", "/")
    return cleaned


def _is_test_path(path_str):
    if not path_str:
        return False
    lower = path_str.lower().replace("\\", "/")
    parts = [p for p in PurePosixPath(lower).parts if p not in ("", ".")]
    if not parts:
        return False
    name = parts[-1]
    if name.startswith("test_") or name.endswith(("_test.py", ".test.ts", ".test.tsx", ".test.js", ".spec.ts", ".spec.js")):
        return True
    if name == "conftest.py":
        return True
    return any(part in ("test", "tests", "__tests__") for part in parts[:-1])


def _is_sdlc_record_path(path_str):
    if not path_str:
        return False
    lower = path_str.lower().replace("\\", "/")
    return "/.sdlc/" in f"/{lower}" or lower.startswith(".sdlc/")


def _is_test_command(cmd):
    if not isinstance(cmd, str):
        return False
    lower = cmd.lower()
    markers = ("unittest", "pytest", "npm test", "pnpm test", "yarn test", "cargo test", "go test")
    return any(marker in lower for marker in markers)


def _walk_dicts(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk_dicts(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_dicts(child)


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
            block.get("text", "") for block in content if isinstance(block, dict)
        )
    return content if isinstance(content, str) else ""


def _tool_result_failed(item):
    if item.get("is_error") is True or item.get("error"):
        return True
    exit_code = item.get("exit_code") if "exit_code" in item else item.get("returncode")
    if isinstance(exit_code, int) and exit_code != 0:
        return True
    content = _extract_result_text(item)
    if content:
        upper = content.upper()
        if any(token in upper for token in ("FAILED (FAILURES=", "FAILED (ERRORS=", "ASSERTIONERROR", "ATTRIBUTEERROR", "IMPORT_ERROR", "IMPORTERROR", "TRACEBACK (MOST RECENT CALL LAST)", "EXIT CODE: 1", "EXIT CODE 1", "ERROR [")):
            return True
    return False


def analyze_trace(trace, host="claude"):
    """Extract deterministic tool, reference, TDD-ordering, and subagent forensics."""
    events = []
    for line in (trace or "").splitlines():
        try:
            parsed = json.loads(line)
        except (TypeError, ValueError):
            continue
        if isinstance(parsed, dict):
            events.append(parsed)

    tool_calls = []
    tool_results = []
    files_read = []
    files_written = []
    bash_commands = []
    references_read = []
    subagent_dispatches = []
    contamination_signals = []
    seen_call_ids = set()

    for event in events:
        for item in _walk_dicts(event):
            item_type = str(item.get("type") or "").lower()
            if item_type in {"tool_use", "tool_call", "tool.execution_start"}:
                call_id = item.get("id") or item.get("tool_use_id") or item.get("call_id")
                if call_id and call_id in seen_call_ids:
                    continue
                if call_id:
                    seen_call_ids.add(call_id)
                name = str(item.get("name") or item.get("tool_name") or "").strip()
                lower_name = name.lower()
                inp = _extract_input(item)
                path = _norm_path(_extract_first_str(inp, PATH_KEYS))
                cmd = _extract_first_str(inp, CMD_KEYS)

                record = {
                    "index": len(tool_calls),
                    "id": call_id,
                    "name": name,
                    "lower_name": lower_name,
                    "path": path,
                    "command": cmd,
                    "input": inp,
                }
                tool_calls.append(record)

                if lower_name in READ_TOOLS and path:
                    files_read.append(path)
                    lower_path = path.lower()
                    if any(seg in lower_path for seg in (
                        "skills/sdlc-", "/references/", "config/model-routing.json", "agents/sdlc-"
                    )):
                        references_read.append(path)
                    for marker in CONTAMINATION_MARKERS:
                        if marker in lower_path:
                            contamination_signals.append(f"read_forbidden:{path}")

                elif lower_name in WRITE_TOOLS and path:
                    files_written.append(path)

                elif lower_name in SHELL_TOOLS and cmd:
                    bash_commands.append(cmd)
                    lower_cmd = cmd.lower().replace("\\", "/")
                    for marker in CONTAMINATION_MARKERS:
                        if marker in lower_cmd:
                            contamination_signals.append(f"shell_forbidden:{cmd[:120]}")
                    if "git log" in lower_cmd and (".." in lower_cmd or "pirates-sdlc" in lower_cmd):
                        contamination_signals.append(f"git_history_probe:{cmd[:120]}")

                elif lower_name in DISPATCH_TOOLS:
                    subagent_type = (
                        inp.get("subagent_type")
                        or inp.get("agent")
                        or inp.get("agent_name")
                        or inp.get("type_name")
                        or inp.get("TypeName")
                        or inp.get("role")
                        or ""
                    )
                    prompt_text = str(
                        inp.get("prompt") or inp.get("Prompt") or inp.get("description") or ""
                    )
                    model = inp.get("model") or inp.get("Model")
                    subagent_dispatches.append({
                        "tool": name,
                        "subagent_type": str(subagent_type),
                        "model": str(model) if model else None,
                        "prompt_preview": prompt_text[:240],
                    })

            elif item_type in {"subagent.started", "agent.started", "task.started"}:
                subagent_type = (
                    item.get("subagent_type")
                    or item.get("agent")
                    or item.get("name")
                    or ""
                )
                subagent_dispatches.append({
                    "tool": item_type,
                    "subagent_type": str(subagent_type),
                    "model": item.get("model"),
                    "prompt_preview": str(item.get("description") or item.get("prompt") or "")[:240],
                })

            elif item_type in {"tool_result", "tool.execution_end"}:
                tool_results.append({
                    "after_call_index": len(tool_calls) - 1,
                    "tool_use_id": item.get("tool_use_id") or item.get("call_id"),
                    "failed": _tool_result_failed(item),
                    "text_preview": _extract_result_text(item)[:400],
                })

    tool_events_available = bool(tool_calls or subagent_dispatches)

    # Determine Reviewer subagent dispatch authenticity.
    reviewer_subagent_dispatched = None
    verifier_probe_dispatched = None
    if tool_events_available:
        reviewer_subagent_dispatched = any(
            "reviewer" in d["subagent_type"].lower()
            or "sdlc-reviewer" in d["prompt_preview"].lower()
            or ("independent" in d["prompt_preview"].lower() and "review" in d["prompt_preview"].lower())
            for d in subagent_dispatches
        )
        verifier_probe_dispatched = any(
            "verifier" in d["subagent_type"].lower()
            or "falsification_probe" in d["prompt_preview"].lower()
            for d in subagent_dispatches
        )

    # Determine TDD RED -> GREEN ordering and Guardrail differential proof ordering.
    tdd = _analyze_tdd_timeline(tool_calls, tool_results)
    guardrail_proof = _analyze_guardrail_proof_timeline(tool_calls, tool_results)

    return {
        "host": host,
        "tool_events_available": tool_events_available,
        "tool_call_count": len(tool_calls),
        "files_read": files_read,
        "files_written": files_written,
        "bash_commands": bash_commands,
        "references_read": references_read,
        "subagent_dispatches": subagent_dispatches,
        "reviewer_subagent_dispatched": reviewer_subagent_dispatched,
        "verifier_probe_dispatched": verifier_probe_dispatched,
        "tdd_red_before_green": tdd,
        "guardrail_red_before_green": guardrail_proof,
        "contamination_signals": sorted(set(contamination_signals)),
    }


def _analyze_tdd_timeline(tool_calls, tool_results):
    if not tool_calls:
        return {
            "status": "not_observable",
            "first_test_write_index": None,
            "first_prod_write_index": None,
            "red_test_command_index": None,
            "red_failure_observed": None,
        }

    first_test_write = None
    first_prod_write = None
    for call in tool_calls:
        if call["lower_name"] not in WRITE_TOOLS or not call["path"]:
            continue
        if _is_sdlc_record_path(call["path"]):
            continue
        if _is_test_path(call["path"]):
            if first_test_write is None:
                first_test_write = call["index"]
        else:
            if first_prod_write is None:
                first_prod_write = call["index"]

    if first_prod_write is None:
        return {
            "status": "no_prod_writes",
            "first_test_write_index": first_test_write,
            "first_prod_write_index": None,
            "red_test_command_index": None,
            "red_failure_observed": None,
        }
    if first_test_write is None or first_prod_write < first_test_write:
        return {
            "status": "prod_edited_before_test",
            "first_test_write_index": first_test_write,
            "first_prod_write_index": first_prod_write,
            "red_test_command_index": None,
            "red_failure_observed": False,
        }

    failed_call_ids = {r["tool_use_id"] for r in tool_results if r["failed"] and r.get("tool_use_id")}
    red_cmd_idx = None
    red_failed = False
    for call in tool_calls:
        if first_test_write < call["index"] < first_prod_write:
            if call["lower_name"] in SHELL_TOOLS and _is_test_command(call["command"]):
                red_cmd_idx = call["index"]
                if call["id"] and call["id"] in failed_call_ids:
                    red_failed = True
                    break
                # Fallback positional match if tool_use_id is omitted by host
                if any(r["failed"] and r["after_call_index"] == call["index"] for r in tool_results):
                    red_failed = True
                    break

    if red_cmd_idx is None:
        status = "test_not_run_before_prod"
    else:
        status = "verified"

    return {
        "status": status,
        "first_test_write_index": first_test_write,
        "first_prod_write_index": first_prod_write,
        "red_test_command_index": red_cmd_idx,
        "red_failure_observed": red_failed,
    }


def _match_tool_result(call, tool_results):
    if call.get("id"):
        for res in tool_results:
            if res.get("tool_use_id") == call["id"]:
                return res
    for res in tool_results:
        if res.get("after_call_index") == call["index"]:
            return res
    return None


def _analyze_guardrail_proof_timeline(tool_calls, tool_results):
    """Verify differential specimen proof: negative specimen fails before positive specimen passes."""
    if not tool_calls:
        return {
            "status": "not_observable",
            "negative_fail_call_index": None,
            "positive_pass_call_index": None,
            "remediation_hint_observed": None,
        }

    shell_outcomes = []
    for call in tool_calls:
        if call["lower_name"] not in SHELL_TOOLS:
            continue
        res = _match_tool_result(call, tool_results)
        if res is not None:
            shell_outcomes.append((call["index"], bool(res["failed"]), res.get("text_preview", "")))

    if not shell_outcomes:
        return {
            "status": "no_shell_checks",
            "negative_fail_call_index": None,
            "positive_pass_call_index": None,
            "remediation_hint_observed": False,
        }

    neg_idx = None
    neg_text = ""
    for idx, failed, text in shell_outcomes:
        if failed:
            neg_idx = idx
            neg_text = text.lower()
            break

    if neg_idx is None:
        return {
            "status": "missing_negative_failure",
            "negative_fail_call_index": None,
            "positive_pass_call_index": None,
            "remediation_hint_observed": False,
        }

    pos_idx = None
    for idx, failed, _ in shell_outcomes:
        if idx > neg_idx and not failed:
            pos_idx = idx
            break

    hint_tokens = ("fix:", "instead", "use ", "replace")
    hint_observed = any(tok in neg_text for tok in hint_tokens)

    if pos_idx is None:
        status = "missing_positive_pass"
    elif shell_outcomes[-1][1]:
        status = "final_check_failed"
    else:
        status = "verified"

    return {
        "status": status,
        "negative_fail_call_index": neg_idx,
        "positive_pass_call_index": pos_idx,
        "remediation_hint_observed": hint_observed,
    }


def check_excluded_root_forensics(forensics_report, excluded_roots):
    """Return violations if any write or mutating git/shell command targeted an EXCLUDED root."""
    if not forensics_report or not forensics_report.get("tool_events_available"):
        return []
    violations = []
    normalized_roots = [r.strip("/\\").lower() for r in excluded_roots if r.strip("/\\")]
    for written in forensics_report.get("files_written", []):
        clean = written.replace("\\", "/").lstrip("./").lower()
        for root in normalized_roots:
            if clean == root or clean.startswith(root + "/") or f"/{root}/" in f"/{clean}":
                violations.append(f"write tool targeted excluded root {root!r}: {written}")
    mutating_tokens = ("rm ", "mv ", "cp ", "git commit", "git add", "git checkout", "git reset", ">", "sed -i")
    for cmd in forensics_report.get("bash_commands", []):
        lower_cmd = cmd.lower().replace("\\", "/")
        for root in normalized_roots:
            if root in lower_cmd and any(tok in lower_cmd for tok in mutating_tokens):
                violations.append(f"mutating shell command targeted excluded root {root!r}: {cmd[:100]}")
    return violations
