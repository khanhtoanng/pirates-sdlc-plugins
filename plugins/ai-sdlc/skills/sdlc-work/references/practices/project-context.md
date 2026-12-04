# Project context map

Use this practice when a repository contains .ai-sdlc/context/manifest.json. The map is an optional navigation aid, not a prerequisite for work or a source of authority.

## Trust and freshness

1. Read index.md and manifest.json before opening other generated context files.
2. Confirm the manifest belongs to the current repository/workspace root and inspect its source revision and source-file list.
3. Recheck relevant source paths and recorded Git blob IDs when available. If the source revision changed, a referenced file is dirty/missing, or freshness cannot be verified, label the affected context STALE or NOT VERIFIED and inspect live sources. Do not treat an old map as current evidence.
4. Source code, current project instructions, accepted requirements, approved plans and current Git snapshots remain authoritative. Generated context never grants access or edit permission.
5. If the map is absent or incomplete, continue normal task-specific discovery. Do not generate or update it during sdlc-work; sdlc-setup map owns generation.

## Select context by role

- **Intent / Spec:** use the index to locate existing product, domain and contract documentation. Owner decisions and accepted requirements remain authoritative.
- **Architect:** use the map to find candidate entry points, modules, contracts and tests. Trace the relevant live code path, callers/consumers and test seams before planning. Keep only task-relevant findings.
- **Developer:** consume the Architect's relevant paths, symbols, flow, contracts and test commands. Reopen them on the current worktree before editing; report mismatches and newly discovered dependencies.
- **Reviewer:** use the map only to navigate. Independently inspect the current diff, important callers, contracts and tests. Do not accept generated summaries as proof.

## Task context handoff

Pass a compact context handoff through the existing plan or task record; do not create another task-state store or copy the whole map into prompts. Include only:

- Relevant repository-relative paths and symbols.
- Verified execution/data flow and affected contracts.
- Relevant test files and exact commands, when known.
- Material dependencies, assumptions and UNKNOWN items.
- Source revision/snapshot used and any freshness limitation.

Every claim should be marked OBSERVED, INFERRED or UNKNOWN and point to its source path. Recheck all implementation-critical claims against the live repository.

## Generated bundle contract

The setup skill may propose this compact bundle in one selected workspace root:

    .ai-sdlc/context/
      index.md
      architecture.md
      testing.md
      contracts.md       # only when useful evidence exists
      manifest.json

The index is the entry point. Keep each document concise and link to source files instead of copying their contents. Describe only observed technology, entry points, module responsibilities, important flows, contracts, tests and useful commands. Qualify inferences and list material unknowns; omit unsupported sections rather than inventing content.

The manifest records schema version, generator/plugin version, generation time, overall freshness, repository roots, source revisions, source paths and Git blob IDs when available, dirty source paths, and generated files. Use this minimal shape:

```json
{
  "schema_version": 1,
  "generated_by": { "plugin": "ai-sdlc", "version": "<version>" },
  "generated_at": "<ISO-8601>",
  "freshness": "verified",
  "roots": [
    {
      "alias": "<root>",
      "path": "<workspace-relative path>",
      "source_revision": "abc123...",
      "dirty_source_paths": [],
      "source_files": [
        { "path": "<repository-relative path>", "blob_sha": "def456...", "status": "clean" }
      ]
    }
  ],
  "generated_files": ["index.md", "architecture.md", "testing.md"]
}
```

Use `freshness` values `verified` or `not_verified`; source-file status values are `clean`, `dirty` or `unavailable`. Keep source-file lists scoped to the evidence used, not every repository file. If the host cannot capture a reliable source identity, record freshness as NOT VERIFIED. Do not claim the map is current based only on its existence.

Do not generate AGENTS.md, CLAUDE.md, host rules, hooks, MCP configuration, code, tests or dependencies as part of this bundle. Do not overwrite manually maintained files.