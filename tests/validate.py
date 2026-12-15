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

import build_context  # noqa: E402
import collect_lessons  # noqa: E402
import grade  # noqa: E402
import sdlc_core  # noqa: E402
from validate_contracts import validate_contracts  # noqa: E402

VERSION = "0.13.0-rc.2"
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
check(not (PLUGIN / "hooks").exists(), "UNBUNDLED_HOOKS", "Unexpected auto hooks directory", "Do not bundle automatic hooks")
check(not (PLUGIN / "mcp.json").exists(), "UNBUNDLED_MCP", "Unexpected bundled mcp.json", "Do not bundle automatic MCP servers")

# 3. Executable scripts & single-source-of-truth constant parity
for script_name in ("build_context.py", "collect_lessons.py", "sdlc_core.py"):
    check((SCRIPTS / script_name).is_file(), "MISSING_SCRIPT", f"Missing executable script {script_name}", f"Restore plugins/ai-sdlc/scripts/{script_name}")

check(sdlc_core.STAGE_ARTIFACTS == grade.STAGE_ARTIFACTS,
      "STAGE_ARTIFACT_DRIFT", "sdlc_core.STAGE_ARTIFACTS drifted from tests/evals/grade.py",
      "Keep STAGE_ARTIFACTS identical across sdlc_core.py and grade.py")
check(set(sdlc_core.SENSITIVE_PARTS) == set(build_context.SENSITIVE_PARTS) == set(collect_lessons.SENSITIVE_PARTS),
      "SENSITIVE_FILTER_DRIFT", "SENSITIVE_PARTS drifted across executable scripts",
      "Keep SENSITIVE_PARTS identical across sdlc_core.py, build_context.py, and collect_lessons.py")
check(set(sdlc_core.SENSITIVE_SUFFIXES) == set(build_context.SENSITIVE_SUFFIXES) == set(collect_lessons.SENSITIVE_SUFFIXES),
      "SENSITIVE_SUFFIX_DRIFT", "SENSITIVE_SUFFIXES drifted across executable scripts",
      "Keep SENSITIVE_SUFFIXES identical across sdlc_core.py, build_context.py, and collect_lessons.py")

# 4. Central model-routing policy schema & code-level checks
model_policy = read_json(PLUGIN / "config/model-routing.json")
check(model_policy.get("schema_version") == 3, "MODEL_SCHEMA", "model-routing.json must be schema_version 3", "Set schema_version to 3")
expected_profiles = {"explorer", "researcher", "implementer", "verifier"}
worker_profiles = model_policy.get("worker_profiles", {})
check(set(worker_profiles) == expected_profiles, "WORKER_PROFILES", "model-routing.json missing required worker profiles", f"Define {sorted(expected_profiles)}")
for pname, prof in worker_profiles.items():
    check(prof.get("dispatch") == "native_subagent" and prof.get("fallback") == "inherit_parent",
          "WORKER_DISPATCH", f"{pname}: invalid dispatch or fallback", "Use dispatch='native_subagent' and fallback='inherit_parent'")
    check(prof.get("model") in model_policy.get("models", {}),
          "WORKER_MODEL", f"{pname}: model not declared in models map", "Register canonical model in models")
check(set(model_policy.get("host_adapters", {})) == {"claude", "cursor"},
      "HOST_ADAPTERS", "host_adapters must be claude and cursor only", "Keep exactly claude and cursor in host_adapters")
for hname, adapter in model_policy.get("host_adapters", {}).items():
    check(set(adapter.get("worker_profiles", {})) == expected_profiles,
          "HOST_WORKER_MAP", f"{hname}: incomplete worker_profiles mapping", f"Map all {sorted(expected_profiles)}")
for rname in ("intent", "spec", "architect"):
    rpol = model_policy.get("roles", {}).get(rname, {})
    check(rpol.get("model") == "claude-opus-5-5" and rpol.get("effort_policy") == "host_default" and rpol.get("agent") == "sdlc-opus-stage",
          "ROLE_ROUTING", f"{rname}: unexpected planning role model policy", "Route planning roles to claude-opus-5-5 via sdlc-opus-stage with host_default")

# 5. Eval contract parity
for contract_error in validate_contracts(
        read_json(ROOT / "tests/evals/scenarios.json"),
        read_json(ROOT / "tests/evals/host_cases.json")):
    lint_error("EVAL_CONTRACT", contract_error, "Align scenarios.json and host_cases.json contracts")

# 6. Validate present agent & skill files (frontmatter, read-only guards, link hygiene, forbidden tokens)
reviewer_agent = PLUGIN / "agents/sdlc-reviewer.md"
if reviewer_agent.is_file():
    parts = reviewer_agent.read_text(encoding="utf-8").split("---", 2)
    rev_front = parts[1] if len(parts) >= 3 else ""
    check("tools: Read, Grep, Glob" in rev_front and "readonly: true" in rev_front,
          "REVIEWER_READONLY", "sdlc-reviewer.md must enforce read-only tools in Claude and Cursor",
          "Include 'tools: Read, Grep, Glob' and 'readonly: true' in frontmatter")

greenfield_skills = {"sdlc-new", "sdlc-gui", "sdlc-contract", "sdlc-scaffold"}
for name in greenfield_skills:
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
        if sname in greenfield_skills or sname in ("sdlc-work", "sdlc-reflect", "sdlc-correct"):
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
            for stale_tok, fix_tok in (("NOT_VERIFIED", "NOT VERIFIED"), ("NOT_RUN", "NOT RUN")):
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
