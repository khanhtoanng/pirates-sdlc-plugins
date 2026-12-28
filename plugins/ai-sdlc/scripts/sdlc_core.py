#!/usr/bin/env python3
"""Typed executable contracts, state machine, snapshot SHA-256 verifier, and artifact linter.

Replaces unstructured prose rules across skills, roles, workflows, and practices with
deterministic checks emitting self-healing remediation errors:
    ERROR [<RULE_ID>]: <what failed>. Fix: <exact valid replacement>.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys

import quality

from sdlclib.contracts import (
    AC_ID_RE,
    AcBasis,
    GUARDRAIL_PROOF_RE,
    GuardrailLayer,
    LintViolation,
    MAX_REPAIR_CYCLES,
    MODEL_ROUTE_RE,
    Mode,
    ModelRouteDecision,
    OPTIONAL_STAGES,
    ReproductionStatus,
    RequestedMode,
    RootSnapshot,
    RouteStatus,
    SDLC_ROUTE_RE,
    STAGE_ARTIFACTS,
    SnapshotPacket,
    StageStatus,
    TASK_ID_RE,
    TaskType,
    VALID_AC_BASES,
    VALID_GUARDRAIL_LAYERS,
    VALID_MODES,
    VALID_REPRODUCTION,
    VALID_REQUESTED_MODES,
    VALID_ROUTE_STATUSES,
    VALID_STAGE_STATUSES,
    VALID_TASK_TYPES,
    _safe_inside_root,
    _validate_task_id,
)
from sdlclib.routing import (
    STAGE_ROLES,
    format_model_route_receipt,
    format_route_header,
    lint_handoff_text,
    model_family,
    resolve_model_route,
    stage_role,
)
from sdlclib.state import (
    MANUAL_CHECK,
    _check_pins,
    _review_roots,
    _stage_files,
    _submission,
    _template_policy,
    _verify_checks,
    _verify_review,
    _verify_scaffold,
    init_task_state,
    transition_stage,
    validate_state_dir,
)
from sdlclib.greenfield import (
    QUALITY_REPORT,
    SCAFFOLD_MANIFEST,
    TEMPLATE,
    TEMPLATE_DIR,
    TEMPLATE_PATHS,
    _inspect_scaffold,
    _scaffold_files,
    check_scaffold,
    template_manifest,
)
from sdlclib.workflow import next_action
from sdlclib.snapshot import _git_out, capture_snapshot, verify_snapshot
from sdlclib.lint import _plan_ids, _review_fields, _section, _table, lint_artifact, lint_part
from sdlclib.doctor import run_doctor

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_rh = sub.add_parser("route-header")
    p_rh.add_argument("--task-type", required=True)
    p_rh.add_argument("--mode", required=True)

    p_lh = sub.add_parser("lint-handoff")
    p_lh.add_argument("--kind", choices=("route", "guardrail"), default="route")
    p_lh.add_argument("--path", type=Path, required=True)

    p_mr = sub.add_parser("model-route")
    p_mr.add_argument("--policy", type=Path, required=True)
    p_mr.add_argument("--subject", required=True)
    p_mr.add_argument("--host", required=True)
    p_mr.add_argument("--action")
    p_mr.add_argument("--stage")
    p_mr.add_argument("--mode", choices=VALID_MODES, default="standard")
    p_mr.add_argument("--risk", choices=["low", "high"], default="low")
    p_mr.add_argument("--reason", default="")

    action = sub.add_parser("next-action", help="resolve a route or resume without writing files")
    action.add_argument("--task-dir", type=Path)
    action.add_argument("--task-type", choices=VALID_TASK_TYPES)
    action.add_argument("--mode", choices=VALID_REQUESTED_MODES, default="auto")
    action.add_argument("--inferred-type", choices=VALID_TASK_TYPES)
    action.add_argument("--inferred-mode", choices=VALID_MODES)
    action.add_argument("--authority", choices=("read", "research", "implement", "experiment"), default="read")
    action.add_argument("--edit-scope", action="append")
    action.add_argument("--stage", choices=sorted({s for route in STAGE_ARTIFACTS.values() for s, _ in route}))
    action.add_argument("--repair-cycles", type=int, default=0)
    for flag in ("risk", "mixed", "missing-rule", "repair"):
        action.add_argument("--" + flag, action="store_true")

    p_si = sub.add_parser("state-init")
    p_si.add_argument("--root", type=Path, default=Path("."))
    p_si.add_argument("--task-id", required=True)
    p_si.add_argument("--task-type", required=True)
    p_si.add_argument("--mode", default="extended")
    p_si.add_argument("--requested-mode", default="extended")
    p_si.add_argument("--edit-scope", action="append", help="approved root, repeat for multiple roots")
    p_si.add_argument("--greenfield", action="store_true",
                      help="pin stage evidence and require AC coverage for a new Extended Feature")

    p_st = sub.add_parser("state-transition")
    p_st.add_argument("--task-dir", type=Path, required=True)
    p_st.add_argument("--stage", required=True)
    p_st.add_argument("--status", required=True)
    p_st.add_argument("--bump-revision", action="store_true")
    p_st.add_argument("--response-ref")
    p_st.add_argument("--premise-reset")
    p_st.add_argument("--event-id", help="stable id for idempotent transition retries")
    p_st.add_argument("--repair", action="store_true", help="start a developer repair cycle")

    p_sv = sub.add_parser("state-validate")
    p_sv.add_argument("--task-dir", type=Path, required=True)

    template = sub.add_parser("template-manifest", help="print a template manifest for Plan approval")
    template.add_argument("--template", choices=[TEMPLATE], required=True)
    for command in ("scaffold-check", "scaffold-apply"):
        scaffold = sub.add_parser(command)
        scaffold.add_argument("--root", type=Path, required=True)
        scaffold.add_argument("--task-id", required=True)
        if command == "scaffold-check":
            scaffold.add_argument("--verify", action="store_true")
        else:
            scaffold.add_argument("--edit-root", type=Path, required=True, help="current owner-authorized root")

    for command in ("quality-run", "quality-verify"):
        checks = sub.add_parser(command, help="run or verify the committed project quality policy")
        checks.add_argument("--root", type=Path, default=Path("."))
        checks.add_argument("--workspace", type=Path, nargs="?", const=Path(".ai-sdlc/workspace.yaml"))
        destination = checks.add_mutually_exclusive_group(required=True)
        destination.add_argument("--output", type=Path, help="temporary directory or evidence/implementation/quality")
        destination.add_argument("--task-id", help="approved template before first commit")

    review = sub.add_parser("review-packet", help="compute dispatch identity or verify session-only Quick review")
    mode = review.add_mutually_exclusive_group(required=True)
    mode.add_argument("--task-dir", type=Path)
    mode.add_argument("--task-file", type=Path)
    mode.add_argument("--quick", type=Path, help="temporary implementation Markdown outside the worktrees")
    review.add_argument("--root", type=Path, action="append")
    review.add_argument("--dispatch", help="require verified Quick verdict")

    p_sc = sub.add_parser("snapshot-capture")
    p_sc.add_argument("--root", type=Path, action="append", required=True)
    p_sc.add_argument("--output", type=Path)

    p_sver = sub.add_parser("snapshot-verify")
    p_sver.add_argument("--root", type=Path, action="append", required=True)
    p_sver.add_argument("--sha256", required=True)

    p_la = sub.add_parser("lint-artifact")
    p_la.add_argument("--kind", required=True)
    p_la.add_argument("--path", type=Path, required=True)


    p_doc = sub.add_parser("doctor")
    p_doc.add_argument("--plugin-dir", type=Path, required=True)
    p_doc.add_argument("--root", type=Path, default=Path("."))

    from sdlclib import record, baseline
    record.arguments(sub)
    baseline.arguments(sub)
    action.add_argument("--task-file", type=Path)
    for command in (p_sc, p_sver):
        command.add_argument("--baseline", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.cmd == "review-packet":
            from sdlclib import review, state, verification
            if args.quick:
                roots = [r.resolve() for r in args.root or []]
                file = args.quick.resolve()
                if (not roots or len(set(roots)) != len(roots) or len({r.name for r in roots}) != len(roots)
                        or any(file.is_relative_to(root) or not (root / ".git").exists() for root in roots)):
                    raise ValueError("QUALITY_ROOT: list all distinct Git roots and use temporary external evidence")
                evidence = verification.checks(file.parent, roots, file.read_text(encoding="utf8"))
                result = review.packet(roots, capture_snapshot(roots).sha256, evidence, ["quick", str(file)])
                if args.dispatch is not None:
                    review.require_review(args.dispatch, result, [*roots, file.parent])
                    result["verdict"] = "AI PASS"
            elif args.dispatch is not None or args.root:
                raise ValueError("Use --dispatch and --root only for Quick")
            elif args.task_file:
                d, body = record.parse(args.task_file.read_text(encoding="utf8"))
                record.gate(args.task_file, d, body)
                if d["stage"] != "review" or d["verdict"] != "PENDING":
                    raise ValueError("REVIEW_PENDING: start review with PENDING")
                result = record.review_packet(args.task_file, d, body)
            else:
                errors = validate_state_dir(args.task_dir)
                if errors:
                    raise ValueError(errors[0].format())
                data = json.loads((args.task_dir / "state.json").read_bytes())
                if data["current_stage"] != "review" or data["status"] != "in_progress":
                    raise ValueError("REVIEW_PENDING: start review first")
                result = state.review_packet(args.task_dir, data)
            print(json.dumps(result, sort_keys=True))
            return 0
        if args.cmd == "baseline-capture":
            print(baseline.capture(args.root, args.output, args.failures))
            return 0
        if args.cmd in ("task-init", "task-update"):
            print(record.save(args))
            return 0
        if args.cmd == "next-action":
            inputs = vars(args).copy()
            del inputs["cmd"]
            task = inputs.pop("task_file")
            print(json.dumps(record.resume(task, inputs) if task else next_action(**inputs), sort_keys=True))
            return 0
        if args.cmd == "route-header":
            print(format_route_header(args.task_type, args.mode))
            return 0
        if args.cmd == "lint-handoff":
            errs = lint_handoff_text(args.path.read_text(encoding="utf-8"), args.kind)
        elif args.cmd == "model-route":
            route = resolve_model_route(args.policy, args.subject, args.host,
                                        stage=args.stage, action=args.action, risk=args.risk,
                                        reason=args.reason, mode=args.mode)
            print(json.dumps(asdict(route), indent=2))
            return 0
        elif args.cmd == "state-init":
            out = init_task_state(args.root, args.task_id, args.task_type, args.mode, args.requested_mode,
                                  greenfield=args.greenfield, edit_scope=args.edit_scope)
            print(out)
            return 0
        elif args.cmd == "state-transition":
            state = transition_stage(
                args.task_dir, args.stage, args.status, args.bump_revision, args.response_ref, args.premise_reset, args.repair, args.event_id
            )
            print(json.dumps({"current_stage": state["current_stage"], "status": state["status"]}))
            return 0
        elif args.cmd == "state-validate":
            errs = validate_state_dir(args.task_dir)
        elif args.cmd == "template-manifest":
            print(json.dumps(template_manifest(), indent=2))
            return 0
        elif args.cmd in ("scaffold-check", "scaffold-apply"):
            print(json.dumps(check_scaffold(args.root, args.task_id, getattr(args, "verify", False),
                                            edit_root=getattr(args, "edit_root", None)), indent=2))
            return 0
        elif args.cmd in ("quality-run", "quality-verify"):
            root = args.root.resolve()
            approved_sha = None
            if args.workspace and args.task_id:
                raise ValueError("Workspace commands require --output")
            if args.task_id:
                check_scaffold(root, args.task_id, verify=True)
                task = root / ".sdlc/changes" / args.task_id
                approved_sha = _template_policy(task, json.loads((task / "state.json").read_bytes()))
                args.output = task / "evidence/implementation/quality"
            if args.cmd == "quality-run":
                quality.run(root, args.output, capture_snapshot([root]), approved_sha=approved_sha, workspace=args.workspace)
            config = quality.policy(root, approved_sha=approved_sha, workspace=args.workspace)
            quality.verify(root, args.output, capture_snapshot([root]), config=config)
            print(f"OK {args.output / quality.REPORT}")
            return 0
        elif args.cmd == "snapshot-capture":
            pkt = capture_snapshot(args.root, args.baseline)
            if args.output:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_text(json.dumps(asdict(pkt), indent=2) + "\n", encoding="utf-8")
            print(pkt.sha256)
            return 0
        elif args.cmd == "snapshot-verify":
            errs = verify_snapshot(args.root, args.sha256, args.baseline)
        elif args.cmd == "lint-artifact":
            errs = lint_artifact(args.path, args.kind)
        elif args.cmd == "doctor":
            print(json.dumps(run_doctor(args.plugin_dir, args.root), indent=2))
            return 0
        else:
            errs = []
    except (ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 1

    if errs:
        for err in errs:
            print(err.format(), file=sys.stderr)
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
