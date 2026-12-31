"""Data tier: every SQL statement of CourseGate lives here.

The logic tier and the UI tier never write SQL themselves.
"""

from __future__ import annotations

import os
import sqlite3
import sys

if getattr(sys, "frozen", False):
    _RESOURCE_DIR = getattr(sys, "_MEIPASS")
    _RUN_DIR = os.path.dirname(sys.executable)
else:
    _RESOURCE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    _RUN_DIR = _RESOURCE_DIR

BASE_DIR = _RESOURCE_DIR
SCHEMA_PATH = os.path.join(_RESOURCE_DIR, "data", "schema.sql")
DEFAULT_DB = os.environ.get("APP_DB") or os.path.join(_RUN_DIR, "uniportal.db")


def remote_database() -> bool:
    """True when the app is talking to the shared Turso database, not a local file.

    Set TURSO_DATABASE_URL and TURSO_AUTH_TOKEN and every query goes over HTTPS to
    one database that all serverless instances share. Unset, nothing changes: a
    local SQLite file, the same code path the desktop build has always used.
    """
    try:
        import store
    except Exception:
        return False
    return store.enabled()


class Database:
    def __init__(self, path: str | None = None):
        self.path = path or DEFAULT_DB
        self._conn: sqlite3.Connection | None = None

    def _vis(self) -> str:
        """The visitor making this request; '' when nobody is signed in."""
        try:
            import tenancy
        except Exception:
            return ""
        return tenancy.current()

    def connect(self) -> sqlite3.Connection:
        if self._conn is None:
            if remote_database():
                import store
                self._conn = store.connect()
                self._conn.row_factory = store.Row
            else:
                self._conn = sqlite3.connect(self.path, check_same_thread=False)
                self._conn.row_factory = sqlite3.Row
                self._conn.execute("PRAGMA foreign_keys = ON")
            self._upgrade()
        return self._conn

    def _upgrade(self) -> None:
        """Give a database made by an older build the columns and tables this one needs."""
        cols = {r["name"] for r in self._conn.execute("PRAGMA table_info(courses)")}
        if cols and "dept" not in cols:
            self._conn.execute("ALTER TABLE courses ADD COLUMN dept TEXT NOT NULL DEFAULT ''")
            # Courses made before the column existed keep the department of their instructor.
            self._conn.execute(
                "UPDATE courses SET dept = COALESCE((SELECT dept FROM instructors "
                "WHERE instructors.id = courses.instructor_id), '') WHERE trim(dept) = ''")
            self._conn.commit()
        self._upgrade_accounts()

    def _upgrade_accounts(self) -> None:
        """Accounts and sessions, and the one-time cleanup of the old visitor sandboxes.

        Before accounts, a row's owner was a random per-browser id. Those rows can never
        be reached again (the cookie that named them is gone), so they are deleted once,
        which is what a clean reset of the demo data means here. Rows with no owner are
        the demo's own fictional data and are left alone.
        """
        self._conn.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, "
                                                          "value TEXT NOT NULL DEFAULT '')")
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS accounts ("
            " id INTEGER PRIMARY KEY AUTOINCREMENT,"
            " email TEXT NOT NULL UNIQUE,"
            " pass_hash TEXT NOT NULL DEFAULT '',"
            " salt TEXT NOT NULL DEFAULT '',"
            " name TEXT NOT NULL,"
            " role TEXT NOT NULL DEFAULT 'student',"
            " readonly INTEGER NOT NULL DEFAULT 0,"
            " is_guest INTEGER NOT NULL DEFAULT 0,"
            " created_at TEXT NOT NULL DEFAULT (datetime('now')))")
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS sessions ("
            " token TEXT PRIMARY KEY,"
            " account_id INTEGER NOT NULL,"
            " created_at TEXT NOT NULL,"
            " expires_at TEXT NOT NULL)")
        self._conn.execute("CREATE INDEX IF NOT EXISTS idx_session_account ON sessions (account_id)")
        # An empty file has no data to clean: the app seeds it later.
        tables = {r["name"] for r in self._conn.execute("PRAGMA table_info(students)")}
        done = None if not tables else self._conn.execute(
            "SELECT value FROM meta WHERE key = 'accounts_v1'").fetchone()
        if tables and done is None:
            legacy = "SELECT id FROM students WHERE owner <> '' AND owner NOT LIKE 'u%'"
            self._conn.execute("DELETE FROM enrollments WHERE owner <> '' AND owner NOT LIKE 'u%'")
            for table in ("waitlist", "submissions", "notifications"):
                self._conn.execute("DELETE FROM %s WHERE student_id IN (%s)" % (table, legacy))
            self._conn.execute("DELETE FROM students WHERE owner <> '' AND owner NOT LIKE 'u%'")
            self._conn.execute("INSERT OR IGNORE INTO meta (key, value) VALUES ('accounts_v1', datetime('now'))")
        self._conn.commit()

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def init_schema(self) -> None:
        if remote_database():
            # The schema file starts with DROP TABLE. On a shared database that would
            # wipe every visitor's record, so it is never run against one.
            raise RuntimeError(
                "Refusing to rebuild the schema of the shared database; "
                "load a local file with tools/turso_load.py instead")
        with open(SCHEMA_PATH, encoding="utf-8") as fh:
            self.connect().executescript(fh.read())
        self.connect().commit()

    def reset(self) -> None:
        self.init_schema()

    def add_student(self, name: str, year: int) -> int:
        cur = self.connect().execute(
            "INSERT INTO students (name, year, owner) VALUES (?,?,?)", (name, year, self._vis()))
        self.connect().commit()
        return int(cur.lastrowid or 0)

    def get_student(self, student_id: int) -> sqlite3.Row | None:
        return self.connect().execute(
            "SELECT * FROM students WHERE id = ? AND (owner = '' OR owner = ?)",
            (student_id, self._vis())).fetchone()

    def list_students(self) -> list[sqlite3.Row]:
        return self.connect().execute(
            "SELECT * FROM students WHERE owner = '' OR owner = ? ORDER BY name", (self._vis(),)).fetchall()

    def find_student(self, text: str) -> list[sqlite3.Row]:
        like = f"%{text.strip()}%"
        return self.connect().execute(
            "SELECT * FROM students WHERE (name LIKE ? OR CAST(id AS TEXT) = ?) "
            "AND (owner = '' OR owner = ?) ORDER BY name",
            (like, text.strip(), self._vis())).fetchall()

    def set_student_gpa(self, student_id: int, gpa: float) -> None:
        self.connect().execute("UPDATE students SET gpa = ? WHERE id = ? AND (owner = '' OR owner = ?)",
                               (gpa, student_id, self._vis()))
        self.connect().commit()

    def delete_student(self, student_id: int) -> None:
        self.connect().execute("DELETE FROM students WHERE id = ? AND (owner = '' OR owner = ?)",
                               (student_id, self._vis()))
        self.connect().commit()

    def add_course(self, code: str, title: str, credits: int, capacity: int,
                   prereq_code: str | None, level: int, day: str,
                   start_time: str, end_time: str, dept: str = "") -> str:
        self.connect().execute(
            "INSERT INTO courses (code, title, credits, capacity, prereq_code, level, "
            "day, start_time, end_time, dept) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (code, title, credits, capacity, prereq_code, level, day, start_time, end_time, dept))
        self.connect().commit()
        return code

    def get_course(self, code: str) -> sqlite3.Row | None:
        return self.connect().execute(
            "SELECT * FROM courses WHERE code = ?", (code,)).fetchone()

    def list_courses(self) -> list[sqlite3.Row]:
        return self.connect().execute(
            "SELECT * FROM courses ORDER BY code").fetchall()

    def search_courses(self, text: str, level: int | None = None,
                       dept: str = "") -> list[sqlite3.Row]:
        like = f"%{(text or '').strip()}%"
        sql = ("SELECT c.*, c.dept AS dept, i.dept AS instructor_dept, i.name AS instructor "
               "FROM courses c LEFT JOIN instructors i ON i.id = c.instructor_id "
               "WHERE (c.code LIKE ? OR c.title LIKE ?) ")
        params: list = [like, like]
        if level is not None:
            sql += "AND c.level = ? "
            params.append(level)
        if (dept or "").strip():
            sql += "AND c.dept = ? "
            params.append(dept.strip())
        sql += "ORDER BY c.code"
        return self.connect().execute(sql, params).fetchall()

    def list_departments(self) -> list[str]:
        rows = self.connect().execute(
            "SELECT DISTINCT dept FROM courses WHERE trim(dept) <> '' ORDER BY dept").fetchall()
        return [r["dept"] for r in rows]

    def update_capacity(self, code: str, capacity: int) -> None:
        self.connect().execute(
            "UPDATE courses SET capacity = ? WHERE code = ?", (capacity, code))
        self.connect().commit()

    def delete_course(self, code: str) -> None:
        self.connect().execute("DELETE FROM courses WHERE code = ?", (code,))
        self.connect().commit()

    def add_semester(self, code: str, start_date: str) -> None:
        self.connect().execute(
            "INSERT OR REPLACE INTO semesters (code, start_date) VALUES (?,?)",
            (code, start_date))
        self.connect().commit()

    def get_semester(self, code: str) -> sqlite3.Row | None:
        return self.connect().execute(
            "SELECT * FROM semesters WHERE code = ?", (code,)).fetchone()

    def list_semesters(self) -> list[sqlite3.Row]:
        return self.connect().execute(
            "SELECT * FROM semesters ORDER BY start_date DESC").fetchall()

    def count_enrolled(self, course_code: str, semester: str) -> int:
        row = self.connect().execute(
            "SELECT COUNT(*) AS n FROM enrollments WHERE course_code = ? "
            "AND semester = ? AND status IN ('active', 'completed')",
            (course_code, semester)).fetchone()
        return int(row["n"])

    def enroll(self, student_id: int, course_code: str, semester: str,
               status: str = "active") -> int:
        cur = self.connect().execute(
            "INSERT INTO enrollments (student_id, course_code, semester, status, owner) "
            "VALUES (?,?,?,?,?)", (student_id, course_code, semester, status, self._vis()))
        self.connect().commit()
        return int(cur.lastrowid or 0)

    def get_enrollment(self, enrollment_id: int) -> sqlite3.Row | None:
        return self.connect().execute(
            "SELECT * FROM enrollments WHERE id = ? AND (owner = '' OR owner = ?)",
            (enrollment_id, self._vis())).fetchone()

    def set_enrollment_status(self, enrollment_id: int, status: str) -> None:
        self.connect().execute(
            "UPDATE enrollments SET status = ? WHERE id = ? AND (owner = '' OR owner = ?)",
            (status, enrollment_id, self._vis()))
        self.connect().commit()

    def set_grade(self, enrollment_id: int, grade: str) -> None:
        self.connect().execute(
            "UPDATE enrollments SET grade = ?, status = 'completed' WHERE id = ? AND (owner = '' OR owner = ?)",
            (grade, enrollment_id, self._vis()))
        self.connect().commit()

    def active_enrollments(self, student_id: int, semester: str) -> list[sqlite3.Row]:
        return self.connect().execute(
            "SELECT e.*, c.title, c.credits, c.day, c.start_time, c.end_time, "
            "       c.prereq_code, c.level "
            "FROM enrollments e JOIN courses c ON c.code = e.course_code "
            "WHERE e.student_id = ? AND e.semester = ? AND e.status = 'active' "
            "AND (e.owner = '' OR e.owner = ?) ORDER BY c.code", (student_id, semester, self._vis())).fetchall()

    def student_course_in_semester(self, student_id: int, course_code: str,
                                   semester: str) -> sqlite3.Row | None:
        return self.connect().execute(
            "SELECT * FROM enrollments WHERE student_id = ? AND course_code = ? "
            "AND semester = ? AND status <> 'dropped' AND (owner = '' OR owner = ?)",
            (student_id, course_code, semester, self._vis())).fetchone()

    def semester_credits(self, student_id: int, semester: str) -> int:
        row = self.connect().execute(
            "SELECT COALESCE(SUM(c.credits), 0) AS total FROM enrollments e "
            "JOIN courses c ON c.code = e.course_code "
            "WHERE e.student_id = ? AND e.semester = ? AND e.status IN ('active','completed') "
            "AND (e.owner = '' OR e.owner = ?)",
            (student_id, semester, self._vis())).fetchone()
        return int(row["total"])

    def credits_of(self, codes: list[str]) -> int:
        """Credit hours of the named courses, for registrations the browser holds."""
        codes = [c for c in (codes or []) if c]
        if not codes:
            return 0
        marks = ",".join("?" for _ in codes)
        row = self.connect().execute(
            f"SELECT COALESCE(SUM(credits), 0) AS total FROM courses WHERE code IN ({marks})",
            tuple(codes)).fetchone()
        return int(row["total"])

    def enrolled_codes(self, student_id: int, semester: str) -> set[str]:
        """Course codes this instance already has for the student, so the same
        registration is never counted twice when the browser also holds it."""
        rows = self.connect().execute(
            "SELECT course_code FROM enrollments WHERE student_id = ? AND semester = ? "
            "AND status IN ('active','completed') AND (owner = '' OR owner = ?)",
            (student_id, semester, self._vis())).fetchall()
        return {r["course_code"] for r in rows}

    def passed_courses(self, student_id: int) -> list[str]:
        rows = self.connect().execute(
            "SELECT DISTINCT course_code FROM enrollments "
            "WHERE student_id = ? AND grade IS NOT NULL AND grade <> 'F' AND (owner = '' OR owner = ?)",
            (student_id, self._vis())).fetchall()
        return [r["course_code"] for r in rows]

    def transcript(self, student_id: int) -> list[sqlite3.Row]:
        return self.connect().execute(
            "SELECT e.semester, e.course_code, c.title, c.credits, e.grade, e.status "
            "FROM enrollments e JOIN courses c ON c.code = e.course_code "
            "WHERE e.student_id = ? AND e.status IN ('completed', 'active') AND (e.owner = '' OR e.owner = ?) "
            "ORDER BY e.semester, e.course_code", (student_id, self._vis())).fetchall()

    def graded_rows(self, student_id: int) -> list[sqlite3.Row]:
        return self.connect().execute(
            "SELECT c.credits, e.grade FROM enrollments e "
            "JOIN courses c ON c.code = e.course_code "
            "WHERE e.student_id = ? AND e.grade IS NOT NULL AND (e.owner = '' OR e.owner = ?)",
            (student_id, self._vis())).fetchall()

    def seats_report(self, semester: str) -> list[sqlite3.Row]:
        return self.connect().execute(
            "SELECT c.code, c.title, c.credits, c.capacity, c.level, c.prereq_code, "
            "  (SELECT COUNT(*) FROM enrollments e WHERE e.course_code = c.code "
            "   AND e.semester = ? AND e.status IN ('active','completed')) AS enrolled "
            "FROM courses c ORDER BY c.code", (semester,)).fetchall()

    def timetable(self, student_id: int, semester: str) -> list[sqlite3.Row]:
        return self.connect().execute(
            "SELECT c.code, c.title, c.day, c.start_time, c.end_time "
            "FROM enrollments e JOIN courses c ON c.code = e.course_code "
            "WHERE e.student_id = ? AND e.semester = ? AND e.status = 'active' "
            "AND (e.owner = '' OR e.owner = ?) ORDER BY c.day, c.start_time",
            (student_id, semester, self._vis())).fetchall()
