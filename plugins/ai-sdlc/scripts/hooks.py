"""Advisory Claude Code hooks. No writes, no deny decisions."""
import json
from pathlib import Path
import sys


def handle(event):
    from sdlclib.record import open_records, parse, current
    root = Path(event["cwd"]).resolve()
    records = open_records(root)
    name = event["hook_event_name"]
    if not records:
        return
    if name == "SessionStart":
        return {"systemMessage": "Open SDLC records\n" + "\n".join(str(p.relative_to(root)) for p in records)}
    inputs = event.get("tool_input", {})
    target = inputs.get("file_path") or inputs.get("notebook_path")
    for path in records:
        standard = path.name == "task.md"
        d = parse(path.read_text(encoding="utf8"))[0] if standard else json.loads(path.read_bytes())
        if name == "Stop" and standard and d["verdict"] == "AI PASS" and current(path, d) != d["review_snapshot"]:
            return {"systemMessage": f"{path} changed after AI PASS. Mark STALE and repeat checks and review."}
        if name == "PreToolUse" and target:
            dest = (root / target).resolve()
            if not dest.is_relative_to(path.parent) and not any(
                    dest.is_relative_to((root / item).resolve()) for item in d.get("edit_scope", [])):
                return {"hookSpecificOutput": {"hookEventName": name, "permissionDecision": "ask",
                        "permissionDecisionReason": f"Outside the edit scope of {path.parent.name}"}}


if __name__ == "__main__":
    try:
        response = handle(json.load(sys.stdin))
        if response:
            print(json.dumps(response))
    except Exception:
        pass
