# CourseGate: findings for the partner

Each line carries a status: fixed in this build, disputed with the reason, or out of scope with the reason.

## Fixed in this build

1. **The course list had no department filter** (change list 17.5). Fixed on both lists that show courses. The student catalog has a department select beside the level select, and the registrar's course list has one in its header plus a Department column; both filter in the query, next to the existing text and level filters. A course now carries its own department, separate from the department of the instructor who teaches it, and the filter reads the course's, so a course taught by someone from another department still appears under its own. Two tests cover the filter, the separation of the two departments and the refusal of a course with no department.

2. **The README had no screenshots** (change list 17.1). Fixed: four images with captions, the course catalog, a blocked registration with its reason, the student timetable, and the registrar course list filtered by department.

## Fixed in this build (31 December 2026)

1. **Identity is now an account, not a per-browser cookie.** A second device used to be a second
   sandbox. There is now an `accounts` table, a `sessions` table, a sign-in screen (email and
   password, or one click on the student demo), and the data tier is stamped with the signed-in
   account's id. Register on one browser, sign in on another, and the record is the same. The
   session cookie carries a random token that is looked up in the database on every request, so it
   is valid on every serverless instance and can be ended on the server.

2. **A fixed demo identity, a read-only registrar and a reset.** The demo student is one click and
   creates a private account per visitor, so showing the demo cannot change what the next visitor
   sees. The registrar demo has fixed credentials and is read-only: the server refuses every write
   from it. Settings -> Reset my demo data restores the visitor's own record and nothing else.

3. **Every write needs a signed-in account.** Before this build the JSON actions were open, so a
   hand-made request could enrol, drop, grade or announce without any sign-in. Reads that are not
   the demo's own catalogue now need a session too, a student can only act as their own student row,
   and a student cannot call a registrar action.

4. **The old visitor rows are gone.** Rows stamped with the retired per-browser id could never be
   reached again, so the first start on the shared database deletes them once. The demo's own
   fictional data is untouched.

## Open, known gaps

- **The Cloudflare Pages copy (`cloudflare/`) still runs the old per-visitor build.** The Vercel app
  is the one with accounts. Porting sign-in to the D1 functions is the next step if that address
  stays in use.
- **No email is sent.** Sign-up takes an email as the account name and does not verify it. A real
  deployment would verify it and offer a password reset by email.

## Out of scope, with the reason

3. **The repo ships `__pycache__` folders with committed `.pyc` files.** Out of scope: repository hygiene, unrelated to this change list. The zip leaves them out.

## Disputed

None.

## Checked and confirmed in this repo, nothing to change

4. **17.2 the blocked message names the exact course or limit, with tests.** Confirmed: the eligibility messages read "Prerequisite CS101 is not passed", "Schedule clash with CS210", "Course is full" and "Registration hold: ...", the catalog shows them on the card, and the repo's own tests assert the exact strings (`tests/test_console.py:60-77`, `106-111`). All pass.

5. **17.3 waitlist with a position number.** Confirmed by the repo's tests: two students joining the same full course get positions 1 and 2, and a duplicate join is refused (`tests/test_hub.py:51-63`). The catalog row for a waiting student carries "Position N", which the card shows.

6. **17.4 time-conflict detection that names the clashing course.** Confirmed: `test_schedule_clash_is_rejected` asserts the message "Schedule clash with CS210" (`tests/test_console.py:106-111`), and it passes.

7. **17.6 weekly timetable grid.** Confirmed on the Calendar screen: Sunday to Thursday columns with the student's classes in their day and time (`web/app.js:206-214`), visible in `screenshots/timetable.png`.
