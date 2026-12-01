"""Logic tier, part 2: PortalHub wraps RegistrationService (R1-R8) and adds the v2 rules.

    R9   waiting list: only for a full course, once per course, same checks as enrolling
         (prerequisite, hold); a freed seat goes to the first student in line
    R10  submissions: only enrolled students, once per assignment; after the due date it is marked late
    R11  scores: between 0 and the assignment maximum, only for a submitted work
    R12  announcements: a title is required and a broadcast reaches every student
    R13  registration hold: a student with a hold cannot enroll or join a waiting list

The web layer only talks to this class.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from data.database import Database
from data.extras import ExtraStore

from .exceptions import ValidationError
from .models import GRADE_POINTS, GRADES
from .services import FULL_TIME_CREDITS, MAX_CREDITS, RegistrationService

KINDS = ("homework", "quiz", "exam", "project")
RESOURCE_KINDS = ("slides", "reading", "video", "sheet", "lab")
DEGREE_CREDITS = 120


def letter(percent: float) -> str:
    for floor, grade in ((93, "A"), (90, "A-"), (87, "B+"), (83, "B"), (80, "B-"), (77, "C+"), (73, "C"), (70, "C-"), (60, "D")):
        if percent >= floor:
            return grade
    return "F"


class PortalHub:
    def __init__(self, db: Database):
        self.db = db
        self.core = RegistrationService(db)
        self.store = ExtraStore(db)

    # -------------------------------------------------------------- lookups
    @property
    def semester(self) -> str:
        return self.core.current_semester_code()

    def student(self, student_id: int) -> dict:
        self.core.student(int(student_id))
        return self.store.student_full(int(student_id)) or {}

    def students(self) -> list[dict]:
        return self.store.students_full()

    def instructors(self) -> list[dict]:
        return self.store.instructors()

    # ---------------------------------------------------------------- catalog
    def catalog(self, student_id: int | None, text: str = "", level: int | None = None) -> list[dict]:
        sem = self.semester
        rows = self.core.search_courses(text, level)
        meta = {c["code"]: c for c in self.store.courses_full()}
        waits = self.store.waitlist_counts(sem)
        mine = {r["course_code"]: r for r in self.db.active_enrollments(student_id, sem)} if student_id else {}
        passed = set(self.db.passed_courses(student_id)) if student_id else set()
        queue = {w["course_code"]: w["position"] for w in self.store.waitlist_for_student(student_id, sem)} if student_id else {}
        out = []
        for row in rows:
            info = meta.get(row["code"], {})
            state, reason = "open", ""
            if row["code"] in mine:
                state = "enrolled"
            elif row["code"] in queue:
                state, reason = "waiting", f"Position {queue[row['code']]}"
            elif row["code"] in passed:
                state = "passed"
            elif student_id:
                try:
                    self._eligible(int(student_id), row["code"], sem, check_capacity=False)
                    if row["full"]:
                        state = "full"
                except ValidationError as err:
                    state, reason = "blocked", err.message
            row.update({"instructor": info.get("instructor"), "room": info.get("room", ""),
                        "description": info.get("description", ""), "waiting": waits.get(row["code"], 0),
                        "state": state, "reason": reason})
            out.append(row)
        return out

    def course_detail(self, code: str) -> dict:
        sem = self.semester
        info = self.store.course_full(code.strip().upper())
        if info is None:
            raise ValidationError("That course does not exist", "lookup")
        info["enrolled"] = self.db.count_enrolled(info["code"], sem)
        info["waitlist"] = self.store.waitlist_for_course(info["code"], sem)
        info["assignments"] = self.store.assignments_for_course(info["code"], sem)
        info["resources"] = self.store.resources([info["code"]])
        info["roster"] = [dict(r) for r in self.db.connect().execute(
            "SELECT s.id, s.name, s.year, e.status FROM enrollments e JOIN students s ON s.id = e.student_id "
            "WHERE e.course_code = ? AND e.semester = ? AND e.status IN ('active','completed') ORDER BY s.name",
            (info["code"], sem)).fetchall()]
        return info

    # --------------------------------------------------------------- enrolling
    def _eligible(self, student_id: int, code: str, sem: str, check_capacity: bool = True) -> None:
        student = self.student(student_id)
        if student["hold"]:                                            # R13
            raise ValidationError(f"Registration hold: {student['hold']}", "R13")
        course = self.core.course(code)
        if self.db.student_course_in_semester(student_id, course.code, sem):
            raise ValidationError("Already enrolled", "R4")
        if check_capacity:
            self.core.check_capacity(course, sem)
        self.core.check_prereq(student_id, course)
        self.core.check_credits(student_id, course, sem)
        self.core.check_clash(student_id, course, sem)

    def enroll(self, student_id: int, code: str) -> dict:
        sem = self.semester
        if self.student(student_id)["hold"]:
            raise ValidationError(f"Registration hold: {self.student(student_id)['hold']}", "R13")
        enrollment = self.core.enroll(int(student_id), code, sem)
        self.store.remove_waitlist(int(student_id), enrollment.course_code, sem)
        course = self.core.course(enrollment.course_code)
        self.store.notify(int(student_id), "general", f"Registered for {course.code}",
                          f"{course.title} on {course.day} {course.start_time}-{course.end_time}.")
        return {"id": enrollment.id, "course": course.code}

    def enrollment_id(self, student_id: int, code: str) -> dict:
        row = self.db.student_course_in_semester(int(student_id), code.strip().upper(), self.semester)
        if row is None or row["status"] != "active":
            raise ValidationError("You are not registered in that course", "lookup")
        return {"id": row["id"]}

    def drop(self, enrollment_id: int) -> dict:
        row = self.db.get_enrollment(int(enrollment_id))
        enrollment = self.core.drop(int(enrollment_id))
        self.store.notify(enrollment.student_id, "general", f"Dropped {enrollment.course_code}", "The seat was released.")
        promoted = self._promote(enrollment.course_code, row["semester"] if row else self.semester)
        return {"dropped": enrollment.course_code, "promoted": promoted}

    def _promote(self, code: str, sem: str) -> str | None:
        """R9: give the freed seat to the first student in line who can still take it."""
        course = self.core.course(code)
        for entry in self.store.waitlist_for_course(code, sem):
            if self.db.count_enrolled(code, sem) >= course.capacity:
                return None
            try:
                self._eligible(entry["student_id"], code, sem)
            except ValidationError:
                continue
            self.core.enroll(entry["student_id"], code, sem)
            self.store.remove_waitlist(entry["student_id"], code, sem)
            self.store.notify(entry["student_id"], "waitlist", f"A seat opened in {code}",
                              f"You moved from the waiting list into {course.title}.")
            return entry["name"]
        return None

    def join_waitlist(self, student_id: int, code: str) -> dict:
        sem = self.semester
        course = self.core.course(code)
        self._eligible(int(student_id), course.code, sem, check_capacity=False)
        if self.db.count_enrolled(course.code, sem) < course.capacity:
            raise ValidationError("There are free seats, enroll directly", "R9")
        if any(w["course_code"] == course.code for w in self.store.waitlist_for_student(int(student_id), sem)):
            raise ValidationError("You are already on this waiting list", "R9")
        self.store.add_waitlist(int(student_id), course.code, sem)
        position = [w for w in self.store.waitlist_for_student(int(student_id), sem) if w["course_code"] == course.code][0]["position"]
        self.store.notify(int(student_id), "waitlist", f"On the waiting list for {course.code}", f"Your position is {position}.")
        return {"position": position}

    def leave_waitlist(self, student_id: int, code: str) -> None:
        self.store.remove_waitlist(int(student_id), code.strip().upper(), self.semester)

    # --------------------------------------------------------------- timetable
    def timetable(self, student_id: int, month: str | None = None) -> dict:
        sem = self.semester
        sessions = [dict(r) for r in self.db.timetable(int(student_id), sem)]
        meta = {c["code"]: c for c in self.store.courses_full()}
        for s in sessions:
            s["room"] = meta.get(s["code"], {}).get("room", "")
            s["instructor"] = meta.get(s["code"], {}).get("instructor")
        today = date.today()
        start = today.replace(day=1) - timedelta(days=7)
        events = self.store.events(start.isoformat(), (start + timedelta(days=120)).isoformat())
        deadlines = [{"title": a["title"], "day": a["due_date"], "kind": "deadline", "course": a["course_code"]}
                     for a in self.store.assignments_for_student(int(student_id), sem)]
        return {"sessions": sessions, "events": events, "deadlines": deadlines,
                "load": self.core.load(int(student_id), sem)}

    # ------------------------------------------------------------------ grades
    def grades(self, student_id: int) -> dict:
        sem = self.semester
        transcript = self.core.transcript(int(student_id))
        courses = []
        work = self.store.assignments_for_student(int(student_id), sem)
        for row in self.db.active_enrollments(int(student_id), sem):
            items = [w for w in work if w["course_code"] == row["course_code"]]
            scored = [w for w in items if w["score"] is not None]
            weight = sum(w["weight"] for w in scored)
            percent = round(sum(w["score"] / w["max_points"] * 100 * w["weight"] for w in scored) / weight, 1) if weight else None
            courses.append({"code": row["course_code"], "title": row["title"], "credits": row["credits"],
                            "percent": percent, "letter": letter(percent) if percent is not None else None,
                            "graded": len(scored), "total": len(items)})
        by_term: dict[str, list[dict]] = {}
        for item in transcript["rows"]:
            by_term.setdefault(item["semester"], []).append(item)
        return {"transcript": transcript, "current": courses, "terms": by_term}

    def recent_grades(self, student_id: int, limit: int = 6) -> list[dict]:
        rows = [w for w in self.store.assignments_for_student(int(student_id), self.semester) if w["score"] is not None]
        rows.sort(key=lambda w: (w["submitted_at"] or "", w["id"]), reverse=True)
        return [{"title": f"{w['course_code']} - {w['title']}", "score": round(w["score"] / w["max_points"] * 10, 1),
                 "percent": round(w["score"] / w["max_points"] * 100), "kind": w["kind"]} for w in rows[:limit]]

    # ---------------------------------------------------------------- progress
    def progress(self, student_id: int) -> dict:
        student = self.student(student_id)
        rows = [r for r in self.core.transcript(int(student_id))["rows"] if r["grade"] and r["grade"] != "F"]
        earned = sum(r["credits"] for r in rows)
        levels = {100: 0, 200: 0, 300: 0, 400: 0}
        courses = {c["code"]: c for c in self.store.courses_full()}
        for r in rows:
            levels[courses[r["course_code"]]["level"]] += r["credits"]
        terms: dict[str, list[tuple[int, str]]] = {}
        for g in self.store.term_gpas(int(student_id)):
            terms.setdefault(g["label"], []).append((g["credits"], g["grade"]))
        trend = [{"label": t, "value": round(sum(c * GRADE_POINTS[g] for c, g in items) / sum(c for c, _ in items), 2)}
                 for t, items in sorted(terms.items())]
        passed = set(self.db.passed_courses(int(student_id)))
        nxt = [c for c in self.catalog(int(student_id)) if c["state"] in ("open", "full") and c["level"] <= 100 * (student["year"] + 0)][:6]
        required = int(student["required_credits"] or DEGREE_CREDITS)
        return {"earned": earned, "required": required, "percent": round(earned / required * 100, 1), "levels": levels,
                "trend": trend, "passed": sorted(passed), "next": nxt, "year": student["year"], "gpa": self.core.gpa(int(student_id))}

    # ------------------------------------------------------------ assignments
    def assignments(self, student_id: int) -> list[dict]:
        today = date.today().isoformat()
        out = self.store.assignments_for_student(int(student_id), self.semester)
        for a in out:
            if a["submission_id"]:
                a["state"] = "graded" if a["score"] is not None else ("late" if a["late"] else "submitted")
            else:
                a["state"] = "missing" if a["due_date"] < today else "todo"
        return out

    def submit(self, student_id: int, assignment_id: int, today: date | None = None) -> dict:
        today = today or date.today()
        item = self.store.assignment(int(assignment_id))
        if item is None:
            raise ValidationError("That assignment does not exist", "lookup")
        if not self.db.student_course_in_semester(int(student_id), item["course_code"], item["semester"]):
            raise ValidationError("You are not enrolled in this course", "R10")
        if self.store.submission(item["id"], int(student_id)):
            raise ValidationError("You already submitted this work", "R10")
        late = today.isoformat() > item["due_date"]
        self.store.add_submission(item["id"], int(student_id), late)
        self.store.notify(int(student_id), "deadline", f"Submitted: {item['title']}",
                          ("Marked as late. " if late else "") + f"Course {item['course_code']}.")
        return {"late": late}

    def score(self, assignment_id: int, student_id: int, score, feedback: str = "") -> dict:
        item = self.store.assignment(int(assignment_id))
        if item is None:
            raise ValidationError("That assignment does not exist", "lookup")
        if self.store.submission(item["id"], int(student_id)) is None:
            raise ValidationError("Nothing was submitted yet", "R11")
        try:
            value = float(score)
        except (TypeError, ValueError):
            raise ValidationError("Score must be a number", "R11") from None
        if not 0 <= value <= item["max_points"]:
            raise ValidationError(f"Score must be between 0 and {item['max_points']}", "R11")
        self.store.set_score(item["id"], int(student_id), value, (feedback or "").strip()[:240])
        self.store.notify(int(student_id), "grade", f"New grade: {item['title']}",
                          f"{value:g} / {item['max_points']} in {item['course_code']}.")
        return {"score": value}

    def add_assignment(self, code: str, title: str, kind: str, due: str, max_points, weight) -> dict:
        course = self.core.course(code)
        if not (title or "").strip():
            raise ValidationError("Write a title", "format")
        if kind not in KINDS:
            raise ValidationError("Pick a kind: homework, quiz, exam or project", "format")
        try:
            datetime.strptime(due, "%Y-%m-%d")
            points, share = int(max_points), int(weight)
        except (TypeError, ValueError):
            raise ValidationError("Due date and points must be valid", "format") from None
        if points < 1 or not 1 <= share <= 100:
            raise ValidationError("Points must be positive and weight 1-100", "format")
        aid = self.store.add_assignment(course.code, self.semester, title.strip(), kind, due, points, share)
        for row in self.db.connect().execute("SELECT student_id FROM enrollments WHERE course_code = ? AND semester = ? "
                                             "AND status = 'active'", (course.code, self.semester)).fetchall():
            self.store.notify(row["student_id"], "deadline", f"New {kind}: {title.strip()}", f"Due {due} in {course.code}.")
        return {"id": aid}

    # ---------------------------------------------------------- notifications
    def notifications(self, student_id: int) -> dict:
        items = self.store.notifications(int(student_id))
        return {"items": items, "unread": self.store.unread(int(student_id))}

    def mark_read(self, student_id: int, notification_id: int | None = None) -> None:
        self.store.mark_read(int(student_id), int(notification_id) if notification_id else None)

    def announce(self, title: str, body: str) -> dict:
        title = (title or "").strip()
        if len(title) < 3:
            raise ValidationError("Write a title for the announcement", "R12")
        nid = self.store.notify(None, "general", title, (body or "").strip()[:400])
        return {"id": nid}

    def resources(self, student_id: int) -> list[dict]:
        codes = [r["course_code"] for r in self.db.active_enrollments(int(student_id), self.semester)]
        return self.store.resources(codes)

    # --------------------------------------------------------------- registrar
    def set_hold(self, student_id: int, reason: str | None) -> dict:
        self.core.student(int(student_id))
        reason = (reason or "").strip() or None
        self.store.set_hold(int(student_id), reason)
        if reason:
            self.store.notify(int(student_id), "hold", "A registration hold was placed", reason)
        else:
            self.store.notify(int(student_id), "hold", "Your registration hold was lifted", "You can register again.")
        return {"hold": reason}

    def record_grade(self, enrollment_id: int, grade: str) -> dict:
        enrollment = self.core.record_grade(int(enrollment_id), grade)
        self.store.notify(enrollment.student_id, "grade", f"Final grade posted: {enrollment.course_code}", f"Your grade is {enrollment.grade}.")
        return {"grade": enrollment.grade}

    def gradebook(self, code: str) -> list[dict]:
        sem = self.semester
        rows = [dict(r) for r in self.db.connect().execute(
            "SELECT e.id AS enrollment_id, e.status, e.grade, s.id AS student_id, s.name FROM enrollments e "
            "JOIN students s ON s.id = e.student_id WHERE e.course_code = ? AND e.semester = ? "
            "AND e.status IN ('active','completed') ORDER BY s.name", (code.strip().upper(), sem)).fetchall()]
        work = self.store.assignments_for_course(code.strip().upper(), sem)
        for row in rows:
            row["scores"] = {}
            for a in work:
                sub = self.store.submission(a["id"], row["student_id"])
                row["scores"][a["id"]] = sub
        return rows

    def add_course(self, data: dict) -> dict:
        course = self.core.add_course(data.get("code", ""), data.get("title", ""), _num(data.get("credits")), _num(data.get("capacity")),
                                      _num(data.get("level")), data.get("day", ""), data.get("start_time", ""), data.get("end_time", ""),
                                      data.get("prereq_code"))
        self.store.set_course_meta(course.code, _num(data.get("instructor_id")) or None, (data.get("room") or "").strip(),
                                   (data.get("description") or "").strip()[:300])
        return {"code": course.code}

    def update_capacity(self, code: str, capacity) -> dict:
        course = self.core.update_capacity(code, _num(capacity))
        promoted = []
        while True:                                         # new seats go to the waiting list (R9)
            name = self._promote(course.code, self.semester)
            if not name:
                break
            promoted.append(name)
        return {"capacity": course.capacity, "promoted": promoted}

    def add_student(self, data: dict) -> dict:
        student = self.core.add_student(data.get("name", ""), _num(data.get("year")))
        email = (data.get("email") or f"{student.name.lower().replace(' ', '.')}@uni.edu").strip()
        self.store.set_student_profile(student.id, email, data.get("major") or "Computer Science", _num(data.get("advisor_id")) or None)
        self.store.notify(student.id, "general", "Welcome to UniPortal", "Browse the catalog and register for your courses.")
        return {"id": student.id}

    # ------------------------------------------------------------------ views
    def dashboard(self, student_id: int) -> dict:
        sem = self.semester
        student = self.student(student_id)
        better, total = self.store.gpa_rank(int(student_id))
        top = max(1, round((better + 1) / total * 100)) if total else 100
        now = date.today()
        todo = [a for a in self.assignments(int(student_id)) if a["state"] in ("todo", "missing")][:5]
        return {"student": student, "semester": sem, "week": self.core.week_number(sem), "gpa": self.core.gpa(int(student_id)),
                "top_percent": top, "load": self.core.load(int(student_id), sem), "recent_grades": self.recent_grades(int(student_id)),
                "notifications": self.store.notifications(int(student_id), 5), "unread": self.store.unread(int(student_id)),
                "todo": todo, "today": now.isoformat(), "waitlist": self.store.waitlist_for_student(int(student_id), sem),
                "sessions": [dict(r) for r in self.db.timetable(int(student_id), sem)], "advisor": student.get("advisor")}

    def registrar_overview(self) -> dict:
        sem = self.semester
        seats = self.db.seats_report(sem)
        capacity = sum(r["capacity"] for r in seats)
        enrolled = sum(r["enrolled"] for r in seats)
        waits = self.store.waitlist_counts(sem)
        holds = [s for s in self.store.students_full() if s["hold"]]
        return {"semester": sem, "week": self.core.week_number(sem), "students": len(self.store.students_full()), "courses": len(seats),
                "capacity": capacity, "enrolled": enrolled, "fill": round(enrolled / capacity * 100) if capacity else 0,
                "waiting": sum(waits.values()), "holds": len(holds), "dropped": self.store.dropped_count(sem),
                "by_level": self.store.enrollment_by_level(sem), "by_day": self.store.enrollment_by_day(sem),
                "grades": sorted(self.store.grade_distribution(), key=lambda g: GRADES.index(g["label"])),
                "work": self.store.assignment_stats(sem),
                "full": [dict(r, waiting=waits.get(r["code"], 0)) for r in seats if r["enrolled"] >= r["capacity"]],
                "announcements": self.store.announcements(5)}

    def search(self, text: str) -> dict:
        text = (text or "").strip()
        if not text:
            return {"students": [], "courses": [], "instructors": []}
        students = [dict(id=s.id, name=s.name, year=s.year) for s in self.core.find_student(text)][:6]
        courses = [dict(code=c["code"], title=c["title"]) for c in self.core.search_courses(text)][:6]
        like = text.lower()
        instructors = [i for i in self.store.instructors() if like in i["name"].lower() or like in i["dept"].lower()][:4]
        return {"students": students, "courses": courses, "instructors": instructors}

    def calendar_csv(self, student_id: int) -> str:
        return self.core.export_transcript_csv(int(student_id))


def _num(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0
