# AGENTS.md

**Purpose:** give coding agents working in this repository only the verification entrypoints and engineering judgment rules that automated checks cannot infer.

## Executable checks (run before handoff)

- Package, schema, contract parity, and link linter: `python3 tests/validate.py`
- Core & script unit tests: `python3 -m unittest discover -s tests -p "test_*.py"`
- Eval harness unit tests: `python3 -m unittest discover -s tests/evals -p "test_*.py"`
- Executable SDLC state, SHA-256 snapshot, routing, and artifact linter: `python3 plugins/ai-sdlc/scripts/sdlc_core.py --help`

## Engineering judgment

- **No silent scope or contract changes:** surface unresolved business-rule ambiguities as explicit owner decisions instead of inventing rules.
- **Smallest complete change:** reuse existing helpers and standard-library primitives first; subtract touched dead code and never add single-caller pass-through wrappers.
- **Executable over prose:** turn recurring mistakes or mechanical checks into types, lints (`sdlc_core.py` / `tests/validate.py`), or tests rather than adding Markdown instructions.
- **Task records:** store durable SDLC artifacts strictly under `.sdlc/changes/<task-id>/` in one task-home root.
