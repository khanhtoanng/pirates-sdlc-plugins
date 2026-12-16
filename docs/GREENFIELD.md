# Greenfield pilot

Use this route when the team must agree on the first observable behavior of a new application. The plugin keeps the normal Extended Feature stages. UI work contributes to Spec and contracts contribute to Plan. For an existing feature, bug or research question, continue to use `sdlc-work`.

## Try the local candidate

From the extracted repository run `claude --plugin-dir ./plugins/ai-sdlc` or use the local Cursor instructions in [Hosts](HOSTS.md). Use a disposable starter directory for a pilot. Confirm that the host lists all four greenfield skills and reports the expected plugin location. A marketplace install uses the published version.

Use these prompts in order, stopping for each decision and approval. The booking rules below are a sample product policy. Choose actual rules with the product owner.

1. `/ai-sdlc:sdlc-new booking "A visitor can book an available slot and see it after reload. Record planning artifacts under .sdlc/changes/booking in this root. No product edits."`
2. Review the proposed actor, outcome and scope. Approve Intent r1 only if it matches. Use `/ai-sdlc:sdlc-new resume booking` for the draft Spec. Decide who wins a concurrent reservation and what the other user sees.
3. `/ai-sdlc:sdlc-gui booking` for a UI product. Inspect the proposed flow and recovery behavior, then approve the exact Spec revision. A headless product can finish Spec in step 2.
4. `/ai-sdlc:sdlc-contract booking` to plan interfaces, tests, ownership and recovery. Review the files and approve the Plan revision separately.
5. For a single-root scaffold, use `/ai-sdlc:sdlc-scaffold booking preview`. If the targets match the intended change, request `/ai-sdlc:sdlc-scaffold booking apply` with current edit scope. The default preview is read-only.
6. `/ai-sdlc:sdlc-work resume booking` with an explicit list of approved edit roots and tasks when ready to implement. Review Implementation and the independent Review separately. No command grants permission to install, migrate, publish or deploy.

## What a good plan contains

The Spec has one canonical table under `## Acceptance criteria` with the ID first, Given / When / Then and the source or owner basis. The following abbreviated example shows how the two required Plan tables relate. A real Plan also needs a Summary, precise test paths, risks and scope.

### Implementation tasks

| Task | Action and files | Responsibility | AC IDs | Blocked by |
|---|---|---|---|---|
| T1 | CREATE contracts/booking.yaml, CREATE tests/smoke.py | Copy approved HTTP definition and examples | AC-01, AC-02 | None |
| T2 | CREATE src/reservations.py and tests/test_reservations.py | Atomically persist a booking or report a conflict | AC-01, AC-02 | T1 defines response shape |
| T3 | CREATE web/booking.ts and tests/booking.spec.ts | Show confirmation after reload and recover from conflict | AC-01, AC-02 | T1 defines client contract |

### Verification

| AC ID | Seam | Expected evidence |
|---|---|---|
| AC-01 | Browser against the real service and test store | Book, reload and see the same confirmation ID |
| AC-02 | Two simultaneous requests for one slot | One success, one conflict, one saved booking and useful retry action |

## Optional first files

For the T1 example, put the agreed contract in `evidence/plan/booking.yaml` and include the following in `evidence/plan/scaffold.json` before submitting Plan. Both paths are relative to the task directory.

```json
[
  {"path": "contracts/booking.yaml", "from": "booking.yaml"},
  {"path": "tests/smoke.py"}
]
```

List only new targets under the application root that holds the task record. Use one literal `CREATE path` per target in the Plan table. Keep updates and cross-repository work with Developer. The CLI verifies path membership, duplicate or overlapping destinations, exclusions and attachment names. Preview never writes files.

Run these checks from the application root with the real plugin path. The first is available after Plan approval. The second requires Implementation in progress with its draft present.

```bash
python3 "$PLUGIN/scripts/sdlc_core.py" scaffold-check --root . --task-id booking
python3 "$PLUGIN/scripts/sdlc_core.py" scaffold-check --root . --task-id booking --verify
```

Preview stops on existing targets. With an explicit apply request, Developer creates the agreed files. Verify checks that all listed files exist and the copied contract matches the approved bytes. The smoke test still has to run. The same file checks run on Implementation and Review submission and approval. An interrupted apply can leave partial work. Preserve it and inspect the actual diff before resuming.

## Python/SQLite starter

Select this template explicitly for a one-slot booking service. Place the output of `template-manifest --template python-sqlite` in `evidence/plan/scaffold.json`. List each manifest path as a separate CREATE in Plan. Review the [source and checks](../plugins/ai-sdlc/templates/python-sqlite) before approving.

After preview, current edit permission and the transition to Implementation, run in the selected Git root. The template supports an unborn branch.

```sh
python3 "$PLUGIN/scripts/sdlc_core.py" scaffold-apply --root . --task-id booking --edit-root .
python3 "$PLUGIN/scripts/sdlc_core.py" quality-run --root . --task-id booking
```

The approved policy runs before the first commit. CI uses the same commands via the pinned Session 1 workflow. Failed checks remain available to `sdlc-reflect` across retries. Only an owner-approved correction may change a test or rule.

## How checks work

`state-init --task-type feature --mode extended --greenfield` opts in. Use the CLI from `plugins/ai-sdlc/scripts/sdlc_core.py`. The Coordinator runs it as part of the workflow.

- When submitting for approval, the CLI lints and hashes the canonical stage file plus all regular files in `evidence/<stage>/` under the task directory. For example, add `evidence/spec/flow.md` or `evidence/plan/api.yaml` before submitting. Attachments are optional. A URL does not capture remote bytes.
- `state-validate --task-dir .sdlc/changes/booking` checks saved approvals and file hashes. Changes, additions or deletions block normal progress. Restore unintended changes or reopen the earliest affected stage with `state-transition --task-dir .sdlc/changes/booking --stage spec --status in_progress --bump-revision`, replacing `spec` as needed. Revise, submit and seek approval again. Reassess downstream files before reuse.
- Plan submission compares the AC ID sets in the two tables with Spec. Use level-two headings and pipe tables with headers. This checks references. Reviewers still judge whether the implementation and assertions prove each rule.
- Use `build_context.py --require-complete` for mandatory text inputs and a fresh temporary output path. A failed command leaves any older output untouched. Never consume it on failure.
- Review before a first commit requires a Git worktree and Git supporting `show-ref --exists`. The packet uses `UNBORN` and the branch name. A first commit requires a fresh review. Plain directories support discovery only until a worktree exists for review.
- Across routes, sensitive tracked changes block snapshots. Untracked sensitive paths are omitted. The filter includes `.env.*`, including sample files. Resolve exclusions with the owner and keep secrets out of inputs. Filenames alone cannot detect secret values.

Greenfield review submission requires separate lines `INDEPENDENCE: VERIFIED`, `Snapshot: <sha256>` and `Verdict: AI PASS` supported by actual host evidence. Blocked reviews stay in the repair loop.

The hashes detect accidental changes against trusted local state. They do not authenticate approval, prove tests ran or verify an external service. Preserve host evidence and perform the normal independent review.
