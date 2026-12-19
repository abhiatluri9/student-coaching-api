
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import main


class TestAlcoviaTools(unittest.TestCase):

    def setUp(self):
        # Keep the original data unchanged during tests.
        self.original_data = copy.deepcopy(main.DATA)
        main.DATA = copy.deepcopy(main.ORIGINAL_DATA)

        self.temp_dir = tempfile.TemporaryDirectory()
        self.log_file = Path(self.temp_dir.name) / "actions_log.jsonl"

        self.log_patch = patch.object(main, "LOG_FILE", self.log_file)
        self.save_patch = patch.object(main, "save_json")

        self.log_patch.start()
        self.save_patch.start()

    def tearDown(self):
        main.DATA = self.original_data

        self.log_patch.stop()
        self.save_patch.stop()

        self.temp_dir.cleanup()

    def get_student(self):
        return main.DATA["students"][0]

    def test_1_list_students(self):
        student = self.get_student()

        result = main.list_students(
            student["student_id"],
            "teen",
            {}
        )

        self.assertTrue(result["ok"])
        self.assertGreaterEqual(len(result["data"]["students"]), 1)

    def test_2_get_roadmap(self):
        roadmap = main.DATA["roadmaps"][0]
        student_id = roadmap["student_id"]

        result = main.get_roadmap(
            student_id,
            "teen",
            {"student_id": student_id}
        )

        self.assertTrue(result["ok"])

    def test_3_list_sessions(self):
        student = self.get_student()

        result = main.list_sessions(
            student["student_id"],
            "teen",
            {"student_id": student["student_id"]}
        )

        self.assertTrue(result["ok"])
        self.assertIn("sessions", result["data"])

    def test_4_get_progress(self):
        student = self.get_student()

        result = main.get_progress(
            student["student_id"],
            "teen",
            {"student_id": student["student_id"]}
        )

        self.assertTrue(result["ok"])
        self.assertIn("entries", result["data"])

    def test_5_search_faqs(self):
        faq = main.DATA["faqs"][0]

        result = main.search_faqs(
            self.get_student()["student_id"],
            "teen",
            {"query": faq["question"]}
        )

        self.assertTrue(result["ok"])
        self.assertIn("results", result["data"])

    def test_6_reschedule_session(self):
        session = next(
            (
                item for item in main.DATA["sessions"]
                if item["status"] == "scheduled"
            ),
            None
        )

        self.assertIsNotNone(session)

        result = main.reschedule_session(
            session["student_id"],
            "teen",
            {
                "session_id": session["session_id"],
                "new_start": "2099-12-28T17:30:00+05:30"
            }
        )

        self.assertTrue(result["ok"])
        self.assertEqual(
            result["data"]["session"]["start"],
            "2099-12-28T17:30:00+05:30"
        )

    def test_7_escalate_to_coach(self):
        student = self.get_student()

        result = main.escalate_to_coach(
            student["student_id"],
            "teen",
            {
                "student_id": student["student_id"],
                "reason": "academic_support",
                "summary": "Automated test escalation"
            }
        )

        self.assertTrue(result["ok"])
        self.assertIn("task", result["data"])

    def test_8_log_feedback(self):
        student = self.get_student()

        result = main.log_feedback(
            student["student_id"],
            "teen",
            {
                "student_id": student["student_id"],
                "text": "Automated test feedback"
            }
        )

        self.assertTrue(result["ok"])
        self.assertIn("feedback", result["data"])


if __name__ == "__main__":
    unittest.main()
