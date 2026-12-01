"""Sample data for the UniPortal demo.

    python data/seed.py            (drops and rebuilds uniportal.db)

Two past semesters with grades (so transcripts, GPA and prerequisites have real data), a current
semester that started 10 days ago (the week-3 drop window is still open), 8 instructors, 18 courses,
40 students, assignments with submissions and scores, notifications, a waiting list and a calendar.
"""

from __future__ import annotations

import os
import random
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data.database import Database            # noqa: E402
from logic.exceptions import ValidationError   # noqa: E402
from logic.hub import PortalHub                # noqa: E402

INSTRUCTORS = [
    ("Dr. Nadia Farouk", "Professor", "Computer Science", "B-210"),
    ("Dr. Tamer Hegazy", "Associate Professor", "Computer Science", "B-214"),
    ("Dr. Rania Shawky", "Assistant Professor", "Computer Science", "B-220"),
    ("Prof. Adel Mansour", "Professor", "Mathematics", "A-105"),
    ("Dr. Hoda Salem", "Lecturer", "Mathematics", "A-110"),
    ("Dr. Khaled Nour", "Associate Professor", "Physics", "C-301"),
    ("Dr. Salma Ezzat", "Lecturer", "English", "D-012"),
    ("Dr. Wael Ramzy", "Assistant Professor", "Business", "D-120"),
]
# code, title, credits, capacity, level, day, start, end, prereq, instructor index, room, description
COURSES = [
    ("CS101", "Intro to Programming", 3, 40, 100, "Sun", "09:00", "10:30", None, 0, "L-101", "Python from zero: variables, loops, functions and small projects."),
    ("CS150", "Discrete Structures", 3, 40, 100, "Wed", "09:00", "10:30", None, 2, "L-104", "Logic, sets, proofs, graphs and counting."),
    ("CS201", "Algorithms", 3, 40, 200, "Mon", "09:00", "10:30", "CS101", 1, "L-201", "Sorting, searching, recursion and complexity analysis."),
    ("CS220", "Data Structures", 3, 35, 200, "Tue", "11:00", "12:30", "CS101", 0, "L-202", "Lists, trees, hash tables and heaps in practice."),
    ("CS240", "Computer Networks", 3, 35, 200, "Thu", "11:00", "12:30", "CS101", 2, "L-210", "How the internet moves data: TCP/IP, routing and sockets."),
    ("CS305", "Databases", 3, 35, 300, "Mon", "11:00", "12:30", "CS201", 1, "L-301", "Relational design, SQL, transactions and indexing."),
    ("CS310", "Operating Systems", 3, 30, 300, "Wed", "14:00", "15:30", "CS201", 0, "L-302", "Processes, memory, files and scheduling."),
    ("CS330", "Artificial Intelligence", 3, 30, 300, "Thu", "09:00", "10:30", "CS201", 2, "L-305", "Search, learning and reasoning, with hands-on labs."),
    ("CS399", "Senior Seminar", 2, 3, 400, "Thu", "14:00", "15:30", "CS305", 1, "L-401", "Capstone talks and project reviews. Small group."),
    ("MA101", "Calculus I", 4, 50, 100, "Sun", "11:00", "12:30", None, 3, "M-101", "Limits, derivatives and integrals."),
    ("MA201", "Linear Algebra", 3, 45, 200, "Tue", "09:00", "10:30", "MA101", 4, "M-102", "Vectors, matrices and transformations."),
    ("PH110", "Physics I", 3, 45, 100, "Tue", "14:00", "15:30", None, 5, "P-110", "Mechanics, waves and heat with weekly labs."),
    ("PH210", "Electricity and Magnetism", 3, 40, 200, "Sun", "14:00", "15:30", "PH110", 5, "P-212", "Fields, circuits and Maxwell's equations."),
    ("EN101", "Academic Writing", 2, 50, 100, "Mon", "14:00", "15:30", None, 6, "E-020", "Essays, citations and clear technical writing."),
    ("EN201", "Technical Communication", 2, 40, 200, "Wed", "11:00", "12:30", "EN101", 6, "E-022", "Reports, presentations and team documents."),
    ("BA110", "Intro to Management", 3, 45, 100, "Thu", "14:00", "15:30", None, 7, "F-110", "Teams, planning and how organisations run."),
    ("BA220", "Project Management", 3, 35, 200, "Mon", "16:00", "17:30", "BA110", 7, "F-222", "Scheduling, risk and delivery with real case studies."),
    ("CS420", "Cloud Computing", 3, 30, 400, "Tue", "16:00", "17:30", "CS305", 0, "L-420", "Containers, services and scalable back ends."),
]
NAMES = ["Sara Ali", "Omar Khaled", "Mona Samir", "Youssef Adel", "Nada Fouad", "Ahmed Hassan", "Fatma Ibrahim", "Karim Nabil",
         "Laila Mostafa", "Hossam Anwar", "Dina Mahmoud", "Yara Salah", "Mostafa Lotfy", "Heba Ramadan", "Tarek Zaki", "Reem Sherif",
         "Ali Mourad", "Salma Gad", "Mahmoud Saeed", "Aya Hamdy", "Amr Diab", "Farida Nagy", "Ziad Tarek", "Jana Wael", "Malak Essam",
         "Hady Younis", "Rana Kamal", "Seif Ashraf", "Mariam Adel", "Bassem Fathy", "Noor Hesham", "Adham Rizk", "Lina Fawzy", "Kareem Sabry",
         "Judy Samy", "Marwan Gamal", "Habiba Osama", "Mazen Tawfik", "Nour Alaa", "Hana Magdy"]
GRADE_POOL = ["A", "A", "A-", "B+", "B+", "B", "B", "B-", "C+", "C", "C-", "D", "F"]


def seed(db_path: str | None = None) -> Database:
    db = Database(db_path)
    db.reset()
    hub = PortalHub(db)
    core, store = hub.core, hub.store
    rnd = random.Random(2026)
    today = date.today()
    current = "2026-Fall" if today.month >= 8 else "2026-Spring"

    core.add_semester("2025-Fall", "2025-09-07")
    core.add_semester("2026-Spring", "2026-02-08")
    core.add_semester(current, (today - timedelta(days=10)).isoformat())

    ids = [store.add_instructor(n, t, d, n.lower().replace("dr. ", "").replace("prof. ", "").replace(" ", ".") + "@uni.edu", o)
           for n, t, d, o in INSTRUCTORS]
    for code, title, credits, cap, level, day, start, end, prereq, who, room, desc in COURSES:
        core.add_course(code, title, credits, cap, level, day, start, end, prereq)
        store.set_course_meta(code, ids[who], room, desc)

    students = []
    for index, name in enumerate(NAMES):
        year = 1 + index % 4
        student = core.add_student(name, year)
        store.set_student_profile(student.id, name.lower().replace(" ", ".") + "@student.uni.edu",
                                  "Computer Science" if index % 5 else "Business Informatics", ids[index % 3])
        students.append((student, year))

    # ------------------------------------------------ past semesters, graded
    plan = {1: [], 2: [("2025-Fall", ["CS101", "MA101", "EN101", "PH110"])],
            3: [("2025-Fall", ["CS101", "MA101", "EN101"]), ("2026-Spring", ["CS201", "CS220", "MA201", "BA110"])],
            4: [("2025-Fall", ["CS101", "MA101", "PH110"]), ("2026-Spring", ["CS201", "CS220", "EN101", "BA110"])]}
    for student, year in students:
        for term, codes in plan[year]:
            for code in codes:
                grade = rnd.choice(GRADE_POOL)
                eid = db.enroll(student.id, code, term, status="active")
                core.record_grade(eid, grade)
    # a few seniors finished a third-level course so level-400 prerequisites can be met
    for student, year in students:
        if year == 4 and student.id % 2 == 0:
            for code in ("CS305", "CS310"):
                if code not in db.passed_courses(student.id):
                    core.record_grade(db.enroll(student.id, code, "2026-Spring", status="active"), rnd.choice(["A-", "B+", "B", "C+"]))

    # ------------------------------------------------------ current semester
    wanted = {1: ["CS101", "CS150", "MA101", "EN101", "PH110"], 2: ["CS201", "CS220", "CS240", "MA201", "BA110", "PH210"],
              3: ["CS305", "CS310", "CS330", "EN201", "BA220", "CS240", "MA201"], 4: ["CS399", "CS420", "CS330", "CS305", "BA220"]}
    for student, year in students:
        picks = wanted[year][:]
        rnd.shuffle(picks)
        taken = 0
        for code in picks:
            if taken >= 4:
                break
            try:
                hub.enroll(student.id, code)
                taken += 1
            except ValidationError:
                continue
    # one course is full, with people waiting
    for student, year in students:
        if year == 4:
            try:
                hub.enroll(student.id, "CS399")
            except ValidationError:
                pass
    for student, year in students:
        if year == 4:
            try:
                hub.join_waitlist(student.id, "CS399")
            except ValidationError:
                continue
    hub.set_hold(students[5][0].id, "Unpaid tuition balance. Visit the bursar.")

    # ------------------------------------ assignments, submissions, scores
    kinds = [("Homework 1", "homework", 5, 100, 10), ("Quiz 1", "quiz", 8, 20, 15), ("Homework 2", "homework", 4, 100, 10),
             ("Midterm exam", "exam", -2, 100, 30), ("Project proposal", "project", -9, 50, 15), ("Lab report", "homework", -14, 100, 10)]
    for code, *_ in COURSES:
        enrolled = [r["student_id"] for r in db.connect().execute(
            "SELECT student_id FROM enrollments WHERE course_code = ? AND semester = ? AND status = 'active'", (code, current)).fetchall()]
        if not enrolled:
            continue
        for title, kind, offset, points, weight in kinds:
            due = (today + timedelta(days=offset)).isoformat()
            before = len(store.notifications(enrolled[0], 200))
            aid = store.add_assignment(code, current, title, kind, due, points, weight)
            if offset < 0:                                   # already due: most students submitted, most got scores
                for sid in enrolled:
                    if rnd.random() < 0.88:
                        store.add_submission(aid, sid, rnd.random() < 0.12)
                        if rnd.random() < 0.85:
                            store.set_score(aid, sid, round(points * rnd.uniform(0.48, 0.99), 1), "")
            del before
    for student, year in students[:14]:
        store.notify(student.id, "advisor", "Advising week is open", "Book a slot with your advisor before registration closes.")
    store.notify(None, "general", "Welcome to the new semester", "Registration is open. Courses can be dropped until the end of week 2.")
    store.notify(None, "general", "Library opening hours", "The library is open until 22:00 during exam weeks.")
    for offset, title, kind in ((6, "Drop deadline", "deadline"), (14, "Mid-term exam week", "exam"), (21, "Career fair", "academic"),
                                (30, "Public holiday", "holiday"), (45, "Registration for next semester opens", "academic"),
                                (58, "Project showcase", "academic"), (75, "Final exams begin", "exam")):
        store.add_event(title, (today + timedelta(days=offset)).isoformat(), kind)
    for code, title, *_ in COURSES:
        for kind, label in (("slides", "Lecture slides"), ("reading", "Reading list"), ("sheet", "Practice sheet")):
            store.add_resource(code, f"{title}: {label}", kind, "")
    print(f"Seeded {db.path}: {len(COURSES)} courses, {len(NAMES)} students, semester {current} (week {core.week_number(current)}).")
    return db


if __name__ == "__main__":
    seed()
