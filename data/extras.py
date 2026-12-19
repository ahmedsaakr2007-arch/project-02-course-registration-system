"""Data tier, part 2: SQL for the v2 tables (instructors, waitlist, assignments, submissions,
notifications, events, resources) and the richer student and course views.

Like database.py, this is the only place that writes SQL for these tables.
"""

from __future__ import annotations

import sqlite3

from .database import Database


def _rows(cur: sqlite3.Cursor) -> list[dict]:
    return [dict(r) for r in cur.fetchall()]


class ExtraStore:
    def __init__(self, db: Database):
        self.db = db

    @property
    def conn(self) -> sqlite3.Connection:
        return self.db.connect()

    def _vis(self) -> str:
        """The visitor making this request; '' when nobody is signed in."""
        try:
            import tenancy
        except Exception:
            return ""
        return tenancy.current()

    def _run(self, sql: str, params: tuple = ()) -> int:
        cur = self.conn.execute(sql, params)
        self.conn.commit()
        return int(cur.lastrowid or 0)

    def add_instructor(self, name: str, title: str, dept: str, email: str, office: str) -> int:
        return self._run("INSERT INTO instructors (name, title, dept, email, office) VALUES (?,?,?,?,?)",
                         (name, title, dept, email, office))

    def instructors(self) -> list[dict]:
        return _rows(self.conn.execute(
            "SELECT i.*, (SELECT COUNT(*) FROM courses c WHERE c.instructor_id = i.id) AS courses "
            "FROM instructors i ORDER BY i.name"))

    def instructor(self, instructor_id: int) -> dict | None:
        row = self.conn.execute("SELECT * FROM instructors WHERE id = ?", (instructor_id,)).fetchone()
        return dict(row) if row else None

    def set_course_meta(self, code: str, instructor_id: int | None, room: str, description: str) -> None:
        self._run("UPDATE courses SET instructor_id = ?, room = ?, description = ? WHERE code = ?",
                  (instructor_id, room, description, code))

    def course_full(self, code: str) -> dict | None:
        row = self.conn.execute(
            "SELECT c.*, i.name AS instructor, i.title AS instructor_title, i.email AS instructor_email, "
            "i.dept AS instructor_dept FROM courses c LEFT JOIN instructors i ON i.id = c.instructor_id "
            "WHERE c.code = ?", (code,)).fetchone()
        return dict(row) if row else None

    def courses_full(self) -> list[dict]:
        return _rows(self.conn.execute(
            "SELECT c.*, i.name AS instructor, i.dept AS instructor_dept FROM courses c "
            "LEFT JOIN instructors i ON i.id = c.instructor_id ORDER BY c.code"))

    def set_student_profile(self, student_id: int, email: str, major: str, advisor_id: int | None) -> None:
        self._run("UPDATE students SET email = ?, major = ?, advisor_id = ? WHERE id = ? "
                  "AND (owner = '' OR owner = ?)", (email, major, advisor_id, student_id, self._vis()))

    def set_hold(self, student_id: int, reason: str | None) -> None:
        self._run("UPDATE students SET hold = ? WHERE id = ? AND (owner = '' OR owner = ?)",
                  (reason, student_id, self._vis()))

    def student_full(self, student_id: int) -> dict | None:
        row = self.conn.execute(
            "SELECT s.*, i.name AS advisor, i.email AS advisor_email, i.office AS advisor_office "
            "FROM students s LEFT JOIN instructors i ON i.id = s.advisor_id "
            "WHERE s.id = ? AND (s.owner = '' OR s.owner = ?)", (student_id, self._vis())).fetchone()
        return dict(row) if row else None

    def students_full(self) -> list[dict]:
        return _rows(self.conn.execute(
            "SELECT s.*, i.name AS advisor FROM students s LEFT JOIN instructors i ON i.id = s.advisor_id "
            "WHERE (s.owner = '' OR s.owner = ?) ORDER BY s.name", (self._vis(),)))

    def gpa_rank(self, student_id: int) -> tuple[int, int]:
        """(students with a higher GPA, students with a GPA) for the percentile ring."""
        vis = self._vis()
        mine = self.conn.execute("SELECT gpa FROM students WHERE id = ? AND (owner = '' OR owner = ?)",
                                 (student_id, vis)).fetchone()
        total = self.conn.execute("SELECT COUNT(*) AS n FROM students WHERE gpa > 0 "
                                  "AND (owner = '' OR owner = ?)", (vis,)).fetchone()["n"]
        better = self.conn.execute("SELECT COUNT(*) AS n FROM students WHERE gpa > ? AND (owner = '' OR owner = ?)",
                                   (mine["gpa"] if mine else 0, vis)).fetchone()["n"]
        return int(better), int(total)

    def add_waitlist(self, student_id: int, code: str, semester: str) -> int:
        return self._run("INSERT INTO waitlist (student_id, course_code, semester) VALUES (?,?,?)",
                         (student_id, code, semester))

    def remove_waitlist(self, student_id: int, code: str, semester: str) -> None:
        self._run("DELETE FROM waitlist WHERE student_id = ? AND course_code = ? AND semester = ?",
                  (student_id, code, semester))

    def waitlist_for_course(self, code: str, semester: str) -> list[dict]:
        return _rows(self.conn.execute(
            "SELECT w.*, s.name FROM waitlist w JOIN students s ON s.id = w.student_id "
            "WHERE w.course_code = ? AND w.semester = ? AND (s.owner = '' OR s.owner = ?) "
            "ORDER BY w.joined_at, w.id", (code, semester, self._vis())))

    def waitlist_for_student(self, student_id: int, semester: str) -> list[dict]:
        rows = _rows(self.conn.execute(
            "SELECT w.*, c.title FROM waitlist w JOIN courses c ON c.code = w.course_code "
            "JOIN students s ON s.id = w.student_id "
            "WHERE w.student_id = ? AND w.semester = ? AND (s.owner = '' OR s.owner = ?) "
            "ORDER BY w.joined_at", (student_id, semester, self._vis())))
        for row in rows:
            ahead = self.conn.execute(
                "SELECT COUNT(*) AS n FROM waitlist WHERE course_code = ? AND semester = ? AND id < ?",
                (row["course_code"], semester, row["id"])).fetchone()["n"]
            row["position"] = int(ahead) + 1
        return rows

    def waitlist_counts(self, semester: str) -> dict[str, int]:
        rows = self.conn.execute("SELECT course_code, COUNT(*) AS n FROM waitlist WHERE semester = ? GROUP BY course_code",
                                 (semester,)).fetchall()
        return {r["course_code"]: int(r["n"]) for r in rows}

    def add_assignment(self, code: str, semester: str, title: str, kind: str, due: str, max_points: int, weight: int) -> int:
        return self._run("INSERT INTO assignments (course_code, semester, title, kind, due_date, max_points, weight) "
                         "VALUES (?,?,?,?,?,?,?)", (code, semester, title, kind, due, max_points, weight))

    def assignment(self, assignment_id: int) -> dict | None:
        row = self.conn.execute("SELECT a.*, c.title AS course_title FROM assignments a "
                                "JOIN courses c ON c.code = a.course_code WHERE a.id = ?", (assignment_id,)).fetchone()
        return dict(row) if row else None

    def assignments_for_course(self, code: str, semester: str) -> list[dict]:
        return _rows(self.conn.execute(
            "SELECT * FROM assignments WHERE course_code = ? AND semester = ? ORDER BY due_date, id", (code, semester)))

    def assignments_for_student(self, student_id: int, semester: str) -> list[dict]:
        return _rows(self.conn.execute(
            "SELECT a.*, c.title AS course_title, s.id AS submission_id, s.submitted_at, s.late, s.score, s.feedback "
            "FROM assignments a "
            "JOIN enrollments e ON e.course_code = a.course_code AND e.semester = a.semester "
            "     AND e.student_id = ? AND e.status IN ('active','completed') "
            "JOIN courses c ON c.code = a.course_code "
            "LEFT JOIN submissions s ON s.assignment_id = a.id AND s.student_id = ? "
            "WHERE a.semester = ? AND (e.owner = '' OR e.owner = ?) ORDER BY a.due_date, a.id",
            (student_id, student_id, semester, self._vis())))

    def submission(self, assignment_id: int, student_id: int) -> dict | None:
        row = self.conn.execute("SELECT * FROM submissions WHERE assignment_id = ? AND student_id = ?",
                                (assignment_id, student_id)).fetchone()
        return dict(row) if row else None

    def add_submission(self, assignment_id: int, student_id: int, late: bool, score: float | None = None,
                       feedback: str = "") -> int:
        return self._run("INSERT INTO submissions (assignment_id, student_id, late, score, feedback) VALUES (?,?,?,?,?)",
                         (assignment_id, student_id, 1 if late else 0, score, feedback))

    def set_score(self, assignment_id: int, student_id: int, score: float, feedback: str) -> None:
        self._run("UPDATE submissions SET score = ?, feedback = ? WHERE assignment_id = ? AND student_id = ?",
                  (score, feedback, assignment_id, student_id))

    def submissions_for_assignment(self, assignment_id: int) -> list[dict]:
        return _rows(self.conn.execute(
            "SELECT s.*, st.name FROM submissions s JOIN students st ON st.id = s.student_id "
            "WHERE s.assignment_id = ? AND (st.owner = '' OR st.owner = ?) ORDER BY st.name",
            (assignment_id, self._vis())))

    def notify(self, student_id: int | None, kind: str, title: str, body: str = "") -> int:
        return self._run("INSERT INTO notifications (student_id, kind, title, body) VALUES (?,?,?,?)",
                         (student_id, kind, title, body))

    def notifications(self, student_id: int, limit: int = 60) -> list[dict]:
        return _rows(self.conn.execute(
            "SELECT * FROM notifications WHERE (student_id = ? OR student_id IS NULL) "
            "AND (student_id IS NULL OR COALESCE((SELECT owner FROM students WHERE id = notifications.student_id), '') IN ('', ?)) "
            "ORDER BY created_at DESC, id DESC LIMIT ?", (student_id, self._vis(), limit)))

    def mark_read(self, student_id: int, notification_id: int | None) -> None:
        if notification_id:
            self._run("UPDATE notifications SET is_read = 1 WHERE id = ? AND student_id = ?", (notification_id, student_id))
        else:
            self._run("UPDATE notifications SET is_read = 1 WHERE student_id = ?", (student_id,))

    def unread(self, student_id: int) -> int:
        return int(self.conn.execute("SELECT COUNT(*) AS n FROM notifications WHERE student_id = ? AND is_read = 0",
                                     (student_id,)).fetchone()["n"])

    def announcements(self, limit: int = 20) -> list[dict]:
        return _rows(self.conn.execute(
            "SELECT * FROM notifications WHERE student_id IS NULL ORDER BY created_at DESC, id DESC LIMIT ?", (limit,)))

    def add_event(self, title: str, day: str, kind: str) -> int:
        return self._run("INSERT INTO events (title, day, kind) VALUES (?,?,?)", (title, day, kind))

    def events(self, start: str, end: str) -> list[dict]:
        return _rows(self.conn.execute("SELECT * FROM events WHERE day BETWEEN ? AND ? ORDER BY day, id", (start, end)))

    def add_resource(self, code: str, title: str, kind: str, url: str) -> int:
        return self._run("INSERT INTO resources (course_code, title, kind, url) VALUES (?,?,?,?)", (code, title, kind, url))

    def resources(self, codes: list[str]) -> list[dict]:
        if not codes:
            return []
        marks = ",".join("?" * len(codes))
        return _rows(self.conn.execute(
            f"SELECT r.*, c.title AS course_title FROM resources r JOIN courses c ON c.code = r.course_code "
            f"WHERE r.course_code IN ({marks}) ORDER BY r.course_code, r.id", tuple(codes)))

    def grade_distribution(self) -> list[dict]:
        return _rows(self.conn.execute("SELECT grade AS label, COUNT(*) AS value FROM enrollments "
                                       "WHERE grade IS NOT NULL AND (owner = '' OR owner = ?) GROUP BY grade",
                                       (self._vis(),)))

    def enrollment_by_level(self, semester: str) -> list[dict]:
        return _rows(self.conn.execute(
            "SELECT c.level AS label, COUNT(*) AS value FROM enrollments e JOIN courses c ON c.code = e.course_code "
            "WHERE e.semester = ? AND e.status IN ('active','completed') AND (e.owner = '' OR e.owner = ?) "
            "GROUP BY c.level ORDER BY c.level", (semester, self._vis())))

    def enrollment_by_day(self, semester: str) -> list[dict]:
        return _rows(self.conn.execute(
            "SELECT c.day AS label, COUNT(*) AS value FROM enrollments e JOIN courses c ON c.code = e.course_code "
            "WHERE e.semester = ? AND e.status = 'active' AND (e.owner = '' OR e.owner = ?) "
            "GROUP BY c.day", (semester, self._vis())))

    def dropped_count(self, semester: str) -> int:
        return int(self.conn.execute("SELECT COUNT(*) AS n FROM enrollments WHERE semester = ? "
                                     "AND status = 'dropped' AND (owner = '' OR owner = ?)",
                                     (semester, self._vis())).fetchone()["n"])

    def assignment_stats(self, semester: str) -> dict:
        row = self.conn.execute(
            "SELECT COUNT(*) AS submitted, SUM(late) AS late, AVG(CASE WHEN s.score IS NOT NULL THEN s.score * 100.0 / a.max_points END) AS avg "
            "FROM submissions s JOIN assignments a ON a.id = s.assignment_id WHERE a.semester = ?", (semester,)).fetchone()
        return {"submitted": int(row["submitted"] or 0), "late": int(row["late"] or 0), "average": round(row["avg"] or 0, 1)}

    def term_gpas(self, student_id: int) -> list[dict]:
        return _rows(self.conn.execute(
            "SELECT e.semester AS label, c.credits AS credits, e.grade AS grade FROM enrollments e "
            "JOIN courses c ON c.code = e.course_code WHERE e.student_id = ? AND e.grade IS NOT NULL "
            "AND (e.owner = '' OR e.owner = ?) ORDER BY e.semester", (student_id, self._vis())))
