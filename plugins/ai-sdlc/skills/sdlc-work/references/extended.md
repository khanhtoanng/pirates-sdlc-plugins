# Extended loop


For Review, record Coordinator evidence and the independent verdict. From in_progress transition directly to approved after a verified pass. Drift blocks approval. Steps 3 and 4 apply to owner checkpoints. Spike may skip both experiment stages together.

1. `sdlc_core.py state-init --root <task home> --task-id <slug> --task-type <type> --edit-scope <absolute root>`. Repeat the scope for each approved repository. Keep one task home and one AC set. `state.json` lists each stage and its artifact filename.
2. Use a unique --event-id per transition and reuse it on a retry. Start the next stage with `--status in_progress`. Draft its artifact and place attachments in `evidence/<stage>/`.
3. `sdlc_core.py state-transition ... --status awaiting_human_approval`, validates and pins the files. Show the revision and **end the turn**.
4. Continue only after the owner approves that exact stage and revision (`--status approved --response-ref "<their words>"`). For changes or missing pins, reopen with `--status in_progress --bump-revision`. Obtain fresh downstream approvals.
5. If the task home is not writable, report `HANDOFF: NOT DURABLE` with a pasteable handoff.
