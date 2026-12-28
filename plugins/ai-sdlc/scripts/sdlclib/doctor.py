from __future__ import annotations

import json
from pathlib import Path
import re



def run_doctor(plugin_dir: Path, workspace_root: Path) -> dict[str, object]:
    plugin_dir = Path(plugin_dir).resolve()
    workspace_root = Path(workspace_root).resolve()
    issues: list[str] = []

    for rel in (".claude-plugin/plugin.json", ".cursor-plugin/plugin.json", "agents/sdlc-reviewer.md",
                "skills/sdlc-work/SKILL.md", "config/model-routing.json"):
        if not (plugin_dir / rel).is_file():
            issues.append(f"missing_plugin_file:{rel}")

    for name in ("reviewer",):
        path = plugin_dir / f"agents/sdlc-{name}.md"
        if path.is_file():
            front = path.read_text(encoding="utf-8").split("---", 2)
            if len(front) != 3 or not {"tools: Read, Grep, Glob", "readonly: true"} <= set(front[1].splitlines()):
                issues.append(f"{name}_not_readonly")

    for legacy in (".claude/skills/sdlc-work", ".cursor/skills/sdlc-work"):
        if (workspace_root / legacy).exists():
            issues.append(f"legacy_project_skill_conflict:{legacy}")

    from .record import open_records
    policy = plugin_dir / "config/model-routing.json"
    if policy.exists():
        cfg = json.loads(policy.read_bytes())
        for model in cfg["families"].values():
            if re.search(r"\d", model):
                issues.extend(f"pinned_model:{host}:{model}" for host in cfg["host_adapters"])
    manifest = plugin_dir / ".claude-plugin/plugin.json"
    if manifest.exists():
        version = json.loads(manifest.read_bytes())["version"]
        for host in (".claude", ".cursor"):
            for cached in (Path.home()/host/"plugins/cache").glob("*/ai-sdlc/*"):
                if cached.is_dir() and cached.name != version:
                    issues.append(f"stale_cache:{cached}")
    records = open_records(workspace_root)
    issues.extend("open_record:" + str(path) for path in records)
    return {
        "plugin_dir": str(plugin_dir),
        "workspace_root": str(workspace_root),
        "live_discovery": "not_verified",
        "reviewer_dispatch": "not_verified",
        "plugin_ready": not any(i.startswith(("missing_plugin_file", "reviewer_not_readonly")) for i in issues),
        "open_records": [str(path) for path in records],
        "issues": issues,
    }


# --- CLI Entrypoint ---
