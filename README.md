# CourseGate - University Course Registration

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
Location `app.py`, Additional Files `web` -> `web` and `data` -> `data`, the icon
from the Icons folder, and in Advanced -> Hidden Imports add `webview`,
`webview.platforms.winforms`, `webview.platforms.edgechromium`, `clr` and
`clr_loader`. PyInstaller's bundled hooks then copy the WebView2 and .NET files
by themselves.
