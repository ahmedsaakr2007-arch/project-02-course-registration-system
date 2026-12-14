"""Logic tier: registration rules R1-R8 (CourseGate).

RegistrationService is the only class the UI talks to. Every rule is checked
here before anything is written, and every failure raises ValidationError with
the message the catalog specifies.
"""

from __future__ import annotations

import csv
import os
import sys
from datetime import date, datetime

from data.database import Database

from .exceptions import ValidationError
from .models import (Course, Enrollment, GRADE_POINTS, GRADES, Student,
                     to_minutes)

MAX_CREDITS = 18
FULL_TIME_CREDITS = 12
DROP_DEADLINE_WEEK = 3
DAY_COLUMNS = ("Sun", "Mon", "Tue", "Wed", "Thu")


class RegistrationService:
    def __init__(self, db: Database):
        self.db = db

    def add_student(self, name: str, year: int) -> Student:
        student = Student(0, (name or "").strip(), int(year) if year else 0)
        student.validate()
        student.id = self.db.add_student(student.name, student.year)
        return student

    def students(self) -> list[Student]:
        return [Student.from_row(r) for r in self.db.list_students()]

    def student(self, student_id: int) -> Student:
        row = self.db.get_student(student_id)
        if row is None:
            raise ValidationError("That student does not exist", "lookup")
        return Student.from_row(row)

    def find_student(self, text: str) -> list[Student]:
        return [Student.from_row(r) for r in self.db.find_student(text or "")]

    def add_course(self, code: str, title: str, credits: int, capacity: int,
                   level: int, day: str, start_time: str, end_time: str,
                   prereq_code: str | None = None, dept: str = "") -> Course:
        course = Course((code or "").strip().upper(), (title or "").strip(),
                        int(credits) if credits else 0,
                        int(capacity) if capacity else 0,
                        int(level) if level else 0, day or "", start_time or "",
                        end_time or "",
                        (prereq_code or "").strip().upper() or None,
                        (dept or "").strip())
        course.validate()
        if self.db.get_course(course.code) is not None:
            raise ValidationError("A course with that code already exists", "format")
        if course.prereq_code and self.db.get_course(course.prereq_code) is None:
            raise ValidationError("Prerequisite course does not exist", "format")
        self.db.add_course(course.code, course.title, course.credits, course.capacity,
                           course.prereq_code, course.level, course.day,
                           course.start_time, course.end_time, course.dept)
        return course

    def courses(self) -> list[Course]:
        return [Course.from_row(r) for r in self.db.list_courses()]

    def course(self, code: str) -> Course:
        row = self.db.get_course((code or "").strip().upper())
        if row is None:
            raise ValidationError("That course does not exist", "lookup")
        return Course.from_row(row)

    def search_courses(self, text: str, level: int | None = None,
                       dept: str = "") -> list[dict]:
        """Catalog rows with seats left (screen 1 of the design)."""
        rows = self.db.search_courses(text, level, dept)
        out = []
        for row in rows:
            enrolled = self.db.count_enrolled(row["code"], self.current_semester_code())
            out.append({
                "code": row["code"], "title": row["title"], "credits": row["credits"],
                "level": row["level"], "seats": f"{enrolled}/{row['capacity']}",
                "enrolled": enrolled, "capacity": row["capacity"],
                "prereq": row["prereq_code"] or "-",
                "day": row["day"], "time": f"{row['start_time']}-{row['end_time']}",
                "full": enrolled >= row["capacity"],
                "dept": row["dept"] or "", "instructor": row["instructor"] or "",
                "instructor_dept": row["instructor_dept"] or "",
            })
        return out

    def update_capacity(self, code: str, capacity: int) -> Course:
        """R8: capacity can be raised but never below the enrolled count."""
        course = self.course(code)
        enrolled = self.db.count_enrolled(course.code, self.current_semester_code())
        if not isinstance(capacity, int) or capacity < 1:
            raise ValidationError("Capacity must be at least 1", "R8")
        if capacity < enrolled:
            raise ValidationError("Capacity below enrolled", "R8")
        self.db.update_capacity(course.code, capacity)
        course.capacity = capacity
        return course

    def add_semester(self, code: str, start_date: str) -> None:
        try:
            datetime.strptime(start_date, "%Y-%m-%d")
        except ValueError:
            raise ValidationError("Start date must look like 2026-09-06", "format") from None
        self.db.add_semester(code.strip(), start_date)

    def semester(self, code: str) -> dict:
        row = self.db.get_semester((code or "").strip())
        if row is None:
            raise ValidationError("Unknown semester", "lookup")
        return dict(row)

    def semesters(self) -> list[dict]:
        return [dict(r) for r in self.db.list_semesters()]

    def current_semester_code(self) -> str:
        rows = self.db.list_semesters()
        if not rows:
            raise ValidationError("No semester is set up yet", "lookup")
        return rows[0]["code"]

    def week_number(self, semester: str, today: date | None = None) -> int:
        today = today or date.today()
        start = datetime.strptime(self.semester(semester)["start_date"], "%Y-%m-%d").date()
        return max(1, (today - start).days // 7 + 1)

    def check_capacity(self, course: Course, semester: str) -> None:
        """R1: reject enrollment when the course is full."""
        enrolled = self.db.count_enrolled(course.code, semester)
        if enrolled >= course.capacity:
            raise ValidationError("Course is full", "R1")

    def check_prereq(self, student_id: int, course: Course) -> None:
        """R2: reject if the prerequisite is not passed."""
        if not course.prereq_code:
            return
        passed = self.db.passed_courses(student_id)
        if course.prereq_code not in passed:
            raise ValidationError(
                f"Prerequisite {course.prereq_code} is not passed", "R2")

    def check_credits(self, student_id: int, course: Course, semester: str, extra_codes: list[str] | None = None) -> None:
        """R3: at most 18 credit hours per semester.

        The demo runs several instances and each has its own copy of the seed, so
        registrations the browser holds may not be in this instance's database.
        They are counted here, otherwise the cap sees only its own rows and lets a
        visitor past the limit."""
        current = self.db.semester_credits(student_id, semester)
        known = self.db.enrolled_codes(student_id, semester)
        held = [c for c in (extra_codes or []) if c and c != course.code and c not in known]
        if held:
            current += self.db.credits_of(held)
        if current + course.credits > MAX_CREDITS:
            raise ValidationError(
                f"{MAX_CREDITS} hour limit - this course would make {current + course.credits}", "R3")

    def check_clash(self, student_id: int, course: Course, semester: str) -> None:
        """R7: two courses cannot share the same time slot."""
        for row in self.db.active_enrollments(student_id, semester):
            other = Course(row["course_code"], row["title"], row["credits"], 0,
                           row["level"], row["day"], row["start_time"],
                           row["end_time"], None)
            if other.code != course.code and other.overlaps(course):
                raise ValidationError(f"Schedule clash with {other.code}", "R7")

    def enroll(self, student_id: int, course_code: str, semester: str, extra_codes: list[str] | None = None) -> Enrollment:
        self.student(student_id)
        course = self.course(course_code)
        semester = (semester or "").strip()
        self.semester(semester)

        if self.db.student_course_in_semester(student_id, course.code, semester):
            raise ValidationError("Already enrolled", "R4")
        self.check_capacity(course, semester)
        self.check_prereq(student_id, course)
        self.check_credits(student_id, course, semester, extra_codes)
        self.check_clash(student_id, course, semester)

        enrollment = Enrollment(0, student_id, course.code, semester)
        enrollment.validate()
        try:
            enrollment.id = self.db.enroll(student_id, course.code, semester)
        except Exception as exc:
            if "UNIQUE" in str(exc):
                raise ValidationError("Already enrolled", "R4") from None
            raise
        return enrollment

    def drop(self, enrollment_id: int, today: date | None = None) -> Enrollment:
        """R5 drop only before week 3, R6 stay at or above 12 credits."""
        today = today or date.today()
        row = self.db.get_enrollment(enrollment_id)
        if row is None:
            raise ValidationError("That enrollment does not exist", "lookup")
        enrollment = Enrollment.from_row(row)
        if enrollment.status != "active":
            raise ValidationError("That course is not active", "R5")

        week = self.week_number(enrollment.semester, today)
        if week >= DROP_DEADLINE_WEEK:
            raise ValidationError("Drop deadline passed", "R5")

        course = self.course(enrollment.course_code)
        current = self.db.semester_credits(enrollment.student_id, enrollment.semester)
        if current >= FULL_TIME_CREDITS and current - course.credits < FULL_TIME_CREDITS:
            raise ValidationError("Below full-time load", "R6")

        self.db.set_enrollment_status(enrollment_id, "dropped")
        enrollment.status = "dropped"
        return enrollment

    def record_grade(self, enrollment_id: int, grade: str) -> Enrollment:
        row = self.db.get_enrollment(enrollment_id)
        if row is None:
            raise ValidationError("That enrollment does not exist", "lookup")
        grade = (grade or "").strip().upper()
        if grade not in GRADES:
            raise ValidationError("Grade must be A to F (for example B+)", "format")
        self.db.set_grade(enrollment_id, grade)
        enrollment = Enrollment.from_row(self.db.get_enrollment(enrollment_id))
        self.refresh_gpa(enrollment.student_id)
        return enrollment

    def gpa(self, student_id: int) -> float:
        """Credit-weighted GPA over every graded course."""
        rows = self.db.graded_rows(student_id)
        credits = sum(r["credits"] for r in rows)
        if credits == 0:
            return self.student(student_id).gpa
        points = sum(r["credits"] * GRADE_POINTS[r["grade"]] for r in rows)
        return round(points / credits, 2)

    def refresh_gpa(self, student_id: int) -> float:
        value = self.gpa(student_id)
        self.db.set_student_gpa(student_id, value)
        return value

    def transcript(self, student_id: int) -> dict:
        rows = [dict(r) for r in self.db.transcript(student_id)]
        graded = [r for r in rows if r["grade"]]
        earned = sum(r["credits"] for r in graded if r["grade"] != "F")
        by_term: dict[str, list[dict]] = {}
        for row in rows:
            by_term.setdefault(row["semester"], []).append(row)
        term_gpa = {}
        for term, items in by_term.items():
            credits = sum(i["credits"] for i in items if i["grade"])
            if credits:
                term_gpa[term] = round(
                    sum(i["credits"] * GRADE_POINTS[i["grade"]] for i in items if i["grade"])
                    / credits, 2)
        return {"rows": rows, "gpa": self.gpa(student_id), "credits": earned,
                "term_gpa": term_gpa}

    def export_transcript_csv(self, student_id: int, folder: str | None = None) -> str:
        """Reporting requirement: transcript exported to CSV."""
        student = self.student(student_id)
        data = self.transcript(student_id)
        folder = folder or (os.path.join(os.path.dirname(sys.executable), "reports") if getattr(sys, "frozen", False) else os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "reports"))
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, f"transcript_{student.id}_{student.name.replace(' ', '_')}.csv")
        with open(path, "w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(["student", "semester", "course", "title", "credits",
                             "grade", "status"])
            for row in data["rows"]:
                writer.writerow([student.name, row["semester"], row["course_code"],
                                 row["title"], row["credits"], row["grade"] or "",
                                 row["status"]])
            writer.writerow([])
            writer.writerow(["GPA", data["gpa"]])
            writer.writerow(["Credits earned", data["credits"]])
        return path

    def export_seats_csv(self, folder: str | None = None) -> str:
        semester = self.current_semester_code()
        folder = folder or (os.path.join(os.path.dirname(sys.executable), "reports") if getattr(sys, "frozen", False) else os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "reports"))
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, f"catalog_{semester}.csv")
        with open(path, "w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(["code", "title", "credits", "level", "capacity",
                             "enrolled", "seats_left", "prereq"])
            for row in self.db.seats_report(semester):
                writer.writerow([row["code"], row["title"], row["credits"], row["level"],
                                 row["capacity"], row["enrolled"],
                                 row["capacity"] - row["enrolled"],
                                 row["prereq_code"] or ""])
        return path

    def timetable(self, student_id: int, semester: str) -> dict:
        """Week grid: rows are days, columns are the 9-11, 11-13, 14-16 blocks."""
        blocks = [(9, 11), (11, 13), (14, 16)]
        grid = {day: ["-"] * len(blocks) for day in DAY_COLUMNS}
        for row in self.db.timetable(student_id, semester):
            start = to_minutes(row["start_time"])
            end = to_minutes(row["end_time"])
            for index, (from_h, to_h) in enumerate(blocks):
                if start < to_h * 60 and from_h * 60 < end:
                    cell = row["code"]
                    grid[row["day"]][index] = (
                        cell if grid[row["day"]][index] == "-"
                        else grid[row["day"]][index] + ", " + cell)
        return {"grid": grid, "blocks": [f"{a}-{b}" for a, b in blocks]}

    def load(self, student_id: int, semester: str) -> dict:
        credits = self.db.semester_credits(student_id, semester)
        return {"credits": credits, "max": MAX_CREDITS,
                "full_time": credits >= FULL_TIME_CREDITS,
                "week": self.week_number(semester)}
