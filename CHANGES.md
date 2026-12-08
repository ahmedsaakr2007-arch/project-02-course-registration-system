# CourseGate: build notes

Repo: https://github.com/ahmedsaakr2007-arch/project-02-course-registration-system
Built against: commit b11238b on main, read-only clone, nothing pushed
Change list: 00-02-booking-apps-034ae441.md, section 17, items 17.1 and 17.5
Built: 8 December 2026, revised the same evening: a course now has its own department

## What is in this zip

Only the new and changed files, at their real paths under `02/project-02-course-registration-system/`, plus `CHANGES.md`, `ISSUES.md` and `screenshots/`. It is not a copy of the whole repo: unzip it over a fresh clone of the repo above and the app runs as before. The app creates its demo database (`uniportal.db`) on first run, so that file and every `__pycache__` folder are left out, and there is no key, token or connection string in it.

## How the screenshots were taken

All eight apps in this batch are a pywebview window over a small stdlib HTTP server, so the shots come from that same server rather than from a browser stand-in. Clone the repo, start it headless with `PORT=8765 python3 app.py --no-window`, poll `/api/students` until it answers, then drive Chrome through Playwright (node, `channel: 'chrome'`, `--hide-scrollbars`, `--force-device-scale-factor=1`, `colorScheme: 'light'`, an init script that writes the app's theme key `app_theme` as light before the first paint, and this app's own session key `up_session` so the shot is taken as a signed-in student or as the registrar), open the hash route of the screen that changed at a 1280x800 viewport, set the filter selects where a filtered screen is the point, wait for that screen's own selector and for networkidle, screenshot, and kill the server. Screens read the demo data the app writes into SQLite on first run, so each shot is taken against a seeded record chosen to show the changed part (here: a student with twelve blocked courses, so the reasons show), and every PNG is opened and looked at before it is filed. A 390-wide shot is added only where the app really has a narrow layout; this app is a desk screen, so this build has none.

## Changed files

### `data/schema.sql`: the course's own department (item 17.5)

`courses` gains a `dept` column. The department belongs to the course; `instructors.dept` is untouched and still records the department each instructor works in. The two are separate fields, and neither is derived from the other.

### `data/database.py`: the column, the migration and the filter (item 17.5)

- `add_course` writes the department with the rest of the course.
- `search_courses` now selects the course's department as `dept` and the instructor's as `instructor_dept`, and filters on `c.dept`, so the filter follows the course rather than the person teaching it.
- `list_departments()` returns the departments courses actually use, which is what the filter can match.
- `connect()` runs a small `_upgrade()`: a database made by an older build gets the `dept` column added, and every existing course is filled with the department of its instructor at that moment. Nothing else in an old database is touched, and a fresh database skips it.

### `logic/models.py`: a course must name its department

The `Course` model carries `dept`, reads it from the row, and refuses to save a course without one ("Course department is required"), so a course can never fall out of every filter.

### `logic/services.py`: the department reaches the catalog rows (item 17.5)

`search_courses(text, level, dept)` passes the department down and puts `dept` (the course's) and `instructor_dept` (the instructor's) on every row. `add_course` takes and validates the department.

### `logic/hub.py`: catalog, department list and the course form (item 17.5)

`catalog()` takes a department and passes it through; each row carries both departments. `departments()` returns the list the page fills its select with, and `add_course()` accepts the department the registrar picks.

### `data/extras.py`: both departments on the joined rows (item 17.5)

`course_full()` and `courses_full()` also return `instructor_dept`, so the course window can show the course's department and the instructor's side by side.

### `data/seed.py`: every seeded course gets its department

The 18 demo courses take their department from their code: CS Computer Science, MA Mathematics, PH Physics, EN English, BA Business. Every seeded course has one, and in the demo data it matches the instructor's department.

### `ui/api.py`: two routes (item 17.5)

`/api/catalog` accepts `dept`, and `/api/departments` returns the department names.

### `web/app.js`: the filter on both lists, and the department on the course itself (item 17.5)

- The student catalog has a department select next to the level select. It is remembered in the page state like the other filters, it sends the department to the server, and each course card shows the course's department beside the instructor.
- The registrar's course list has a department select in the page header and a Department column, also filtered on the server.
- The course window shows the course's department on its own row, and the instructor line shows the instructor's department, so the two are visibly separate.
- The new-course form has a Department field, offered from the departments already in use and free to type a new one.

### `tests/test_hub.py`: the filter and the separation under test (item 17.5)

- One test builds two instructors in different departments, adds a course for each, and adds a third course owned by Computer Science but taught by the Mathematics professor. It checks that the filter returns the courses of the department asked for (following the course, not the instructor), that the mixed course keeps its own department while `instructor_dept` still reads Mathematics, that `departments()` lists both, and that an empty department returns everything.
- A second test checks that a course with a blank department is refused with "Course department is required".

### `README.md`: Screens, and how departments work (items 17.1 and 17.5)

A `## Courses and departments` paragraph explaining that the filter reads the course's own department, and a `## Screens` section with four images and captions: the course catalog, a blocked registration with its reason, the student timetable, and the registrar course list filtered by department. The README had no image before.

## What happens when a course's department differs from its instructor's

The two are independent fields, so they can disagree, for example a Mathematics professor teaching a Computer Science course. In that case:

- The department filter follows the course. The course appears under Computer Science, not under Mathematics.
- The Department column in the registrar's list, and the department on the student's course card, show the course's department.
- The instructor keeps their own department: `instructors.dept` is unchanged, and the course window shows it on the instructor line, marked as the instructor's department.
- Nothing is copied from one field to the other after a course exists. Changing an instructor's department does not move their courses, and changing a course's department does not touch the instructor.

No seeded course currently differs from its instructor's department; the test above covers the case.

## Checks run

- `python3 -m pytest tests -q`: 37 passed, 1 skipped (the desktop-window test needs a display). Two tests are new.
- Live against the running app, freshly seeded: `/api/departments` returns Business, Computer Science, English, Mathematics and Physics; `catalog?dept=Computer Science` returns the ten CS courses and nothing else; all 18 seeded courses have a department; `course?code=CS101` returns `dept` Computer Science and `instructor_dept` Computer Science.
- The student catalog with the select set to Computer Science shows only those cards, each carrying its department; the registrar table with the select set to Mathematics shows its two courses with the Department column filled. Both are in `screenshots/`.
- Migration: opening a database built before this change adds the column and fills each course from its instructor. Checked by building a database with the old schema, opening it with the new code, and reading the departments back.

## Judgment calls

- A course must have a department, and saving one without it is refused. The alternative was to allow an empty department, which would leave that course invisible to every filter.
- The department list in the filter comes from the courses, not from the instructors, because the filter matches courses. A department that only exists on an instructor's record has no courses to show.
- The filter is server-side, like the level filter it sits next to, rather than a client-side hide, so the seat and waiting counts on screen always come from the same query.
