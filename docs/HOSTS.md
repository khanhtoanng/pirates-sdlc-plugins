# Host installation

**Purpose:** show how to install and verify `ai-sdlc` in Claude Code and Cursor.

- **Claude Code:** run `/plugin marketplace add khanhtoanng/pirates-sdlc-plugins` and `/plugin install ai-sdlc@ai-sdlc-local` (or locally `claude --plugin-dir /path/to/plugins/ai-sdlc`). Bundled `agents/sdlc-reviewer.md` restricts the Reviewer to `Read, Grep, Glob`.
- **Cursor:** copy `plugins/ai-sdlc` to `~/.cursor/plugins/local/ai-sdlc` and reload, or add `.cursor-plugin/marketplace.json`. Bundled `agents/sdlc-reviewer.md` enforces `readonly: true`.
- **Verify** local readiness with `sdlc-setup doctor`. Test native discovery, root permissions and fresh, read-only reviewer execution separately on a disposable task. The Cursor evaluation snapshot omits templates. Cursor inherits until a live build demonstrates model selection. Claude may request the policy alias. Confirm the actual child model in host evidence. See [Migration](MIGRATION.md) for retired hosts and [Evaluation](EVALUATION.md) for benchmark runs.

## Independent review export

The host integration owns `SDLC_REVIEW_DIR`, an absolute directory outside all project and Quick evidence roots. Provide a read-only mount to the coordinator. Retain one filtered UTF-8 JSONL file named `<dispatch-id>.jsonl` per review. The host must control the environment and export permissions. The CLI checks consistency, not authorship of arbitrary files writable by an agent. Never create a receipt from an assistant reply. Keep credentials, prompts and unrelated tool calls out of the export.

1. Start Standard review with `task-update --task-file <file> --stage review --verdict PENDING` or start Extended review in progress. Run `review-packet --task-file <file>` or `review-packet --task-dir <dir>`. It prints snapshot_sha256 and packet_sha256. The second value binds the snapshot to the selected roots, design and verified implementation evidence.
2. The host passes both values to a fresh, read-only sdlc-reviewer. Export the request, observed child start and final child result in order. Claude-style assistant message.content tool_use and Cursor-style top-level tool_call with arguments are accepted alongside normalized envelopes. Map host fields only when actually observed. The following is the wire format, with placeholder digests.
3. For Standard pass the dispatch ID as --independence and the snapshot as --review-snapshot. Extended includes one `Dispatch: <id>` line in Review. Resume and completion reread the original export. If the export expires, restore it from the trusted host or reopen for fresh review.

```jsonl
{"type":"tool_call","id":"r1","name":"spawn_agent","arguments":{"subagent_type":"sdlc-reviewer","snapshot_sha256":"<source>","packet_sha256":"<packet>"}}
{"type":"agent.started","tool_use_id":"r1","agent_id":"child1","subagent_type":"sdlc-reviewer","readonly":true,"fresh_context":true}
{"type":"agent.completed","agent_id":"child1","status":"completed","snapshot_sha256":"<source>","packet_sha256":"<packet>","verdict":"AI PASS"}
```

This is an adapter contract. Installing the plugin alone does not provision a trusted exporter. Missing capabilities, conflicting events, unreadable exports or a different packet leave review pending. Historical unverified passes require new review. Offline fixtures exercise both envelope formats. Live host versions need separate validation.
