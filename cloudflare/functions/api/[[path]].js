// CourseGate on Cloudflare Pages + D1.
// The Python app (logic/hub.py, logic/services.py, data/*.py) is the specification:
// same routes, same JSON, same rules (capacity R1, prereq R2, credits R3, no duplicate R4,
// drop deadline R5, full-time floor R6, clash R7, capacity floor R8, waitlist R9,
// submissions R10, scores R11, announcements R12, holds R13).

const GRADES = ["A", "A-", "B+", "B", "B-", "C+", "C", "C-", "D", "F"];
const GRADE_POINTS = { "A": 4.0, "A-": 3.7, "B+": 3.3, "B": 3.0, "B-": 2.7, "C+": 2.3, "C": 2.0, "C-": 1.7, "D": 1.0, "F": 0.0 };
const MAX_CREDITS = 18, FULL_TIME_CREDITS = 12, DROP_DEADLINE_WEEK = 3;
const DAY_COLUMNS = ["Sun", "Mon", "Tue", "Wed", "Thu"];
const KINDS = ["homework", "quiz", "exam", "project"];
const DEGREE_CREDITS = 120;

class ValidationError extends Error {
  constructor(message, rule) { super(message); this.rule = rule || ""; }
}

// ---------- database helpers ----------
async function all(env, sql, ...args) {
  const st = env.DB.prepare(sql);
  const r = args.length ? await st.bind(...args).all() : await st.all();
  return r.results || [];
}
async function one(env, sql, ...args) {
  const rows = await all(env, sql, ...args);
  return rows.length ? rows[0] : null;
}
async function exec(env, sql, ...args) {
  const st = env.DB.prepare(sql);
  const r = args.length ? await st.bind(...args).run() : await st.run();
  const meta = r.meta || {};
  return { lastId: meta.last_row_id || 0, changes: meta.changes || 0 };
}
function num(v) { const n = parseInt(v, 10); return Number.isFinite(n) ? n : 0; }
function intOrNull(v) { const n = parseInt(v, 10); return Number.isFinite(n) ? n : null; }
function todayISO() { return new Date().toISOString().slice(0, 10); }
function daysBetween(a, b) { return Math.floor((Date.parse(b + "T00:00:00Z") - Date.parse(a + "T00:00:00Z")) / 86400000); }
function toMinutes(t) { const m = /^([01]\d|2[0-3]):([0-5]\d)$/.exec(String(t || "").trim()); if (!m) throw new ValidationError("Times must look like 09:00", "format"); return Number(m[1]) * 60 + Number(m[2]); }
function letter(percent) {
  const floors = [[93, "A"], [90, "A-"], [87, "B+"], [83, "B"], [80, "B-"], [77, "C+"], [73, "C"], [70, "C-"], [60, "D"]];
  for (const [f, g] of floors) if (percent >= f) return g;
  return "F";
}

// ---------- visitor identity (signed cookie, same idea as api/index.py) ----------
const COOKIE = "cg_v";
function b64url(buf) { return btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, ""); }
async function sign(secret, vid) {
  const key = await crypto.subtle.importKey("raw", new TextEncoder().encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const sig = await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(vid));
  return b64url(sig).slice(0, 32);
}
function cookieValue(request, name) {
  const raw = request.headers.get("Cookie") || "";
  for (const part of raw.split(";")) {
    const [k, ...rest] = part.trim().split("=");
    if (k === name) return rest.join("=");
  }
  return "";
}
async function visitorOf(request, secret) {
  const raw = cookieValue(request, COOKIE);
  if (raw && raw.includes(".")) {
    const i = raw.lastIndexOf(".");
    const vid = raw.slice(0, i), sig = raw.slice(i + 1);
    if (vid && sig === await sign(secret, vid)) return { vid, minted: false };
  }
  const vid = [...crypto.getRandomValues(new Uint8Array(12))].map(b => b.toString(16).padStart(2, "0")).join("");
  return { vid, minted: true };
}

// ---------- the hub: PortalHub over D1 ----------
class Hub {
  constructor(env, vis) { this.env = env; this.vis = vis || ""; }

  // --- core (RegistrationService) ---
  async semesters() { return all(this.env, "SELECT * FROM semesters ORDER BY start_date DESC"); }
  async currentSemester() {
    const rows = await this.semesters();
    if (!rows.length) throw new ValidationError("No semester is set up yet", "lookup");
    return rows[0].code;
  }
  async semester(code) {
    const row = await one(this.env, "SELECT * FROM semesters WHERE code = ?", String(code || "").trim());
    if (!row) throw new ValidationError("Unknown semester", "lookup");
    return row;
  }
  async weekNumber(semester) {
    const row = await this.semester(semester);
    return Math.max(1, Math.floor(daysBetween(String(row.start_date).slice(0, 10), todayISO()) / 7) + 1);
  }
  async student(id) {
    const row = await one(this.env, "SELECT * FROM students WHERE id = ? AND (owner = '' OR owner = ?)", num(id), this.vis);
    if (!row) throw new ValidationError("That student does not exist", "lookup");
    return row;
  }
  async course(code) {
    const row = await one(this.env, "SELECT * FROM courses WHERE code = ?", String(code || "").trim().toUpperCase());
    if (!row) throw new ValidationError("That course does not exist", "lookup");
    return row;
  }
  async countEnrolled(code, sem) {
    const row = await one(this.env, "SELECT COUNT(*) AS n FROM enrollments WHERE course_code = ? AND semester = ? AND status IN ('active','completed')", code, sem);
    return row ? Number(row.n) : 0;
  }
  async studentCourseInSemester(sid, code, sem) {
    return one(this.env, "SELECT * FROM enrollments WHERE student_id = ? AND course_code = ? AND semester = ? AND status <> 'dropped' AND (owner = '' OR owner = ?)", sid, code, sem, this.vis);
  }
  async activeEnrollments(sid, sem) {
    return all(this.env, "SELECT e.*, c.title, c.credits, c.day, c.start_time, c.end_time, c.prereq_code, c.level FROM enrollments e JOIN courses c ON c.code = e.course_code WHERE e.student_id = ? AND e.semester = ? AND e.status = 'active' AND (e.owner = '' OR e.owner = ?) ORDER BY c.code", sid, sem, this.vis);
  }
  async semesterCredits(sid, sem) {
    const row = await one(this.env, "SELECT COALESCE(SUM(c.credits),0) AS total FROM enrollments e JOIN courses c ON c.code = e.course_code WHERE e.student_id = ? AND e.semester = ? AND e.status IN ('active','completed') AND (e.owner = '' OR e.owner = ?)", sid, sem, this.vis);
    return row ? Number(row.total) : 0;
  }
  async passedCourses(sid) {
    const rows = await all(this.env, "SELECT DISTINCT course_code FROM enrollments WHERE student_id = ? AND grade IS NOT NULL AND grade <> 'F' AND (owner = '' OR owner = ?)", sid, this.vis);
    return rows.map(r => r.course_code);
  }
  async transcriptRows(sid) {
    return all(this.env, "SELECT e.semester, e.course_code, c.title, c.credits, e.grade, e.status FROM enrollments e JOIN courses c ON c.code = e.course_code WHERE e.student_id = ? AND e.status IN ('completed','active') AND (e.owner = '' OR e.owner = ?) ORDER BY e.semester, e.course_code", sid, this.vis);
  }
  async gradedRows(sid) {
    return all(this.env, "SELECT c.credits, e.grade FROM enrollments e JOIN courses c ON c.code = e.course_code WHERE e.student_id = ? AND e.grade IS NOT NULL AND (e.owner = '' OR e.owner = ?)", sid, this.vis);
  }
  async gpa(sid) {
    const rows = await this.gradedRows(sid);
    const credits = rows.reduce((a, r) => a + Number(r.credits), 0);
    if (!credits) return Number((await this.student(sid)).gpa);
    const points = rows.reduce((a, r) => a + Number(r.credits) * GRADE_POINTS[r.grade], 0);
    return Math.round((points / credits) * 100) / 100;
  }
  async transcript(sid) {
    const rows = await this.transcriptRows(sid);
    const graded = rows.filter(r => r.grade);
    const earned = graded.filter(r => r.grade !== "F").reduce((a, r) => a + Number(r.credits), 0);
    const term_gpa = {};
    const byTerm = {};
    for (const r of rows) (byTerm[r.semester] = byTerm[r.semester] || []).push(r);
    for (const [term, items] of Object.entries(byTerm)) {
      const credits = items.filter(i => i.grade).reduce((a, i) => a + Number(i.credits), 0);
      if (credits) term_gpa[term] = Math.round(items.filter(i => i.grade).reduce((a, i) => a + Number(i.credits) * GRADE_POINTS[i.grade], 0) / credits * 100) / 100;
    }
    return { rows, gpa: await this.gpa(sid), credits: earned, term_gpa };
  }
  async load(sid, sem) {
    const credits = await this.semesterCredits(sid, sem);
    return { credits, max: MAX_CREDITS, full_time: credits >= FULL_TIME_CREDITS, week: await this.weekNumber(sem) };
  }
  async checkCapacity(course, sem) {
    if (await this.countEnrolled(course.code, sem) >= Number(course.capacity)) throw new ValidationError("Course is full", "R1");
  }
  async checkPrereq(sid, course) {
    if (!course.prereq_code) return;
    const passed = await this.passedCourses(sid);
    if (!passed.includes(course.prereq_code)) throw new ValidationError(`Prerequisite ${course.prereq_code} is not passed`, "R2");
  }
  async checkCredits(sid, course, sem) {
    const current = await this.semesterCredits(sid, sem);
    if (current + Number(course.credits) > MAX_CREDITS) throw new ValidationError(`${MAX_CREDITS} hour limit - this course would make ${current + Number(course.credits)}`, "R3");
  }
  async checkClash(sid, course, sem) {
    const rows = await this.activeEnrollments(sid, sem);
    for (const row of rows) {
      if (row.course_code === course.code) continue;
      if (overlaps(row, course)) throw new ValidationError(`Schedule clash with ${row.course_code}`, "R7");
    }
  }
  async eligible(sid, code, sem, checkCapacity) {
    const student = await this.student(sid);
    if (student.hold) throw new ValidationError(`Registration hold: ${student.hold}`, "R13");
    const course = await this.course(code);
    if (await this.studentCourseInSemester(sid, course.code, sem)) throw new ValidationError("Already enrolled", "R4");
    if (checkCapacity) await this.checkCapacity(course, sem);
    await this.checkPrereq(sid, course);
    await this.checkCredits(sid, course, sem);
    await this.checkClash(sid, course, sem);
  }

  // --- reads (ExtraStore) ---
  async studentsFull() {
    return all(this.env, "SELECT s.*, i.name AS advisor FROM students s LEFT JOIN instructors i ON i.id = s.advisor_id WHERE (s.owner = '' OR s.owner = ?) ORDER BY s.name", this.vis);
  }
  async studentFull(id) {
    return one(this.env, "SELECT s.*, i.name AS advisor, i.email AS advisor_email, i.office AS advisor_office FROM students s LEFT JOIN instructors i ON i.id = s.advisor_id WHERE s.id = ? AND (s.owner = '' OR s.owner = ?)", num(id), this.vis);
  }
  async instructors() {
    return all(this.env, "SELECT i.*, (SELECT COUNT(*) FROM courses c WHERE c.instructor_id = i.id) AS courses FROM instructors i ORDER BY i.name");
  }
  async coursesFull() {
    return all(this.env, "SELECT c.*, i.name AS instructor, i.dept AS instructor_dept FROM courses c LEFT JOIN instructors i ON i.id = c.instructor_id ORDER BY c.code");
  }
  async courseFull(code) {
    return one(this.env, "SELECT c.*, i.name AS instructor, i.title AS instructor_title, i.email AS instructor_email, i.dept AS instructor_dept FROM courses c LEFT JOIN instructors i ON i.id = c.instructor_id WHERE c.code = ?", code);
  }
  async searchCourses(text, level, dept) {
    const like = `%${String(text || "").trim()}%`;
    let sql = "SELECT c.*, c.dept AS dept, i.dept AS instructor_dept, i.name AS instructor FROM courses c LEFT JOIN instructors i ON i.id = c.instructor_id WHERE (c.code LIKE ? OR c.title LIKE ?) ";
    const args = [like, like];
    if (level !== null && level !== undefined) { sql += "AND c.level = ? "; args.push(level); }
    if (String(dept || "").trim()) { sql += "AND c.dept = ? "; args.push(String(dept).trim()); }
    sql += "ORDER BY c.code";
    const rows = await all(this.env, sql, ...args);
    const sem = await this.currentSemester();
    const out = [];
    for (const row of rows) {
      const enrolled = await this.countEnrolled(row.code, sem);
      out.push({
        code: row.code, title: row.title, credits: row.credits, level: row.level,
        seats: `${enrolled}/${row.capacity}`, enrolled, capacity: row.capacity,
        prereq: row.prereq_code || "-", day: row.day,
        time: `${row.start_time}-${row.end_time}`,
        full: enrolled >= Number(row.capacity),
        dept: row.dept || "", instructor: row.instructor || "", instructor_dept: row.instructor_dept || "",
      });
    }
    return out;
  }
  async departments() {
    const rows = await all(this.env, "SELECT DISTINCT dept FROM courses WHERE trim(dept) <> '' ORDER BY dept");
    return rows.map(r => r.dept);
  }
  async waitlistCounts(sem) {
    const rows = await all(this.env, "SELECT course_code, COUNT(*) AS n FROM waitlist WHERE semester = ? GROUP BY course_code", sem);
    const out = {};
    for (const r of rows) out[r.course_code] = Number(r.n);
    return out;
  }
  async waitlistForCourse(code, sem) {
    return all(this.env, "SELECT w.*, s.name FROM waitlist w JOIN students s ON s.id = w.student_id WHERE w.course_code = ? AND w.semester = ? AND (s.owner = '' OR s.owner = ?) ORDER BY w.joined_at, w.id", code, sem, this.vis);
  }
  async waitlistForStudent(sid, sem) {
    const rows = await all(this.env, "SELECT w.*, c.title FROM waitlist w JOIN courses c ON c.code = w.course_code JOIN students s ON s.id = w.student_id WHERE w.student_id = ? AND w.semester = ? AND (s.owner = '' OR s.owner = ?) ORDER BY w.joined_at", sid, sem, this.vis);
    for (const row of rows) {
      const ahead = await one(this.env, "SELECT COUNT(*) AS n FROM waitlist WHERE course_code = ? AND semester = ? AND id < ?", row.course_code, sem, row.id);
      row.position = Number(ahead ? ahead.n : 0) + 1;
    }
    return rows;
  }
  async notify(sid, kind, title, body) {
    const r = await exec(this.env, "INSERT INTO notifications (student_id, kind, title, body) VALUES (?,?,?,?)", sid, kind, title, body || "");
    return r.lastId;
  }
  async notifications(sid, limit) {
    return all(this.env, "SELECT * FROM notifications WHERE (student_id = ? OR student_id IS NULL) AND (student_id IS NULL OR COALESCE((SELECT owner FROM students WHERE id = notifications.student_id), '') IN ('', ?)) ORDER BY created_at DESC, id DESC LIMIT ?", sid, this.vis, limit || 60);
  }
  async unread(sid) {
    const row = await one(this.env, "SELECT COUNT(*) AS n FROM notifications WHERE student_id = ? AND is_read = 0", sid);
    return row ? Number(row.n) : 0;
  }
  async announcements(limit) {
    return all(this.env, "SELECT * FROM notifications WHERE student_id IS NULL ORDER BY created_at DESC, id DESC LIMIT ?", limit || 20);
  }
  async events(start, end) {
    return all(this.env, "SELECT * FROM events WHERE day BETWEEN ? AND ? ORDER BY day, id", start, end);
  }
  async resources(codes) {
    if (!codes.length) return [];
    const marks = codes.map(() => "?").join(",");
    return all(this.env, `SELECT r.*, c.title AS course_title FROM resources r JOIN courses c ON c.code = r.course_code WHERE r.course_code IN (${marks}) ORDER BY r.course_code, r.id`, ...codes);
  }
  async assignmentsForCourse(code, sem) {
    return all(this.env, "SELECT * FROM assignments WHERE course_code = ? AND semester = ? ORDER BY due_date, id", code, sem);
  }
  async assignmentsForStudent(sid, sem) {
    return all(this.env, "SELECT a.*, c.title AS course_title, s.id AS submission_id, s.submitted_at, s.late, s.score, s.feedback FROM assignments a JOIN enrollments e ON e.course_code = a.course_code AND e.semester = a.semester AND e.student_id = ? AND e.status IN ('active','completed') JOIN courses c ON c.code = a.course_code LEFT JOIN submissions s ON s.assignment_id = a.id AND s.student_id = ? WHERE a.semester = ? AND (e.owner = '' OR e.owner = ?) ORDER BY a.due_date, a.id", sid, sid, sem, this.vis);
  }
  async assignment(id) {
    return one(this.env, "SELECT a.*, c.title AS course_title FROM assignments a JOIN courses c ON c.code = a.course_code WHERE a.id = ?", num(id));
  }
  async submission(assignmentId, sid) {
    return one(this.env, "SELECT * FROM submissions WHERE assignment_id = ? AND student_id = ?", assignmentId, sid);
  }
  async gpaRank(sid) {
    const mine = await one(this.env, "SELECT gpa FROM students WHERE id = ? AND (owner = '' OR owner = ?)", sid, this.vis);
    const total = await one(this.env, "SELECT COUNT(*) AS n FROM students WHERE gpa > 0 AND (owner = '' OR owner = ?)", this.vis);
    const better = await one(this.env, "SELECT COUNT(*) AS n FROM students WHERE gpa > ? AND (owner = '' OR owner = ?)", mine ? mine.gpa : 0, this.vis);
    return [Number(better ? better.n : 0), Number(total ? total.n : 0)];
  }
  async termGpas(sid) {
    return all(this.env, "SELECT e.semester AS label, c.credits AS credits, e.grade AS grade FROM enrollments e JOIN courses c ON c.code = e.course_code WHERE e.student_id = ? AND e.grade IS NOT NULL AND (e.owner = '' OR e.owner = ?) ORDER BY e.semester", sid, this.vis);
  }
  async droppedCount(sem) {
    const row = await one(this.env, "SELECT COUNT(*) AS n FROM enrollments WHERE semester = ? AND status = 'dropped' AND (owner = '' OR owner = ?)", sem, this.vis);
    return row ? Number(row.n) : 0;
  }
  async enrollmentByLevel(sem) {
    return all(this.env, "SELECT c.level AS label, COUNT(*) AS value FROM enrollments e JOIN courses c ON c.code = e.course_code WHERE e.semester = ? AND e.status IN ('active','completed') AND (e.owner = '' OR e.owner = ?) GROUP BY c.level ORDER BY c.level", sem, this.vis);
  }
  async enrollmentByDay(sem) {
    return all(this.env, "SELECT c.day AS label, COUNT(*) AS value FROM enrollments e JOIN courses c ON c.code = e.course_code WHERE e.semester = ? AND e.status = 'active' AND (e.owner = '' OR e.owner = ?) GROUP BY c.day", sem, this.vis);
  }
  async gradeDistribution() {
    return all(this.env, "SELECT grade AS label, COUNT(*) AS value FROM enrollments WHERE grade IS NOT NULL AND (owner = '' OR owner = ?) GROUP BY grade", this.vis);
  }
  async assignmentStats(sem) {
    const row = await one(this.env, "SELECT COUNT(*) AS submitted, SUM(late) AS late, AVG(CASE WHEN s.score IS NOT NULL THEN s.score * 100.0 / a.max_points END) AS avg FROM submissions s JOIN assignments a ON a.id = s.assignment_id WHERE a.semester = ?", sem);
    return { submitted: Number(row && row.submitted || 0), late: Number(row && row.late || 0), average: Math.round(Number(row && row.avg || 0) * 10) / 10 };
  }
  async seatsReport(sem) {
    return all(this.env, "SELECT c.code, c.title, c.credits, c.capacity, c.level, c.prereq_code, (SELECT COUNT(*) FROM enrollments e WHERE e.course_code = c.code AND e.semester = ? AND e.status IN ('active','completed')) AS enrolled FROM courses c ORDER BY c.code", sem);
  }
  async timetableRows(sid, sem) {
    return all(this.env, "SELECT c.code, c.title, c.day, c.start_time, c.end_time FROM enrollments e JOIN courses c ON c.code = e.course_code WHERE e.student_id = ? AND e.semester = ? AND e.status = 'active' AND (e.owner = '' OR e.owner = ?) ORDER BY c.day, c.start_time", sid, sem, this.vis);
  }

}

// ---------- views (PortalHub) ----------
function overlaps(row, course) {
  if (row.day !== course.day) return false;
  const a1 = toMinutes(row.start_time), a2 = toMinutes(row.end_time);
  const b1 = toMinutes(course.start_time), b2 = toMinutes(course.end_time);
  return a1 < b2 && b1 < a2;
}

Object.assign(Hub.prototype, {
  async studentView(id) {
    await this.student(id);
    return (await this.studentFull(id)) || {};
  },
  async studentsView() { return this.studentsFull(); },
  async instructorsView() { return this.instructors(); },

  async catalog(sid, text, level, dept) {
    const sem = await this.currentSemester();
    const rows = await this.searchCourses(text, level, dept);
    const meta = {};
    for (const c of await this.coursesFull()) meta[c.code] = c;
    const waits = await this.waitlistCounts(sem);
    const mine = {};
    if (sid) for (const r of await this.activeEnrollments(sid, sem)) mine[r.course_code] = r;
    const passed = new Set(sid ? await this.passedCourses(sid) : []);
    const queue = {};
    if (sid) for (const w of await this.waitlistForStudent(sid, sem)) queue[w.course_code] = w.position;
    const out = [];
    for (const row of rows) {
      const info = meta[row.code] || {};
      let state = "open", reason = "";
      if (mine[row.code]) state = "enrolled";
      else if (queue[row.code]) { state = "waiting"; reason = `Position ${queue[row.code]}`; }
      else if (passed.has(row.code)) state = "passed";
      else if (sid) {
        try {
          await this.eligible(sid, row.code, sem, false);
          if (row.full) state = "full";
        } catch (err) {
          if (!(err instanceof ValidationError)) throw err;
          state = "blocked"; reason = err.message;
        }
      }
      row.instructor = info.instructor || null;
      row.room = info.room || "";
      row.description = info.description || "";
      row.waiting = waits[row.code] || 0;
      row.dept = row.dept || "";
      row.state = state;
      row.reason = reason;
      out.push(row);
    }
    return out;
  },

  async courseDetail(code) {
    const sem = await this.currentSemester();
    const info = await this.courseFull(String(code || "").trim().toUpperCase());
    if (!info) throw new ValidationError("That course does not exist", "lookup");
    info.enrolled = await this.countEnrolled(info.code, sem);
    info.waitlist = await this.waitlistForCourse(info.code, sem);
    info.assignments = await this.assignmentsForCourse(info.code, sem);
    info.resources = await this.resources([info.code]);
    info.roster = await all(this.env, "SELECT s.id, s.name, s.year, e.status FROM enrollments e JOIN students s ON s.id = e.student_id WHERE e.course_code = ? AND e.semester = ? AND e.status IN ('active','completed') ORDER BY s.name", info.code, sem);
    return info;
  },

  async enroll(sid, code) {
    const sem = await this.currentSemester();
    const student = await this.student(sid);
    if (student.hold) throw new ValidationError(`Registration hold: ${student.hold}`, "R13");
    const course = await this.course(code);
    if (await this.studentCourseInSemester(sid, course.code, sem)) throw new ValidationError("Already enrolled", "R4");
    await this.checkCapacity(course, sem);
    await this.checkPrereq(sid, course);
    await this.checkCredits(sid, course, sem);
    await this.checkClash(sid, course, sem);
    let id;
    try {
      id = (await exec(this.env, "INSERT INTO enrollments (student_id, course_code, semester, status, owner) VALUES (?,?,?,?,?)", sid, course.code, sem, "active", this.vis)).lastId;
    } catch (err) {
      if (String(err.message || "").includes("UNIQUE")) throw new ValidationError("Already enrolled", "R4");
      throw err;
    }
    await exec(this.env, "DELETE FROM waitlist WHERE student_id = ? AND course_code = ? AND semester = ?", sid, course.code, sem);
    await this.notify(sid, "general", `Registered for ${course.code}`, `${course.title} on ${course.day} ${course.start_time}-${course.end_time}.`);
    return { id, course: course.code, load: await this.load(sid, sem), unread: await this.unread(sid) };
  },

  async enrollmentId(sid, code) {
    const row = await this.studentCourseInSemester(sid, String(code || "").trim().toUpperCase(), await this.currentSemester());
    if (!row || row.status !== "active") throw new ValidationError("You are not registered in that course", "lookup");
    return { id: row.id };
  },

  async drop(eid) {
    const row = await one(this.env, "SELECT * FROM enrollments WHERE id = ? AND (owner = '' OR owner = ?)", num(eid), this.vis);
    if (!row) throw new ValidationError("That enrollment does not exist", "lookup");
    if (row.status !== "active") throw new ValidationError("That course is not active", "R5");
    const week = await this.weekNumber(row.semester);
    if (week >= DROP_DEADLINE_WEEK) throw new ValidationError("Drop deadline passed", "R5");
    const course = await this.course(row.course_code);
    const current = await this.semesterCredits(row.student_id, row.semester);
    if (current >= FULL_TIME_CREDITS && current - Number(course.credits) < FULL_TIME_CREDITS) throw new ValidationError("Below full-time load", "R6");
    await exec(this.env, "UPDATE enrollments SET status = 'dropped' WHERE id = ? AND (owner = '' OR owner = ?)", num(eid), this.vis);
    await this.notify(row.student_id, "general", `Dropped ${row.course_code}`, "The seat was released.");
    const promoted = await this.promote(row.course_code, row.semester);
    return { dropped: row.course_code, promoted };
  },

  async promote(code, sem) {
    const course = await this.course(code);
    for (const entry of await this.waitlistForCourse(code, sem)) {
      if (await this.countEnrolled(code, sem) >= Number(course.capacity)) return null;
      try { await this.eligible(entry.student_id, code, sem, true); } catch (err) { if (err instanceof ValidationError) continue; throw err; }
      await exec(this.env, "INSERT INTO enrollments (student_id, course_code, semester, status, owner) VALUES (?,?,?,?,?)", entry.student_id, code, sem, "active", this.vis);
      await exec(this.env, "DELETE FROM waitlist WHERE student_id = ? AND course_code = ? AND semester = ?", entry.student_id, code, sem);
      await this.notify(entry.student_id, "waitlist", `A seat opened in ${code}`, `You moved from the waiting list into ${course.title}.`);
      return entry.name;
    }
    return null;
  },

  async joinWaitlist(sid, code) {
    const sem = await this.currentSemester();
    const course = await this.course(code);
    await this.eligible(sid, course.code, sem, false);
    if (await this.countEnrolled(course.code, sem) < Number(course.capacity)) throw new ValidationError("There are free seats, enroll directly", "R9");
    const already = (await this.waitlistForStudent(sid, sem)).filter(w => w.course_code === course.code);
    if (already.length) throw new ValidationError("You are already on this waiting list", "R9");
    await exec(this.env, "INSERT INTO waitlist (student_id, course_code, semester) VALUES (?,?,?)", sid, course.code, sem);
    const position = (await this.waitlistForStudent(sid, sem)).filter(w => w.course_code === course.code)[0].position;
    await this.notify(sid, "waitlist", `On the waiting list for ${course.code}`, `Your position is ${position}.`);
    return { position };
  },

  async leaveWaitlist(sid, code) {
    await exec(this.env, "DELETE FROM waitlist WHERE student_id = ? AND course_code = ? AND semester = ?", sid, String(code || "").trim().toUpperCase(), await this.currentSemester());
    return { ok: true };
  },

  async timetable(sid) {
    const sem = await this.currentSemester();
    const sessions = await this.timetableRows(sid, sem);
    const meta = {};
    for (const c of await this.coursesFull()) meta[c.code] = c;
    for (const s of sessions) {
      s.room = (meta[s.code] || {}).room || "";
      s.instructor = (meta[s.code] || {}).instructor || null;
    }
    const today = new Date();
    const start = new Date(Date.UTC(today.getUTCFullYear(), today.getUTCMonth(), 1));
    start.setUTCDate(start.getUTCDate() - 7);
    const startISO = start.toISOString().slice(0, 10);
    const endISO = new Date(start.getTime() + 120 * 86400000).toISOString().slice(0, 10);
    const events = await this.events(startISO, endISO);
    const deadlines = (await this.assignmentsForStudent(sid, sem)).map(a => ({ title: a.title, day: a.due_date, kind: "deadline", course: a.course_code }));
    return { sessions, events, deadlines, load: await this.load(sid, sem) };
  },

  async grades(sid) {
    const sem = await this.currentSemester();
    const transcript = await this.transcript(sid);
    const work = await this.assignmentsForStudent(sid, sem);
    const courses = [];
    for (const row of await this.activeEnrollments(sid, sem)) {
      const items = work.filter(w => w.course_code === row.course_code);
      const scored = items.filter(w => w.score !== null && w.score !== undefined);
      const weight = scored.reduce((a, w) => a + Number(w.weight), 0);
      const percent = weight ? Math.round(scored.reduce((a, w) => a + (Number(w.score) / Number(w.max_points)) * 100 * Number(w.weight), 0) / weight * 10) / 10 : null;
      courses.push({ code: row.course_code, title: row.title, credits: row.credits, percent, letter: percent === null ? null : letter(percent), graded: scored.length, total: items.length });
    }
    const by_term = {};
    for (const item of transcript.rows) (by_term[item.semester] = by_term[item.semester] || []).push(item);
    return { transcript, current: courses, terms: by_term };
  },

  async recentGrades(sid, limit) {
    const rows = (await this.assignmentsForStudent(sid, await this.currentSemester())).filter(w => w.score !== null && w.score !== undefined);
    rows.sort((a, b) => (String(b.submitted_at || "") + String(b.id).padStart(6, "0")).localeCompare(String(a.submitted_at || "") + String(a.id).padStart(6, "0")));
    return rows.slice(0, limit || 6).map(w => ({ title: `${w.course_code} - ${w.title}`, score: Math.round((Number(w.score) / Number(w.max_points)) * 100) / 10, percent: Math.round((Number(w.score) / Number(w.max_points)) * 100), kind: w.kind }));
  },

  async progress(sid) {
    const student = await this.student(sid);
    const rows = (await this.transcript(sid)).rows.filter(r => r.grade && r.grade !== "F");
    const earned = rows.reduce((a, r) => a + Number(r.credits), 0);
    const levels = { 100: 0, 200: 0, 300: 0, 400: 0 };
    const courses = {};
    for (const c of await this.coursesFull()) courses[c.code] = c;
    for (const r of rows) levels[courses[r.course_code].level] += Number(r.credits);
    const terms = {};
    for (const g of await this.termGpas(sid)) (terms[g.label] = terms[g.label] || []).push([Number(g.credits), g.grade]);
    const trend = Object.keys(terms).sort().map(t => {
      const items = terms[t];
      const credits = items.reduce((a, [c]) => a + c, 0);
      return { label: t, value: Math.round(items.reduce((a, [c, g]) => a + c * GRADE_POINTS[g], 0) / credits * 100) / 100 };
    });
    const passed = (await this.passedCourses(sid)).sort();
    const cat = await this.catalog(sid, "", null, "");
    const nxt = cat.filter(c => (c.state === "open" || c.state === "full") && c.level <= 100 * Number(student.year)).slice(0, 6);
    const required = Number(student.required_credits || DEGREE_CREDITS);
    return { earned, required, percent: Math.round((earned / required) * 1000) / 10, levels, trend, passed, next: nxt, year: student.year, gpa: await this.gpa(sid) };
  },

  async assignmentsView(sid) {
    const today = todayISO();
    const out = await this.assignmentsForStudent(sid, await this.currentSemester());
    for (const a of out) {
      if (a.submission_id) a.state = a.score !== null && a.score !== undefined ? "graded" : (a.late ? "late" : "submitted");
      else a.state = String(a.due_date) < today ? "missing" : "todo";
    }
    return out;
  },

  async submit(sid, assignmentId) {
    const item = await this.assignment(assignmentId);
    if (!item) throw new ValidationError("That assignment does not exist", "lookup");
    if (!(await this.studentCourseInSemester(sid, item.course_code, item.semester))) throw new ValidationError("You are not enrolled in this course", "R10");
    if (await this.submission(item.id, sid)) throw new ValidationError("You already submitted this work", "R10");
    const late = todayISO() > String(item.due_date) ? 1 : 0;
    await exec(this.env, "INSERT INTO submissions (assignment_id, student_id, late, score, feedback) VALUES (?,?,?,?,?)", item.id, sid, late, null, "");
    await this.notify(sid, "deadline", `Submitted: ${item.title}`, (late ? "Marked as late. " : "") + `Course ${item.course_code}.`);
    return { late: !!late };
  },

  async score(assignmentId, sid, score, feedback) {
    const item = await this.assignment(assignmentId);
    if (!item) throw new ValidationError("That assignment does not exist", "lookup");
    if (!(await this.submission(item.id, sid))) throw new ValidationError("Nothing was submitted yet", "R11");
    const value = Number(score);
    if (!Number.isFinite(value)) throw new ValidationError("Score must be a number", "R11");
    if (value < 0 || value > Number(item.max_points)) throw new ValidationError(`Score must be between 0 and ${item.max_points}`, "R11");
    await exec(this.env, "UPDATE submissions SET score = ?, feedback = ? WHERE assignment_id = ? AND student_id = ?", value, String(feedback || "").trim().slice(0, 240), item.id, sid);
    await this.notify(sid, "grade", `New grade: ${item.title}`, `${value} / ${item.max_points} in ${item.course_code}.`);
    return { score: value };
  },

  async addAssignment(code, title, kind, due, maxPoints, weight) {
    const course = await this.course(code);
    if (!String(title || "").trim()) throw new ValidationError("Write a title", "format");
    if (!KINDS.includes(kind)) throw new ValidationError("Pick a kind: homework, quiz, exam or project", "format");
    const points = parseInt(maxPoints, 10), share = parseInt(weight, 10);
    if (!/^\d{4}-\d{2}-\d{2}$/.test(String(due || "")) || !Number.isFinite(points) || !Number.isFinite(share)) throw new ValidationError("Due date and points must be valid", "format");
    if (points < 1 || share < 1 || share > 100) throw new ValidationError("Points must be positive and weight 1-100", "format");
    const sem = await this.currentSemester();
    const id = (await exec(this.env, "INSERT INTO assignments (course_code, semester, title, kind, due_date, max_points, weight) VALUES (?,?,?,?,?,?,?)", course.code, sem, String(title).trim(), kind, due, points, share)).lastId;
    const enrolled = await all(this.env, "SELECT student_id FROM enrollments WHERE course_code = ? AND semester = ? AND status = 'active'", course.code, sem);
    for (const row of enrolled) await this.notify(row.student_id, "deadline", `New ${kind}: ${String(title).trim()}`, `Due ${due} in ${course.code}.`);
    return { id };
  },

  async notificationsView(sid) { return { items: await this.notifications(sid, 60), unread: await this.unread(sid) }; },

  async markRead(sid, notificationId) {
    if (notificationId) await exec(this.env, "UPDATE notifications SET is_read = 1 WHERE id = ? AND student_id = ?", num(notificationId), sid);
    else await exec(this.env, "UPDATE notifications SET is_read = 1 WHERE student_id = ?", sid);
    return { ok: true };
  },

  async announce(title, body) {
    const clean = String(title || "").trim();
    if (clean.length < 3) throw new ValidationError("Write a title for the announcement", "R12");
    const id = await this.notify(null, "general", clean, String(body || "").trim().slice(0, 400));
    return { id };
  },

  async resourcesView(sid) {
    const codes = (await this.activeEnrollments(sid, await this.currentSemester())).map(r => r.course_code);
    return this.resources(codes);
  },

  async setHold(sid, reason) {
    await this.student(sid);
    const clean = String(reason || "").trim() || null;
    await exec(this.env, "UPDATE students SET hold = ? WHERE id = ? AND (owner = '' OR owner = ?)", clean, sid, this.vis);
    if (clean) await this.notify(sid, "hold", "A registration hold was placed", clean);
    else await this.notify(sid, "hold", "Your registration hold was lifted", "You can register again.");
    return { hold: clean };
  },

  async recordGrade(eid, grade) {
    const row = await one(this.env, "SELECT * FROM enrollments WHERE id = ? AND (owner = '' OR owner = ?)", num(eid), this.vis);
    if (!row) throw new ValidationError("That enrollment does not exist", "lookup");
    const clean = String(grade || "").trim().toUpperCase();
    if (!GRADES.includes(clean)) throw new ValidationError("Grade must be A to F (for example B+)", "format");
    await exec(this.env, "UPDATE enrollments SET grade = ?, status = 'completed' WHERE id = ? AND (owner = '' OR owner = ?)", clean, num(eid), this.vis);
    const gpa = await this.gpa(row.student_id);
    await exec(this.env, "UPDATE students SET gpa = ? WHERE id = ? AND (owner = '' OR owner = ?)", gpa, row.student_id, this.vis);
    await this.notify(row.student_id, "grade", `Final grade posted: ${row.course_code}`, `Your grade is ${clean}.`);
    return { grade: clean };
  },

  async gradebook(code) {
    const sem = await this.currentSemester();
    const rows = await all(this.env, "SELECT e.id AS enrollment_id, e.status, e.grade, s.id AS student_id, s.name FROM enrollments e JOIN students s ON s.id = e.student_id WHERE e.course_code = ? AND e.semester = ? AND e.status IN ('active','completed') ORDER BY s.name", String(code || "").trim().toUpperCase(), sem);
    const work = await this.assignmentsForCourse(String(code || "").trim().toUpperCase(), sem);
    for (const row of rows) {
      row.scores = {};
      for (const a of work) row.scores[a.id] = await this.submission(a.id, row.student_id);
    }
    return rows;
  },

  async addCourse(data) {
    const code = String(data.code || "").trim().toUpperCase();
    if (!/^[A-Z]{2,4}\d{3}$/.test(code)) throw new ValidationError("Course code must look like CS101", "format");
    const title = String(data.title || "").trim();
    if (title.length < 2) throw new ValidationError("Course title is required", "format");
    const credits = num(data.credits), capacity = num(data.capacity), level = num(data.level);
    if (credits < 1 || credits > 6) throw new ValidationError("Credits must be between 1 and 6", "format");
    if (capacity < 1) throw new ValidationError("Capacity must be at least 1", "format");
    if (![100, 200, 300, 400].includes(level)) throw new ValidationError("Level must be 100, 200, 300 or 400", "format");
    if (!DAY_COLUMNS.includes(data.day)) throw new ValidationError("Day must be Sun to Thu", "format");
    if (toMinutes(data.start_time) >= toMinutes(data.end_time)) throw new ValidationError("Start time must be before the end", "format");
    if (await this.courseFull(code)) throw new ValidationError("A course with that code already exists", "format");
    const prereq = String(data.prereq_code || "").trim().toUpperCase() || null;
    if (prereq && !(await this.courseFull(prereq))) throw new ValidationError("Prerequisite course does not exist", "format");
    await exec(this.env, "INSERT INTO courses (code, title, credits, capacity, prereq_code, level, day, start_time, end_time, dept) VALUES (?,?,?,?,?,?,?,?,?,?)", code, title, credits, capacity, prereq, level, data.day, data.start_time, data.end_time, String(data.dept || "").trim());
    await exec(this.env, "UPDATE courses SET instructor_id = ?, room = ?, description = ? WHERE code = ?", intOrNull(data.instructor_id), String(data.room || "").trim(), String(data.description || "").trim().slice(0, 300), code);
    return { code };
  },

  async updateCapacity(code, capacity) {
    const course = await this.course(code);
    const value = num(capacity);
    const enrolled = await this.countEnrolled(course.code, await this.currentSemester());
    if (value < 1) throw new ValidationError("Capacity must be at least 1", "R8");
    if (value < enrolled) throw new ValidationError("Capacity below enrolled", "R8");
    await exec(this.env, "UPDATE courses SET capacity = ? WHERE code = ?", value, course.code);
    const promoted = [];
    for (;;) {
      const name = await this.promote(course.code, await this.currentSemester());
      if (!name) break;
      promoted.push(name);
    }
    return { capacity: value, promoted };
  },

  async addStudent(data) {
    const name = String(data.name || "").trim();
    if (name.length < 2) throw new ValidationError("Student name is required", "format");
    const year = num(data.year);
    if (!(year >= 1 && year <= 5)) throw new ValidationError("Year must be between 1 and 5", "format");
    const id = (await exec(this.env, "INSERT INTO students (name, year, owner) VALUES (?,?,?)", name, year, this.vis)).lastId;
    const email = String(data.email || `${name.toLowerCase().replace(/ /g, ".")}@uni.edu`).trim();
    await exec(this.env, "UPDATE students SET email = ?, major = ?, advisor_id = ? WHERE id = ? AND (owner = '' OR owner = ?)", email, data.major || "Computer Science", intOrNull(data.advisor_id), id, this.vis);
    await this.notify(id, "general", "Welcome to UniPortal", "Browse the catalog and register for your courses.");
    return { id };
  },

  async dashboard(sid) {
    const sem = await this.currentSemester();
    const student = await this.studentView(sid);
    const [better, total] = await this.gpaRank(sid);
    const top = total ? Math.max(1, Math.min(100, Math.round(((better + 1) / total) * 100))) : null;
    const todo = (await this.assignmentsView(sid)).filter(a => a.state === "todo" || a.state === "missing").slice(0, 5);
    return { student, semester: sem, week: await this.weekNumber(sem), gpa: await this.gpa(sid), top_percent: top, rank: total ? better + 1 : null, cohort: total, load: await this.load(sid, sem), recent_grades: await this.recentGrades(sid, 6), notifications: await this.notifications(sid, 5), unread: await this.unread(sid), todo, today: todayISO(), waitlist: await this.waitlistForStudent(sid, sem), sessions: await this.timetableRows(sid, sem), advisor: student.advisor };
  },

  async registrar() {
    const sem = await this.currentSemester();
    const seats = await this.seatsReport(sem);
    const capacity = seats.reduce((a, r) => a + Number(r.capacity), 0);
    const enrolled = seats.reduce((a, r) => a + Number(r.enrolled), 0);
    const waits = await this.waitlistCounts(sem);
    const students = await this.studentsFull();
    const holds = students.filter(s => s.hold);
    const grades = (await this.gradeDistribution()).sort((a, b) => GRADES.indexOf(a.label) - GRADES.indexOf(b.label));
    return {
      semester: sem, week: await this.weekNumber(sem), students: students.length, courses: seats.length,
      capacity, enrolled, fill: capacity ? Math.round((enrolled / capacity) * 100) : 0,
      waiting: Object.values(waits).reduce((a, b) => a + b, 0), holds: holds.length, dropped: await this.droppedCount(sem),
      by_level: await this.enrollmentByLevel(sem), by_day: await this.enrollmentByDay(sem), grades,
      work: await this.assignmentStats(sem),
      full: seats.filter(r => Number(r.enrolled) >= Number(r.capacity)).map(r => ({ ...r, waiting: waits[r.code] || 0 })),
      announcements: await this.announcements(5),
    };
  },

  async search(text) {
    const clean = String(text || "").trim();
    if (!clean) return { students: [], courses: [], instructors: [] };
    const like = `%${clean}%`;
    const students = (await all(this.env, "SELECT * FROM students WHERE (name LIKE ? OR CAST(id AS TEXT) = ?) AND (owner = '' OR owner = ?) ORDER BY name", like, clean, this.vis)).slice(0, 6).map(s => ({ id: s.id, name: s.name, year: s.year }));
    const courses = (await this.searchCourses(clean, null, "")).slice(0, 6).map(c => ({ code: c.code, title: c.title }));
    const lower = clean.toLowerCase();
    const instructors = (await this.instructors()).filter(i => String(i.name).toLowerCase().includes(lower) || String(i.dept).toLowerCase().includes(lower)).slice(0, 4);
    return { students, courses, instructors };
  },
});

// ---------- routes: the same 27 actions ui/api.py exposes ----------
const ROUTES = {
  "/api/students": (h) => h.studentsView(),
  "/api/student": (h, q) => h.studentView(num(q.id)),
  "/api/instructors": (h) => h.instructorsView(),
  "/api/dashboard": (h, q) => h.dashboard(num(q.sid)),
  "/api/catalog": (h, q) => h.catalog(intOrNull(q.sid), q.q || "", intOrNull(q.level), q.dept || ""),
  "/api/departments": (h) => h.departments(),
  "/api/course": (h, q) => h.courseDetail(q.code),
  "/api/timetable": (h, q) => h.timetable(num(q.sid)),
  "/api/grades": (h, q) => h.grades(num(q.sid)),
  "/api/progress": (h, q) => h.progress(num(q.sid)),
  "/api/assignments": (h, q) => h.assignmentsView(num(q.sid)),
  "/api/notifications": (h, q) => h.notificationsView(num(q.sid)),
  "/api/resources": (h, q) => h.resourcesView(num(q.sid)),
  "/api/registrar": (h) => h.registrar(),
  "/api/gradebook": (h, q) => h.gradebook(q.code),
  "/api/search": (h, q) => h.search(q.q || ""),
  "/api/enroll": (h, q, b) => h.enroll(num(b.sid), b.code),
  "/api/enrollment": (h, q) => h.enrollmentId(num(q.sid), q.code),
  "/api/drop": (h, q, b) => h.drop(num(b.id)),
  "/api/waitlist/join": (h, q, b) => h.joinWaitlist(num(b.sid), b.code),
  "/api/waitlist/leave": (h, q, b) => h.leaveWaitlist(num(b.sid), b.code),
  "/api/submit": (h, q, b) => h.submit(num(b.sid), num(b.assignment_id)),
  "/api/score": (h, q, b) => h.score(num(b.assignment_id), num(b.student_id), b.score, b.feedback),
  "/api/assignment/add": (h, q, b) => h.addAssignment(b.code, b.title, b.kind, b.due, b.max_points, b.weight),
  "/api/read": (h, q, b) => h.markRead(num(b.sid), intOrNull(b.id)),
  "/api/announce": (h, q, b) => h.announce(b.title, b.body),
  "/api/hold": (h, q, b) => h.setHold(num(b.student_id), b.reason),
  "/api/grade": (h, q, b) => h.recordGrade(num(b.enrollment_id), b.grade),
  "/api/course/add": (h, q, b) => h.addCourse(b),
  "/api/capacity": (h, q, b) => h.updateCapacity(b.code, b.capacity),
  "/api/student/add": (h, q, b) => h.addStudent(b),
};

function jsonOut(data, status, extraHeaders) {
  const headers = new Headers({ "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" });
  for (const [k, v] of Object.entries(extraHeaders || {})) headers.set(k, v);
  return new Response(JSON.stringify(data), { status: status || 200, headers });
}

export async function onRequest(context) {
  const { request, env } = context;
  const url = new URL(request.url);
  const path = url.pathname.replace(/\/+$/, "") || "/";

  // One-time data load. Guarded by SEED_KEY, refuses once the database has students,
  // and runs the seed as batches so it stays inside the per-invocation query limit.
  if (path === "/api/_schema") {
    if (!env.SEED_KEY || url.searchParams.get("key") !== env.SEED_KEY) return jsonOut({ error: "Not found" }, 404);
    const have = await one(env, "SELECT COUNT(*) AS n FROM sqlite_master WHERE type='table' AND name='students'");
    if (have && Number(have.n) > 0) return jsonOut({ created: false, note: "tables already exist" });
    const { SCHEMA_STATEMENTS } = await import("../schema-data.js");
    for (let i = 0; i < SCHEMA_STATEMENTS.length; i += 20) {
      await env.DB.batch(SCHEMA_STATEMENTS.slice(i, i + 20).map(sql => env.DB.prepare(sql)));
    }
    return jsonOut({ created: true, statements: SCHEMA_STATEMENTS.length });
  }

  if (path === "/api/_seed") {
    if (!env.SEED_KEY || url.searchParams.get("key") !== env.SEED_KEY) return jsonOut({ error: "Not found" }, 404);
    const have = await one(env, "SELECT COUNT(*) AS n FROM students");
    if (have && Number(have.n) > 0) return jsonOut({ seeded: false, students: Number(have.n) });
    const { SEED_STATEMENTS } = await import("../seed-data.js");
    let done = 0;
    for (let i = 0; i < SEED_STATEMENTS.length; i += 40) {
      const chunk = SEED_STATEMENTS.slice(i, i + 40).map(sql => env.DB.prepare(sql));
      await env.DB.batch(chunk);
      done += chunk.length;
    }
    const after = await one(env, "SELECT COUNT(*) AS n FROM students");
    return jsonOut({ seeded: true, statements: done, students: Number(after ? after.n : 0) });
  }

  const method = request.method.toUpperCase();
  const secret = env.SESSION_SECRET || "coursegate-local-dev-secret";
  const { vid, minted } = await visitorOf(request, secret);
  const handler = ROUTES[path];
  const extra = {};
  if (minted) extra["Set-Cookie"] = `${COOKIE}=${vid}.${await sign(secret, vid)}; Path=/; HttpOnly; SameSite=Lax; Max-Age=31536000` + (url.protocol === "https:" ? "; Secure" : "");
  if (!handler) return jsonOut({ error: "Unknown action" }, 404, extra);
  const q = {};
  for (const [k, v] of url.searchParams) q[k] = v;
  let body = {};
  if (method === "POST") {
    const raw = await request.text();
    try { body = raw ? JSON.parse(raw) : {}; } catch (e) { return jsonOut({ error: "Bad request body" }, 400, extra); }
  }
  const hub = new Hub(env, vid);
  try {
    const result = await handler(hub, q, body);
    return jsonOut(result, 200, extra);
  } catch (err) {
    if (err instanceof ValidationError) return jsonOut({ error: err.message, rule: err.rule }, 400, extra);
    console.error("coursegate:", err && err.stack || err);
    return jsonOut({ error: "Something went wrong on our side. Nothing was saved." }, 500, extra);
  }
}
