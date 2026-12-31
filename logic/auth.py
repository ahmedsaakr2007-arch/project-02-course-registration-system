"""Accounts and sessions for the hosted demo.

The old build told visitors apart by a signed cookie holding a random visitor id,
so a student who opened the site on a phone and a laptop got two different
sandboxes. This module replaces that id with a real account: an email, a password
hash and a session row in the database, so the same account sees the same records
from any browser.

Nothing here trusts the cookie for identity. The cookie carries a random token and
the token is looked up in the `sessions` table on every request, so a session is
valid on every serverless instance and can be ended on the server.

Passwords are hashed with PBKDF2-HMAC-SHA256 from the standard library. The salt is
per account and the hash never leaves the database.
"""

from __future__ import annotations

import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone

from logic.exceptions import ValidationError

ITERATIONS = 120_000
SESSION_DAYS = 30
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# The demo registrar is a fixed identity with fixed credentials. It is read-only:
# every write is refused on the server, so a visitor showing the registrar office
# cannot change the demo data another visitor is looking at.
DEMO_REGISTRAR_EMAIL = "registrar@coursegate.demo"
DEMO_REGISTRAR_PASSWORD = "RegistrarDemo2026"


def owner_of(account_id: int) -> str:
    """The value the data tier stamps on a row that belongs to this account."""
    return "u%d" % int(account_id)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _stamp(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%d %H:%M:%S")


def _hash(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), ITERATIONS).hex()


def _token_key(token: str) -> str:
    """What the sessions table stores: the token's hash, never the token itself."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class Auth:
    """Accounts, sessions and each account's private copy of the demo record."""

    def __init__(self, db):
        self.db = db

    # ---------------------------------------------------------------- tables
    def _conn(self):
        return self.db.connect()

    def ensure(self) -> None:
        """Create the account tables on a database that predates them."""
        c = self._conn()
        c.execute(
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
        c.execute(
            "CREATE TABLE IF NOT EXISTS sessions ("
            " token TEXT PRIMARY KEY,"
            " account_id INTEGER NOT NULL,"
            " created_at TEXT NOT NULL,"
            " expires_at TEXT NOT NULL)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_session_account ON sessions (account_id)")
        c.commit()

    # -------------------------------------------------------------- accounts
    def find_by_email(self, email: str):
        return self._conn().execute(
            "SELECT * FROM accounts WHERE email = ?", ((email or "").strip().lower(),)).fetchone()

    def account(self, account_id: int):
        return self._conn().execute("SELECT * FROM accounts WHERE id = ?", (int(account_id),)).fetchone()

    def register(self, email: str, password: str, name: str, role: str = "student",
                 readonly: int = 0, guest: bool = False):
        email = (email or "").strip().lower()
        name = (name or "").strip()
        if not guest:
            if not EMAIL.match(email or ""):
                raise ValidationError("That email address does not look complete.", rule="account")
            if len(password or "") < 8:
                raise ValidationError("Use a password of at least 8 characters.", rule="account")
            if self.find_by_email(email) is not None:
                raise ValidationError("An account with that email already exists. Sign in instead.", rule="account")
        if len(name) < 2:
            raise ValidationError("Type your name so the portal can greet you.", rule="account")
        salt = secrets.token_hex(16)
        pass_hash = "" if guest else _hash(password, salt)
        c = self._conn()
        cur = c.execute(
            "INSERT INTO accounts (email, pass_hash, salt, name, role, readonly, is_guest) VALUES (?,?,?,?,?,?,?)",
            (email, pass_hash, salt, name, role, int(readonly), 1 if guest else 0))
        c.commit()
        return self.account(int(cur.lastrowid or 0))

    def claim(self, account, email: str, password: str):
        """Give a guest account an email and a password, keeping its records."""
        email = (email or "").strip().lower()
        if not EMAIL.match(email or ""):
            raise ValidationError("That email address does not look complete.", rule="account")
        if len(password or "") < 8:
            raise ValidationError("Use a password of at least 8 characters.", rule="account")
        if self.find_by_email(email) is not None:
            raise ValidationError("An account with that email already exists. Sign in instead.", rule="account")
        salt = secrets.token_hex(16)
        c = self._conn()
        c.execute("UPDATE accounts SET email = ?, pass_hash = ?, salt = ?, is_guest = 0 WHERE id = ?",
                  (email, _hash(password, salt), salt, int(account["id"])))
        c.commit()
        return self.account(int(account["id"]))

    def login(self, email: str, password: str):
        row = self.find_by_email(email)
        if row is None or row["is_guest"] or not row["pass_hash"]:
            return None
        if not secrets.compare_digest(_hash(password or "", row["salt"]), row["pass_hash"]):
            return None
        return row

    def set_password(self, account, password: str) -> None:
        if len(password or "") < 8:
            raise ValidationError("Use a password of at least 8 characters.", rule="account")
        salt = secrets.token_hex(16)
        c = self._conn()
        c.execute("UPDATE accounts SET pass_hash = ?, salt = ? WHERE id = ?",
                  (_hash(password, salt), salt, int(account["id"])))
        c.commit()

    # -------------------------------------------------------------- sessions
    def new_session(self, account_id: int) -> str:
        token = secrets.token_urlsafe(32)
        now = _now()
        c = self._conn()
        c.execute("INSERT INTO sessions (token, account_id, created_at, expires_at) VALUES (?,?,?,?)",
                  (_token_key(token), int(account_id), _stamp(now), _stamp(now + timedelta(days=SESSION_DAYS))))
        c.commit()
        return token

    def session_account(self, token: str):
        """The account behind a session token, or None when it is unknown or expired."""
        if not token or len(token) < 20:
            return None
        row = self._conn().execute(
            "SELECT a.* FROM sessions s JOIN accounts a ON a.id = s.account_id "
            "WHERE s.token = ? AND s.expires_at > ?",
            (_token_key(token), _stamp(_now()))).fetchone()
        return row

    def end_session(self, token: str) -> None:
        if not token:
            return
        c = self._conn()
        c.execute("DELETE FROM sessions WHERE token = ?", (_token_key(token),))
        c.commit()

    def end_other_sessions(self, account_id: int, keep_token: str) -> None:
        c = self._conn()
        c.execute("DELETE FROM sessions WHERE account_id = ? AND token <> ?",
                  (int(account_id), _token_key(keep_token or "")))
        c.commit()

    # ------------------------------------------------- private demo records
    def student_id(self, account_id: int) -> int | None:
        row = self._conn().execute(
            "SELECT id FROM students WHERE owner = ? ORDER BY id LIMIT 1",
            (owner_of(account_id),)).fetchone()
        return int(row["id"]) if row is not None else None

    def _template(self):
        """A seeded student whose transcript makes a new account look alive.

        Only past, graded work is copied, never the current term: the visitor
        enrols themselves, and their seats are not taken from anyone else.
        """
        return self._conn().execute(
            "SELECT s.id, s.year, s.gpa, s.major, s.advisor_id, s.required_credits,"
            " (SELECT COUNT(*) FROM enrollments e WHERE e.student_id = s.id AND e.owner = ''"
            "  AND e.status = 'completed') AS done,"
            " (SELECT COUNT(*) FROM enrollments e WHERE e.student_id = s.id AND e.owner = ''"
            "  AND e.grade = 'F') AS fails"
            " FROM students s WHERE s.owner = '' AND s.hold IS NULL AND s.year BETWEEN 2 AND 4"
            " ORDER BY fails ASC, done DESC, s.id LIMIT 1").fetchone()

    def _copy_transcript(self, student_id: int, owner: str) -> None:
        """Copy a seeded student's past, graded work onto this account's student.

        Only completed semesters are copied. The current term starts empty, so the
        visitor enrols themselves and no seat is taken from anyone else.
        """
        t = self._template()
        if t is None:
            return
        c = self._conn()
        c.execute(
            "INSERT INTO enrollments (student_id, course_code, semester, status, grade, owner)"
            " SELECT ?, course_code, semester, status, grade, ? FROM enrollments"
            " WHERE student_id = ? AND owner = '' AND status = 'completed'",
            (int(student_id), owner, int(t["id"])))
        c.commit()

    def seed_record(self, account_id: int, name: str, email: str) -> int | None:
        """Give the account its own student row, with a made-up transcript."""
        owner = owner_of(account_id)
        existing = self.student_id(account_id)
        if existing is not None:
            return existing
        t = self._template()
        if t is None:
            return None
        c = self._conn()
        cur = c.execute(
            "INSERT INTO students (name, year, gpa, email, major, advisor_id, hold, required_credits, owner)"
            " VALUES (?,?,?,?,?,?,NULL,?,?)",
            (name, int(t["year"]), float(t["gpa"]), email, t["major"], t["advisor_id"],
             int(t["required_credits"]), owner))
        sid = int(cur.lastrowid or 0)
        if sid:
            self._copy_transcript(sid, owner)
        return sid or None

    def reset_record(self, account_id: int, name: str, email: str) -> int | None:
        """Put the account's demo data back to the state a new account starts in.

        The student row is kept, so its id does not move under an open page; only
        what the visitor did is removed and the made-up transcript is put back.
        """
        owner = owner_of(account_id)
        c = self._conn()
        mine = [r["id"] for r in c.execute("SELECT id FROM students WHERE owner = ?", (owner,)).fetchall()]
        for sid in mine:
            c.execute("DELETE FROM enrollments WHERE student_id = ?", (sid,))
            c.execute("DELETE FROM waitlist WHERE student_id = ?", (sid,))
            c.execute("DELETE FROM submissions WHERE student_id = ?", (sid,))
            c.execute("DELETE FROM notifications WHERE student_id = ?", (sid,))
        for extra in mine[1:]:
            c.execute("DELETE FROM students WHERE id = ?", (extra,))
        c.execute("DELETE FROM enrollments WHERE owner = ?", (owner,))
        if mine:
            c.execute("UPDATE students SET hold = NULL WHERE id = ?", (mine[0],))
        c.commit()
        if mine:
            self._copy_transcript(mine[0], owner)
            return mine[0]
        return self.seed_record(account_id, name, email)

    # ---------------------------------------------------------- demo accounts
    def ensure_demo_registrar(self):
        """The fixed, read-only registrar identity the sign-in screen shows."""
        row = self.find_by_email(DEMO_REGISTRAR_EMAIL)
        if row is not None:
            return row
        try:
            return self.register(DEMO_REGISTRAR_EMAIL, DEMO_REGISTRAR_PASSWORD,
                                 "Registrar office (demo)", role="staff", readonly=1)
        except ValidationError:
            return self.find_by_email(DEMO_REGISTRAR_EMAIL)

    def new_guest(self, name: str = "Demo Student"):
        """A private student account for a visitor who just wants to look around."""
        account = self.register("guest-%s@demo.invalid" % secrets.token_hex(8), "",
                                name, guest=True)
        self.seed_record(int(account["id"]), name, "")
        return self.account(int(account["id"]))
