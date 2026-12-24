# CourseGate: findings for the partner

Each line carries a status: fixed in this build, disputed with the reason, or out of scope with the reason.

## Fixed in this build

1. **The course list had no department filter** (change list 17.5). Fixed on both lists that show courses. The student catalog has a department select beside the level select, and the registrar's course list has one in its header plus a Department column; both filter in the query, next to the existing text and level filters. A course now carries its own department, separate from the department of the instructor who teaches it, and the filter reads the course's, so a course taught by someone from another department still appears under its own. Two tests cover the filter, the separation of the two departments and the refusal of a course with no department.

2. **The README had no screenshots** (change list 17.1). Fixed: four images with captions, the course catalog, a blocked registration with its reason, the student timetable, and the registrar course list filtered by department.

## Open, known gaps

- **Identity is a per-browser cookie, so a second device is a separate sandbox.** The Cloudflare build
  keeps the Python app's model: a signed cookie names the visitor and every record is stamped with it.
  An enrolment is written to D1 and survives a reload, but a student opening the site on a phone and a
  laptop sees two different sandboxes. What it would take: a `users`/`sessions` table, a login flow
  (password or emailed magic link), and the visitor id replaced by the signed-in student's id in the
  tenancy filter. Not built, not sold around.

## Out of scope, with the reason

3. **The repo ships `__pycache__` folders with committed `.pyc` files.** Out of scope: repository hygiene, unrelated to this change list. The zip leaves them out.

## Disputed

None.

## Checked and confirmed in this repo, nothing to change

4. **17.2 the blocked message names the exact course or limit, with tests.** Confirmed: the eligibility messages read "Prerequisite CS101 is not passed", "Schedule clash with CS210", "Course is full" and "Registration hold: ...", the catalog shows them on the card, and the repo's own tests assert the exact strings (`tests/test_console.py:60-77`, `106-111`). All pass.

5. **17.3 waitlist with a position number.** Confirmed by the repo's tests: two students joining the same full course get positions 1 and 2, and a duplicate join is refused (`tests/test_hub.py:51-63`). The catalog row for a waiting student carries "Position N", which the card shows.

6. **17.4 time-conflict detection that names the clashing course.** Confirmed: `test_schedule_clash_is_rejected` asserts the message "Schedule clash with CS210" (`tests/test_console.py:106-111`), and it passes.

7. **17.6 weekly timetable grid.** Confirmed on the Calendar screen: Sunday to Thursday columns with the student's classes in their day and time (`web/app.js:206-214`), visible in `screenshots/timetable.png`.
