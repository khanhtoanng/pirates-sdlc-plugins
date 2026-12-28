#!/usr/bin/env python3
"""Executable package, typed-contract parity, manifest, and Markdown link/frontmatter linter."""
from pathlib import Path
import json
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "ai-sdlc"
SKILLS = PLUGIN / "skills"
SCRIPTS = PLUGIN / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests" / "evals"))

import grade  # noqa: E402
import sdlc_core  # noqa: E402
from validate_contracts import validate_contracts, catalog  # noqa: E402

VERSION = "0.17.0-rc.1"
REPO_URL = "https://github.com/khanhtoanng/pirates-sdlc-plugins"
errors = []


def lint_error(rule_id, message, fix):
    errors.append(f"ERROR [{rule_id}]: {message.rstrip('.')}. Fix: {fix.rstrip('.')}.")


def check(condition, rule_id, message, fix):
    if not condition:
        lint_error(rule_id, message, fix)


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        lint_error("JSON_PARSE", f"{path.relative_to(ROOT)}: {exc}", "Write valid UTF-8 JSON")
        return {}


# 1. Manifest & Marketplace schema validation
for label, path in [
    ("Claude", PLUGIN / ".claude-plugin/plugin.json"),
    ("Cursor", PLUGIN / ".cursor-plugin/plugin.json"),
]:
    manifest = read_json(path)
    check(manifest.get("name") == "ai-sdlc", "MANIFEST_NAME", f"{label}: invalid name", "Set name to 'ai-sdlc'")
    check(manifest.get("version") == VERSION, "MANIFEST_VERSION", f"{label}: version mismatch", f"Set version to {VERSION}")
    check(bool(manifest.get("description")), "MANIFEST_DESC", f"{label}: missing description", "Provide non-empty description")
    check(isinstance(manifest.get("author"), dict) and manifest["author"].get("name"),
          "MANIFEST_AUTHOR", f"{label}: missing author.name", "Provide author object with name")
    check(manifest.get("repository") == REPO_URL, "MANIFEST_REPO", f"{label}: invalid repository URL", f"Set repository to {REPO_URL}")
    check(bool(manifest.get("keywords")), "MANIFEST_KEYWORDS", f"{label}: missing keywords", "Provide non-empty keywords array")
    if label == "Cursor":
        check(manifest.get("skills") == "./skills/" and manifest.get("agents") == "./agents/",
              "CURSOR_PATHS", "Cursor manifest component path mismatch", "Set skills='./skills/' and agents='./agents/'")
        check(bool(manifest.get("displayName")), "CURSOR_DISPLAY_NAME", "Cursor missing displayName", "Set displayName")

for marketplace, label in [
    (ROOT / ".claude-plugin/marketplace.json", "Claude"),
    (ROOT / ".cursor-plugin/marketplace.json", "Cursor"),
]:
    data = read_json(marketplace)
    try:
        entry = data["plugins"][0]
        source = entry["source"] if isinstance(entry["source"], str) else entry["source"]["path"]
        check(data.get("name") == "ai-sdlc-local" and data.get("owner", {}).get("name"),
              "MARKETPLACE_OWNER", f"{label}: marketplace needs name and owner", "Set name='ai-sdlc-local' and owner.name")
        check(entry["name"] == "ai-sdlc" and (ROOT / source).resolve() == PLUGIN.resolve(),
              "MARKETPLACE_SOURCE", f"{label}: invalid local plugin source link", "Point marketplace source to plugins/ai-sdlc")
    except Exception as exc:
        lint_error("MARKETPLACE_SCHEMA", f"{label} marketplace invalid: {exc}", "Fix marketplace.json structure")

# 2. Structural boundaries: no removed hosts, auto-hooks, or bundled MCPs
check(not (PLUGIN / "plugin.json").exists(), "LEGACY_MANIFEST", "Removed-host root plugin.json present", "Delete plugins/ai-sdlc/plugin.json")
check(not (PLUGIN / "com.github.copilot").exists(), "LEGACY_COPILOT", "Copilot directory present", "Delete com.github.copilot/")
check(not (ROOT / ".agents").exists(), "LEGACY_CODEX", "Codex .agents directory present", "Delete .agents/")
hooks = PLUGIN / "hooks"
check(set(hooks.iterdir()) == {hooks / "hooks.json"}, "HOOK_FILES", "Unexpected hook files", "Keep hooks.json only")
events = read_json(hooks / "hooks.json").get("hooks", {})
check(set(events) == {"SessionStart", "PreToolUse", "Stop"}, "HOOK_EVENTS", "Invalid events", "Use advisory hooks")
for event, groups in events.items():
    for group in groups:
        for hook in group["hooks"]:
            check(hook["type"] == "command" and hook["command"] == 'python3 "${CLAUDE_PLUGIN_ROOT}/scripts/hooks.py"'
                  and 0 < hook["timeout"] <= 30, "HOOK_COMMAND", "Invalid hook", "Use hooks.py with a short timeout")
check(not (PLUGIN / "mcp.json").exists(), "UNBUNDLED_MCP", "Unexpected bundled mcp.json", "Do not bundle automatic MCP servers")

# 3. Executable scripts & single-source-of-truth constant parity
for script_name in ("hooks.py", "usage_report.py", "collect_lessons.py", "sdlc_core.py"):
    check((SCRIPTS / script_name).is_file(), "MISSING_SCRIPT", f"Missing executable script {script_name}", f"Restore plugins/ai-sdlc/scripts/{script_name}")

check(sdlc_core.STAGE_ARTIFACTS == grade.STAGE_ARTIFACTS,
      "STAGE_ARTIFACT_DRIFT", "sdlc_core.STAGE_ARTIFACTS drifted from tests/evals/grade.py",
      "Keep STAGE_ARTIFACTS identical across sdlc_core.py and grade.py")

# 4. Validate the same policy and agent files that hosts will load.
policy_path = PLUGIN / "config/model-routing.json"
policy = read_json(policy_path)
check(policy.get("schema_version") == 5, "MODEL_SCHEMA", "Unexpected schema", "Use schema 5")
check(set(policy.get("host_adapters", {})) == {"claude", "cursor"}, "HOST_ADAPTERS",
      "Missing or unsupported host", "Declare Claude and Cursor capabilities")
for host, adapter in policy.get("host_adapters", {}).items():
    check(adapter.get("selection") in {"alias", "inherit"} and bool(adapter.get("verification")),
          "HOST_SELECTION", f"Invalid {host} adapter", "Declare selection and evidence requirements")
    try:
        for subject in sdlc_core.STAGE_ROLES:
            route = sdlc_core.resolve_model_route(policy_path, subject, host)
            check(route.host_model_id and route.host_model_id != "discover" and
                  (not route.agent or (PLUGIN / "agents" / (route.agent + ".md")).is_file()),
                  "ROLE_ROUTING", f"Invalid {subject} route", "Check agent paths and model families")
    except (KeyError, ValueError, TypeError) as exc:
        lint_error("MODEL_SCHEMA", str(exc), "Restore a valid model policy")
for agent in ("sdlc-reviewer",):
    path = PLUGIN / "agents" / (agent + ".md")
    parts = path.read_text().split("---", 2) if path.is_file() else []
    front = parts[1].splitlines() if len(parts) == 3 else []
    check(all(line in front for line in (f"name: {agent}", "tools: Read, Grep, Glob", "readonly: true")),
          "AGENT_READONLY", f"Missing or unsafe {agent}", "Restore read-only frontmatter")

# 5. Eval contract parity
for contract_error in validate_contracts(*catalog()):
    lint_error("EVAL_CONTRACT", contract_error, "Check cases.json")

# 6. Validate present agent & skill files (frontmatter, read-only guards, link hygiene, forbidden tokens)
greenfield_skills = {"sdlc-greenfield"}
expected_skills = greenfield_skills | {"sdlc-work", "sdlc-setup", "sdlc-learn"}
check({f.parent.name for f in SKILLS.glob("*/SKILL.md")} == expected_skills, "SKILL_SET",
      "Unexpected skill catalog", "Keep the four supported skills")
check({f.name for f in (PLUGIN / "agents").glob("*.md")} == {"sdlc-reviewer.md"},
      "AGENT_SET", "Unexpected agent", "Dispatch only the Reviewer")
for name in expected_skills:
    check((SKILLS / name / "SKILL.md").is_file(), "MISSING_SKILL",
          f"Missing {name}", f"Restore skills/{name}/SKILL.md")

if SKILLS.is_dir():
    for skill_md in sorted(SKILLS.glob("*/SKILL.md")):
        sname = skill_md.parent.name
        txt = skill_md.read_text(encoding="utf-8")
        parts = txt.split("---", 2)
        front = parts[1] if len(parts) >= 3 and txt.startswith("---") else ""
        check(bool(front) and f"name: {sname}" in front and "description:" in front,
              "SKILL_FRONTMATTER", f"{sname}/SKILL.md invalid YAML frontmatter", f"Set name: {sname} and description in frontmatter")
        if sname in greenfield_skills or sname in ("sdlc-work", "sdlc-learn"):
            check("disable-model-invocation: true" in front,
                  "EXPLICIT_INVOCATION", f"{sname} must disable auto model invocation", "Add 'disable-model-invocation: true' to frontmatter")

removed_host_pattern = re.compile(r"codex|copilot|\.agents/", re.IGNORECASE)
for path in [*PLUGIN.rglob("*.md"), *PLUGIN.rglob("*.json")]:
    rel = path.relative_to(ROOT)
    content = path.read_text(encoding="utf-8")
    check(not removed_host_pattern.search(content),
          "REMOVED_HOST_REF", f"Removed host referenced in {rel}", "Remove codex/copilot/.agents references")
    if path.suffix == ".md":
        check("ai-sdlc-bootstrap" not in content, "STALE_BOOTSTRAP", f"Stale bootstrap ref in {rel}", "Remove ai-sdlc-bootstrap")
        stripped = re.sub(r"```.*?```|~~~.*?~~~", "", content, flags=re.DOTALL)
        for line_no, line in enumerate(stripped.splitlines(), 1):
            unquoted = re.sub(r"`[^`]*`", "", line)
            for stale_tok, fix_tok in (("AI_PASS","AI PASS"), ("CHANGES_REQUESTED","CHANGES REQUESTED"), ("NEEDS_DECISION","NEEDS DECISION"), ("READY_FOR_REVIEW","READY FOR REVIEW"), ("NOT_VERIFIED", "NOT VERIFIED"), ("NOT_RUN", "NOT RUN")):
                check(stale_tok not in unquoted,
                      "PROSE_STATUS_TOKEN", f"{rel}:{line_no} uses non-canonical prose token {stale_tok}",
                      f"Use '{fix_tok}' in prose or wrap machine identifiers in backticks")

# 7. Markdown local link validation & skill-to-docs firewall
link_pattern = r"(?<!!)\[[^\]]*\]\(([^)\s]+)(?:\s+[^)]*)?\)"
human_docs_root = (ROOT / "docs").resolve()
for path in sorted(ROOT.rglob("*.md")):
    if ".git" in path.parts or ".sdlc" in path.parts:
        continue
    content = re.sub(r"```.*?```|~~~.*?~~~", "", path.read_text(encoding="utf-8"), flags=re.DOTALL)
    in_skills = SKILLS in path.resolve().parents
    for target in re.findall(link_pattern, content):
        target = target.strip("<>")
        if target.startswith(("https://", "http://", "mailto:", "#")):
            continue
        target_path = target.split("#", 1)[0].split("?", 1)[0]
        if not target_path:
            continue
        resolved = (path.parent / target_path).resolve()
        try:
            resolved.relative_to(ROOT.resolve())
        except ValueError:
            lint_error("LINK_ESCAPE", f"{path.relative_to(ROOT)}: link escapes repository: {target}", "Keep Markdown links inside repository")
            continue
        check(resolved.exists(), "BROKEN_LINK", f"{path.relative_to(ROOT)}: broken local link '{target}'", "Update or remove broken link")
        if in_skills and (resolved == human_docs_root or human_docs_root in resolved.parents):
            lint_error("DOCS_FIREWALL", f"{path.relative_to(ROOT)}: runtime skill links to human docs/: {target}", "Keep runtime skills independent of docs/")

if errors:
    print("\n".join(errors))
    sys.exit(1)
print("PASS: executable manifests, typed contract parity, policy schemas, link firewall and frontmatter checks")
