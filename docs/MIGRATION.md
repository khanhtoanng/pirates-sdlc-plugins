# Migration to 0.17.0-rc.1

| Previous command | Current command |
|---|---|
| sdlc-work | sdlc-work |
| sdlc-doctor | sdlc-setup doctor |
| sdlc-setup map | sdlc-setup inspect (read live files) |
| sdlc-reflect / sdlc-correct | sdlc-learn propose / enforce |
| sdlc-new / sdlc-gui / sdlc-contract / sdlc-scaffold | sdlc-greenfield new / gui / contract / scaffold |

Remove saved references to sdlc-opus-stage and sdlc-planner. Use schema 5 with families.deep and host_adapters. Planning is inline. Only sdlc-reviewer is dispatched.

Keep existing Extended records and verify old digests without --baseline. Free-form task.md files give TASK_FRONTMATTER. Preserve the original and use task-init with a fresh ID, then carry accepted ACs into the new template. See [Standard](../plugins/ai-sdlc/skills/sdlc-work/references/standard.md).

## Earlier migrations

# Migration guide

## Planning and setup

Replace the installed plugin and policy together. Use --risk low|high for model selection.

The deprecated setup `configure` operation has been removed. Existing workspace YAML stays untouched. Resume at the recorded revision. No task or approval rewrite is required. Recheck the live snapshot before relying on an older review.

## From 0.10.x to 0.11.0 (Claude Code and Cursor only)

Codex and GitHub Copilot are no longer supported. If you installed the plugin there:

- **Codex:** run `codex plugin remove ai-sdlc` and remove the `ai-sdlc-local` marketplace; delete any copied `~/.agents/skills/sdlc-*` or project `.agents/skills/sdlc-*` snapshots.
- **GitHub Copilot (CLI / VS Code):** uninstall `ai-sdlc` with `copilot plugin uninstall ai-sdlc` or from Chat Customizations → Plugins, and remove any `chat.pluginLocations` entry.
- **Claude Code / Cursor:** no action beyond updating; `/plugin marketplace update ai-sdlc-local` refreshes Claude Code, and Cursor's local copy must be replaced (see [Hosts](HOSTS.md)). Task records under `.sdlc/changes/` are unchanged.
- Stay on tag/commit `0.10.1` if you still need Codex or Copilot.

## From 0.8.0 to the canonical task-record layout

New durable plugin-generated records use one canonical location:

```text
.sdlc/changes/<task-id>/
```

Quick creates no record by default. Standard uses one compact `task.md` when continuity is needed. Extended requires `state.json` and applicable stage artifacts.

External issues, tickets, PRs and ADRs remain request/source references. They are no longer alternate locations for plugin state or stage artifacts.

### Existing tasks

Do not automatically move, rename or rewrite an existing task record. Do not treat an approval for an earlier artifact revision as approval of a moved or changed artifact.

When resuming a task created before this policy:

1. Identify its existing record and verify task identity, artifact revisions, approval references and source/snapshot context.
2. Continue in the original location only when the record is unambiguous and its state can be safely verified.
3. Otherwise ask the owner to explicitly migrate it to `.sdlc/changes/<task-id>/`.
4. Preserve the old record until the owner confirms the new record is complete. Do not maintain two active state stores.

### Updating the plugin

Replace the installed plugin and reload the host. Existing project files are not rewritten automatically. The plugin does not generate project harness files or change host settings by default.

For installation, see [Hosts](HOSTS.md). For the new layout and resume behavior, see [Task records](TASK_RECORDS.md).

## Evidence-bound review

Before upgrading, preserve incomplete task records. Standard records missing a baseline identity need a new task and baseline taken before further edits. Never recapture prior edits as if unrelated. A pending design without submission pins needs a new revision. Existing passes without a trusted dispatch export require a fresh review. Extended tasks can reopen the first affected stage with --bump-revision. Provide nonempty local logs for manual checks, then follow [Host review export](HOSTS.md#independent-review-export). Quick uses temporary files outside the project for this verification.
