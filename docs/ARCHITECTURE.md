# How a task moves through Pirates

Start with [sdlc-work](../plugins/ai-sdlc/skills/sdlc-work/SKILL.md). One coordinator interprets the request and current grants, calls the CLI, runs roles and reports evidence. A role defines a decision or output. A stage records a checkpoint. A separate agent is only needed when the selected execution requires isolation.

| Request | Workflow | Completion |
|---|---|---|
| Feature | Intent → Spec → Plan → Implementation → Review | Skip settled planning outside Extended. Check every accepted criterion. |
| Bug | Diagnosis Plan → Implementation → Review | Quick allows Developer triage. Verify the original symptom and regression. |
| Spike | Scope → Research → optional Experiment Plan and Experiment → Decision | Researcher returns PROCEED, CLARIFY or STOP. Split production changes into another task. |

## Who owns each decision

| Decision | Owner and implementation |
|---|---|
| Route and checkpoint | Coordinator supplies facts to [next-action](../plugins/ai-sdlc/scripts/sdlc_core.py). Missing rules go to the owner. Risk raises mode to Extended. |
| Authority | The host enforces current permissions. The owner approves exact revisions. Plan approval alone grants no product writes. [Runtime rules](../plugins/ai-sdlc/skills/sdlc-work/references/core/runtime.md) cover repairs and escalation. |
| Execution | [Policy](../plugins/ai-sdlc/config/model-routing.json) supplies model preferences to model-route. The host selects and reports the actual model. The [planner](../plugins/ai-sdlc/agents/sdlc-planner.md) returns a draft. Only the coordinator writes authorized records. |
| Optional work | [Delegation](../plugins/ai-sdlc/skills/sdlc-work/references/practices/delegation.md) requires independent, bounded work. Start with zero optional workers. Keep coupled writes serial. |
| Verification | Developer tests each changed root. [Quality](../plugins/ai-sdlc/scripts/quality.py) checks committed policy, revision, results and log hashes. [Task records](TASK_RECORDS.md) describes manual evidence and resume. |
| Review | A fresh [reviewer](../plugins/ai-sdlc/agents/sdlc-reviewer.md) checks callers, tests and the integrated snapshot. The coordinator verifies identity, permissions and digest. Missing proof blocks completion. |
| Release | Maintainers use [paired host evaluations](EVALUATION.md) and blind human review. Experiments and reflection run separately from delivery. |

Quick stays in chat. Standard can save one task summary. Extended pins artifacts and evidence in one task home and pauses for each applicable approval. Reopen the earliest changed input and invalidate downstream approvals. Recheck the snapshot after review. On drift repeat verification and independent review. After three repairs stop for a decision. Cycles two and three must test the failed assumption.

## Optional commands

For [new projects](GREENFIELD.md), start with sdlc-new, refine UI behavior with sdlc-gui if needed, use sdlc-contract for Plan and preview first files with sdlc-scaffold. Resume through sdlc-work. For maintenance use sdlc-doctor for readiness, sdlc-setup for inspection or an approved map, sdlc-reflect for proposals and sdlc-correct for an authorized guardrail with bad and good examples.

## Rollout and rollback

Keep the existing planning control until each host independently demonstrates verified model exposure, complete required reviews, no critical or authority misses and no regression in reliability, quality, mutation detection or p95 duration. Require a lower cost or token ratio per verified task with a paired 95% upper bound below one. Count failed attempts. Report token-only gains separately. If inconclusive, retain the control. Roll back the plugin and policy together, preserve records and revalidate pending approvals and snapshots.
