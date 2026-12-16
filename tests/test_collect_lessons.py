import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parents[1] / "plugins/ai-sdlc/scripts"
sys.path.insert(0, str(SCRIPT_DIR))
from collect_lessons import collect_lessons


class CollectLessonsTests(unittest.TestCase):
    def test_counts_independent_tasks_and_deduplicates_same_task_mentions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            t1 = root / ".sdlc/changes/export-csv"
            t2 = root / ".sdlc/changes/monthly-totals"
            t3 = root / ".sdlc/changes/one-off-ui"
            for d in (t1, t2, t3):
                d.mkdir(parents=True)

            # Two mentions of raw_query_all inside t1 count as 1 occurrence for t1.
            (t1 / "05-review.md").write_text(
                "Verdict: CHANGES_REQUESTED\n"
                "- **High** (`exporter.py:10`): Direct `raw_query_all` bypassed tenant filter.\n"
                "- **Medium** (`exporter.py:24`): Second `raw_query_all` call in helper.\n",
                encoding="utf-8",
            )
            only_t1 = collect_lessons(root, task_ids=["export-csv"])
            self.assertEqual(only_t1["recurring_candidates"], [])
            self.assertEqual(len(only_t1["single_occurrence_observations"]), 1)

            # Second independent task t2 promotes raw_query_all to recurring_candidates.
            (t2 / "05-review.md").write_text(
                "Verdict: CHANGES_REQUESTED\n"
                "- **High** (`monthly.py:8`): Used `raw_query_all` instead of `query_for_tenant`.\n",
                encoding="utf-8",
            )
            (t3 / "05-review.md").write_text(
                "Verdict: CHANGES_REQUESTED\n"
                "- **Low** (`badge.py:4`): Stale docstring on `render_badge`.\n",
                encoding="utf-8",
            )
            selected = collect_lessons(root, task_ids=[t1.name])
            self.assertFalse(selected["recurring_candidates"])
            report = collect_lessons(root)
            self.assertEqual(len(report["recurring_candidates"]), 1)
            cand = report["recurring_candidates"][0]
            self.assertEqual(cand["signature"], "raw_query_all")
            self.assertEqual(cand["independent_task_count"], 2)
            self.assertEqual(cand["highest_severity"], "High")
            self.assertEqual(len(report["single_occurrence_observations"]), 1)

    def test_escalates_single_critical_finding_immediately(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            t1 = root / ".sdlc/changes/auth-bypass"
            t1.mkdir(parents=True)
            (t1 / "03-review.md").write_text(
                "Verdict: CHANGES_REQUESTED\n"
                "- **Critical** (`auth.py:15`): Missing role check in `protected_data` allows privilege escalation.\n",
                encoding="utf-8",
            )
            report = collect_lessons(root)
            self.assertEqual(len(report["immediate_escalations"]), 1)
            self.assertEqual(report["immediate_escalations"][0]["signature"], "protected_data")

    def test_rejects_parent_traversal_outside_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                collect_lessons(Path(tmp), changes_dir="../outside")


if __name__ == "__main__":
    unittest.main()
