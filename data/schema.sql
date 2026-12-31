-- UniPortal (CourseGate engine) - Course Registration System, schema v2
-- Data tier schema (SQLite). 4 related tables: students, courses, enrollments, semesters
-- (semesters exists so the drop deadline of R5 can be checked).

PRAGMA foreign_keys = ON;

DROP TABLE IF EXISTS sessions;
DROP TABLE IF EXISTS accounts;
DROP TABLE IF EXISTS resources;
DROP TABLE IF EXISTS submissions;
DROP TABLE IF EXISTS assignments;
DROP TABLE IF EXISTS notifications;
DROP TABLE IF EXISTS waitlist;
DROP TABLE IF EXISTS events;
DROP TABLE IF EXISTS enrollments;
DROP TABLE IF EXISTS semesters;
DROP TABLE IF EXISTS courses;
DROP TABLE IF EXISTS students;
DROP TABLE IF EXISTS instructors;

CREATE TABLE instructors (
    id     INTEGER PRIMARY KEY AUTOINCREMENT,
    name   TEXT NOT NULL,
    title  TEXT NOT NULL DEFAULT 'Lecturer',
    dept   TEXT NOT NULL,
    email  TEXT NOT NULL DEFAULT '',
    office TEXT NOT NULL DEFAULT ''
);

CREATE TABLE students (
    id    INTEGER PRIMARY KEY AUTOINCREMENT,
    name  TEXT    NOT NULL,
    year  INTEGER NOT NULL CHECK (year BETWEEN 1 AND 5),
    gpa   REAL    NOT NULL DEFAULT 0.0 CHECK (gpa BETWEEN 0.0 AND 4.0),
    email      TEXT    NOT NULL DEFAULT '',
    major      TEXT    NOT NULL DEFAULT 'Computer Science',
    advisor_id INTEGER          REFERENCES instructors(id) ON DELETE SET NULL,
    hold       TEXT,                       -- R13: reason of a registration hold, NULL when none
    required_credits INTEGER NOT NULL DEFAULT 120,
    owner      TEXT    NOT NULL DEFAULT '',  -- '' = the demo's own data, else a visitor id
    CHECK (length(trim(name)) > 1)
);

CREATE TABLE courses (
    code        TEXT    PRIMARY KEY,
    title       TEXT    NOT NULL,
    credits     INTEGER NOT NULL CHECK (credits BETWEEN 1 AND 6),
    capacity    INTEGER NOT NULL CHECK (capacity > 0),
    prereq_code TEXT             REFERENCES courses(code) ON DELETE SET NULL,
    level       INTEGER NOT NULL CHECK (level IN (100, 200, 300, 400)),
    dept        TEXT    NOT NULL DEFAULT '',  -- the department the course belongs to, not the instructor's
    day         TEXT    NOT NULL CHECK (day IN ('Sun', 'Mon', 'Tue', 'Wed', 'Thu')),
    start_time  TEXT    NOT NULL,          -- 'HH:MM'
    end_time    TEXT    NOT NULL,          -- 'HH:MM'
    instructor_id INTEGER       REFERENCES instructors(id) ON DELETE SET NULL,
    room        TEXT    NOT NULL DEFAULT '',
    description TEXT    NOT NULL DEFAULT '',
    CHECK (start_time < end_time),
    CHECK (prereq_code IS NULL OR prereq_code <> code)
);

CREATE TABLE semesters (
    code       TEXT PRIMARY KEY,           -- '2026-Fall'
    start_date TEXT NOT NULL               -- 'YYYY-MM-DD'
);

CREATE TABLE enrollments (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id  INTEGER NOT NULL REFERENCES students(id)  ON DELETE CASCADE,
    course_code TEXT    NOT NULL REFERENCES courses(code) ON DELETE CASCADE,
    semester    TEXT    NOT NULL REFERENCES semesters(code),
    status      TEXT    NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'dropped', 'completed')),
    grade       TEXT             CHECK (grade IS NULL OR grade IN
                ('A','A-','B+','B','B-','C+','C','C-','D','F')),
    enrolled_at TEXT    NOT NULL DEFAULT (datetime('now')),
    owner       TEXT    NOT NULL DEFAULT ''   -- '' = the demo's own data, else a visitor id
);

-- R4: a student cannot hold the same course twice in one semester.
-- A dropped row stays for the audit trail, so the uniqueness is partial.
CREATE UNIQUE INDEX ux_enrollment_active
    ON enrollments (student_id, course_code, semester)
    WHERE status <> 'dropped';

CREATE INDEX idx_enroll_course  ON enrollments (course_code, semester, status);
CREATE INDEX idx_enroll_student ON enrollments (student_id, semester, status);

-- v2 tables ---------------------------------------------------------------
-- R9: a full course has a first-come waiting list; a freed seat goes to the first student.
CREATE TABLE waitlist (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id  INTEGER NOT NULL REFERENCES students(id)  ON DELETE CASCADE,
    course_code TEXT    NOT NULL REFERENCES courses(code) ON DELETE CASCADE,
    semester    TEXT    NOT NULL REFERENCES semesters(code),
    joined_at   TEXT    NOT NULL DEFAULT (datetime('now')),
    UNIQUE (student_id, course_code, semester)
);

CREATE TABLE assignments (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    course_code TEXT    NOT NULL REFERENCES courses(code) ON DELETE CASCADE,
    semester    TEXT    NOT NULL REFERENCES semesters(code),
    title       TEXT    NOT NULL,
    kind        TEXT    NOT NULL DEFAULT 'homework' CHECK (kind IN ('homework','quiz','exam','project')),
    due_date    TEXT    NOT NULL,          -- 'YYYY-MM-DD'
    max_points  INTEGER NOT NULL DEFAULT 100 CHECK (max_points > 0),
    weight      INTEGER NOT NULL DEFAULT 10 CHECK (weight BETWEEN 1 AND 100)
);

CREATE TABLE submissions (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    assignment_id INTEGER NOT NULL REFERENCES assignments(id) ON DELETE CASCADE,
    student_id    INTEGER NOT NULL REFERENCES students(id)    ON DELETE CASCADE,
    submitted_at  TEXT    NOT NULL DEFAULT (datetime('now')),
    late          INTEGER NOT NULL DEFAULT 0,
    score         REAL,                    -- R11: 0..max_points, set by the instructor
    feedback      TEXT    NOT NULL DEFAULT '',
    UNIQUE (assignment_id, student_id)
);

CREATE TABLE notifications (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER          REFERENCES students(id) ON DELETE CASCADE,   -- NULL = everyone
    kind       TEXT    NOT NULL DEFAULT 'general' CHECK (kind IN ('general','grade','deadline','waitlist','advisor','hold')),
    title      TEXT    NOT NULL,
    body       TEXT    NOT NULL DEFAULT '',
    created_at TEXT    NOT NULL DEFAULT (datetime('now')),
    is_read    INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE events (                      -- academic calendar: exam weeks, holidays, deadlines
    id    INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    day   TEXT NOT NULL,                   -- 'YYYY-MM-DD'
    kind  TEXT NOT NULL DEFAULT 'academic' CHECK (kind IN ('academic','holiday','deadline','exam'))
);

CREATE TABLE resources (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    course_code TEXT NOT NULL REFERENCES courses(code) ON DELETE CASCADE,
    title       TEXT NOT NULL,
    kind        TEXT NOT NULL DEFAULT 'slides' CHECK (kind IN ('slides','reading','video','sheet','lab')),
    url         TEXT NOT NULL DEFAULT ''
);

CREATE INDEX idx_assign_course ON assignments (course_code, semester);
CREATE INDEX idx_notif_student ON notifications (student_id, is_read);
CREATE INDEX idx_wait_course   ON waitlist (course_code, semester, joined_at);

-- Accounts ---------------------------------------------------------------
-- The hosted demo signs a visitor in, so the same account sees the same records
-- on any device. A row's `owner` carries 'u<account id>' for rows the account
-- created; '' stays the demo's own fictional data, the same for everyone.
CREATE TABLE accounts (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    email      TEXT    NOT NULL UNIQUE,
    pass_hash  TEXT    NOT NULL DEFAULT '',   -- PBKDF2-HMAC-SHA256, hex
    salt       TEXT    NOT NULL DEFAULT '',   -- per account, hex
    name       TEXT    NOT NULL,
    role       TEXT    NOT NULL DEFAULT 'student',  -- student | staff
    readonly   INTEGER NOT NULL DEFAULT 0,    -- 1 = the demo registrar: every write refused
    is_guest   INTEGER NOT NULL DEFAULT 0,    -- 1 = no email or password yet
    created_at TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE sessions (
    token      TEXT PRIMARY KEY,              -- sha256 of the cookie's token, never the token
    account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    created_at TEXT    NOT NULL,
    expires_at TEXT    NOT NULL
);

CREATE INDEX idx_session_account ON sessions (account_id);
