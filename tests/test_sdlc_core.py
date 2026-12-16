#!/usr/bin/env python3
"""Unit tests for typed executable SDLC contracts, state machine, snapshot SHA-256, and artifact linters."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "plugins/ai-sdlc/scripts"
POLICY = ROOT / "plugins/ai-sdlc/config/model-routing.json"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests/evals"))

from test_greenfield import SPEC  # noqa: E402
import grade  # noqa: E402
import sdlc_core  # noqa: E402


def _git_init(repo: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@local.invalid", "commit", "-qm", "init"],
        cwd=repo,
        check=True,
    )


class SdlcCoreTests(unittest.TestCase):
    def test_stage_artifacts_parity_with_eval_grader(self):
        self.assertEqual(sdlc_core.STAGE_ARTIFACTS, grade.STAGE_ARTIFACTS)

    def test_self_healing_error_format(self):
        v = sdlc_core.LintViolation("TEST_RULE", "Bad input", "Use valid input")
        self.assertEqual(v.format(), "ERROR [TEST_RULE]: Bad input. Fix: Use valid input.")

    def test_route_and_guardrail_headers_and_status_vocab(self):
        self.assertEqual(
            sdlc_core.format_route_header("feature", "standard"),
            "SDLC_ROUTE: task_type=feature; mode=standard",
        )
        with self.assertRaises(ValueError):
            sdlc_core.format_route_header("refactor", "standard")
        with self.assertRaises(ValueError):
            sdlc_core.format_route_header("feature", "auto")

        good = "SDLC_ROUTE: task_type=bug; mode=quick\nStatus is NOT VERIFIED (`not_verified`)."
        self.assertEqual(sdlc_core.lint_handoff_text(good, "route"), [])

        bad = "Intro prose first\nSDLC_ROUTE: task_type=bug; mode=quick\nCheck was NOT_RUN."
        ids = {e.rule_id for e in sdlc_core.lint_handoff_text(bad, "route")}
        self.assertIn("ROUTE_HEADER_LINE1", ids)
        self.assertIn("STATUS_VOCAB", ids)

        gp_good = "GUARDRAIL_PROOF: status=verified; layer=L3_lint\nClean proof."
        self.assertEqual(sdlc_core.lint_handoff_text(gp_good, "guardrail"), [])

    def test_model_route_resolution_and_receipt_guards(self):
        arch = sdlc_core.resolve_model_route(POLICY, "architect", "claude", "role")
        self.assertEqual(arch.requested_model, "claude-opus-5-5")
        self.assertEqual(arch.agent, "sdlc-opus-stage")
        self.assertEqual(arch.effort_policy, "host_default")

        dev = sdlc_core.resolve_model_route(POLICY, "developer", "claude", "role")
        self.assertEqual(dev.dispatch, "inline")

        worker = sdlc_core.resolve_model_route(POLICY, "explorer", "cursor", "worker_profile")
        self.assertEqual(worker.host_model_id, "discover")

        with self.assertRaises(ValueError):
            sdlc_core.format_model_route_receipt("architect", "claude-opus-5-5", status="applied")

        receipt = sdlc_core.format_model_route_receipt(
            "architect",
            "claude-opus-5-5",
            actual_model="claude-opus-5-5",
            status="applied",
            evidence_ref="task_12",
        )
        self.assertTrue(receipt.startswith("MODEL_ROUTE: role=architect;"))

    def test_state_machine_transitions_and_invalidation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(ValueError):
                sdlc_core.init_task_state(root, "../Bad_Slug", "feature")

            state_path = sdlc_core.init_task_state(root, "customer-status", "feature")
            task_dir = state_path.parent
            (task_dir / "01-intent.md").write_text("# Intent\nProblem, outcome, scope\n", encoding="utf-8")
            sdlc_core.transition_stage(task_dir, "intent", "awaiting_human_approval")
            self.assertEqual(sdlc_core.validate_state_dir(task_dir), [])

            # Premature spec transition blocked before intent approved
            with self.assertRaises(ValueError):
                sdlc_core.transition_stage(task_dir, "spec", "in_progress")

            sdlc_core.transition_stage(task_dir, "intent", "approved", response_ref="approve intent r1")
            sdlc_core.transition_stage(task_dir, "spec", "in_progress")
            (task_dir / "02-spec.md").write_text(SPEC, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "STAGE_GATE"):
                sdlc_core.transition_stage(task_dir, "spec", "approved", response_ref="approve spec r1")
            sdlc_core.transition_stage(task_dir, "spec", "awaiting_human_approval")
            sdlc_core.transition_stage(task_dir, "spec", "approved", response_ref="approve spec r1")

            # Bumping upstream intent revision invalidates downstream approved spec
            state = sdlc_core.transition_stage(task_dir, "intent", "in_progress", bump_revision=True)
            self.assertEqual(state["stages"]["intent"]["revision"], 2)
            self.assertEqual(state["stages"]["spec"]["status"], "invalidated")
            self.assertIsNone(state["stages"]["spec"]["approval"])

    def test_spike_optional_not_applicable_bans_placeholder_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state_path = sdlc_core.init_task_state(root, "cache-spike", "spike")
            task_dir = state_path.parent
            (task_dir / "01-scope.md").write_text("# Scope\nCompare cache lifetimes", encoding="utf-8")
            sdlc_core.transition_stage(task_dir, "scope", "in_progress")
            sdlc_core.transition_stage(task_dir, "scope", "awaiting_human_approval")
            sdlc_core.transition_stage(task_dir, "scope", "approved", response_ref="approve scope r1")
            (task_dir / "02-research.md").write_text("# Research\nNo shared cache available", encoding="utf-8")
            sdlc_core.transition_stage(task_dir, "research", "in_progress")
            sdlc_core.transition_stage(task_dir, "research", "awaiting_human_approval")
            sdlc_core.transition_stage(task_dir, "research", "approved", response_ref="approve research r1")

            # Placeholder file for optional stage must be rejected
            placeholder = task_dir / "03-experiment-plan.md"
            placeholder.write_text("empty\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                sdlc_core.transition_stage(task_dir, "experiment_plan", "not_applicable")
            placeholder.unlink()

            sdlc_core.transition_stage(task_dir, "experiment_plan", "not_applicable")
            sdlc_core.transition_stage(task_dir, "experiment", "not_applicable")
            (task_dir / "05-decision.md").write_text("# Decision\nPROCEED\n", encoding="utf-8")
            sdlc_core.transition_stage(task_dir, "decision", "in_progress")
            sdlc_core.transition_stage(task_dir, "decision", "awaiting_human_approval")
            state = sdlc_core.transition_stage(task_dir, "decision", "approved", response_ref="approve decision r1")
            self.assertEqual(state["status"], "completed")
            self.assertEqual(sdlc_core.validate_state_dir(task_dir), [])

    def test_snapshot_capture_excludes_sdlc_and_detects_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "app.py").write_text("x = 1\n", encoding="utf-8")
            _git_init(root)
            (root / "app.py").write_text("x = 2\n", encoding="utf-8")
            (root / "helper.py").write_text("y = 3\n", encoding="utf-8")
            (root / ".env").write_text("SECRET=1\n", encoding="utf-8")
            sdlc_rec = root / ".sdlc/changes/demo"
            sdlc_rec.mkdir(parents=True)
            (sdlc_rec / "state.json").write_text("{}\n", encoding="utf-8")

            pkt = sdlc_core.capture_snapshot([root])
            untracked_paths = [u["path"] for u in pkt.roots[0].untracked_files]
            self.assertEqual(untracked_paths, ["helper.py"])

            # Mutating .sdlc task record must NOT invalidate source review snapshot
            (sdlc_rec / "state.json").write_text('{"updated": true}\n', encoding="utf-8")
            self.assertEqual(sdlc_core.verify_snapshot([root], pkt.sha256), [])

            # Mutating source file MUST trigger SNAPSHOT_DRIFT
            (root / "app.py").write_text("x = 999\n", encoding="utf-8")
            errs = sdlc_core.verify_snapshot([root], pkt.sha256)
            self.assertEqual([e.rule_id for e in errs], ["SNAPSHOT_DRIFT"])

    def test_artifact_linters_catch_spec_plan_and_review_violations(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            bad_spec = d / "02-spec.md"
            bad_spec.write_text(
                "# Spec\n> Status: accepted\n## Outcome\nFast API.\n## Acceptance criteria\n"
                "| ID | Behavior | Basis |\n|---|---|---|\n"
                "| **AC-01** | **Given** u **When** a **Then** r | **PROPOSED** — pending |\n"
                "## Scope\nIn: API\n\nREADY\n",
                encoding="utf-8",
            )
            spec_errs = {e.rule_id for e in sdlc_core.lint_artifact(bad_spec, "spec")}
            self.assertIn("SPEC_UNRESOLVED_READY", spec_errs)

            good_spec = d / "02-spec.md"
            good_spec.write_text(
                "# Spec\n> Status: accepted\n## Outcome\nFast API.\n## Acceptance criteria\n"
                "| ID | Behavior | Basis |\n|---|---|---|\n"
                "| **AC-01** | **Given** u **When** a **Then** r | **SOURCE_BACKED** — ticket |\n"
                "## Scope\nIn: API\n",
                encoding="utf-8",
            )
            self.assertEqual(sdlc_core.lint_artifact(good_spec, "spec"), [])

            bad_rev = d / "05-review.md"
            bad_rev.write_text(
                "INDEPENDENCE: NOT VERIFIED\n- **High**: SQL injection\nVerdict: AI_PASS\n",
                encoding="utf-8",
            )
            rev_errs = {e.rule_id for e in sdlc_core.lint_artifact(bad_rev, "review")}
            self.assertIn("REVIEW_UNVERIFIED_PASS", rev_errs)
            self.assertIn("REVIEW_BLOCKING_FINDING_PASS", rev_errs)

    def test_context_manifest_freshness_and_doctor(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "svc.py").write_text("v = 1\n", encoding="utf-8")
            _git_init(root)
            head = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
            blob = subprocess.check_output(["git", "-C", str(root), "hash-object", "svc.py"], text=True).strip()
            ctx = root / ".ai-sdlc/context"
            ctx.mkdir(parents=True)
            (ctx / "manifest.json").write_text(
                json.dumps({"source_revision": head, "source_blobs": {"svc.py": blob}}),
                encoding="utf-8",
            )
            self.assertEqual(sdlc_core.check_context_manifest(root)["status"], "FRESH")

            (root / "svc.py").write_text("v = 2\n", encoding="utf-8")
            self.assertEqual(sdlc_core.check_context_manifest(root)["status"], "STALE")

            fake_plugin = Path(tmp) / "fake-plugin"
            (fake_plugin / ".claude-plugin").mkdir(parents=True)
            (fake_plugin / ".cursor-plugin").mkdir(parents=True)
            (fake_plugin / "agents").mkdir(parents=True)
            (fake_plugin / ".claude-plugin/plugin.json").write_text("{}", encoding="utf-8")
            (fake_plugin / ".cursor-plugin/plugin.json").write_text("{}", encoding="utf-8")
            (fake_plugin / "agents/sdlc-reviewer.md").write_text(
                "---\ntools: Read, Grep, Glob\nreadonly: true\n---\n", encoding="utf-8"
            )
            (root / ".claude/skills/sdlc-work").mkdir(parents=True)
            doc = sdlc_core.run_doctor(fake_plugin, root)
            self.assertTrue(doc["plugin_ready"])
            self.assertIn("legacy_project_skill_conflict:.claude/skills/sdlc-work", doc["issues"])


if __name__ == "__main__":
    unittest.main()
