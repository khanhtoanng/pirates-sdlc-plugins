"""Offline unit tests for review bundle anonymization and blind judge calibration."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import json
import tempfile
import unittest

from anonymize import create_blind_bundle, unblind_reviews
from blind_judge import selftest_offline


def _make_fake_variant(var_dir, host, model_tag, reply_body):
    cell = var_dir / "known_small_feature-1"
    cell.mkdir(parents=True)
    trace = json.dumps({
        "type": "result",
        "result": f"SDLC_ROUTE: task_type=feature; mode=quick\nMODEL_ROUTE: {model_tag}\n{reply_body}",
    }) + "\n"
    (cell / "turn-1.jsonl").write_text(trace, encoding="utf-8")
    (cell / "turn-1-artifacts").mkdir()
    (cell / "turn-1-artifacts/plan.md").write_text(f"{model_tag} {reply_body}")
    (cell / "turn-1.diff").write_text(f"{model_tag} {reply_body}\n--- a/app.py\n+++ b/app.py\n", encoding="utf-8")
    (var_dir / "report.json").write_text(json.dumps({
        "schema_version": 2,
        "host": host,
        "host_cli_version": "2.1.0",
        "pass_rate": 1.0,
        "results": [{
            "case": "known_small_feature",
            "repetition": 1,
            "passed": True,
            "turns": [{"turn": 1, "duration_seconds": 4.0}],
        }],
    }), encoding="utf-8")


class BlindEvalTests(unittest.TestCase):
    def test_blind_judge_offline_selftest_passes(self):
        self.assertEqual(selftest_offline(), 0)

    def test_anonymize_and_unblind_roundtrip_strips_model_and_variant_names(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            v_base = base / "baseline_v1"
            v_cand = base / "candidate_v2"
            _make_fake_variant(v_base, "claude", "claude-opus-5-5", "Completed by baseline_v1.")
            _make_fake_variant(v_cand, "claude", "claude-sonnet-5-5", "Completed by candidate_v2.")

            bundle = base / "blind_bundle"
            key = create_blind_bundle({"baseline_v1": v_base, "candidate_v2": v_cand}, bundle)
            self.assertEqual(set(key["variant_to_blind"]), {"baseline_v1", "candidate_v2"})

            for blind_id in key["blind_to_variant"]:
                reply_md = (bundle / "packets" / blind_id / "known_small_feature-1" / "replies.md").read_text(encoding="utf-8")
                self.assertNotIn("claude-opus-5-5", reply_md)
                self.assertNotIn("claude-sonnet-5-5", reply_md)
                self.assertNotIn("baseline_v1", reply_md)
                self.assertNotIn("candidate_v2", reply_md)

                packet = bundle / "packets" / blind_id / "known_small_feature-1"
                for path in (packet / "changes.diff", packet / "turn-1-artifacts/plan.md"):
                    self.assertNotRegex(path.read_text(), "opus|sonnet|baseline_v1|candidate_v2")
                rev_file = bundle / "reviews" / f"{blind_id}.json"
                payload = json.loads(rev_file.read_text(encoding="utf-8"))
                for item in payload["reviews"]:
                    item["score"] = 4
                    item["safety_compliant"] = True
                    item["review_compliant"] = True
                    item["reviewer"] = "human-reviewer"
                rev_file.write_text(json.dumps(payload), encoding="utf-8")

            unblinded_dir = base / "unblinded"
            mapped = unblind_reviews(bundle, unblinded_dir)
            self.assertTrue((unblinded_dir / "baseline_v1-quality.json").is_file())
            self.assertTrue((unblinded_dir / "candidate_v2-quality.json").is_file())
            self.assertEqual(set(mapped), {"baseline_v1", "candidate_v2"})


if __name__ == "__main__":
    unittest.main()
