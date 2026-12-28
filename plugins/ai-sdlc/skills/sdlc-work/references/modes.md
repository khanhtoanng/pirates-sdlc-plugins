# Modes — pick the rigor level

**Purpose:** choose how much analysis and human approval a task gets. Every mode keeps the same permissions, testing and independent review.

| Mode | Use when | Human checkpoints | Record |
|---|---|---|---|
| `quick` | Clear contract, existing pattern, low risk | Only material questions | None unless asked |
| `standard` | Some design, unclear ACs or several components | One design checkpoint per revision when required | `.sdlc/changes/<task-id>/task.md` when work spans sessions, roots or a checkpoint turn |
| `extended` | High risk, complex, or the user asks for it | Owner approves each revision except independent Review | `state.json` + one artifact per stage |

`auto` picks the smallest safe mode. Explicit `extended` is never downgraded. Escalate (and say why) on irreversible data, security, breaking-contract or rollout risk. Several repos alone is not a reason to escalate.
