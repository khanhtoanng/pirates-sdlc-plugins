# Host installation and support

The plugin provides one workflow across Claude Code and Cursor. Host integration determines how skills, agents and tools are discovered; it does not change SDLC permissions or grant project edit authority. Commands below are Linux/macOS examples; use the installed host's help when CLI behavior differs by version.

Other hosts (Codex, GitHub Copilot) are no longer supported as of 0.11.0; see the [migration guide](MIGRATION.md).

## Host capability overview

| Host | Plugin integration | Automated runner coverage | Reviewer integration |
|---|---|---|---|
| Claude Code | Native plugin via `.claude-plugin/` marketplace or `--plugin-dir` | CLI loads the native plugin | Bundled `sdlc-reviewer` agent limited to `Read, Grep, Glob`; verify fresh dispatch |
| Cursor | Native plugin via `.cursor-plugin/` (local folder or marketplace) | Runner copies skills into a fixture project | Bundled `sdlc-reviewer` agent with `readonly: true`; verify discovery and dispatch |

Plugin support does not mean every host capability is exercised by automated evaluation. The Cursor runner path tests a project-local skill snapshot; the Cursor app needs a manual discovery check. See [Evaluation](EVALUATION.md).

## Claude Code

Install persistently from the marketplace in this repository:

```text
/plugin marketplace add khanhtoanng/pirates-sdlc-plugins
/plugin install ai-sdlc@ai-sdlc-local
```

For local development, run from a project repository:

```bash
claude --plugin-dir /absolute/path/to/pirates-sdlc-plugins/plugins/ai-sdlc
```

Verify `/ai-sdlc:sdlc-work`, `/ai-sdlc:sdlc-setup`, `/ai-sdlc:sdlc-doctor`, `/ai-sdlc:sdlc-reflect` and the Reviewer are discoverable. Add only required additional roots with `--add-dir`, and verify access and project instructions. Added directories are not approval to edit them.

The marketplace catalog is `.claude-plugin/marketplace.json`; the plugin manifest is `plugins/ai-sdlc/.claude-plugin/plugin.json`. Run `/plugin marketplace update ai-sdlc-local` after pulling changes.

## Cursor

Local install:

```bash
mkdir -p ~/.cursor/plugins/local
cp -R /absolute/path/to/pirates-sdlc-plugins/plugins/ai-sdlc ~/.cursor/plugins/local/ai-sdlc
```

Inspect an existing copy before replacing it. Restart/reload Cursor, open Customize → Plugins and confirm skills and Reviewer discovery. Open required repositories in a multi-root workspace. Cloud agents may not have the same access as the local editor.

The repository also ships `.cursor-plugin/marketplace.json` so it can be added as a Cursor plugin marketplace source where your Cursor plan supports team or custom marketplaces. The plugin manifest is `plugins/ai-sdlc/.cursor-plugin/plugin.json`.

## Verify the actual workflow

Plugin discovery is only the first check. Verify skill discovery/invocation, route and mode selection, available tools and repository roots, actual Developer/Reviewer handoffs, Reviewer independence, and durable records under the selected `.sdlc/changes/<task-id>/` task home.

The Markdown adapters under `plugins/ai-sdlc/skills/sdlc-work/references/hosts/` are runtime instructions for the Coordinator, not installation guides.