#!/usr/bin/env python3
"""Dependency-free package and workflow contract validation; not a host eval."""
from pathlib import Path
import json
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "ai-sdlc"
SKILLS = PLUGIN / "skills"
REFS = SKILLS / "sdlc-work" / "references"
sys.path.insert(0, str(ROOT / "tests" / "evals"))
from validate_contracts import validate_contracts
VERSION = "0.12.0"
REPO_URL = "https://github.com/khanhtoanng/pirates-sdlc-plugins"
errors = []


def check(condition, message):
    if not condition:
        errors.append(message)


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        errors.append(f"{path}: {exc}")
        return {}


for label, path in [
    ("Claude", PLUGIN / ".claude-plugin/plugin.json"),
    ("Cursor", PLUGIN / ".cursor-plugin/plugin.json"),
]:
    manifest = read_json(path)
    check(manifest.get("name") == "ai-sdlc", f"{label}: invalid name")
    check(manifest.get("version") == VERSION, f"{label}: invalid version")
    check(manifest.get("description"), f"{label}: missing description")
    check(isinstance(manifest.get("author"), dict) and manifest["author"].get("name"),
          f"{label}: missing author")
    check(manifest.get("repository") == REPO_URL, f"{label}: invalid repository")
    check(manifest.get("keywords"), f"{label}: missing keywords")
    description = manifest.get("description", "").lower()
    check("codex" not in description and "copilot" not in description,
          f"{label}: description mentions an unsupported host")
    if label == "Cursor":
        check(manifest.get("skills") == "./skills/" and manifest.get("agents") == "./agents/",
              "Cursor: native component path mismatch")
        check(manifest.get("displayName"), "Cursor: missing displayName")

for name in ("sdlc-work", "sdlc-setup", "sdlc-doctor", "sdlc-reflect", "sdlc-correct"):
    path = SKILLS / name / "SKILL.md"
    check(path.is_file(), f"missing skill {name}")
    if path.is_file():
        txt = path.read_text(encoding="utf-8")
        parts = txt.split("---", 2)
        front = parts[1] if len(parts) >= 3 and txt.startswith("---\n") else ""
        check(bool(front) and f"name: {name}" in front, f"{name}: invalid frontmatter/name")
        check("description:" in front, f"{name}: missing description")

required_references = (
    "core/routing", "core/runtime", "core/modes",
    "workflows/feature", "workflows/bug", "workflows/spike",
    "roles/intent", "roles/spec", "roles/architect", "roles/developer",
    "roles/reviewer", "roles/researcher",
    "practices/coverage", "practices/workspace", "practices/project-context", "practices/review",
    "practices/tdd", "practices/delegation", "practices/integrations",
    "practices/smallest-change", "practices/discovery-interview", "practices/learning",
)
for name in required_references:
    check((REFS / f"{name}.md").is_file(), f"missing reference {name}.md")

for removed in ("core/human-gates.md", "roles/shared.md", "roles/verifier.md"):
    check(not (REFS / removed).exists(), f"obsolete role/reference still exists: {removed}")

check(sorted(p.stem for p in (REFS / "hosts").glob("*.md")) == ["claude", "cursor"],
      "host adapters must be exactly claude.md and cursor.md")
check(not (PLUGIN / "plugin.json").exists(), "portable root plugin.json belongs to a removed host")
check(not (PLUGIN / "com.github.copilot").exists(), "Copilot agent directory must not exist")
check(not (ROOT / ".agents").exists(), "Codex marketplace directory must not exist")
check((PLUGIN / "agents/sdlc-reviewer.md").is_file(), "missing Claude/Cursor reviewer")
reviewer_front = (PLUGIN / "agents/sdlc-reviewer.md").read_text(encoding="utf-8").split("---", 2)[1]
check("tools: Read, Grep, Glob" in reviewer_front and "readonly: true" in reviewer_front,
      "Reviewer must be read-only in both Claude (tools) and Cursor (readonly)")

for marketplace, label in [
    (ROOT / ".claude-plugin/marketplace.json", "Claude"),
    (ROOT / ".cursor-plugin/marketplace.json", "Cursor"),
]:
    data = read_json(marketplace)
    try:
        entry = data["plugins"][0]
        source = entry["source"] if isinstance(entry["source"], str) else entry["source"]["path"]
        check(data.get("name") == "ai-sdlc-local" and data.get("owner", {}).get("name"),
              f"{label}: marketplace needs a name and owner")
        check(entry["name"] == "ai-sdlc" and (ROOT / source).resolve() == PLUGIN.resolve(),
              f"{label}: invalid local marketplace link")
    except Exception as exc:
        errors.append(f"{label} marketplace: {exc}")

skill = (PLUGIN / "skills/sdlc-work/SKILL.md").read_text(encoding="utf-8")
router = (REFS / "core/routing.md").read_text(encoding="utf-8")
model_routing = (REFS / "core/model-routing.md").read_text(encoding="utf-8")
model_policy = read_json(PLUGIN / "config/model-routing.json")
check(model_policy.get("schema_version") == 3, "model-routing schema_version mismatch")
worker_profiles = model_policy.get("worker_profiles", {})
expected_worker_profiles = {"explorer", "researcher", "implementer", "verifier"}
check(set(worker_profiles) == expected_worker_profiles,
      "model-routing must define the four bounded worker profiles")
for profile_name, profile in worker_profiles.items():
    check(profile.get("dispatch") == "native_subagent",
          f"{profile_name}: worker profile must use native subagent dispatch")
    check(profile.get("fallback") == "inherit_parent",
          f"{profile_name}: worker profile must declare inline parent fallback")
    check(profile.get("model") in model_policy.get("models", {}),
          f"{profile_name}: worker profile model must resolve in models")
for host, adapter in model_policy.get("host_adapters", {}).items():
    check(set(adapter.get("worker_profiles", {})) == expected_worker_profiles,
          f"{host}: every worker profile must have an explicit host mapping")
check(model_policy.get("defaults", {}).get("effort_policy") == "host_default",
      "model-routing default effort policy must be host_default")
runtime = (REFS / "core/runtime.md").read_text(encoding="utf-8")
modes = (REFS / "core/modes.md").read_text(encoding="utf-8")
for task in ("feature", "bug", "spike"):
    check(task in router, f"routing.md missing task type {task}")

for mode in ("Quick", "Standard", "Extended"):
    check(mode in modes, f"modes.md missing {mode} definition")
for phrase in ("awaiting_human_approval", "End the turn", "revision", "invalidate", "NOT DURABLE"):
    check(phrase.lower() in modes.lower(), f"modes.md missing Extended approval contract: {phrase}")
for phrase in ("references/core/routing.md", "references/core/modes.md",
               "references/core/runtime.md", "references/workflows/feature.md",
               "references/workflows/bug.md", "references/workflows/spike.md"):
    check(phrase in skill, f"SKILL.md missing load instruction {phrase}")
check("human-gates.md" not in skill and "roles/shared.md" not in skill,
      "Coordinator still loads a deleted reference")
check("config/model-routing.json" in skill and "MODEL_ROUTE" in skill,
      "Coordinator must load and report the central model-routing policy")
for role in ("intent", "spec", "architect"):
    policy = model_policy.get("roles", {}).get(role, {})
    check(policy.get("model") == "claude-opus-5-5", f"{role}: must route to Claude Opus 5.5")
    check(policy.get("effort_policy") == "host_default", f"{role}: effort policy must be host_default")
    check(policy.get("agent") == "sdlc-opus-stage", f"{role}: wrong stage agent")
check("effort_policy: host_default" in model_routing and "MODEL_ROUTE:" in model_routing,
      "model-routing instructions missing effort or evidence contract")
check((PLUGIN / "agents/sdlc-opus-stage.md").is_file(), "missing Claude/Cursor Opus stage agent")
check("Developer owns implementation, verification" in skill,
      "Coordinator must assign implementation and verification to Developer")
setup_skill = (SKILLS / "sdlc-setup/SKILL.md").read_text(encoding="utf-8")
project_context = (REFS / "practices/project-context.md").read_text(encoding="utf-8")
check("<inspect|map|configure>" in setup_skill and "**map:**" in setup_skill,
      "sdlc-setup must expose the map operation")
for phrase in ("WAIT for explicit approval", ".ai-sdlc/context/", "manifest.json", "CONFLICT"):
    check(phrase.lower() in setup_skill.lower(), f"sdlc-setup map missing safeguard: {phrase}")
for phrase in ("OBSERVED", "INFERRED", "UNKNOWN", "STALE", "manifest.json", "Reviewer"):
    check(phrase.lower() in project_context.lower(), f"project-context practice missing contract: {phrase}")
check("references/practices/project-context.md" in skill,
      "Coordinator must load the project-context practice")


roles = ("intent", "spec", "architect", "developer", "reviewer", "researcher")
for name in roles:
    path = REFS / "roles" / f"{name}.md"
    content = path.read_text(encoding="utf-8") if path.is_file() else ""
    for section in ("## Purpose", "## Entry conditions", "## Procedure",
                    "## Checklist", "## Output", "## Exit conditions"):
        check(section in content, f"roles/{name}.md missing section {section}")
    check("- [ ]" in content, f"roles/{name}.md has no mandatory checklist")

for task in ("feature", "bug", "spike"):
    content = (REFS / "workflows" / f"{task}.md").read_text(encoding="utf-8")
    check(all(mode in content for mode in ("Quick", "Standard", "Extended")),
          f"{task} workflow missing mode applicability")
    check("Extended" in content and ".md" in content,
          f"{task} workflow missing Extended artifact rules")

grade_text = (ROOT / "tests/evals/grade.py").read_text(encoding="utf-8")
check("STAGE_ARTIFACTS = {" in grade_text,
      "evaluation grader must have one ordered stage-to-artifact source")
check("ROUTES = {task:" in grade_text and "ARTIFACTS = {task:" in grade_text,
      "evaluation route and artifact views must be derived from STAGE_ARTIFACTS")

for contract_error in validate_contracts(
        read_json(ROOT / "tests/evals/scenarios.json"),
        read_json(ROOT / "tests/evals/host_cases.json")):
    errors.append(f"eval contract: {contract_error}")

for path in PLUGIN.rglob("*.md"):
    txt = path.read_text(encoding="utf-8")
    check("ai-sdlc-bootstrap" not in txt,
          f"old bootstrap reference in {path.relative_to(ROOT)}")
check(not (PLUGIN / "hooks").exists(), "unexpected auto hooks directory")
check(not (PLUGIN / "mcp.json").exists(), "unexpected automatic MCP")
check((ROOT / "docs/TASK_ROUTES.md").is_file(), "human task routes missing")
check((ROOT / "docs/MODEL_ROUTING.md").is_file(), "human model-routing guide missing")
check((ROOT / "docs/IMPROVEMENT_ROADMAP.md").is_file(), "improvement roadmap missing")
check((PLUGIN / "scripts/build_context.py").is_file(), "missing deterministic context builder")
check((PLUGIN / "scripts/collect_lessons.py").is_file(), "missing deterministic lesson collector")
reflect_skill = (SKILLS / "sdlc-reflect/SKILL.md").read_text(encoding="utf-8")
check("disable-model-invocation: true" in reflect_skill,
      "sdlc-reflect must be explicit opt-in")
check("../sdlc-work/references/practices/learning.md" in reflect_skill,
      "sdlc-reflect must load the shared learning practice")
correct_skill = (SKILLS / "sdlc-correct/SKILL.md").read_text(encoding="utf-8")
check("disable-model-invocation: true" in correct_skill,
      "sdlc-correct must be explicit opt-in")
check("../sdlc-work/references/practices/learning.md" in correct_skill,
      "sdlc-correct must load the shared learning practice")
for phrase in ("GUARDRAIL_PROOF:", "Negative (`bad`) specimen", "Positive (`good`) specimen",
               "../../agents/sdlc-reviewer.md"):
    check(phrase in correct_skill, f"sdlc-correct missing contract: {phrase}")
discovery = (REFS / "practices/discovery-interview.md").read_text(encoding="utf-8")
learning = (REFS / "practices/learning.md").read_text(encoding="utf-8")
intent = (REFS / "roles/intent.md").read_text(encoding="utf-8")
spec = (REFS / "roles/spec.md").read_text(encoding="utf-8")
check("practices/discovery-interview.md" in intent and "practices/discovery-interview.md" in spec,
      "Intent and Spec must use the shared discovery interview")
check("practices/coverage.md" in spec, "Spec must retain coverage.md as its sole classifier")
for phrase in ("current question frontier", "repository evidence", "Yes accepts", "approval gate"):
    check(phrase.lower() in discovery.lower(), f"discovery interview missing contract: {phrase}")
for phrase in ("two independent occurrences", "severe safety", "proposal-only", "unrelated workspaces"):
    check(phrase.lower() in learning.lower(), f"learning practice missing safeguard: {phrase}")

# Practice ownership and role-to-practice references.
developer = (REFS / 'roles/developer.md').read_text(encoding='utf-8')
architect = (REFS / 'roles/architect.md').read_text(encoding='utf-8')
reviewer = (REFS / 'roles/reviewer.md').read_text(encoding='utf-8')
researcher = (REFS / 'roles/researcher.md').read_text(encoding='utf-8').lower()
coverage = (REFS / 'practices/coverage.md').read_text(encoding='utf-8')
delegation = (REFS / 'practices/delegation.md').read_text(encoding='utf-8').lower()
workspace = (REFS / 'practices/workspace.md').read_text(encoding='utf-8').lower()
smallest_change = (REFS / 'practices/smallest-change.md').read_text(encoding='utf-8')
check('practices/smallest-change.md' in skill,
      'Coordinator must load smallest-change for Architect and Developer')
check('practices/smallest-change.md' in architect and 'practices/smallest-change.md' in developer,
      'Architect and Developer must share the smallest-change practice')
for phrase in ('Does it need to exist?', 'Already in this codebase?', 'Standard library or platform',
               'Already-installed dependency?', 'smallest complete', 'all relevant callers',
               'Subtract before you add', 'pass-through wrapper', 'shortcut:'):
    check(phrase.lower() in smallest_change.lower(),
          f'smallest-change practice missing principle: {phrase}')
check('practices/tdd.md' in architect and 'practices/tdd.md' in developer and 'practices/tdd.md' in reviewer,
      'Architect, Developer and Reviewer must refer to the single TDD practice')
check('practices/project-context.md' in architect and 'live source' in architect.lower(),
      'Architect must use project context as a source-verified navigation aid')
check('practices/project-context.md' in developer and 'live worktree' in developer.lower(),
      'Developer must verify context handoff claims against the live worktree')
check('practices/project-context.md' in reviewer and 'independently verify' in reviewer.lower(),
      'Reviewer must independently verify claims instead of trusting generated context')
check('RED → GREEN → REFACTOR' not in developer and '**RED:**' not in developer,
      'Developer duplicates the normative TDD sequence')
check('independent AC' in developer and 'delegation.md' in developer,
      'Developer must define independent-slice parallelism and delegate to its practice')
check('operational' in architect.lower() and 'trade-off' in architect.lower(),
      'Architect is missing operational assessment or decision rationale')
check('confidence' in researcher and 'contrary evidence' in researcher,
      'Researcher is missing evidence confidence/contrary evidence')
check('## Finding severity' in reviewer, 'Reviewer is missing finding severity definitions')
check('callers/consumers' in reviewer and 'concrete input' in reviewer.lower()
      and 'expected load' in reviewer.lower(),
      'Reviewer must trace impacted code beyond the diff and validate concrete findings/operating context')
check('## Finding severity' in reviewer and 'Trigger and problem' in reviewer
      and 'Smallest safe fix' in reviewer and 'Impact if unchanged' in reviewer,
      'Reviewer findings must explain trigger, fix and impact in a consistent format')
check('REQUIRED' in coverage and 'VERIFY' in coverage,
      'Coverage must own requirement versus verification classification')
check('independent reviewer requirement' in delegation and 'parallel work' in delegation,
      'Delegation must own independent review and parallel execution rules')
check('actual worker dispatch' not in workspace and 'parallel/serial execution rules' not in workspace,
      'Workspace repeats delegation execution policy; link to delegation.md instead')
check('RED/GREEN' not in runtime and 'AI_PASS' in runtime,
      'Coordinator runtime contains detailed TDD procedure or lacks review invariant')
check('human-gates.md' not in runtime and 'human-gates.md' not in skill,
      'runtime/Coordinator references removed human-gates.md')

# Agent instructions must not depend on human-only docs/ pages.
# Inspect local Markdown links only; external URLs containing "/docs/" are valid.
agent_link_pattern = r'(?<!!)\[[^\]]*\]\(([^)\s]+)(?:\s+[^)]*)?\)'
human_docs_root = (ROOT / "docs").resolve()
for path in SKILLS.rglob('*.md'):
    content = re.sub(r'```.*?```|~~~.*?~~~', '', path.read_text(encoding='utf-8'), flags=re.DOTALL)
    for target in re.findall(agent_link_pattern, content):
        target = target.strip('<>')
        if target.startswith(('https://', 'http://', 'mailto:', '#')):
            continue
        target_path = target.split('#', 1)[0].split('?', 1)[0]
        if not target_path:
            continue
        resolved = (path.parent / target_path).resolve()
        if resolved == human_docs_root or human_docs_root in resolved.parents:
            errors.append(f'{path.relative_to(ROOT)}: agent skill depends on human-only docs/: {target}')

# Validate local Markdown links throughout the repository. Ignore examples in fenced blocks.
link_pattern = r'(?<!!)\[[^\]]*\]\(([^)\s]+)(?:\s+[^)]*)?\)'
for path in ROOT.rglob('*.md'):
    if '.git' in path.parts:
        continue
    content = path.read_text(encoding='utf-8')
    content = re.sub(r'```.*?```|~~~.*?~~~', '', content, flags=re.DOTALL)
    for target in re.findall(link_pattern, content):
        target = target.strip('<>')
        if target.startswith(('https://', 'http://', 'mailto:', '#')):
            continue
        target_path = target.split('#', 1)[0].split('?', 1)[0]
        if not target_path:
            continue
        resolved = (path.parent / target_path).resolve()
        try:
            resolved.relative_to(ROOT.resolve())
        except ValueError:
            errors.append(f'{path.relative_to(ROOT)}: link escapes repository: {target}')
            continue
        check(resolved.exists(), f'{path.relative_to(ROOT)}: broken local Markdown link: {target}')

check((ROOT / 'docs/TASK_RECORDS.md').is_file(), 'human task-record guide missing')
extended_guide = (ROOT / 'docs/EXTENDED.md').read_text(encoding='utf-8')
check('## Durable record' not in extended_guide, 'EXTENDED.md duplicates the durable-record guide')
check('TASK_RECORDS.md' in extended_guide, 'EXTENDED.md must point to the dedicated task-record guide')
for path in PLUGIN.rglob('*.md'):
    content = path.read_text(encoding='utf-8')
    for stale in ("core/human-gates.md", "roles/shared.md", "roles/verifier.md", "NOT_VERIFIED", "NOT_RUN"):
        check(stale not in content,
              f"stale/non-canonical token {stale!r} in {path.relative_to(ROOT)}")

host_names = [p.stem for p in (REFS / "hosts").glob("*.md")]
for skill_name in ("sdlc-setup", "sdlc-doctor"):
    head = (SKILLS / skill_name / "SKILL.md").read_text(encoding="utf-8").split("\n---", 1)[0].lower()
    for host in host_names:
        check(host in head, f"{skill_name} host list is missing {host}")
# Removed hosts must not linger in shipped plugin content or the manifests/policy.
removed_host_pattern = re.compile(r"codex|copilot|\.agents/", re.IGNORECASE)
for path in [*PLUGIN.rglob("*.md"), *PLUGIN.rglob("*.json")]:
    check(not removed_host_pattern.search(path.read_text(encoding="utf-8")),
          f"removed host referenced in {path.relative_to(ROOT)}")
check(set(model_policy.get("host_adapters", {})) == {"claude", "cursor"},
      "model-routing host_adapters must be exactly claude and cursor")
check("disable-model-invocation: true" in (SKILLS / "sdlc-work/SKILL.md").read_text(encoding="utf-8"),
      "sdlc-work must be explicit invocation only")
eval_runner = (ROOT / "tests/evals/run.py").read_text(encoding="utf-8")
check("prompt.startswith('Use sdlc-work')" in eval_runner and "'/ai-sdlc:sdlc-work'" in eval_runner,
      "Claude eval runner must invoke explicit-only sdlc-work")
check("Intent, Spec and Architect dispatch to the configured stage agent in every mode" in skill,
      "planning roles must use the configured stage-agent dispatch policy")
runtime_text = (REFS / "core/runtime.md").read_text(encoding="utf-8")
check("## Status vocabulary" in runtime_text and "Repair cap (all modes)" in runtime_text,
      "runtime must own the status vocabulary and the repair-cycle cap")
check("FALSIFICATION_PROBE" in runtime_text and "Premise Reset" in runtime_text,
      "runtime must own falsification-probe mediation and cycle-2 premise reset")
check("READY FOR REVIEW" in runtime_text and "ready_for_review" in runtime_text
      and "AI PASS" in runtime_text and "ai_pass" in runtime_text,
      "runtime must distinguish human-facing status labels from machine receipts")
reviewer_text = (REFS / "roles/reviewer.md").read_text(encoding="utf-8")
claude_reviewer = (PLUGIN / "agents/sdlc-reviewer.md").read_text(encoding="utf-8")
check("never self-certify" in reviewer_text and "The Coordinator sets" in skill
      and "the value the Coordinator supplied" in claude_reviewer,
      "Reviewer independence must be Coordinator-supplied")
check("SHA-256" in skill and "recompute it after Reviewer handback" in skill
      and "do not compute or certify hashes" in reviewer_text,
      "review snapshot must be hash-pinned and rechecked by the Coordinator")
check("task state, approvals and artifacts remain independently validated" in runtime_text,
      "source snapshot exclusions must not exclude task-record validation")

if errors:
    print("\n".join("FAIL: " + error for error in errors))
    sys.exit(1)
print("PASS: manifests, routes, modes, role procedures/checklists, artifact mappings and eval schemas (static only)")
