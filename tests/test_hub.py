"""Tests for the v2 rules R9-R13 (waiting list, submissions, scores, announcements, holds).

    python tests/test_hub.py
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data.database import Database             # noqa: E402
from logic.exceptions import ValidationError   # noqa: E402
from logic.hub import PortalHub                 # noqa: E402

CURRENT = "2026-Fall"


class HubTestCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        tmp.close()
        self.path = tmp.name
        self.db = Database(self.path)
        self.db.reset()
        self.hub = PortalHub(self.db)
        core = self.hub.core
        core.add_semester("2025-Fall", "2025-09-07")
        core.add_semester(CURRENT, (date.today() - timedelta(days=5)).isoformat())
        core.add_course("CS101", "Intro", 3, 2, 100, "Sun", "09:00", "10:30")
        core.add_course("CS201", "Algorithms", 3, 30, 200, "Mon", "09:00", "10:30", "CS101")
        self.a = core.add_student("Sara Ali", 2)
        self.b = core.add_student("Omar Khaled", 2)
        self.c = core.add_student("Mona Samir", 2)
        self.d = core.add_student("Youssef Adel", 2)

    def tearDown(self):
        self.db.close()
        os.unlink(self.path)

    def fill(self):
        self.hub.enroll(self.a.id, "CS101")
        self.hub.enroll(self.b.id, "CS101")

    # R9
    def test_waiting_list_only_for_full_course_and_promotes_in_order(self):
        with self.assertRaises(ValidationError) as ctx:
            self.hub.join_waitlist(self.c.id, "CS101")
        self.assertEqual(ctx.exception.rule, "R9")
        self.fill()
        self.assertEqual(self.hub.join_waitlist(self.c.id, "CS101")["position"], 1)
        self.assertEqual(self.hub.join_waitlist(self.d.id, "CS101")["position"], 2)
        with self.assertRaises(ValidationError):
            self.hub.join_waitlist(self.c.id, "CS101")
        enrollment = self.db.student_course_in_semester(self.a.id, "CS101", CURRENT)
        assert enrollment is not None
        result = self.hub.drop(enrollment["id"])
        self.assertEqual(result["promoted"], "Mona Samir")
        self.assertTrue(self.db.student_course_in_semester(self.c.id, "CS101", CURRENT))
        self.assertEqual(self.hub.store.waitlist_for_student(self.d.id, CURRENT)[0]["position"], 1)

    def test_more_capacity_moves_waiting_students_in(self):
        self.fill()
        self.hub.join_waitlist(self.c.id, "CS101")
        result = self.hub.update_capacity("CS101", 3)
        self.assertEqual(result["promoted"], ["Mona Samir"])

    # R10
    def test_submit_needs_enrollment_and_only_once_and_marks_late(self):
        self.hub.enroll(self.a.id, "CS101")
        aid = self.hub.add_assignment("CS101", "Homework 1", "homework", (date.today() - timedelta(days=1)).isoformat(), 100, 10)["id"]
        with self.assertRaises(ValidationError) as ctx:
            self.hub.submit(self.b.id, aid)
        self.assertEqual(ctx.exception.rule, "R10")
        self.assertTrue(self.hub.submit(self.a.id, aid)["late"])
        with self.assertRaises(ValidationError):
            self.hub.submit(self.a.id, aid)

    # R11
    def test_score_range_and_notification(self):
        self.hub.enroll(self.a.id, "CS101")
        aid = self.hub.add_assignment("CS101", "Quiz", "quiz", (date.today() + timedelta(days=2)).isoformat(), 20, 10)["id"]
        with self.assertRaises(ValidationError):
            self.hub.score(aid, self.a.id, 10)            # nothing submitted yet
        self.hub.submit(self.a.id, aid)
        for bad in (-1, 21, "abc"):
            with self.assertRaises(ValidationError):
                self.hub.score(aid, self.a.id, bad)
        self.hub.score(aid, self.a.id, 17.5, "Good")
        self.assertEqual(self.hub.grades(self.a.id)["current"][0]["percent"], 87.5)
        self.assertTrue(any(n["kind"] == "grade" for n in self.hub.notifications(self.a.id)["items"]))

    # R12
    def test_announcement_needs_title_and_reaches_everyone(self):
        with self.assertRaises(ValidationError):
            self.hub.announce("", "text")
        self.hub.announce("Exam week", "Starts Sunday")
        for student in (self.a, self.d):
            self.assertTrue(any(n["title"] == "Exam week" for n in self.hub.notifications(student.id)["items"]))

    # R13
    def test_hold_blocks_registration_until_lifted(self):
        self.hub.set_hold(self.a.id, "Unpaid fees")
        with self.assertRaises(ValidationError) as ctx:
            self.hub.enroll(self.a.id, "CS101")
        self.assertEqual(ctx.exception.rule, "R13")
        self.hub.set_hold(self.a.id, "")
        self.assertTrue(self.hub.enroll(self.a.id, "CS101")["id"])

    def test_catalog_states(self):
        self.fill()
        states = {c["code"]: c["state"] for c in self.hub.catalog(self.c.id)}
        self.assertEqual(states["CS101"], "full")
        self.assertEqual(states["CS201"], "blocked")
        self.assertEqual({c["code"]: c["state"] for c in self.hub.catalog(self.a.id)}["CS101"], "enrolled")

    def test_dashboard_and_progress_on_small_data(self):
        self.hub.enroll(self.a.id, "CS101")
        self.assertEqual(self.hub.dashboard(self.a.id)["load"]["credits"], 3)
        self.assertEqual(self.hub.progress(self.a.id)["earned"], 0)
        self.assertTrue(self.hub.search("Sara")["students"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
