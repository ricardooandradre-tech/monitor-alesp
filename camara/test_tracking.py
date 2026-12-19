#!/usr/bin/env python3
"""Testes de regressão do acompanhamento persistente de matérias da CMSP."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import coletor_camara


def candidate(stage, number="886", year="2026"):
    return {
        "alert_status": "eligible_for_review",
        "matter_identity": {"type": "PL", "number": number, "year": year},
        "editorial_priority": {"level": "high", "reason": "teste"},
        "approval_stage": stage,
        "date": "19/12/2026",
        "app_id": f"app-{number}-{stage}",
        "result": "Aprovado",
        "source_url": "https://example.invalid/source",
        "message_preview": {},
    }


class TrackingStateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.state_dir = root / "state"
        self.state_path = self.state_dir / "tracked_matters.json"
        self.dir_patch = patch.object(coletor_camara, "STATE_DIR", self.state_dir)
        self.path_patch = patch.object(coletor_camara, "TRACKING_STATE_PATH", self.state_path)
        self.dir_patch.start()
        self.path_patch.start()
        self.addCleanup(self.dir_patch.stop)
        self.addCleanup(self.path_patch.stop)

    def run_update(self, item, timestamp):
        items = item if isinstance(item, list) else [item]
        return coletor_camara.update_tracking_state(items, timestamp)

    def test_first_to_second_discussion_emits_one_transition(self):
        first = candidate("approved_in_first_discussion_not_final")
        self.run_update(first, "2026-12-18T09:00:00-03:00")
        second = candidate("approved_in_second_discussion")
        result = self.run_update(second, "2026-12-19T09:00:00-03:00")
        self.assertEqual(len(result["transitions_detected"]), 1)
        self.assertEqual(result["transitions_detected"][0]["event"], "second_discussion_approved")
        repeated = candidate("approved_in_second_discussion")
        result = self.run_update(repeated, "2026-12-20T09:00:00-03:00")
        self.assertEqual(result["transitions_detected"], [])

    def test_second_to_third_discussion_emits_transition(self):
        self.run_update(candidate("approved_in_second_discussion"), "2026-12-18T09:00:00-03:00")
        third = candidate("approved_in_third_discussion")
        result = self.run_update(third, "2026-12-19T09:00:00-03:00")
        self.assertEqual(len(result["transitions_detected"]), 1)
        self.assertEqual(result["transitions_detected"][0]["event"], "third_discussion_approved")

    def test_duplicate_candidate_in_same_batch_emits_transition_once(self):
        self.run_update(candidate("approved_in_first_discussion_not_final"), "2026-12-18T09:00:00-03:00")
        second = candidate("approved_in_second_discussion")
        result = self.run_update([second, dict(second)], "2026-12-19T09:00:00-03:00")
        self.assertEqual(len(result["transitions_detected"]), 1)
        state = json.loads(self.state_path.read_text(encoding="utf-8"))
        self.assertEqual(state["matters"]["PL 886/2026"]["stage_rank"], 2)

    def test_unverified_observation_does_not_regress_first_discussion_status(self):
        self.run_update(candidate("approved_in_first_discussion_not_final"), "2026-12-18T09:00:00-03:00")
        self.run_update(candidate("stage_unverified"), "2026-12-19T09:00:00-03:00")
        state = json.loads(self.state_path.read_text(encoding="utf-8"))
        matter = state["matters"]["PL 886/2026"]
        self.assertEqual(matter["stage_rank"], 1)
        self.assertEqual(matter["last_stage"], "approved_in_first_discussion_not_final")
        self.assertEqual(matter["tracking_status"], "awaiting_second_discussion")
    def test_state_file_is_valid_json_and_atomic_write_leaves_no_temp_file(self):
        self.run_update(candidate("approved_in_first_discussion_not_final"), "2026-12-18T09:00:00-03:00")
        persisted = json.loads(self.state_path.read_text(encoding="utf-8"))
        self.assertEqual(persisted["matters"]["PL 886/2026"]["stage_rank"], 1)
        leftovers = list(self.state_dir.glob(f".{self.state_path.name}.*.tmp"))
        self.assertEqual(leftovers, [])

    def test_incomplete_later_observation_does_not_regress_confirmed_stage(self):
        self.run_update(candidate("approved_in_second_discussion"), "2026-12-18T09:00:00-03:00")
        incomplete = candidate("stage_unverified")
        self.run_update(incomplete, "2026-12-19T09:00:00-03:00")
        state = json.loads(self.state_path.read_text(encoding="utf-8"))
        matter = state["matters"]["PL 886/2026"]
        self.assertEqual(matter["stage_rank"], 2)
        self.assertEqual(matter["last_stage"], "approved_in_second_discussion")
        self.assertEqual(matter["tracking_status"], "second_discussion_approved")


if __name__ == "__main__":
    unittest.main()
