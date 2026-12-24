# First files in a new project

This optional task runs inside Implementation. The selected application root must also be the task home. Use the existing Developer workflow for multi-root changes and updates to starter files.

1. **Preview** with `sdlc_core.py scaffold-check --root <home> --task-id <id>`. Show Plan revision, paths, hashes and first check. Stop on collisions or missing approval.
2. **Apply** only on explicit request with current permission for every path. Start Implementation and repeat preview. For an approved template use `scaffold-apply --root <home> --task-id <id> --edit-root <authorized-root>`. For custom plans, Developer creates files exclusively and copies named attachments exactly. Preserve partial work.
3. **Verify** with `scaffold-check --verify` and the same root and task ID. For template delivery run `quality-run --root <home> --task-id <id>`. Report paths, results and blockers. Resume through independent review and owner approval. Never commit, install or deploy automatically.
