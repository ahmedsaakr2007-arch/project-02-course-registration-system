"""Console tests (course requirement: 3 test cases including bad input).

Run from the project root:

    python tests/test_console.py
    python -m unittest -v tests.test_console
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data.database import Database                      # noqa: E402
from logic.exceptions import ValidationError             # noqa: E402
from logic.services import RegistrationService           # noqa: E402

CURRENT = "2026-Fall"


class CourseGateTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        self.db = Database(self.tmp.name)
        self.db.reset()
        self.service = RegistrationService(self.db)
        self.service.add_semester("2025-Fall", "2025-09-07")
        self.service.add_semester(CURRENT, (date.today() - timedelta(days=10)).isoformat())
        self.service.add_course("CS101", "Intro to Programming", 3, 30, 100, "Sun", "09:00", "10:30")
        self.service.add_course("CS201", "Algorithms", 3, 2, 200, "Mon", "09:00", "10:30", "CS101")
        self.service.add_course("CS210", "Networks", 3, 30, 200, "Tue", "09:00", "10:30")
        self.service.add_course("CS305", "Databases", 3, 30, 300, "Mon", "11:00", "12:30", "CS201")
        self.sara = self.service.add_student("Sara Ali", 2)
        self.omar = self.service.add_student("Omar Khaled", 3)

    def tearDown(self):
        self.db.close()
        os.unlink(self.tmp.name)

    def pass_course(self, student, code, grade="A"):
        enrollment = self.db.enroll(student.id, code, "2025-Fall", status="active")
        self.service.record_grade(enrollment, grade)

    # 1 ---------------------------------------------------------------- R1
    def test_full_course_is_rejected(self):
        self.pass_course(self.sara, "CS101")
        self.pass_course(self.omar, "CS101")
        third = self.service.add_student("Mona Samir", 1)
        self.service.enroll(self.sara.id, "CS201", CURRENT)
        self.service.enroll(self.omar.id, "CS201", CURRENT)      # capacity 2 -> full
        with self.assertRaises(ValidationError) as ctx:
            self.service.enroll(third.id, "CS201", CURRENT)
        self.assertEqual(ctx.exception.message, "Course is full")

    # 2 ---------------------------------------------------------------- R2
    def test_missing_prerequisite_is_rejected(self):
        with self.assertRaises(ValidationError) as ctx:
            self.service.enroll(self.sara.id, "CS201", CURRENT)
        self.assertEqual(ctx.exception.message, "Prerequisite CS101 is not passed")
        self.pass_course(self.sara, "CS101", "C")
        self.service.enroll(self.sara.id, "CS201", CURRENT)      # now allowed

    # 3 ---------------------------------------------------------------- R3
    def test_more_than_eighteen_credits_is_rejected(self):
        heavy = self.service.add_student("Heavy Load", 3)
        for index in range(6):
            code = f"XX{100 + index}"
            self.service.add_course(code, f"Course {index}", 3, 30, 100, "Sun",
                                    f"{8 + index:02d}:00", f"{9 + index:02d}:00")
            self.service.enroll(heavy.id, code, CURRENT)         # 18 credits
        self.service.add_course("YY100", "One more", 3, 30, 100, "Thu", "16:00", "17:00")
        with self.assertRaises(ValidationError) as ctx:
            self.service.enroll(heavy.id, "YY100", CURRENT)
        self.assertEqual(ctx.exception.message, "Credit limit is 18 hours")

    # 4 ---------------------------------------------------------------- R4
    def test_same_course_twice_in_one_semester_is_rejected(self):
        self.service.enroll(self.sara.id, "CS210", CURRENT)
        with self.assertRaises(ValidationError) as ctx:
            self.service.enroll(self.sara.id, "CS210", CURRENT)
        self.assertEqual(ctx.exception.message, "Already enrolled")

    # 5 ---------------------------------------------------------------- R5
    def test_drop_after_week_three_is_rejected(self):
        self.service.add_semester("2026-Spring", (date.today() - timedelta(days=30)).isoformat())
        enrollment = self.service.enroll(self.sara.id, "CS210", "2026-Spring")
        with self.assertRaises(ValidationError) as ctx:
            self.service.drop(enrollment.id)
        self.assertEqual(ctx.exception.message, "Drop deadline passed")
        # and dropping inside the window works
        fresh = self.service.enroll(self.sara.id, "CS210", CURRENT)
        self.service.drop(fresh.id)

    # 6 ---------------------------------------------------------------- R6
    def test_dropping_below_twelve_credits_is_rejected(self):
        heavy = self.service.add_student("Full Timer", 3)
        for index, credits in enumerate((3, 3, 3, 3)):
            code = f"FF{200 + index}"
            self.service.add_course(code, f"Course {index}", credits, 30, 100, "Sun",
                                    f"{8 + index:02d}:00", f"{9 + index:02d}:00")
            self.service.enroll(heavy.id, code, CURRENT)         # 12 credits
        first = self.service.db.active_enrollments(heavy.id, CURRENT)[0]
        with self.assertRaises(ValidationError) as ctx:
            self.service.drop(first["id"])
        self.assertEqual(ctx.exception.message, "Below full-time load")

    # 7 ---------------------------------------------------------------- R7
    def test_schedule_clash_is_rejected(self):
        self.service.enroll(self.sara.id, "CS210", CURRENT)      # Tue 09:00-10:30
        self.service.add_course("CS220", "Data Structures", 3, 30, 200, "Tue", "09:30", "11:00")
        with self.assertRaises(ValidationError) as ctx:
            self.service.enroll(self.sara.id, "CS220", CURRENT)
        self.assertEqual(ctx.exception.message, "Schedule clash with CS210")

    # 8 ---------------------------------------------------------------- R8
    def test_capacity_cannot_drop_below_enrolled(self):
        self.service.enroll(self.sara.id, "CS210", CURRENT)
        self.service.enroll(self.omar.id, "CS210", CURRENT)
        with self.assertRaises(ValidationError) as ctx:
            self.service.update_capacity("CS210", 1)
        self.assertEqual(ctx.exception.message, "Capacity below enrolled")
        self.service.update_capacity("CS210", 25)                # raising is fine

    # 9 ------------------------------------------------------- GPA and CSV
    def test_gpa_and_transcript_csv(self):
        self.pass_course(self.sara, "CS101", "A")                 # 4.0 x 3 credits
        self.pass_course(self.sara, "CS210", "B")                 # 3.0 x 3 credits
        self.assertAlmostEqual(self.service.gpa(self.sara.id), 3.5, places=2)
        path = self.service.export_transcript_csv(
            self.sara.id, folder=self.tmp.name + "_reports")
        self.assertTrue(os.path.exists(path))
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn("student,semester,course,title,credits,grade,status", text)
        self.assertIn("GPA,3.5", text)

    # 10 ------------------------------------------------------- catalog seats
    def test_catalog_shows_seats_left(self):
        self.service.enroll(self.sara.id, "CS210", CURRENT)
        rows = {r["code"]: r for r in self.service.search_courses("")}
        self.assertEqual(rows["CS210"]["seats"], "1/30")
        self.assertFalse(rows["CS210"]["full"])

    # 11 -------------------------------------------------------- timetable grid
    def test_timetable_grid_places_courses(self):
        self.service.enroll(self.sara.id, "CS210", CURRENT)       # Tue 09:00-10:30
        grid = self.service.timetable(self.sara.id, CURRENT)["grid"]
        self.assertEqual(grid["Tue"][0], "CS210")
        self.assertEqual(grid["Mon"][0], "-")


if __name__ == "__main__":
    unittest.main(verbosity=2)
