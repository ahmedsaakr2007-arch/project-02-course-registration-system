"""Host adapter for the demo: WSGI in front of the app's own modules.

The application code is not modified. This file only translates a WSGI request
into the (query, body) call the app's route table already expects, and serves
the app's own web folder for everything else.

Sign-in lives here, not in the app's own tiers: the desktop build is one person on
one machine and needs no accounts. The hosted demo does, so this file reads the
session cookie, looks the session up in the database and hands the data tier the
account's owner id. Every write is refused without a session, and the demo
registrar account is refused every write because it is marked read-only.
"""
from __future__ import annotations

import json
import mimetypes
import os
import shutil
import sys
import threading
import time
from urllib.parse import parse_qs

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE not in sys.path:
    sys.path.insert(0, BASE)

os.environ.setdefault("APP_DB", "/tmp/app.db")

from logic.exceptions import ValidationError  # noqa: E402
from logic.auth import Auth, DEMO_REGISTRAR_EMAIL, DEMO_REGISTRAR_PASSWORD, owner_of  # noqa: E402
from ui.api import build_routes              # noqa: E402
import app as _app_entry                      # noqa: E402

WEB_DIR = os.path.join(BASE, "web")
ROUTE_HEADS = {"dashboard", "catalog", "calendar", "grades", "progress", "assignments",
               "notifications", "resources", "settings", "office", "courses", "people",
               "gradebook", "announce"}

_lock = threading.Lock()
_routes = None
_auth = None
_hub = None

# The session cookie. It carries a random token; the token is looked up in the
# sessions table on every request, so the cookie says nothing about who you are
# and a session can be ended on the server.
COOKIE = "cg_s"
SESSION_MAX_AGE = 60 * 60 * 24 * 30

# --- write rate limit -------------------------------------------------------
# A public demo that writes to a real database needs a ceiling. Per client IP,
# a small token bucket: WRITE_BURST writes at once, refilling one per minute.
WRITE_BURST = 20
WRITE_PER_MIN = 20
_buckets: dict[str, tuple[float, float]] = {}
_bucket_lock = threading.Lock()

# --- sign-in rate limit -----------------------------------------------------
# Passwords are worth guessing at, so sign-in attempts are counted per IP.
LOGIN_TRIES = 12
LOGIN_WINDOW = 300.0
_tries: dict[str, tuple[int, float]] = {}
_tries_lock = threading.Lock()

# --- who may call what ------------------------------------------------------
# A student account may only act as itself; the registrar screens are the staff
# account's; the demo registrar account is read-only, so every write is refused.
STUDENT_WRITES = {"/api/enroll", "/api/waitlist/join", "/api/waitlist/leave",
                  "/api/submit", "/api/read", "/api/drop"}
STAFF_WRITES = {"/api/capacity", "/api/course/add", "/api/student/add", "/api/hold",
                "/api/grade", "/api/announce", "/api/assignment/add", "/api/score"}
STAFF_READS = {"/api/registrar", "/api/gradebook"}
STUDENT_READS = {"/api/dashboard", "/api/timetable", "/api/grades", "/api/progress",
                 "/api/assignments", "/api/notifications", "/api/resources", "/api/catalog",
                 "/api/enrollment"}
PUBLIC_READS = {"/api/departments", "/api/course", "/api/instructors", "/api/search",
                "/api/students", "/api/student"}


# --------------------------------------------------------------------- setup
def _token(environ) -> str:
    for part in (environ.get("HTTP_COOKIE") or "").split(";"):
        name, _, value = part.strip().partition("=")
        if name == COOKIE:
            return value.strip()
    return ""


def _cookie_header(token: str, secure: bool = True, clear: bool = False) -> str:
    flags = "; Secure" if secure else ""
    if clear:
        return f"{COOKIE}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0{flags}"
    return f"{COOKIE}={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age={SESSION_MAX_AGE}{flags}"


def _secure(environ) -> bool:
    return (environ.get("HTTPS") == "on"
            or (environ.get("HTTP_X_FORWARDED_PROTO") or "").lower() == "https")


def _client_ip(environ) -> str:
    forwarded = (environ.get("HTTP_X_FORWARDED_FOR") or "").split(",")[0].strip()
    return forwarded or environ.get("REMOTE_ADDR") or "unknown"


def _allow_write(environ) -> bool:
    key = _client_ip(environ)
    now = time.time()
    with _bucket_lock:
        tokens, last = _buckets.get(key, (float(WRITE_BURST), now))
        tokens = min(float(WRITE_BURST), tokens + (now - last) * (WRITE_PER_MIN / 60.0))
        if tokens < 1:
            _buckets[key] = (tokens, now)
            return False
        _buckets[key] = (tokens - 1, now)
        if len(_buckets) > 5000:
            for k in [k for k, (t, _) in _buckets.items() if now - _ > 600]:
                _buckets.pop(k, None)
        return True


def _allow_try(environ) -> bool:
    key = _client_ip(environ)
    now = time.time()
    with _tries_lock:
        count, start = _tries.get(key, (0, now))
        if now - start > LOGIN_WINDOW:
            count, start = 0, now
        count += 1
        _tries[key] = (count, start)
        if len(_tries) > 5000:
            for k in [k for k, (_, s) in _tries.items() if now - s > LOGIN_WINDOW]:
                _tries.pop(k, None)
        return count <= LOGIN_TRIES


SEED_DB = os.path.join(BASE, "seed.db")


def _prepare_db():
    """Give the app a database before it asks for one.

    The demo ships a database built by the app's own seed script. Copying it into
    the writable path costs milliseconds, where seeding inside the first request
    costs tens of seconds on a cold serverless instance. The app still seeds
    itself when no bundled file is there, so nothing breaks without it.
    """
    target = os.environ.get("APP_DB") or "/tmp/app.db"
    try:
        import store
        if store.enabled():
            # The shared database already holds the demo data; there is no local
            # file to copy and nothing to seed.
            return target
    except Exception:
        pass
    if os.path.exists(target) or not os.path.exists(SEED_DB):
        return target
    folder = os.path.dirname(target)
    if folder:
        os.makedirs(folder, exist_ok=True)
    try:
        shutil.copyfile(SEED_DB, target)
    except OSError:
        pass
    return target


def _state():
    """The route table and the account store, built once per instance."""
    global _routes, _auth, _hub
    with _lock:
        if _routes is None:
            _prepare_db()
            hub = _hub = _app_entry.get_hub()
            _auth = Auth(hub.db)
            _auth.ensure()
            _auth.ensure_demo_registrar()
            _routes = build_routes(hub)
    return _routes, _auth


# ------------------------------------------------------------------- replies
def _send(start_response, status, payload, ctype):
    if isinstance(payload, str):
        payload = payload.encode("utf-8")
    start_response(status, [("Content-Type", ctype), ("Content-Length", str(len(payload))),
                            ("Cache-Control", "no-store")])
    return [payload]


def _json_out(start_response, status, data):
    return _send(start_response, status, json.dumps(data, ensure_ascii=False),
                 "application/json; charset=utf-8")


def _original_path(environ):
    """The path the visitor asked for.

    Vercel's catch-all rewrite sends every request to /api/index, so PATH_INFO
    is the function path, not the visitor's. The rewrite carries the real path
    in the __p query parameter; the headers are a second source in case a
    rewrite ever drops it. Everything below dispatches on this, never on
    PATH_INFO.
    """
    params = parse_qs(environ.get("QUERY_STRING") or "", keep_blank_values=True)
    carried = params.pop("__p", None)
    environ["demo.params"] = params
    if carried:
        path = carried[0]
    else:
        path = (environ.get("HTTP_X_ORIGINAL_PATH")
                or environ.get("HTTP_X_FORWARDED_URI")
                or environ.get("REQUEST_URI")
                or environ.get("PATH_INFO")
                or "/")
    path = path.split("?", 1)[0]
    if not path.startswith("/"):
        path = "/" + path
    return path


# --------------------------------------------------------------------- auth
def _me(auth: Auth, account) -> dict:
    """What the page needs to draw itself, and nothing about anyone else."""
    if account is None:
        return {"signed_in": False,
                "demo_registrar": {"email": DEMO_REGISTRAR_EMAIL, "password": DEMO_REGISTRAR_PASSWORD}}
    return {"signed_in": True,
            "name": account["name"],
            "email": account["email"],
            "role": account["role"],
            "readonly": bool(account["readonly"]),
            "is_guest": bool(account["is_guest"]),
            "student_id": auth.student_id(int(account["id"])),
            "demo_registrar": {"email": DEMO_REGISTRAR_EMAIL, "password": DEMO_REGISTRAR_PASSWORD}}


def _handle_auth(path, method, body, environ, account, token, extra, start_response):
    routes, auth = _state()
    secure = _secure(environ)
    if path == "/api/auth/me":
        return _json_out(start_response, "200 OK", _me(auth, account))
    if method != "POST":
        return _json_out(start_response, "405 Method Not Allowed", {"error": "Use POST"})

    def sign_in(account_row):
        fresh = auth.new_session(int(account_row["id"]))
        extra.append(("Set-Cookie", _cookie_header(fresh, secure=secure)))
        return _json_out(start_response, "200 OK", _me(auth, auth.account(int(account_row["id"]))))

    if path == "/api/auth/register":
        if not _allow_try(environ):
            return _json_out(start_response, "429 Too Many Requests",
                             {"error": "Too many sign-up attempts from here. Try again in a few minutes."})
        row = auth.register(body.get("email", ""), body.get("password", ""), body.get("name", ""))
        auth.seed_record(int(row["id"]), row["name"], row["email"])
        return sign_in(row)

    if path == "/api/auth/login":
        if not _allow_try(environ):
            return _json_out(start_response, "429 Too Many Requests",
                             {"error": "Too many sign-in attempts from here. Try again in a few minutes."})
        row = auth.login(body.get("email", ""), body.get("password", ""))
        if row is None:
            return _json_out(start_response, "401 Unauthorized",
                             {"error": "That email and password do not match an account."})
        return sign_in(row)

    if path == "/api/auth/demo":
        # One click, no password: a private student account with its own copy of the
        # demo record. Two visitors never share one, so nobody edits anyone else's data.
        if account is not None:
            return _json_out(start_response, "200 OK", _me(auth, account))
        guest = auth.new_guest()
        return sign_in(guest)

    if path == "/api/auth/claim":
        if account is None:
            return _json_out(start_response, "401 Unauthorized", {"error": "Sign in first."})
        row = auth.claim(account, body.get("email", ""), body.get("password", ""))
        return _json_out(start_response, "200 OK", _me(auth, row))

    if path == "/api/auth/logout":
        auth.end_session(token)
        extra.append(("Set-Cookie", _cookie_header("", secure=secure, clear=True)))
        return _json_out(start_response, "200 OK", _me(auth, None))

    if path == "/api/auth/reset":
        if account is None:
            return _json_out(start_response, "401 Unauthorized", {"error": "Sign in first."})
        if account["readonly"]:
            return _json_out(start_response, "403 Forbidden",
                             {"error": "This is the read-only demo account, so it has nothing to reset."})
        auth.reset_record(int(account["id"]), account["name"], account["email"])
        return _json_out(start_response, "200 OK", _me(auth, auth.account(int(account["id"]))))

    return _json_out(start_response, "404 Not Found", {"error": "Unknown action"})


# ------------------------------------------------------------------- request
def application(environ, start_response):
    path = _original_path(environ)
    method = (environ.get("REQUEST_METHOD") or "GET").upper()
    extra: list[tuple[str, str]] = []

    def reply(status, headers, exc_info=None):  # every reply carries the cookies set above
        return start_response(status, list(headers) + extra, exc_info)

    routes, auth = _state()
    token = _token(environ)
    account = auth.session_account(token) if token else None
    role = (account["role"] if account is not None else "")

    body = {}
    if method == "POST":
        try:
            size = int(environ.get("CONTENT_LENGTH") or 0)
        except ValueError:
            size = 0
        raw = environ["wsgi.input"].read(size) if size else b"{}"
        try:
            body = json.loads(raw.decode("utf-8") or "{}")
        except ValueError:
            return _json_out(reply, "400 Bad Request", {"error": "Bad request body"})

    if path.startswith("/api/auth/"):
        return _handle_auth(path, method, body, environ, account, token, extra, reply)

    try:
        if path.startswith("/api/"):
            handler = routes.get(path)
            if handler is None:
                return _json_out(reply, "404 Not Found", {"error": "Unknown action"})
            if account is None and path not in PUBLIC_READS:
                return _json_out(reply, "401 Unauthorized",
                                 {"error": "Sign in to use this part of the demo."})
            if method == "POST":
                if account is None:
                    return _json_out(reply, "401 Unauthorized", {"error": "Sign in first."})
                if account["readonly"]:
                    return _json_out(reply, "403 Forbidden",
                                     {"error": "This is the read-only demo account: it can look, not change."})
                if path in STAFF_WRITES and role != "staff":
                    return _json_out(reply, "403 Forbidden",
                                     {"error": "Only the registrar office can do that."})
                if path in STUDENT_WRITES and role != "student":
                    return _json_out(reply, "403 Forbidden", {"error": "That is a student action."})
                if not _allow_write(environ):
                    return _json_out(reply, "429 Too Many Requests",
                                     {"error": "That is a lot of changes in a minute. Try again shortly."})
            else:
                if path in STAFF_READS and role != "staff":
                    return _json_out(reply, "403 Forbidden",
                                     {"error": "Only the registrar office can see that."})

            query = {k: v[0] for k, v in (environ.get("demo.params") or {}).items()}
            mine = auth.student_id(int(account["id"])) if account is not None else None
            # A student acts as themselves: the server decides which student row a
            # read or a write touches, so a hand-made request cannot name another one.
            if role == "student":
                if path in STUDENT_READS or path in STUDENT_WRITES:
                    if mine is None:
                        return _json_out(reply, "409 Conflict",
                                         {"error": "This account has no student record. Reset the demo data."})
                    # The account's own student row is the one it reads and writes,
                    # whatever the request asked for.
                    query["sid"] = str(mine)
                    if path in STUDENT_WRITES:
                        body["sid"] = mine
                        if path == "/api/drop":
                            owner = _enrollment_owner(routes, body.get("id"))
                            if owner != owner_of(int(account["id"])):
                                return _json_out(reply, "403 Forbidden",
                                                 {"error": "That enrolment is not yours to drop."})
            try:
                import tenancy
                tenancy.set_visitor(owner_of(int(account["id"])) if account is not None else "")
            except Exception:
                pass
            try:
                with _lock:
                    result = handler(query, body)
            except ValidationError as exc:
                return _json_out(reply, "400 Bad Request",
                                 {"error": str(exc), "rule": getattr(exc, "rule", "")})
            return _json_out(reply, "200 OK", result)

        if path in ("", "/"):
            path = "/index.html"
        full = os.path.normpath(os.path.join(WEB_DIR, path.lstrip("/")))
        if not full.startswith(WEB_DIR) or not os.path.isfile(full):
            head = path.lstrip("/").split("/")[0]
            if head not in ROUTE_HEADS:
                return _send(reply, "404 Not Found", "Not found", "text/plain; charset=utf-8")
            full = os.path.join(WEB_DIR, "index.html")
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        with open(full, "rb") as fh:
            data = fh.read()
        return _send(reply, "200 OK", data, ctype)
    except Exception as exc:  # never show the visitor a database message
        sys.stderr.write("demo: %s: %s\n" % (type(exc).__name__, exc))
        return _json_out(reply, "500 Internal Server Error",
                         {"error": "Something went wrong on our side. Nothing was saved."})


def _enrollment_owner(routes, enrollment_id):
    """Which account owns an enrolment row, or '' for the demo's own data."""
    try:
        row = _hub.db.connect().execute("SELECT owner FROM enrollments WHERE id = ?",
                                        (int(enrollment_id),)).fetchone()
        return row["owner"] if row is not None else None
    except Exception:
        return None
