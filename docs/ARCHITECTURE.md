# Workflow architecture

The [Coordinator](../plugins/ai-sdlc/skills/sdlc-work/SKILL.md) selects [Quick, Standard or Extended](../plugins/ai-sdlc/skills/sdlc-work/references/modes.md). The CLI delegates to sdlclib. Routing resolves inline roles and selects a deep reviewer for high risk. The host grants authority and supplies evidence of independence. The [Reviewer](../plugins/ai-sdlc/agents/sdlc-reviewer.md) works in a separate read-only context. The Coordinator applies [review and repair rules](../plugins/ai-sdlc/skills/sdlc-work/references/rules.md).

Standard keeps one Markdown record. Extended pins stage files, evidence and approval revisions in state.json. For Review a verified pass can move directly from in_progress to approved. Both flows recheck the source snapshot. See [task records](TASK_RECORDS.md).

Claude Code hooks summarize open records on SessionStart, ask on out-of-scope edits and warn at Stop after review drift. They never grant authority. The CLI remains usable without hooks.
