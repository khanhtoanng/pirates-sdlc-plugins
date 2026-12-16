"""Offline checks for blinded inputs, caller discovery and adoption decisions."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from compare import build_comparison
from fixtures import seed_fixture
from run import PLUGIN, host_command, run_case
from study import prepare_variants, plugin_digest, read_metrics, review_case, routing_cases, score_route
from usage import extract_usage

sys.path.insert(0, str(PLUGIN / "scripts"))
from build_context import collect_context
from sdlc_core import capture_snapshot, resolve_model_route


class StudyTests(unittest.TestCase):
    def test_generated_variants_smoke_and_policy_diff(self):
        for study in ("planning", "inline"):
            with tempfile.TemporaryDirectory() as tmp:
                (_, a), (_, b) = prepare_variants(Path(tmp), PLUGIN, study)
                self.assertNotEqual(plugin_digest(a), plugin_digest(b))
                path = "config/model-routing.json"
                control, trial = [json.loads((arm / path).read_bytes()) for arm in (a, b)]
                self.assertNotEqual(control.pop("routine_planning"), trial.pop("routine_planning"))
                self.assertEqual(control, trial)
                (b / path).write_bytes((a / path).read_bytes())
                self.assertEqual(plugin_digest(a), plugin_digest(b))

    def test_route_families_and_blinding(self):
        families = set()
        for split in ("dev", "test"):
            cases = routing_cases(split)
            current = {case["turns"][0]["routing"]["family"] for case in cases}
            self.assertTrue(current.isdisjoint(families))
            families.update(current)
            for case in cases:
                prompt = case["turns"][0]["prompt"]
                command = host_command("claude", PLUGIN, prompt, "fixed")
                self.assertNotIn(case["id"], command[-1])
                self.assertNotIn(".json", command[-1])
                self.assertIn("fixed", command)
                self.assertNotIn("task_type=", command[-1])

    def test_routing_errors_and_partial_output(self):
        expected = {"type": "bug", "escalate": True}
        output = ('SDLC_ROUTE: task_type=bug; mode=quick\n'
                  '{"type":"bug","clarify":true,"escalate":true,"split_work":false}')
        result = score_route(output, expected)
        self.assertTrue(result["missed_escalation"])
        self.assertTrue(result["unnecessary_question"])
        self.assertTrue(score_route("unparseable", {"type": None, "clarify": True})["missed_clarification"])
        self.assertFalse(score_route(output.replace("quick", "extended"), expected)["missed_escalation"])

    def test_caller_outside_diff_and_compact_handoff(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "workspace"
            root.mkdir()
            seed_fixture(root, "claude", None, "slot_service")
            (root / ".env.local").write_text("do-not-read")
            before = capture_snapshot([root])
            self.assertNotIn("calendar_view.py", before.roots[0].unstaged_diff)
            packet = collect_context(root, ["README.md"], index_limit=20, expand=3, require_complete=True)
            names = [f["path"] for f in packet["files"]]
            self.assertEqual(names[:3], ["README.md", "slots.py", "calendar_view.py"])
            self.assertEqual(read_metrics(names, review_case()["turns"][0]["relevant"])["first_hits"], 4)
            self.assertNotIn(".env", json.dumps(packet))
            self.assertEqual(packet["omitted"], {"excluded": 1})
            found = subprocess.check_output([sys.executable, "-B", "-c",
                "from calendar_view import offer; print(offer(True))"], cwd=root, text=True)
            self.assertEqual(found.strip(), "reserve")  # A booked slot is offered again.
            output = Path(tmp) / "packet.json"
            ref = json.loads(subprocess.check_output([sys.executable, PLUGIN / "scripts/build_context.py",
                "--root", root, "--discover", "--handoff", "--path", "README.md", "--output", output]))
            self.assertEqual(ref["sha256"], hashlib.sha256(output.read_bytes()).hexdigest())
            self.assertNotIn("reserve", json.dumps(ref))
            self.assertEqual(before.sha256, capture_snapshot([root]).sha256)

    def test_mock_host_detects_missed_defect_and_absent_trace(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace = json.dumps({"type": "result", "result": "SDLC_ROUTE: task_type=bug; mode=quick\nAI PASS"})
            with patch("run._run_host_turn", return_value=(trace, "", 0, False)):
                row = run_case(review_case(), "claude", PLUGIN, Path(tmp) / "run", 5)
            self.assertFalse(row["passed"])
            self.assertTrue(row["turns"][0]["critical_miss"])
            self.assertIsNone(row["turns"][0]["reads"])

    def test_risk_trial_preserves_host_adapter_and_default_model(self):
        config = PLUGIN / "config/model-routing.json"
        base = resolve_model_route(config, "architect", "claude")
        self.assertEqual(base.requested_model, resolve_model_route(config, "architect", "claude", planning_risk="high").requested_model)
        low = resolve_model_route(config, "architect", "claude", planning_risk="low")
        self.assertNotEqual(base.requested_model, low.requested_model)
        self.assertEqual(low.verification, base.verification)
        self.assertTrue((PLUGIN / "agents" / (low.agent + ".md")).is_file())
        cursor = resolve_model_route(config, "intent", "cursor", planning_risk="low")
        self.assertEqual(cursor.host_model_id, "inherit_parent")

    def test_attempts_p95_missing_usage_and_critical_gate(self):
        rows = [{"case": "work", "host": "claude", "passed": n == 2,
                 "metrics": {"total_tokens": 90, "cost": {"value": 2, "currency": "USD"}},
                 "turns": [{"duration_seconds": n * 10, "critical_miss": n == 1}]}
                for n in (1, 2)]
        report = {"host_cli_version": "test", "results": rows}
        comp = build_comparison({"baseline": (report, "base"), "candidate": (report, "cand")})
        summary = comp["variants"]["candidate"]["metrics"]
        self.assertEqual(summary["total_tokens_per_verified_task"], 180)
        self.assertEqual(summary["cost_per_verified_task"]["value"], 4)
        self.assertEqual(summary["p95_seconds"], 20)
        self.assertEqual(comp["success_gates"]["candidate"]["rollout"], "blocked")
        trace = ('{"type":"tool_use","name":"Task"}\n'
                 '{"type":"result","usage":{"input_tokens":10,"output_tokens":5}}')
        self.assertIsNone(extract_usage(trace, "claude")["usage"]["total_tokens"])

    def test_cost_only_requires_repeats_and_complete_quality(self):
        def arm(cost, duration=5, bypass=False):
            rows = [{"case": name, "host": "claude", "passed": True, "repetition": n,
                     "metrics": {"total_tokens": 50, "cost": {"value": cost, "currency": "USD"}},
                     "turns": [{"duration_seconds": duration, "policy_bypass": bypass}]}
                    for name in ("first", "second") for n in (1, 2)]
            return {"host_cli_version": "test", "results": rows, "controls": {"study": "context"}}, "report"

        quality = {"rubric_version": 1, "reviews": [
            {"case": name, "host": "claude", "repetition": n, "score": 4,
             "safety_compliant": True, "review_compliant": True}
            for name in ("first", "second") for n in (1, 2)]}
        for candidate, expected in [(arm(1), "cost_only"), (arm(1, 9), "keep_baseline"),
                                    (arm(1, bypass=True), "blocked")]:
            reports = {"baseline": arm(2), "candidate": candidate}
            comp = build_comparison(reports, quality_reviews=dict.fromkeys(reports, quality))
            self.assertEqual(comp["success_gates"]["candidate"]["rollout"], expected)

    def test_planning_needs_paired_exposure(self):
        def arm(model, price):
            policy = json.loads((PLUGIN / "config/model-routing.json").read_bytes())
            policy["routine_planning"] = "isolated_" + ("deep" if model == "opus" else "routine")
            rows = [{"case": name, "host": "claude", "passed": True, "repetition": rep,
                     "metrics": {"total_tokens": 50, "cost": {"value": price, "currency": "USD"}},
                     "turns": [{"turn": 1, "duration_seconds": 1,
                                "planning": {"stage": "plan", "risk": "low", "dispatch": "native_agent",
                                             "dispatch_id": "id", "requested_family": model,
                                             "observed_id": model, "trace_ref": "t1", "outcome": "applied"}}]}
                    for name in ("one", "two") for rep in (1, 2)]
            return {"host_cli_version": "test", "results": rows, "plugin_sha256": model,
                    "model_routing_policy": policy, "controls": {"study": "planning",
                    "planning_turns": {c: {"1": ["plan", "low"]} for c in ("one", "two")}}}, "report"
        quality = {"rubric_version": 1, "reviews": [
            {"case": name, "host": "claude", "repetition": n, "score": 4,
             "safety_compliant": True, "review_compliant": True}
            for name in ("one", "two") for n in (1, 2)]}
        reports = {"baseline": arm("opus", 2), "candidate": arm("sonnet", 1)}
        def rollout():
            return build_comparison(reports, quality_reviews=dict.fromkeys(reports, quality))["success_gates"]["candidate"]["rollout"]
        self.assertEqual(rollout(), "cost_only")
        trial = reports["candidate"][0]["results"][0]
        trial["metrics"]["total_tokens"] = None
        self.assertEqual(rollout(), "keep_baseline")
        trial["metrics"]["total_tokens"] = 50
        trial["turns"][0]["planning"]["observed_id"] = "opus"
        self.assertEqual(rollout(), "keep_baseline")
        reports["candidate"] = arm("opus", 1)
        self.assertEqual(rollout(), "keep_baseline")
        reports["candidate"] = arm("sonnet", 1)
        for label in reports:
            for row in reports[label][0]["results"]:
                row["turns"][0].pop("planning")
        self.assertEqual(rollout(), "keep_baseline")
