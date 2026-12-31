# CourseGate - University Course Registration

## Hosted demo
Live at https://coursegate-two.vercel.app/ - no install.
The hosted demo keeps its data in one shared database (Turso, reached over HTTPS) and asks
you to sign in, so the account is the same on any device: enrol on a laptop, open the site
on a phone, and the course is there. Every row a visitor makes is stamped with their
account, so one visitor never sees another's work. Nothing is charged and no place is
reserved. Running it locally gives the desktop window and a real SQLite file in the project
folder, with no sign-in: one person, one machine.
Every name, record and grade in the demo is invented.

### Signing in

Three ways in, and the server decides who you are in all three:

| Way in | What it is |
|---|---|
| **Open the student demo** | One click, no password. The server makes a private student account with its own copy of the demo record, so two visitors never share one. Set an email and a password later (Settings -> Keep this account) and it opens on any device. |
| **Create an account** | An email and a password of at least 8 characters. The account keeps its own record, and signing in with the same email elsewhere shows the same courses, marks and timetable. |
| **Registrar office (read-only)** | The fixed demo registrar, `registrar@coursegate.demo` / `RegistrarDemo2026`. It can open every registrar screen and change nothing: the server refuses every write from that account. |

Settings -> **Reset my demo data** puts your own record back to the state a new account
starts in. It touches nothing else, so it cannot disturb another visitor.

Passwords are hashed with PBKDF2-HMAC-SHA256 (standard library, per-account salt) and the
session cookie holds a random token that is looked up in the `sessions` table on every
request, so a session can be ended on the server. Nothing in the page decides who is signed
in.

Python app for course registration: course catalog, enroll and drop with prerequisite and credit checks, GPA.

## Run

    python app.py

Demo data is created on first run. All names and records in the demo data are made up.

## Courses and departments

Every course carries its own department, and the instructor who teaches it carries theirs. The department filter on the student catalog and on the registrar's course list reads the course's department, so a course stays in its own department even when someone from another department teaches it. The department list in the filter is built from the departments courses actually use.

## Screens

![Course list](screenshots/course-list.png)

The course catalog: search, level and department on the right, seats and the department on every card.

![Blocked registration](screenshots/blocked-registration.png)

A blocked registration: the card says why, here that the prerequisite is not passed. The department filter is set to Computer Science.

![Timetable](screenshots/timetable.png)

The student's weekly timetable: classes across Sunday to Thursday, with the month and the next deadlines.

![Registrar course list](screenshots/registrar-courses.png)

The registrar's course list, filtered to Mathematics: code, title, instructor, department, credits, level, when, seats and waiting.

---

## Desktop window

`python app.py` opens the app in a window of its own, never in a browser tab:

1. **pywebview** - a real desktop window (WebView2 on Windows). Install it once with
   `pip install pywebview`. The app still runs without it.
2. **Microsoft Edge or Google Chrome in app mode** - a window with no tabs and no
   address bar, used when pywebview is not installed.
3. **Your default browser** - the last resort, so the app always opens.

The server picks a free port every time, so all the projects can run at the same
time. Closing the window stops the server.

| Switch | What it does |
|---|---|
| `python app.py` | open the app window (the normal way) |
| `python app.py --browser` | use the default browser instead of a window |
| `python app.py --no-window` | serve only, open nothing (tests, servers) |
| `python app.py --check` | build everything and exit |

Building the .exe with auto-py-to-exe: **One File**, **Window Based**, Script
Location `app.py`, Additional Files `web` -> `web` and `data` -> `data`, an icon of your own
(this repository does not ship one), and in Advanced -> Hidden Imports add `webview`,
`webview.platforms.winforms`, `webview.platforms.edgechromium`, `clr` and
`clr_loader`. PyInstaller's bundled hooks then copy the WebView2 and .NET files
by themselves.

## Repository history

A later commit in this repository, "Build from the change list", was made with a file set that left out the launcher (`app.py`), `requirements.txt`, the page in `web/`, the server and desktop modules in `ui/`, and the `__init__.py` files that let `logic/`, `ui/` and `data/` be imported, so the tree at that point could not run. Those files were restored from the earlier commit "Add README title, remove code comments"; nothing was rewritten. With them back, `python app.py --check` builds 31 actions and the test suite passes (38 tests).

`docs/` and `tools/` also exist in that earlier commit and were not restored, because the app does not need them.
