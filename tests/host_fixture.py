"""Synthetic host exports for offline positive and negative controls."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

CLI = Path(__file__).resolve().parents[1] / "plugins/ai-sdlc/scripts/sdlc_core.py"


def export(test, dispatch, *args, cursor=False):
    temp = tempfile.TemporaryDirectory()
    test.addCleanup(temp.cleanup)
    directory = Path(temp.name).resolve()
    env = patch.dict(os.environ, SDLC_REVIEW_DIR=str(directory))
    env.start()
    test.addCleanup(env.stop)
    target = directory / (dispatch + ".jsonl")
    packet = json.loads(subprocess.check_output([sys.executable, CLI, "review-packet", *args]))
    request = {"type": "tool_use", "id": dispatch, "name": "Task", "input": {
        "subagent_type": "sdlc-reviewer", **packet}}
    if cursor:
        request.update(type="tool_call", name="spawn_agent", arguments=request.pop("input"))
    else:
        request = {"type": "assistant", "message": {"content": [request]}}
    events = [request,
              {"type": "agent.started", "tool_use_id": dispatch, "agent_id": "child",
               "subagent_type": "sdlc-reviewer", "readonly": True, "fresh_context": True},
              {"type": "agent.completed", "agent_id": "child", "status": "completed",
               "verdict": "AI PASS", **packet}]
    target.write_text("".join(json.dumps(e) + "\n" for e in events))
    return target, events
