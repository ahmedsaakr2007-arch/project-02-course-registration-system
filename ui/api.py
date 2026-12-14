"""UI tier: the JSON actions the web page calls. Each one is a thin wrapper over PortalHub."""

from __future__ import annotations

from typing import Callable

from logic.hub import PortalHub


def _int(value, default=None):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def build_routes(hub: PortalHub) -> dict[str, Callable[[dict, dict], object]]:
    def level(q: dict):
        return _int(q.get("level"))

    return {
        "/api/students": lambda q, b: hub.students(),
        "/api/student": lambda q, b: hub.student(int(q["id"])),
        "/api/instructors": lambda q, b: hub.instructors(),
        "/api/dashboard": lambda q, b: hub.dashboard(int(q["sid"])),
        "/api/catalog": lambda q, b: hub.catalog(_int(q.get("sid")), q.get("q", ""), level(q), q.get("dept", "")),
        "/api/departments": lambda q, b: hub.departments(),
        "/api/course": lambda q, b: hub.course_detail(q["code"]),
        "/api/timetable": lambda q, b: hub.timetable(int(q["sid"])),
        "/api/grades": lambda q, b: hub.grades(int(q["sid"])),
        "/api/progress": lambda q, b: hub.progress(int(q["sid"])),
        "/api/assignments": lambda q, b: hub.assignments(int(q["sid"])),
        "/api/notifications": lambda q, b: hub.notifications(int(q["sid"])),
        "/api/resources": lambda q, b: hub.resources(int(q["sid"])),
        "/api/registrar": lambda q, b: hub.registrar_overview(),
        "/api/gradebook": lambda q, b: hub.gradebook(q["code"]),
        "/api/search": lambda q, b: hub.search(q.get("q", "")),
        "/api/enroll": lambda q, b: hub.enroll(int(b["sid"]), b["code"], b.get("held")),
        "/api/enrollment": lambda q, b: hub.enrollment_id(int(q["sid"]), q["code"]),
        "/api/drop": lambda q, b: hub.drop(int(b["id"])),
        "/api/waitlist/join": lambda q, b: hub.join_waitlist(int(b["sid"]), b["code"]),
        "/api/waitlist/leave": lambda q, b: hub.leave_waitlist(int(b["sid"]), b["code"]) or {"ok": True},
        "/api/submit": lambda q, b: hub.submit(int(b["sid"]), int(b["assignment_id"])),
        "/api/score": lambda q, b: hub.score(int(b["assignment_id"]), int(b["student_id"]), b.get("score", ""), b.get("feedback", "")),
        "/api/assignment/add": lambda q, b: hub.add_assignment(b.get("code", ""), b.get("title", ""), b.get("kind", ""), b.get("due", ""),
                                                               b.get("max_points", ""), b.get("weight", "")),
        "/api/read": lambda q, b: hub.mark_read(int(b["sid"]), _int(b.get("id", ""))) or {"ok": True},
        "/api/announce": lambda q, b: hub.announce(b.get("title", ""), b.get("body", "")),
        "/api/hold": lambda q, b: hub.set_hold(int(b["student_id"]), b.get("reason", "")),
        "/api/grade": lambda q, b: hub.record_grade(int(b["enrollment_id"]), b.get("grade", "")),
        "/api/course/add": lambda q, b: hub.add_course(b),
        "/api/capacity": lambda q, b: hub.update_capacity(b.get("code", ""), b.get("capacity", "")),
        "/api/student/add": lambda q, b: hub.add_student(b),
    }
