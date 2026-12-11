---
name: sdlc-doctor
description: Diagnose local AI SDLC plugin discovery, host compatibility, workspace scoping, legacy harness conflicts, migrations, and reviewer delegation in Claude Code or Cursor.
argument-hint: "[claude|cursor|all] [workspace roots]"
---

# sdlc-doctor — Plugin & Host Readiness Check

**Purpose:** verify that the installed plugin, host discovery, workspace roots, and read-only Reviewer work as expected without mutating files.

## Steps

1. Run `python3 <plugin>/scripts/sdlc_core.py doctor --plugin-dir <plugin> --root <workspace>` (and `python3 tests/validate.py` if running inside the plugin repo). Label static checks honestly vs live host verification.
2. Check active host discovery, multi-root access, legacy `.claude/skills/sdlc-work` or `.cursor/skills/sdlc-work` collisions (propose manual retirement diffs; never auto-delete), and whether `sdlc-reviewer` can run read-only in a fresh session.
3. Return a concise table: `Host | Discovery | Roots | Reviewer | Issues | Next action`.
