"""Logic tier: OOP models with validation (W5, W6).

Student, Course and Enrollment validate themselves; they never touch SQL.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .exceptions import ValidationError

TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
CODE_RE = re.compile(r"^[A-Z]{2,4}\d{3}$")
DAYS = ("Sun", "Mon", "Tue", "Wed", "Thu")
LEVELS = (100, 200, 300, 400)
GRADES = ("A", "A-", "B+", "B", "B-", "C+", "C", "C-", "D", "F")
GRADE_POINTS = {"A": 4.0, "A-": 3.7, "B+": 3.3, "B": 3.0, "B-": 2.7,
                "C+": 2.3, "C": 2.0, "C-": 1.7, "D": 1.0, "F": 0.0}
PASSING = tuple(g for g in GRADES if g != "F")


def parse_time(value: str) -> tuple[int, int]:
    if not isinstance(value, str) or not TIME_RE.match(value.strip()):
        raise ValidationError("Times must look like 09:00", "format")
    hour, minute = value.strip().split(":")
    return int(hour), int(minute)


def to_minutes(value: str) -> int:
    hour, minute = parse_time(value)
    return hour * 60 + minute


@dataclass
class Student:
    id: int
    name: str
    year: int
    gpa: float = 0.0

    def validate(self) -> None:
        if not self.name or len(self.name.strip()) < 2:
            raise ValidationError("Student name is required", "format")
        if not isinstance(self.year, int) or not 1 <= self.year <= 5:
            raise ValidationError("Year must be between 1 and 5", "format")

    @classmethod
    def from_row(cls, row) -> "Student":
        return cls(row["id"], row["name"], row["year"], row["gpa"])


@dataclass
class Course:
    code: str
    title: str
    credits: int
    capacity: int
    level: int
    day: str
    start_time: str
    end_time: str
    prereq_code: str | None = None
    dept: str = ""

    def validate(self) -> None:
        if not CODE_RE.match((self.code or "").strip().upper()):
            raise ValidationError("Course code must look like CS201", "format")
        if not self.title or len(self.title.strip()) < 2:
            raise ValidationError("Course title is required", "format")
        if not isinstance(self.credits, int) or not 1 <= self.credits <= 6:
            raise ValidationError("Credits must be between 1 and 6", "format")
        if not isinstance(self.capacity, int) or self.capacity < 1:
            raise ValidationError("Capacity must be at least 1", "format")
        if self.level not in LEVELS:
            raise ValidationError("Level must be 100, 200, 300 or 400", "format")
        if self.day not in DAYS:
            raise ValidationError("Day must be Sun to Thu", "format")
        if to_minutes(self.start_time) >= to_minutes(self.end_time):
            raise ValidationError("Course start must be before its end", "format")
        if self.prereq_code and self.prereq_code.upper() == self.code.upper():
            raise ValidationError("A course cannot be its own prerequisite", "format")
        if not (self.dept or "").strip():
            raise ValidationError("Course department is required", "format")

    @property
    def code_upper(self) -> str:
        return self.code.strip().upper()

    def overlaps(self, other: "Course") -> bool:
        """R7: two courses cannot share the same day and a time range."""
        if self.day != other.day:
            return False
        return (to_minutes(self.start_time) < to_minutes(other.end_time)
                and to_minutes(other.start_time) < to_minutes(self.end_time))

    @classmethod
    def from_row(cls, row) -> "Course":
        return cls(row["code"], row["title"], row["credits"], row["capacity"],
                   row["level"], row["day"], row["start_time"], row["end_time"],
                   row["prereq_code"], row["dept"])


@dataclass
class Enrollment:
    id: int
    student_id: int
    course_code: str
    semester: str
    status: str = "active"
    grade: str | None = None

    def validate(self) -> None:
        if self.status not in ("active", "dropped", "completed"):
            raise ValidationError("Unknown enrollment status", "format")
        if self.grade is not None and self.grade not in GRADES:
            raise ValidationError("Grade must be A to F (for example B+)", "format")
        if not self.semester or "-" not in self.semester:
            raise ValidationError("Semester must look like 2026-Fall", "format")

    @classmethod
    def from_row(cls, row) -> "Enrollment":
        return cls(row["id"], row["student_id"], row["course_code"], row["semester"],
                   row["status"], row["grade"])
