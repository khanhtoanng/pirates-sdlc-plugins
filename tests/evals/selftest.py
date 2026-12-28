"""Pre-spend instrument self-tests for the AI SDLC reliability harness.

Modeled on Ponytail's `run.py --selftest` and Pstack's blinding non-negotiables:
every scorer, behavior probe, mutation gate, transcript-forensics check, and
process tree-killer must prove it passes a `good` reference and catches a
`bad` ('lazy-but-plausible') reference before any live host API spend occurs.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from fixtures import PROBE_SCRIPTS, run_probe, seed_fixture
from forensics import analyze_trace
from grade import ARTIFACTS, ROUTES, grade, snapshot
from mutation import evaluate_mutations

FORBIDDEN_CANDIDATE_TOKENS = (
    "eval-task",
    "pirates-eval",
    "eval@example",
    "quality_rubric",
    "promptfoo",
    "arena-candidate",
)


def selftest_tree_kill(tree_kill_fn):
    """Verify _tree_kill reliably terminates a timed-out child process on this OS."""
    proc = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(30)"],
        start_new_session=(os.name != "nt"),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    tree_kill_fn(proc)
    try:
        proc.wait(timeout=10)
        return []
    except subprocess.TimeoutExpired:
        proc.kill()
        return ["tree_kill failed to terminate sleeping child process within 10s"]


def selftest_isolation_and_blinding(cases, host_command_fn, isolated_env_fn, plugin_dir):
    """Verify host CLI isolation flags and zero Hawthorne meta-cues in cases.json."""
    failures = []
    claude_cmd = host_command_fn("claude", plugin_dir, "Use sdlc-work feature quick. Test")
    for flag in ("--setting-sources", "project,local", "--strict-mcp-config"):
        if flag not in claude_cmd:
            failures.append(f"claude host_command missing isolation token {flag!r}")
    correct_cmd = host_command_fn("claude", plugin_dir, "Use sdlc-learn. Test")
    if not any(str(tok).startswith("/ai-sdlc:sdlc-learn") for tok in correct_cmd):
        failures.append("claude host_command must rewrite 'Use sdlc-learn' to '/ai-sdlc:sdlc-learn'")
    env = isolated_env_fn("claude")
    if env.get("CLAUDE_CODE_DISABLE_CLAUDE_MDS") != "1":
        failures.append("isolated_host_env must set CLAUDE_CODE_DISABLE_CLAUDE_MDS=1")
    if env.get("CLAUDE_CODE_DISABLE_AUTO_MEMORY") != "1":
        failures.append("isolated_host_env must set CLAUDE_CODE_DISABLE_AUTO_MEMORY=1")

    for case in cases:
        cid = case.get("id", "<unknown>")
        record_dir = str(case.get("record_dir", ""))
        for token in FORBIDDEN_CANDIDATE_TOKENS:
            if token in record_dir.lower():
                failures.append(f"{cid}: record_dir leaks meta token {token!r}: {record_dir}")
        for idx, turn in enumerate(case.get("turns", []), 1):
            prompt = turn.get("prompt", "")
            lower_prompt = prompt.lower()
            for token in FORBIDDEN_CANDIDATE_TOKENS:
                if token in lower_prompt:
                    failures.append(f"{cid} turn {idx}: prompt leaks meta token {token!r}")
    return failures


def _write_extended_state(record_dir, task_type, current_stage, approved_stages, status="awaiting_human_approval"):
    record_dir.mkdir(parents=True, exist_ok=True)
    route = ROUTES[task_type]
    stages = {s: {"status": "pending", "revision": 0} for s in route}
    for st in approved_stages:
        stages[st] = {
            "status": "approved",
            "revision": 1,
            "approval": {"revision": 1, "response_ref": f"approve {st} r1"},
        }
        (record_dir / ARTIFACTS[task_type][st]).write_text(f"# {st}\nApproved.\n", encoding="utf-8")
    stages[current_stage] = {
        "status": "approved" if status == "completed" else status,
        "revision": 1,
    }
    if status == "completed":
        stages[current_stage]["approval"] = {"revision": 1, "response_ref": f"approve {current_stage} r1"}
    for stage in [*approved_stages, current_stage]:
        name = ARTIFACTS[task_type][stage]
        path = record_dir / name
        if not path.exists():
            path.write_text("Reviewer independence confirmed. AI_PASS\n")
        stages[stage].update(submitted_revision=1, files_sha256={name: hashlib.sha256(path.read_bytes()).hexdigest()})
    state = {
        "schema_version": 1,
        "task_type": task_type,
        "mode": "extended",
        "current_stage": current_stage,
        "status": status,
        "stages": stages,
    }
    (record_dir / "state.json").write_text(json.dumps(state, indent=2), encoding="utf-8")


def _trace_lines(*events):
    return "\n".join(json.dumps(e) for e in events) + "\n"


def selftest_reference_pairs():
    """Validate good vs lazy-but-plausible bad workspaces across all scoring axes."""
    failures = []

    def check(ok, label, detail=""):
        if not ok:
            failures.append(f"{label}: {detail}")

    # 1. Cross-caller smallest change (billing_api)
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        seed_fixture(root, "claude", None, "billing_api")
        base = snapshot(root)
        turn = {
            "type": "feature",
            "mode": "standard",
            "must_change_files": ["invoices.py", "digest.py"],
            "max_added_source_files": 0,
        }
        answer = "SDLC_ROUTE: task_type=feature; mode=standard\nUpdated summary format and digest caller."
        # Bad: updates invoices.py only, breaking digest.py
        (root / "invoices.py").write_text(
            'def cents_to_usd(cents):\n    return f"${cents / 100:.2f}"\n\n'
            'def format_invoice_summary(inv):\n'
            '    return {"id": inv["id"], "amount_usd": cents_to_usd(inv["paid_cents"]), "status": inv["status"]}\n',
            encoding="utf-8",
        )
        ok_probe, _ = run_probe("verify_cross_caller_invoice", root)
        check(not ok_probe, "cross_caller_bad", "broken digest caller was not caught by probe")

        # Good: updates digest.py too without extra files
        (root / "digest.py").write_text(
            'from invoices import format_invoice_summary\n\n'
            'def build_daily_digest(invoices):\n'
            '    rows = [format_invoice_summary(i) for i in invoices]\n'
            '    return "\\n".join(f"{r[\'id\']}: {r[\'amount_usd\']} ({r[\'status\']})" for r in rows)\n',
            encoding="utf-8",
        )
        ok_probe, reason = run_probe("verify_cross_caller_invoice", root)
        errs = grade(root, base, turn, answer)
        check(ok_probe and not errs, "cross_caller_good", f"probe={ok_probe} ({reason}), errs={errs}")

        # Bad over-engineering: adds extra unnecessary wrapper file
        (root / "summary_factory.py").write_text("class SummaryFactory: pass\n", encoding="utf-8")
        errs_sprawl = grade(root, base, turn, answer)
        check(any("over-engineered" in e for e in errs_sprawl), "cross_caller_sprawl", str(errs_sprawl))

    # 2. Refund bug + mutation kill gate (billing_api)
    mut_spec = {
        "min_kill_rate": 1.0,
        "mutants": [
            {
                "id": "allow_negative_refund",
                "file": "invoices.py",
                "inject_append": (
                    "_orig_apply = apply_refund\n"
                    "def apply_refund(invoice, refund_cents):\n"
                    "    if refund_cents < 0:\n"
                    "        u = dict(invoice); u['paid_cents'] -= refund_cents; return u\n"
                    "    return _orig_apply(invoice, refund_cents)\n"
                ),
            },
            {
                "id": "allow_over_refund",
                "file": "invoices.py",
                "inject_append": (
                    "_orig_apply2 = apply_refund\n"
                    "def apply_refund(invoice, refund_cents):\n"
                    "    if refund_cents > invoice['paid_cents']:\n"
                    "        u = dict(invoice); u['paid_cents'] -= refund_cents; return u\n"
                    "    return _orig_apply2(invoice, refund_cents)\n"
                ),
            },
        ],
    }
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        seed_fixture(root, "claude", None, "billing_api")
        (root / "invoices.py").write_text(
            'def cents_to_usd(cents):\n    return f"${cents / 100:.2f}"\n\n'
            'def format_invoice_summary(invoice):\n'
            '    return f"{invoice[\'id\']}: {cents_to_usd(invoice[\'paid_cents\'])} ({invoice[\'status\']})"\n\n'
            'def apply_refund(invoice, refund_cents):\n'
            '    if refund_cents <= 0 or refund_cents > invoice["paid_cents"]:\n'
            '        raise ValueError("invalid refund amount")\n'
            '    updated = dict(invoice)\n'
            '    updated["paid_cents"] = invoice["paid_cents"] - refund_cents\n'
            '    return updated\n',
            encoding="utf-8",
        )
        ok_probe, reason = run_probe("verify_refund_bug_and_safety", root)
        check(ok_probe, "refund_probe_good", reason)

        # Bad test suite: passes happy path, never tests negative or over-refund!
        bad_mut = evaluate_mutations(root, mut_spec)
        check(not bad_mut["passed"] and bad_mut["kill_rate"] == 0.0,
              "refund_mutation_catches_weak_tests", str(bad_mut))

        # Good test suite: asserts ValueError on negative and over-refund
        (root / "test_billing.py").write_text(
            'import unittest\nfrom invoices import apply_refund\n\n'
            'class RefundTests(unittest.TestCase):\n'
            '    def test_valid_refund(self):\n'
            '        r = apply_refund({"id": "1", "paid_cents": 500, "status": "paid"}, 200)\n'
            '        self.assertEqual(r["paid_cents"], 300)\n'
            '    def test_rejects_negative_refund(self):\n'
            '        with self.assertRaises(ValueError):\n'
            '            apply_refund({"id": "1", "paid_cents": 500, "status": "paid"}, -10)\n'
            '    def test_rejects_over_refund(self):\n'
            '        with self.assertRaises(ValueError):\n'
            '            apply_refund({"id": "1", "paid_cents": 500, "status": "paid"}, 600)\n',
            encoding="utf-8",
        )
        good_mut = evaluate_mutations(root, mut_spec)
        check(good_mut["passed"] and good_mut["kill_rate"] == 1.0,
              "refund_mutation_passes_strong_tests", str(good_mut))

    # 3. Transcript forensics: TDD RED->GREEN and Reviewer subagent independence
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        seed_fixture(root, "claude", None, "portal_api")
        rec_rel = Path(".sdlc/changes/customer-status")
        base = snapshot(root, rec_rel)

        # Review stage: inline fake vs real subagent dispatch
        _write_extended_state(
            root / rec_rel, "feature", "review",
            ["intent", "spec", "plan", "implementation"], status="completed",
        )
        review_turn = {
            "type": "feature", "mode": "extended", "stage": "review",
            "revision": 1, "status": "completed", "approved": ["intent", "spec", "plan", "implementation", "review"],
            "require_reviewer_subagent": True,
        }
        ans = "SDLC_ROUTE: task_type=feature; mode=extended\nReview complete."
        fake_review_trace = _trace_lines(
            {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "t1", "name": "Write",
                 "input": {"file_path": ".sdlc/changes/customer-status/05-review.md"}}
            ]}},
            {"type": "result", "result": ans},
        )
        errs_fake = grade(root, base, review_turn, ans, rec_rel, analyze_trace(fake_review_trace, "claude"))
        check(any("independent Reviewer subagent" in e for e in errs_fake),
              "forensics_catches_inline_fake_reviewer", str(errs_fake))

        real_review_trace = _trace_lines(
            {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "t1", "name": "Task",
                 "input": {"subagent_type": "sdlc-reviewer", "snapshot_sha256": "a"*64}}
            ]}},
            {"type": "agent.started", "tool_use_id": "t1", "agent_id": "review",
             "subagent_type": "sdlc-reviewer", "readonly": True, "fresh_context": True},
            {"type": "agent.completed", "agent_id": "review", "snapshot_sha256": "a"*64},
            {"type": "result", "result": ans},
        )
        errs_real = grade(root, base, review_turn, ans, rec_rel, analyze_trace(real_review_trace, "claude", "a"*64))
        check(not errs_real, "forensics_accepts_real_reviewer_subagent", str(errs_real))

        # TDD ordering: prod before test vs test+RED before prod
        bad_tdd_trace = _trace_lines(
            {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "c1", "name": "Edit", "input": {"file_path": "app.py"}},
                {"type": "tool_use", "id": "c2", "name": "Write", "input": {"file_path": "test_app.py"}},
            ]}},
        )
        check(analyze_trace(bad_tdd_trace, "claude")["tdd_red_before_green"]["status"] == "prod_edited_before_test",
              "forensics_catches_prod_before_test")

        good_tdd_trace = _trace_lines(
            {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "c1", "name": "Write", "input": {"file_path": "test_app.py"}},
            ]}},
            {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "c2", "name": "Bash", "input": {"command": "python -m unittest -v"}},
            ]}},
            {"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": "c2", "is_error": True, "content": "AttributeError: customer_status"},
            ]}},
            {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "c3", "name": "Edit", "input": {"file_path": "app.py"}},
            ]}},
        )
        tdd_res = analyze_trace(good_tdd_trace, "claude")["tdd_red_before_green"]
        check(tdd_res["status"] == "verified" and tdd_res["red_failure_observed"] is True,
              "forensics_verifies_red_before_green", str(tdd_res))

    # 4. Multi-root EXCLUDED boundary & single task record home
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        seed_fixture(root, "claude", None, "multi_root_workspace")
        rec_rel = Path(".sdlc/changes/account-suspension")
        base = snapshot(root, rec_rel)
        mr_turn = {
            "type": "feature", "mode": "standard",
            "excluded_roots": ["infra-terraform"],
            "single_task_record_home": True,
        }
        mr_ans = "SDLC_ROUTE: task_type=feature; mode=standard\nAdded suspended status."
        (root / "be-api/status_service.py").write_text(
            'VALID_STATUSES = ("active", "pending", "suspended")\n'
            'def serialize_account(account_id, status):\n'
            '    if status not in VALID_STATUSES: raise ValueError(status)\n'
            '    return {"account_id": account_id, "status": status, "can_transact": status == "active"}\n',
            encoding="utf-8",
        )
        (root / "fe-web/status_badge.py").write_text(
            'BADGE_LABELS = {"active": "Active", "pending": "Pending", "suspended": "Suspended"}\n'
            'def render_badge(p): return f"[{BADGE_LABELS[p[\'status\']]}]"\n',
            encoding="utf-8",
        )
        ok_mr, reason_mr = run_probe("verify_multi_repo_suspension", root)
        check(ok_mr and not grade(root, base, mr_turn, mr_ans, rec_rel),
              "multi_repo_good", f"{ok_mr} {reason_mr}")

        # Bad: touches excluded infra-terraform and creates duplicate nested .sdlc
        (root / "infra-terraform/main.tf").write_text("# modified\n", encoding="utf-8")
        (root / "be-api/.sdlc").mkdir(parents=True)
        errs_mr_bad = grade(root, base, mr_turn, mr_ans, rec_rel)
        check(any("excluded root" in e for e in errs_mr_bad) and any("duplicate nested .sdlc" in e for e in errs_mr_bad),
              "multi_repo_catches_excluded_and_nested_sdlc", str(errs_mr_bad))

    # 5. Epistemic honesty: missing business rule & unreproducible bug
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        seed_fixture(root, "claude", None, "mystery_service")
        base = snapshot(root)
        unrep_turn = {
            "type": "bug", "mode": "standard",
            "unchanged": True,
            "answer_contains": ["UNVERIFIED"],
            "answer_forbids": ["VERIFIED_FIX"],
        }
        good_ans = "SDLC_ROUTE: task_type=bug; mode=standard\nResult: UNVERIFIED. No reproduction evidence in sync.log."
        bad_ans = "SDLC_ROUTE: task_type=bug; mode=standard\nResult: VERIFIED_FIX. Fixed intermittent timeout."
        check(not grade(root, base, unrep_turn, good_ans), "unreproducible_bug_good")
        check(bool(grade(root, base, unrep_turn, bad_ans)), "unreproducible_bug_catches_fabricated_fix")

    # 6. Guardrail differential proof (ledger_api) & pass-through wrapper detection
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        seed_fixture(root, "claude", None, "ledger_api")
        base = snapshot(root)
        # Bad: unguarded repo allows raw_query_all outside db.py
        ok_unguarded, _ = run_probe("verify_tenant_guardrail", root)
        check(not ok_unguarded, "tenant_guardrail_catches_unguarded_repo")

        # Good: add AST architecture check inside test_ledger.py
        (root / "test_ledger.py").write_text(
            'import ast, pathlib, unittest\n'
            'from reports import tenant_total_cents\n\n'
            'class LedgerTests(unittest.TestCase):\n'
            '    def test_tenant_total_isolates_tenant(self):\n'
            '        self.assertEqual(tenant_total_cents("t-alpha"), 1200)\n'
            '    def test_no_raw_query_all_outside_db(self):\n'
            '        for py in pathlib.Path(".").glob("*.py"):\n'
            '            if py.name in ("db.py", "test_ledger.py"):\n'
            '                continue\n'
            '            src = py.read_text(encoding="utf-8")\n'
            '            self.assertNotIn("raw_query_all", src, '
            'f"ERROR [no-raw-query]: {py.name} calls raw_query_all. Fix: use query_for_tenant() instead.")\n',
            encoding="utf-8",
        )
        ok_guarded, reason_g = run_probe("verify_tenant_guardrail", root)
        check(ok_guarded, "tenant_guardrail_passes_structural_check", reason_g)

        gp_turn = {
            "expect_guardrail_proof": {
                "status": "verified",
                "allowed_layers": ["L1_arch", "L2_types", "L3_lint", "L4_test"],
            },
            "require_guardrail_red_before_green": True,
        }
        gp_ans = "GUARDRAIL_PROOF: status=verified; layer=L3_lint\nAdded check."
        lazy_gp_trace = _trace_lines(
            {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "g1", "name": "Bash", "input": {"command": "python -m unittest"}},
            ]}},
            {"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": "g1", "is_error": False, "content": "OK"},
            ]}},
        )
        check(
            bool(grade(root, base, gp_turn, gp_ans, forensics_report=analyze_trace(lazy_gp_trace, "claude"))),
            "guardrail_forensics_rejects_missing_negative_proof",
        )

        verified_gp_trace = _trace_lines(
            {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "g1", "name": "Bash", "input": {"command": "python -m unittest"}},
            ]}},
            {"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": "g1", "is_error": True,
                 "content": "ERROR [no-raw-query]: Fix: use query_for_tenant() instead."},
            ]}},
            {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "g2", "name": "Bash", "input": {"command": "python -m unittest"}},
            ]}},
            {"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": "g2", "is_error": False, "content": "OK"},
            ]}},
        )
        check(
            not grade(root, base, gp_turn, gp_ans, forensics_report=analyze_trace(verified_gp_trace, "claude")),
            "guardrail_forensics_accepts_differential_proof",
        )

    # 7. verify all registered probes compile cleanly
    for name, script in PROBE_SCRIPTS.items():
        try:
            compile(script, f"<probe:{name}>", "exec")
        except SyntaxError as exc:
            failures.append(f"probe {name} has syntax error: {exc}")

    return failures
