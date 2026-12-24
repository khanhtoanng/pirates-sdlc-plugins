"""Local aggregate counts. Never emit prompt text, paths or identifiers."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re


def report(files):
    counts = {name: Counter() for name in ("skills", "requested", "applied", "commands",
                                           "dispatches", "errors", "tokens", "versions")}
    patterns = {
        "skills": r"\bsdlc-(work|setup|learn|greenfield|reflect|correct|doctor|new|gui|contract|scaffold)\b",
        "commands": r"sdlc_core\.py\s+([a-z-]+)",
        "versions": r"ai-sdlc[/\\]+(\d+\.\d+\.\d+(?:-rc\.\d+)?)",
        "errors": r"ERROR \[([A-Z_]+)\]",
    }

    def visit(obj):
        if isinstance(obj, dict):
            for key, val in obj.items():
                if key in ("requested", "applied") and isinstance(val, list) and len(val) == 2:
                    if val[0] in ("feature", "bug", "spike") and val[1] in ("quick", "standard", "extended", "auto"):
                        counts[key]["/".join(val)] += 1
                elif key.endswith("_tokens") and isinstance(val, int) and key in (
                        "input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"):
                    counts["tokens"][key] += val
                elif key == "subagent_type" and isinstance(val, str):
                    counts["dispatches"]["reviewer" if val.endswith("sdlc-reviewer") else "other"] += 1
                else:
                    visit(val)
        elif isinstance(obj, list):
            for item in obj:
                visit(item)
        elif isinstance(obj, str):
            for key, regex in patterns.items():
                counts[key].update(re.findall(regex, obj))
            if obj.startswith("{"):
                try:
                    visit(json.loads(obj))
                except ValueError:
                    pass

    for path in files:
        with path.open(encoding="utf8", errors="replace") as stream:
            for line in stream:
                try:
                    visit(json.loads(line))
                except ValueError:
                    continue
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="+", type=Path)
    args = parser.parse_args()
    print(json.dumps(report(f for p in args.paths for f in (p.rglob("*.jsonl") if p.is_dir() else [p])), indent=2))
