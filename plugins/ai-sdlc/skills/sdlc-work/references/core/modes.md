# Modes — pick the rigor level

**Purpose:** choose how much analysis and human approval a task gets. Every mode keeps the same permissions, testing and independent review.

| Mode | Use when | Human checkpoints | Record |
|---|---|---|---|
| `quick` | Clear contract, existing pattern, low risk | Only material questions | None unless asked |
| `standard` | Some design, unclear ACs or several components | Only consequential WHAT / HOW / scope decisions | `.sdlc/changes/<task-id>/task.md` when work spans sessions or repos |
| `extended` | High risk, complex, or the user asks for it | Approve every stage revision | `state.json` + one artifact per stage |

`auto` picks the smallest safe mode. Explicit `extended` is never downgraded. Escalate (and say why) on irreversible data, security, breaking-contract or rollout risk. Several repos alone is not a reason to escalate.

## Extended loop

Every Feature and Bug checkpoint is mandatory, even with routine inline planning. Spike may skip both experiment stages together.

1. `sdlc_core.py state-init --root <task home> --task-id <slug> --task-type <type> --edit-scope <absolute root>`. Repeat the scope for each approved repository. Keep one task home and one AC set. `state.json` lists each stage and its artifact filename.
2. Start the next stage with `--status in_progress`. Draft its artifact and place attachments in `evidence/<stage>/`.
3. `sdlc_core.py state-transition ... --status awaiting_human_approval`, validates and pins the files. Show the revision and **end the turn**.
4. Continue only after the owner approves that exact stage and revision (`--status approved --response-ref "<their words>"`). For changes or missing pins, reopen with `--status in_progress --bump-revision`. Obtain fresh downstream approvals.
5. If the task home is not writable, report `HANDOFF: NOT DURABLE` with a pasteable handoff.
