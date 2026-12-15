---
name: sdlc-gui
description: Refine a greenfield draft Spec with an accessible user flow, screen states, responsive behavior and optional prototype evidence before Spec approval.
argument-hint: "<task-id> [journey or design reference]"
disable-model-invocation: true
---

# Design the accepted interaction

Act as the [Coordinator](../sdlc-work/SKILL.md). Follow the [greenfield procedure](../sdlc-work/references/core/greenfield.md). Require approved Intent and a draft Spec in progress. If already submitted, use the approval or revision path first.

1. Read the AC table and relevant design assets. Identify the primary action, information hierarchy, device constraints and existing visual language. Propose one direction informed by the audience. Return material behavior or permission gaps to the owner.
2. Ask Spec to refine the same criteria. For each screen map AC ID, user action, visible response, next focus and recovery. Cover applicable loading, empty, invalid, offline, conflict and success states. Describe keyboard order, accessible names, error announcements and behavior at narrow and wide widths.
3. With record permission, the Coordinator writes the supporting flow under `evidence/spec/flow.md`. Where useful, include a self-contained `evidence/spec/prototype.html` with synthetic data, no remote calls and no production code. Capture an external design's revision and local observations. A link alone cannot pin changing content.
4. Walk the success and highest-risk failure paths at both widths, including keyboard operation when a browser is available. Report observations separately from proposed checks and `NOT RUN` items. A simulated interaction cannot establish real persistence.
5. Submit Spec with its evidence. After approval suggest `sdlc-contract <task-id>`. No new stage or independent design approval.
