# Host installation

**Purpose:** show how to install and verify `ai-sdlc` in Claude Code and Cursor.

- **Claude Code:** run `/plugin marketplace add khanhtoanng/pirates-sdlc-plugins` and `/plugin install ai-sdlc@ai-sdlc-local` (or locally `claude --plugin-dir /path/to/plugins/ai-sdlc`). Bundled `agents/sdlc-reviewer.md` restricts the Reviewer to `Read, Grep, Glob`.
- **Cursor:** copy `plugins/ai-sdlc` to `~/.cursor/plugins/local/ai-sdlc` and reload, or add `.cursor-plugin/marketplace.json`. Bundled `agents/sdlc-reviewer.md` enforces `readonly: true`.
- **Verify** local readiness with `sdlc-setup doctor`. Test native discovery, root permissions and fresh, read-only reviewer execution separately on a disposable task. The Cursor evaluation snapshot omits templates. Cursor inherits until a live build demonstrates model selection. Claude may request the policy alias. Confirm the actual child model in host evidence. See [Migration](MIGRATION.md) for retired hosts and [Evaluation](EVALUATION.md) for benchmark runs.
