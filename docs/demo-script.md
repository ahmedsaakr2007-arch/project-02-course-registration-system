# 2-minute demo script (CourseGate)

**0:00 - What it is.** "CourseGate registers students without breaking seats,
prerequisites or the credit cap. web portal, a logic tier with the rules, SQLite."

**0:15 - Catalog.** The table shows every course with credits, seats left and
prerequisite. CS399 shows 2/2 and the status column says Full.

**0:30 - Enroll.** In *Enroll / Drop*, pick *Sara Ali*, semester 2026-Fall, then
CS399 and press *Enroll in course*: red toast "Course is full". Try CS305
(Databases): "Prerequisite CS201 is not passed". Try CS201: it enrolls, the
credits line goes to 6 of 18 and the timetable gains Mon 09:00-10:30.

**1:00 - Clash and cap.** Enroll Sara in CS220 (Tue 09:00-10:30): it goes in.
Then try a second course on the same slot, or press Enroll twice on the same
course: "Already enrolled". A student at 18 credits gets "Credit limit is 18
hours".

**1:20 - Timetable.** The *Timetable* tab shows the week grid with the course
codes in the 9-11, 11-13 and 14-16 blocks and the clash line reads "No clash".

**1:35 - Drop.** Type an enrollment id and press *Drop course*: inside week 3 it
drops and the credits line falls. Past week 3 it answers "Drop deadline passed",
and a full-time student dropping below 12 credits gets "Below full-time load".

**1:50 - Transcript and report.** *Transcript* shows GPA, credits earned and GPA
by term; *Export CSV* downloads it. *Admin and reports* exports the seats CSV,
raises a capacity, and refuses a capacity below the enrolled count.

**2:00 - Tests.** `python tests/test_console.py` - eleven cases, all green.
