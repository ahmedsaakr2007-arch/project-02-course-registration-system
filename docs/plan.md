# Step 1 - Analyze (CourseGate)

## Users
| User | What they do in the app |
| --- | --- |
| Student | Browses the catalog, enrolls and drops courses, reads the timetable and the transcript |
| Registrar | Manages courses and capacity, exports transcripts and the seats report |
| Instructor | Records the final grade of a course |

## Three use cases
1. **Enroll in course** - pick a student, a semester and a course; the system checks seats, prerequisites, credits and the timetable.
2. **Drop course** - drop an active enrollment inside the week-3 window without falling below full-time load.
3. **View transcript** - GPA, credits earned and the courses with their grades.

## Sample data
9 courses (CS101, CS201, CS220, CS305, CS310, CS330, CS399, MA101, PH110), 3 of
them with prerequisites; 4 students; 3 semesters (2025-Fall and 2026-Spring with
grades, the current semester starting 10 days ago so the drop window is open);
9 graded past enrollments and 8 current ones, including CS399 filled to its
capacity of 2 so the "course is full" rule is easy to demo.

## Business rules
| ID | Rule | Enforced in | Message |
| --- | --- | --- | --- |
| R1 | Reject enrollment when the course is full | Logic | Course is full |
| R2 | Reject if the prerequisite is not passed | Logic | Prerequisite CS101 is not passed |
| R3 | Maximum 18 credit hours per semester | Logic | Credit limit is 18 hours |
| R4 | No course twice in the same semester | Data (partial unique index) | Already enrolled |
| R5 | Drop only before week 3 | Logic | Drop deadline passed |
| R6 | Minimum 12 credits to stay full-time | Logic | Below full-time load |
| R7 | Two courses cannot share a time slot | Logic | Schedule clash with CS210 |
| R8 | Capacity can rise but never below the enrolled count | Logic | Capacity below enrolled |

R6 is applied to the drop case: a student who already carries 12+ credits cannot
drop into a part-time load. A student who is already part-time can drop freely.
