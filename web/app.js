/* CourseGate web app: sign-in screen, student portal and registrar office. Talks to the Python tiers through /api/*. */
(function () {
  'use strict';
  var h = K.h, A = K.api, $ = K.$;
  var STUDENT_NAV = [['dashboard', 'home', 'Dashboard'], ['catalog', 'book', 'Courses'], ['calendar', 'calendar', 'Calendar'], ['grades', 'chart', 'Grades'],
    ['progress', 'scan', 'Progress'], ['assignments', 'file', 'Assignments'], ['notifications', 'bell', 'Notifications'], ['resources', 'list', 'Resources'], ['settings', 'cog', 'Settings']];
  var STAFF_NAV = [['office', 'home', 'Registrar office'], ['courses', 'book', 'Courses'], ['people', 'users', 'Students'], ['gradebook', 'file', 'Gradebook'],
    ['announce', 'bell', 'Announcements'], ['settings', 'cog', 'Settings']];
  var DAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu'];
  var DAY_NAMES = {Sun: 'Sunday', Mon: 'Monday', Tue: 'Tuesday', Wed: 'Wednesday', Thu: 'Thursday'};
  var GRADES = ['A', 'A-', 'B+', 'B', 'B-', 'C+', 'C', 'C-', 'D', 'F'];
  var state = {month: K.today().slice(0, 7), level: '', dept: '', q: '', tab: {}};

  /* Who is signed in comes from the server, never from this browser. The page asks
     /api/auth/me on boot; the cookie it sends is a session the server looks up, so a
     student who signs in on a phone sees the same record on a laptop, and clearing
     storage cannot fake a sign-in. */
  var me = null, demoRegistrar = null;
  function session() { return me; }
  function sid() { return me && me.student_id; }
  function isStaff() { return !!(me && me.role === 'staff'); }
  function ro() { return !!(me && me.readonly); }
  /* The demo registrar can look and not change, so a write button becomes a label:
     one on the page header, and a quiet dash in a table row where the badge would
     repeat itself on every line. */
  function wbtn(label, kind, fn, icon, quiet) {
    if (!ro()) return K.btn(label, kind, fn, icon);
    if (quiet) return h('span', {class: 'muted'}, '-');
    return h('span', {class: 'badge', title: 'The demo registrar account is read-only'}, 'Read-only demo');
  }
  function go(p) { history.pushState({}, '', '/' + String(p).replace(/^\/+/, '')); K.refresh(); }
  /* Every screen reads the server. The registration is a row in the shared
     database, so a reload, another instance or another tab all show the same
     thing, and nothing has to be folded in from this browser. */
  function load(path) { return A(path).catch(function (e) { K.fail(e); throw e; }); }
  function post(path, body, ok) {
    if (ro()) { K.toast('The demo registrar is read-only: it can look, not change.', 'error'); return Promise.reject(new Error('read-only')); }
    return A(path, body).then(function (r) { if (ok) K.toast(ok); K.refresh(); refreshBadge(); return r; }).catch(K.fail);
  }
  function signOut() {
    A('auth/logout', {}).then(function () { me = null; booted = false; history.pushState({}, '', '/'); showGate(); }).catch(K.fail);
  }
  function title(t, sub, actions) { return h('div', {class: 'page-title'}, h('div', null, h('h2', null, t), sub ? h('p', null, sub) : null), actions ? h('div', {class: 'row'}, actions) : null); }
  function hue(code) { var n = 0; for (var i = 0; i < code.length; i++) n += code.charCodeAt(i) * (i + 3); return 'c' + (n % 8); }
  function fmtDate(iso) { return K.date(iso.slice(0, 10), {month: 'short', day: 'numeric'}); }
  function daysFrom(iso) { return Math.round((new Date(iso + 'T00:00:00') - new Date(K.today() + 'T00:00:00')) / 86400000); }
  function tileClass(v) { return v >= 8.5 ? 'top' : v >= 6 ? '' : v >= 5 ? 'mid' : 'low'; }
  function noteBox(n) {
    return h('div', {class: 'note ' + n.kind + (n.is_read === 0 && n.student_id ? ' unread' : '')}, h('b', null, n.title), n.body ? h('p', null, n.body) : null, h('small', null, K.date(n.created_at.slice(0, 10), {month: 'short', day: 'numeric'})));
  }

  /* ------------------------------------------------------------ sign in */
  /* Three ways in, and the server decides who you are in all of them:
     - the demo student, one click, a private account of its own so two visitors
       never share one record;
     - an email and a password, which is the same account on any device;
     - the demo registrar, fixed credentials, read-only. */
  function showGate() {
    $('#portal').hidden = true; var g = $('#gate'); g.hidden = false; K.clear(g); me = null;
    var email = K.input({type: 'email', placeholder: 'you@example.com', 'aria-label': 'Email', autocomplete: 'username'});
    var pass = K.input({type: 'password', placeholder: 'Your password', 'aria-label': 'Password', autocomplete: 'current-password'});
    var note = h('p', {class: 'demo-note', hidden: true});
    function enter(account) { me = account; g.hidden = true; history.pushState({}, '', isStaff() ? '/office' : '/dashboard'); startPortal(); }
    function fail(e) { note.hidden = false; note.textContent = (e && e.message) ? e.message : 'Could not sign in'; }
    function signIn() { A('auth/login', {email: email.value, password: pass.value}).then(enter).catch(fail); }
    pass.addEventListener('keydown', function (e) { if (e.key === 'Enter') signIn(); });
    function openDemo() { A('auth/demo', {}).then(enter).catch(fail); }
    function openRegistrar() {
      if (!demoRegistrar) { fail(new Error('Still loading. Try again in a second.')); return; }
      A('auth/login', {email: demoRegistrar.email, password: demoRegistrar.password}).then(enter).catch(fail);
    }
    function createAccount() {
      var name = K.input({type: 'text', placeholder: 'Your name'}), em = K.input({type: 'email', placeholder: 'you@example.com'}),
        pw = K.input({type: 'password', placeholder: 'At least 8 characters'});
      var m = K.modal('Create an account',
        h('div', {class: 'stack'}, h('p', {class: 'muted'}, 'Your account keeps its own record. Sign in with the same email on another device and it is all there.'),
          K.field('Your name', name), K.field('Email', em), K.field('Password', pw),
          h('p', {class: 'demo-note'}, 'Use any email you can remember: nothing is sent to it and no real institution is involved.')),
        [K.btn('Cancel', 'ghost', function () { m.close(); }),
          K.btn('Create account', 'primary', function () {
            A('auth/register', {name: name.value, email: em.value, password: pw.value})
              .then(function (r) { m.close(); enter(r); }).catch(function (e) { K.fail(e); });
          }, 'check')]);
    }
    g.appendChild(h('section', {class: 'gate-left'},
      h('div', null, h('div', {class: 'gate-badge'}, K.icon('cap', 84)),
        h('h1', null, 'Student Registration System'),
        h('p', null, 'Courses, grades, assignments and your timetable in one place.')),
      h('div', {class: 'reg'}, h('span', null, 'Just looking?'),
        h('button', {class: 'btn', type: 'button', onclick: openDemo}, 'Open the student demo'),
        h('button', {class: 'btn', type: 'button', onclick: openRegistrar}, 'Registrar office (read-only)'),
        h('small', {class: 'demo-note'}, 'The demo student is your own private copy. The registrar demo can look, not change anything.'))));
    g.appendChild(h('section', {class: 'gate-right'},
      h('div', {class: 'gate-tools'}, K.langPicker(), K.themeButton()),
      h('h2', null, 'Sign in'),
      h('p', {class: 'sub'}, 'Your courses and grades follow your account, on any device.'),
      K.field('Email', email), K.field('Password', pass),
      h('button', {class: 'btn primary', type: 'button', onclick: signIn}, 'Sign in'),
      h('div', {class: 'row', style: {gap: '10px', alignItems: 'center'}},
        h('button', {class: 'btn soft', type: 'button', onclick: createAccount}, 'Create an account'),
        h('button', {class: 'btn ghost', type: 'button', onclick: openDemo}, 'Try it first')),
      note,
      h('p', {class: 'demo-note'}, 'Demonstration build: every course, student and grade here is made up. Nothing is charged and no real university is involved.')));
  }

  /* -------------------------------------------------------------- portal */
  var booted = false, info = {unread: 0};
  function startPortal() {
    var s = session(); if (!s) { showGate(); return; }
    $('#gate').hidden = true; $('#portal').hidden = false; buildBand(); buildProfile();
    if (!booted) {
      booted = true;
      K.router(PAGES, $('#main'), function (name) {
        var nav = isStaff() ? STAFF_NAV : STUDENT_NAV, n = nav.filter(function (x) { return x[0] === name; })[0];
        K.$$('.menu a').forEach(function (a) { a.classList.toggle('on', a.getAttribute('data-page') === name); });
        document.title = 'CourseGate - ' + (n ? n[2] : 'Student portal');
        if (!isStaff()) refreshBadge();
      });
    } else K.refresh();
  }
  function buildBand() {
    var band = $('#band'); K.clear(band);
    var open = K.palette((isStaff() ? STAFF_NAV : STUDENT_NAV).map(function (n) { return {label: n[2], icon: n[1], hint: 'Page', run: function () { go(n[0]); }}; }));
    K.openPalette = open;
    band.appendChild(h('div', {class: 'logo'}, K.icon('cap', 26), 'CourseGate', h('span', null, isStaff() ? '- Registrar office' : '- Student Portal')));
    band.appendChild(h('div', {class: 'sp'}));
    band.appendChild(h('button', {class: 'find', type: 'button', onclick: globalSearch}, K.icon('search', 16), h('span', null, 'Search courses, students, pages'), h('kbd', null, 'Ctrl K')));
    band.appendChild(K.langPicker()); band.appendChild(K.themeButton());
    if (!isStaff()) { var dot = h('i', {id: 'bell-dot', hidden: true}); band.appendChild(h('button', {class: 'icon-btn', 'aria-label': 'Notifications', onclick: function () { go('notifications'); }}, K.icon('bell', 20), dot)); }
    if (ro()) band.appendChild(h('span', {class: 'badge', title: 'The demo registrar cannot change anything'}, 'Read-only demo'));
    band.appendChild(h('button', {class: 'icon-btn', 'aria-label': 'Sign out', title: 'Sign out', onclick: signOut}, K.icon('logout', 20)));
  }
  function buildProfile() {
    var p = $('#profile'); K.clear(p); var s = session();
    var sub = h('small', null, isStaff() ? (ro() ? 'Registrar - read-only demo' : 'Registrar') : (s.is_guest ? 'Demo student' : 'Student'));
    p.appendChild(h('div', {class: 'me'}, h('div', {class: 'av'}, K.avatar(s.name, 72), h('i')), h('b', null, s.name), sub));
    if (!isStaff() && s.student_id) A('student?id=' + s.student_id).then(function (st) { sub.textContent = 'Year ' + st.year + ' - ' + st.major + (s.is_guest ? ' - demo' : ''); }).catch(function () {});
    var menu = h('nav', {class: 'menu', 'aria-label': 'Main'});
    (isStaff() ? STAFF_NAV : STUDENT_NAV).forEach(function (n) {
      menu.appendChild(h('a', {href: '/' + n[0], 'data-page': n[0]}, K.icon(n[1], 18), h('span', null, n[2]), n[0] === 'notifications' ? h('em', {id: 'nav-unread', hidden: true}, '0') : null));
    });
    p.appendChild(menu);
  }
  function refreshBadge() {
    A('notifications?sid=' + sid()).then(function (r) {
      var d = $('#bell-dot'), e = $('#nav-unread');
      if (d) { d.hidden = !r.unread; d.textContent = r.unread; } if (e) { e.hidden = !r.unread; e.textContent = r.unread; }
    }).catch(function () {});
  }
  function globalSearch() {
    var inp = K.input({type: 'search', placeholder: 'Course code, student or teacher', 'aria-label': 'Search'}), res = h('div', {class: 'list'}), timer = null;
    var m = K.modal('Search', h('div', {class: 'stack'}, inp, res));
    inp.addEventListener('input', function () {
      clearTimeout(timer); timer = setTimeout(function () {
        A('search?q=' + encodeURIComponent(inp.value)).then(function (r) {
          K.clear(res);
          r.courses.forEach(function (c) { res.appendChild(h('div', {class: 'item', style: {cursor: 'pointer'}, onclick: function () { m.close(); courseModal(c.code); }}, K.icon('book', 20), h('div', {class: 'grow'}, h('b', null, c.code), h('small', null, c.title)))); });
          if (isStaff()) r.students.forEach(function (s) { res.appendChild(h('div', {class: 'item', style: {cursor: 'pointer'}, onclick: function () { m.close(); go('people'); }}, K.avatar(s.name, 34), h('div', {class: 'grow'}, h('b', null, s.name), h('small', null, 'Year ' + s.year)))); });
          r.instructors.forEach(function (i) { res.appendChild(h('div', {class: 'item'}, K.avatar(i.name, 34), h('div', {class: 'grow'}, h('b', null, i.name), h('small', null, i.title + ' - ' + i.dept)))); });
          if (!res.children.length) res.appendChild(h('p', {class: 'empty'}, inp.value ? 'No results' : 'Start typing'));
        });
      }, 160);
    }); setTimeout(function () { inp.focus(); }, 30);
  }

  /* ---------------------------------------------------------- course modal */
  function courseModal(code) {
    load('course?code=' + code).then(function (c) {
      var body = h('div', {class: 'stack'},
        h('p', null, c.description), h('div', {class: 'row'}, K.badge(c.credits + ' credits', 'info'), K.badge('Level ' + c.level), K.badge(DAY_NAMES[c.day] + ' ' + c.start_time + '-' + c.end_time), c.room ? K.badge('Room ' + c.room) : null, c.prereq_code ? K.badge('Needs ' + c.prereq_code, 'warn') : null),
        h('div', {class: 'row'}, h('span', {class: 'muted'}, 'Department'), h('b', null, c.dept || '-')),
        h('div', {class: 'cell'}, K.avatar(c.instructor || '?', 38), h('div', null, h('b', null, c.instructor || 'To be announced'),
          h('small', null, [c.instructor_title, c.instructor_dept ? c.instructor_dept + ' department' : ''].filter(Boolean).join(' - ')))),
        h('div', null, h('div', {class: 'row between'}, h('b', null, 'Seats'), h('span', null, c.enrolled + ' / ' + c.capacity)), h('div', {class: 'seatbar'}, h('i', {class: c.enrolled >= c.capacity ? 'full' : '', style: {width: K.pct(c.enrolled, c.capacity) + '%'}}))),
        c.waitlist.length ? h('p', {class: 'muted'}, c.waitlist.length + ' on the waiting list') : null,
        c.assignments.length ? h('div', null, h('b', null, 'Coursework'), h('div', {class: 'list', style: {marginTop: '8px'}}, c.assignments.map(function (a) { return h('div', {class: 'item'}, h('div', {class: 'grow'}, h('b', null, a.title), h('small', null, a.kind + ' - ' + a.weight + '%')), h('small', null, fmtDate(a.due_date))); }))) : null);
      K.modal(c.code + ' - ' + c.title, body, null, {wide: true});
    });
  }

  /* ------------------------------------------------------------ dashboard */
  function pageDashboard(root) {
    var box = h('div'); root.appendChild(box); K.loading(box);
    function ordinal(n) { var s = ['th', 'st', 'nd', 'rd'], v = n % 100; return n + (s[(v - 20) % 10] || s[v] || s[0]); }
    function rankLine(d) {
      var where = d.top_percent <= 50
        ? 'That puts you in the top ' + d.top_percent + '%.'
        : 'That is below the middle of the year.';
      if (d.rank && d.cohort) return 'Ranked against the ' + d.cohort + ' students who have a grade this term. You are ' + ordinal(d.rank) + '. ' + where;
      return where;
    }
    load('dashboard?sid=' + sid()).then(function (d) {
      K.clear(box); var s = d.student;
      if (s.hold) box.appendChild(h('div', {class: 'hold'}, K.icon('alert', 20), h('span', null, 'Registration hold: ' + s.hold)));
      box.appendChild(h('div', {class: 'page-title'}, h('div', null, h('h2', null, 'Student Overview'), h('p', null, 'Analytics for progress, grades, courses, and more.')),
        h('div', {class: 'row'}, K.badge('Week ' + d.week, 'info'), K.badge(d.semester))));
      var left = h('div', {class: 'stack'}), right = h('div', {class: 'stack'});
      /* "Top 100%" for the last student in the group reads as first place.
         Say where they are instead of dressing the number up. */
      var last = d.top_percent >= 100;
      var ring = h('div', {class: 'big'}, K.ring(Math.max(4, 100 - d.top_percent + 1), ''),
        h('div', {class: 'ringtxt'}, h('small', null, last ? 'Ranked' : 'Top'), h('b', null, last ? 'last' : d.top_percent + '%')));
      left.appendChild(K.card('Performance Statistic', h('div', {class: 'perf'}, ring, h('div', {class: 'stack', style: {gap: '8px'}},
        d.top_percent ? h('p', null, rankLine(d))
          : h('p', null, 'No rank yet: it is worked out once you have a graded course.'),
        h('div', {class: 'row'}, K.badge('GPA ' + d.gpa.toFixed(2), 'ok'), K.badge(d.load.credits + ' / ' + d.load.max + ' credits', 'info'), d.load.full_time ? K.badge('Full-time', 'ok') : K.badge('Part-time', 'warn')),
        h('div', {class: 'progress', title: 'Credit load'}, h('i', {style: {width: K.pct(d.load.credits, d.load.max) + '%', background: 'var(--brand)'}}))))));
      left.appendChild(K.card('Recent Grades', d.recent_grades.length ? h('div', {class: 'grades'}, d.recent_grades.map(function (g) {
        return h('div', {class: 'grade-row'}, h('span', null, g.title), h('div', {class: 'tile ' + tileClass(g.score)}, g.score.toFixed(1))); })) : h('p', {class: 'empty'}, 'No graded work yet'),
        h('a', {href: '/grades', class: 'btn soft sm'}, 'All grades')));
      left.appendChild(K.card('To do', d.todo.length ? h('div', {class: 'list'}, d.todo.map(function (a) {
        var n = daysFrom(a.due_date);
        return h('div', {class: 'todo-item' + (n < 0 ? ' late' : '')}, h('div', {class: 'when'}, n < 0 ? Math.abs(n) : n, h('small', null, n < 0 ? 'days late' : 'days left')), h('div', {class: 'grow'}, h('b', null, a.title), h('div', null, h('small', {class: 'muted'}, a.course_code + ' - ' + a.course_title))),
          K.btn('Submit', 'primary sm', function () { post('submit', {sid: sid(), assignment_id: a.id}, 'Submitted'); })); })) : h('p', {class: 'empty'}, 'You are all caught up'),
        h('a', {href: '/assignments', class: 'btn soft sm'}, 'All assignments')));
      var today = DAYS[new Date().getDay()], mine = d.sessions.filter(function (x) { return x.day === today; });
      left.appendChild(K.card('Today', mine.length ? h('div', {class: 'list'}, mine.map(function (x) { return h('div', {class: 'cardx ' + hue(x.code)}, h('b', null, x.code + ' - ' + x.title), h('small', null, x.start_time + '-' + x.end_time)); })) : h('p', {class: 'empty'}, 'No classes today')));
      right.appendChild(K.card('Notifications', h('div', {class: 'list'}, d.notifications.length ? d.notifications.map(noteBox) : h('p', {class: 'empty'}, 'Nothing new')), h('a', {href: '/notifications', class: 'btn gold sm'}, 'View Older Notifications')));
      if (d.waitlist.length) right.appendChild(K.card('Waiting lists', h('div', {class: 'list'}, d.waitlist.map(function (w) { return h('div', {class: 'item'}, h('div', {class: 'grow'}, h('b', null, w.course_code), h('small', null, w.title)), K.badge('#' + w.position, 'warn')); }))));
      if (d.advisor) right.appendChild(K.card('Your advisor', h('div', {class: 'cell'}, K.avatar(d.advisor, 42), h('div', null, h('b', null, d.advisor), h('small', null, s.advisor_office + ' - ' + s.advisor_email)))));
      box.appendChild(h('div', {class: 'ov'}, left, right));
    });
  }

  /* --------------------------------------------------------------- catalog */
  function pageCatalog(root) {
    var s = session();
    var q = K.input({type: 'search', placeholder: 'Search code or title', value: state.q, 'aria-label': 'Search'}), lv = K.select([['', 'All levels'], [100, 'Level 100'], [200, 'Level 200'], [300, 'Level 300'], [400, 'Level 400']], state.level), dp = K.select([['', 'All departments']], state.dept);
    var filt = h('div', {class: 'row'}, h('div', {style: {minWidth: '220px'}}, q), h('div', null, lv), h('div', null, dp));
    root.appendChild(title('Courses', 'Register, drop or join a waiting list', filt));
    load('departments').then(function (list) { list.forEach(function (d) { dp.appendChild(h('option', {value: d}, d)); }); dp.value = state.dept || ''; });
    var box = h('div'); root.appendChild(box);
    function draw() {
      state.q = q.value; state.level = lv.value; state.dept = dp.value; K.loading(box);
      load('catalog?sid=' + sid() + '&q=' + encodeURIComponent(q.value) + '&level=' + lv.value + '&dept=' + encodeURIComponent(dp.value)).then(function (rows) {
        K.clear(box);
        if (!rows.length) { box.appendChild(h('p', {class: 'empty'}, 'No course matches')); return; }
        box.appendChild(h('div', {class: 'cat-grid'}, rows.map(function (c) {
          var pct = K.pct(c.enrolled, c.capacity), act = [];
          if (c.state === 'open') { var rb = K.btn('Register', 'primary sm', function () { enrollNow(c, rb); }, 'plus'); act.push(rb); act.push(h('small', {class: 'muted'}, 'This enrolment is not real: no place is reserved.')); }
          else if (c.state === 'full') act.push(K.btn('Join waiting list', 'gold sm', function () { post('waitlist/join', {sid: sid(), code: c.code}, 'Added to the waiting list'); }, 'clock'));
          else if (c.state === 'waiting') act.push(K.btn('Leave list', 'ghost sm', function () { post('waitlist/leave', {sid: sid(), code: c.code}, 'Removed from the list'); }));
          else if (c.state === 'enrolled') act.push(K.badge('Registered', 'ok'));
          else if (c.state === 'passed') act.push(K.badge('Completed', 'ok'));
          else { /* the reason has to be readable on a phone, so the sentence sits in the card rather than in a title a finger cannot hover */ var rb2 = K.badge(/hour limit/.test(c.reason) ? 'Credit limit' : c.reason, 'warn'); act.push(h('div', {class: 'stack', style: {alignItems: 'flex-end', gap: '4px'}}, rb2, c.reason ? h('small', {class: 'muted', style: {textAlign: 'right', maxWidth: '180px'}}, c.reason) : null)); }
          return h('article', {class: 'course ' + hue(c.code)}, h('div', {class: 'top'}, h('b', null, c.code), K.badge(c.credits + ' cr')),
            h('div', {class: 'body'}, h('h4', null, c.title), h('div', {class: 'meta'}, h('span', null, c.instructor || ''), c.dept ? h('span', null, c.dept) : null, h('span', null, DAY_NAMES[c.day] + ' ' + c.time), c.room ? h('span', null, c.room) : null),
              h('div', {class: 'seatbar', title: c.seats}, h('i', {class: pct >= 100 ? 'full' : pct >= 85 ? 'hot' : '', style: {width: Math.min(100, pct) + '%'}})),
              h('div', {class: 'row between'}, h('small', {class: 'muted'}, c.seats + ' seats'), c.waiting ? h('small', {class: 'muted'}, c.waiting + ' waiting') : null),
              c.prereq !== '-' ? h('small', {class: 'muted'}, 'Needs ' + c.prereq) : null),
            h('div', {class: 'foot'}, K.btn('Details', 'ghost sm', function () { courseModal(c.code); }), h('div', null, act)));
        })));
      });
    }
    q.addEventListener('input', function () { clearTimeout(q._t); q._t = setTimeout(draw, 200); }); lv.addEventListener('change', draw); dp.addEventListener('change', draw); draw();
    var mine = h('div', {style: {marginTop: '22px'}}); root.appendChild(mine); drawMine(mine);
  }
  /* The figures on the page come from the enroll reply: the notification badge and
     the credit count move the moment the server says the registration happened,
     instead of waiting on a re-read that can land on another instance. */
  function applyEnroll(r) {
    if (!r) return;
    var b = document.getElementById('bell-dot');
    if (b && typeof r.unread === 'number') { b.hidden = !r.unread; b.textContent = r.unread; }
    var e = document.getElementById('nav-unread');
    if (e && typeof r.unread === 'number') { e.hidden = !r.unread; e.textContent = r.unread; }
    if (!r.load) return;
    var nodes = document.querySelectorAll('.card h3, .card h2, .card b');
    for (var i = 0; i < nodes.length; i++) {
      if (/^My registered courses/.test(nodes[i].textContent || '')) {
        nodes[i].textContent = 'My registered courses (' + r.load.credits + ' / ' + r.load.max + ' credits)';
        break;
      }
    }
  }
  function enrollNow(c, btn) {
    A('enroll', {sid: sid(), code: c.code, held: []}).then(function (r) {
      K.toast('Registered for ' + c.code);
      if (btn && btn.parentNode) btn.parentNode.replaceChild(K.badge('Registered', 'ok'), btn);
      applyEnroll(r);
      /* Re-read the list, so a course that no longer fits stops offering Register
         the moment the credits move instead of only refusing when it is clicked. */
      if (K.refresh) K.refresh();
    }).catch(function (e) { K.fail(e); if (K.refresh) K.refresh(); });
  }

  function drawMine(box) {
    load('grades?sid=' + sid()).then(function (g) {
      load('timetable?sid=' + sid()).then(function (t) {
        var rows = t.sessions;
        box.appendChild(K.card('My registered courses (' + t.load.credits + ' / ' + t.load.max + ' credits)', rows.length ? K.table({cols: [
          {key: 'code', label: 'Course'}, {key: 'title', label: 'Title'}, {key: 'day', label: 'Day', render: function (r) { return DAY_NAMES[r.day]; }}, {key: 'start_time', label: 'Time', render: function (r) { return r.start_time + '-' + r.end_time; }},
          {key: 'room', label: 'Room'}, {key: 'x', label: '', noSort: true, render: function (r) { return K.btn('Drop', 'ghost sm', function () { dropCourse(r); }, 'x'); }}], rows: rows, pageSize: 10}) : h('p', {class: 'empty'}, 'You have not registered yet')));
      });
    });
  }
  function dropCourse(r) { load('enrollment?sid=' + sid() + '&code=' + r.code).then(function (e) { confirmDrop(r, e.id); }); }
  function confirmDrop(r, enrollmentId) {
    K.confirm('Drop ' + r.code + '?', 'The seat goes to the next student on the waiting list. This works until the end of week 2 and only if you stay full-time.', 'Drop course', function () {
      post('drop', {id: enrollmentId}, 'Course dropped');
    }, true);
  }

  /* -------------------------------------------------------------- calendar */
  function pageCalendar(root) {
    var box = h('div'); root.appendChild(box); K.loading(box);
    load('timetable?sid=' + sid()).then(function (t) {
      K.clear(box);
      root.insertBefore(title('Calendar', 'Your weekly classes, deadlines and the academic calendar', [K.btn('Print', 'ghost', function () { window.print(); }, 'printer')]), box);
      var today = DAYS[new Date().getDay()];
      var week = h('div', {class: 'week'});
      DAYS.forEach(function (d) {
        var col = h('div', {class: 'daycol' + (d === today ? ' today' : '')}, h('h4', null, DAY_NAMES[d]));
        t.sessions.filter(function (x) { return x.day === d; }).sort(function (a, b) { return a.start_time < b.start_time ? -1 : 1; }).forEach(function (x) {
          col.appendChild(h('div', {class: 'cardx ' + hue(x.code), onclick: function () { courseModal(x.code); }}, h('b', null, x.code + ' - ' + x.title), h('small', null, x.start_time + '-' + x.end_time + (x.room ? ' - ' + x.room : '')), x.instructor ? h('small', null, x.instructor) : null));
        });
        if (col.children.length === 1) col.appendChild(h('p', {class: 'muted', style: {fontSize: '13px'}}, 'Free day'));
        week.appendChild(col);
      });
      var marks = {}; t.deadlines.concat(t.events).forEach(function (e) { marks[e.day] = (marks[e.day] || 0) + 1; });
      var cal = h('div'); function drawCal() { K.clear(cal); cal.appendChild(K.calendar({month: state.month, selected: K.today(), marks: marks, onPick: function () {}, onMonth: function (m) { state.month = m; drawCal(); }})); } drawCal();
      var upcoming = t.deadlines.map(function (d) { return {title: d.title, day: d.day, kind: 'deadline', sub: d.course}; }).concat(t.events.map(function (e) { return {title: e.title, day: e.day, kind: e.kind, sub: ''}; }))
        .filter(function (e) { return e.day >= K.today(); }).sort(function (a, b) { return a.day < b.day ? -1 : 1; }).slice(0, 9);
      box.appendChild(K.card('This week', week));
      box.appendChild(h('div', {style: {height: '18px'}}));
      box.appendChild(h('div', {class: 'grid cols-2'}, K.card('Month', cal), K.card('Coming up', upcoming.length ? h('div', null, upcoming.map(function (e) {
        return h('div', {class: 'ev-line ' + e.kind}, h('i'), h('div', null, h('b', null, e.title), e.sub ? h('div', null, h('small', {class: 'muted', style: {marginInlineStart: 0}}, e.sub)) : null), h('small', null, fmtDate(e.day) + ' (' + (daysFrom(e.day) === 0 ? 'today' : daysFrom(e.day) + 'd') + ')')); })) : h('p', {class: 'empty'}, 'Nothing planned'))));
    });
  }

  /* --------------------------------------------------------------- grades */
  function pageGrades(root) {
    root.appendChild(title('Grades', 'Course marks, final grades and your transcript', [K.btn('Download transcript', 'ghost', exportTranscript, 'download')]));
    var box = h('div'); root.appendChild(box); K.loading(box);
    load('grades?sid=' + sid()).then(function (g) {
      K.clear(box); var tr = g.transcript;
      box.appendChild(h('div', {class: 'grid cols-3', style: {marginBottom: '18px'}}, K.stat('chart', 'GPA', tr.gpa.toFixed(2), null, '#0056D2'), K.stat('cap', 'Credits earned', String(tr.credits), null, '#15803d'), K.stat('file', 'Courses this term', String(g.current.length), null, '#0043A4')));
      box.appendChild(K.card('This semester', g.current.length ? h('div', {class: 'grades'}, g.current.map(function (c) {
        var v = c.percent === null ? null : c.percent / 10;
        return h('div', {class: 'grade-row'}, h('span', null, h('b', null, c.code), ' - ' + c.title, h('small', {class: 'muted'}, ' (' + c.graded + '/' + c.total + ' graded)')),
          h('div', {class: 'tile ' + (v === null ? 'mid' : tileClass(v))}, v === null ? '-' : (c.letter + ' ' + c.percent.toFixed(0) + '%'))); })) : h('p', {class: 'empty'}, 'No courses this semester')));
      box.appendChild(h('div', {style: {height: '18px'}}));
      Object.keys(g.terms).sort().reverse().forEach(function (term) {
        var tg = tr.term_gpa[term];
        box.appendChild(K.card(term + (tg ? ' - GPA ' + tg.toFixed(2) : ''), K.table({cols: [{key: 'course_code', label: 'Course'}, {key: 'title', label: 'Title'}, {key: 'credits', label: 'Credits'},
          {key: 'grade', label: 'Grade', render: function (r) { return r.grade ? K.badge(r.grade, r.grade === 'F' ? 'bad' : 'ok') : K.badge('In progress', 'info'); }}], rows: g.terms[term], pageSize: 12})));
        box.appendChild(h('div', {style: {height: '14px'}}));
      });
    });
  }
  function exportTranscript() {
    load('grades?sid=' + sid()).then(function (g) {
      var rows = []; Object.keys(g.terms).sort().forEach(function (t) { g.terms[t].forEach(function (r) { rows.push([t, r.course_code, r.title, r.credits, r.grade || '', r.status]); }); });
      K.csv('transcript.csv', ['semester', 'course', 'title', 'credits', 'grade', 'status'], rows);
    });
  }

  /* ------------------------------------------------------------- progress */
  function pageProgress(root) {
    root.appendChild(title('Progress', 'Your path to the degree'));
    var box = h('div'); root.appendChild(box); K.loading(box);
    load('progress?sid=' + sid()).then(function (p) {
      K.clear(box);
      var ring = h('div', {class: 'big', style: {width: '170px'}}, K.ring(p.percent, ''), h('div', {class: 'ringtxt'}, h('small', null, 'Degree'), h('b', null, Math.round(p.percent) + '%')));
      box.appendChild(h('div', {class: 'grid cols-2'}, K.card('Degree completion', h('div', {class: 'perf'}, ring, h('div', null, h('p', null, h('b', null, p.earned + ' of ' + p.required), ' credits earned'), h('p', null, 'Year ' + p.year + ', GPA ' + p.gpa.toFixed(2)), h('p', {class: 'muted'}, 'Passed ' + p.passed.length + ' courses')))),
        K.card('Credits by level', h('div', {class: 'steps'}, [100, 200, 300, 400].map(function (l) { return h('div', {class: 'step'}, h('b', null, 'Level ' + l), h('div', {class: 'progress'}, h('i', {style: {width: K.pct(p.levels[l], 30) + '%'}})), h('span', null, p.levels[l] + ' cr')); }))),
        K.card('GPA by semester', p.trend.length ? K.line(p.trend.map(function (x) { return {label: x.label, value: x.value}; })) : h('p', {class: 'empty'}, 'No graded semester yet')),
        K.card('You can take next', p.next.length ? h('div', {class: 'list'}, p.next.map(function (c) { return h('div', {class: 'item'}, h('div', {class: 'grow'}, h('b', null, c.code), h('small', null, c.title)), K.btn('View', 'soft sm', function () { courseModal(c.code); })); })) : h('p', {class: 'empty'}, 'Nothing else is open for you right now'))));
    });
  }

  /* ---------------------------------------------------------- assignments */
  function pageAssignments(root) {
    root.appendChild(title('Assignments', 'Hand in work and follow your marks'));
    var tab = state.tab.assign || 'todo', box = h('div');
    var tabs = h('div', {class: 'tabs'}); [['todo', 'To do'], ['done', 'Handed in'], ['all', 'All']].forEach(function (t) { tabs.appendChild(h('button', {type: 'button', class: tab === t[0] ? 'on' : '', onclick: function () { state.tab.assign = t[0]; K.refresh(); }}, t[1])); });
    root.appendChild(tabs); root.appendChild(box); K.loading(box);
    load('assignments?sid=' + sid()).then(function (rows) {
      K.clear(box);
      rows = rows.filter(function (a) { return tab === 'all' || (tab === 'todo' ? (a.state === 'todo' || a.state === 'missing') : (a.state !== 'todo' && a.state !== 'missing')); });
      box.appendChild(K.card(null, K.table({cols: [{key: 'course_code', label: 'Course'}, {key: 'title', label: 'Work'}, {key: 'kind', label: 'Type'}, {key: 'due_date', label: 'Due', render: function (r) { return fmtDate(r.due_date); }},
        {key: 'weight', label: 'Weight', render: function (r) { return r.weight + '%'; }},
        {key: 'state', label: 'Status', render: function (r) { return K.badge(r.state === 'graded' ? (r.score + ' / ' + r.max_points) : r.state, r.state === 'graded' ? 'ok' : r.state === 'missing' ? 'bad' : r.state === 'late' ? 'warn' : 'info'); }},
        {key: 'x', label: '', noSort: true, render: function (r) { return (r.state === 'todo' || r.state === 'missing') ? K.btn(r.state === 'missing' ? 'Hand in late' : 'Submit', 'primary sm', function () { post('submit', {sid: sid(), assignment_id: r.id}, r.state === 'missing' ? 'Submitted late' : 'Submitted'); }) : (r.feedback ? h('small', {class: 'muted'}, r.feedback) : null); }}],
        rows: rows, pageSize: 10, search: true, empty: 'Nothing here'})));
    });
  }

  /* -------------------------------------------------------- notifications */
  function pageNotifications(root) {
    root.appendChild(title('Notifications', 'Alerts from your courses, advisor and the registrar', [K.btn('Mark all as read', 'ghost', function () { post('read', {sid: sid()}); }, 'check')]));
    var box = h('div'); root.appendChild(box); K.loading(box);
    load('notifications?sid=' + sid()).then(function (r) {
      K.clear(box);
      box.appendChild(K.card(r.unread + ' unread', h('div', {class: 'list'}, r.items.map(function (n) {
        var el = noteBox(n); if (n.student_id && !n.is_read) { el.style.cursor = 'pointer'; el.title = 'Mark as read'; el.addEventListener('click', function () { post('read', {sid: sid(), id: n.id}); }); } return el; }))));
      refreshBadge();
    });
  }

  /* ------------------------------------------------------------ resources */
  function pageResources(root) {
    root.appendChild(title('Resources', 'Slides, readings and practice sheets of your courses'));
    var box = h('div'); root.appendChild(box); K.loading(box);
    load('resources?sid=' + sid()).then(function (rows) {
      K.clear(box); var by = {}; rows.forEach(function (r) { (by[r.course_code] = by[r.course_code] || []).push(r); });
      var codes = Object.keys(by); if (!codes.length) { box.appendChild(h('p', {class: 'empty'}, 'Register for a course to see its material')); return; }
      box.appendChild(h('div', {class: 'grid cols-2'}, codes.map(function (c) {
        return K.card(c + ' - ' + by[c][0].course_title, h('div', {class: 'list'}, by[c].map(function (r) { return h('div', {class: 'item'}, K.icon(r.kind === 'video' ? 'scan' : 'file', 20), h('div', {class: 'grow'}, h('b', null, r.title), h('small', null, r.kind)), K.btn('Open', 'soft sm', function () { K.toast('Demo file: ' + r.title); })); })), null, hue(c)); })));
    });
  }

  /* ------------------------------------------------------- registrar pages */
  function pageOffice(root) {
    root.appendChild(title('Registrar office', 'Enrollment, seats and results of the semester'));
    var box = h('div'); root.appendChild(box); K.loading(box);
    load('registrar').then(function (r) {
      K.clear(box);
      box.appendChild(h('div', {class: 'grid cols-4', style: {marginBottom: '18px'}}, K.stat('users', 'Students', K.num(r.students), null, '#0056D2'), K.stat('book', 'Courses', K.num(r.courses), 'Week ' + r.week, '#0043A4'),
        K.stat('chart', 'Seats filled', r.fill + '%', r.enrolled + ' of ' + r.capacity, '#15803d'), K.stat('clock', 'On waiting lists', K.num(r.waiting), r.holds + ' holds', '#c2410c')));
      var lv = r.by_level.map(function (x, i) { return {label: x.label, value: x.value, color: ['#0056D2', '#0E7490', '#15803D', '#B45309'][i % 4]}; });
      box.appendChild(h('div', {class: 'grid cols-3'}, K.card('Registrations by level', h('div', null, K.donut(lv), K.legend(lv))),
        K.card('Classes per day', K.bars(r.by_day.slice().sort(function (a, b) { return DAYS.indexOf(a.label) - DAYS.indexOf(b.label); }).map(function (x) { return {label: x.label, value: x.value}; }))),
        K.card('Final grade distribution', K.bars(r.grades.map(function (x) { return {label: x.label, value: x.value}; })))));
      box.appendChild(h('div', {style: {height: '18px'}}));
      box.appendChild(h('div', {class: 'grid cols-2'}, K.card('Full courses', r.full.length ? h('div', {class: 'list'}, r.full.map(function (c) { return h('div', {class: 'item'}, h('div', {class: 'grow'}, h('b', null, c.code), h('small', null, c.title)), K.badge(c.enrolled + '/' + c.capacity, 'bad'), K.badge(c.waiting + ' waiting', 'warn'), wbtn('Add seats', 'soft sm', function () { capacityModal(c); }, null, true)); })) : h('p', {class: 'empty'}, 'No course is full')),
        K.card('Coursework this semester', h('div', {class: 'list'}, h('div', {class: 'item'}, h('b', {class: 'grow'}, 'Submissions'), h('span', null, r.work.submitted)), h('div', {class: 'item'}, h('b', {class: 'grow'}, 'Late'), h('span', null, r.work.late)), h('div', {class: 'item'}, h('b', {class: 'grow'}, 'Average score'), h('span', null, r.work.average + '%')), h('div', {class: 'item'}, h('b', {class: 'grow'}, 'Dropped courses'), h('span', null, r.dropped))))));
    });
  }
  function capacityModal(c) {
    var n = K.input({type: 'number', value: c.capacity + 5, min: c.enrolled});
    var m = K.modal('Change capacity of ' + c.code, h('div', {class: 'stack'}, h('p', null, 'New seats go to the first students on the waiting list.'), K.field('Capacity', n)), [K.btn('Cancel', 'ghost', function () { m.close(); }), K.btn('Save', 'primary', function () {
      A('capacity', {code: c.code, capacity: +n.value}).then(function (r) { m.close(); K.toast(r.promoted.length ? r.promoted.length + ' students moved in from the waiting list' : 'Capacity updated'); K.refresh(); }).catch(K.fail); }, 'check')]);
  }
  function pageCourses(root) {
    var dp = K.select([['', 'All departments']], '');
    root.appendChild(title('Courses', 'Catalog, seats and timetable of every course', [h('div', {style: {minWidth: '180px'}}, dp), wbtn('New course', 'primary', courseForm, 'plus'), K.btn('Export CSV', 'ghost', function () { exportCourses(); }, 'download')]));
    var box = h('div'); root.appendChild(box);
    load('departments').then(function (list) { list.forEach(function (d) { dp.appendChild(h('option', {value: d}, d)); }); });
    function draw() {
      K.loading(box);
      load('catalog?q=&dept=' + encodeURIComponent(dp.value)).then(function (rows) {
        K.clear(box);
        box.appendChild(K.card(null, K.table({cols: [{key: 'code', label: 'Code'}, {key: 'title', label: 'Title'}, {key: 'instructor', label: 'Instructor'}, {key: 'dept', label: 'Department'}, {key: 'credits', label: 'Credits'}, {key: 'level', label: 'Level'},
          {key: 'day', label: 'When', render: function (r) { return r.day + ' ' + r.time; }}, {key: 'seats', label: 'Seats', render: function (r) { return K.badge(r.seats, r.full ? 'bad' : 'ok'); }}, {key: 'waiting', label: 'Waiting'},
          {key: 'x', label: '', noSort: true, render: function (r) { return h('div', {class: 'row'}, K.btn('Open', 'soft sm', function () { courseModal(r.code); }), wbtn('Seats', 'ghost sm', function () { capacityModal({code: r.code, capacity: r.capacity, enrolled: r.enrolled}); }, null, true)); }}], rows: rows, pageSize: 10, search: true})));
      });
    }
    dp.addEventListener('change', draw); draw();
  }
  function exportCourses() { load('catalog?q=').then(function (rows) { K.csv('catalog.csv', ['code', 'title', 'credits', 'level', 'seats', 'waiting', 'instructor'], rows.map(function (r) { return [r.code, r.title, r.credits, r.level, r.seats, r.waiting, r.instructor || '']; })); }); }
  function courseForm() {
    Promise.all([load('instructors'), load('departments')]).then(function (res) {
      var ins = res[0], depts = res[1] || [];
      var f = {code: K.input({type: 'text', placeholder: 'CS250'}), title: K.input({type: 'text', placeholder: 'Course title'}), dept: K.input({type: 'text', placeholder: 'Computer Science'}), credits: K.input({type: 'number', value: 3, min: 1, max: 6}), capacity: K.input({type: 'number', value: 30, min: 1}),
        level: K.select([[100, '100'], [200, '200'], [300, '300'], [400, '400']], 200), day: K.select(DAYS.map(function (d) { return [d, DAY_NAMES[d]]; }), 'Sun'), start_time: K.input({type: 'time', value: '09:00'}), end_time: K.input({type: 'time', value: '10:30'}),
        prereq_code: K.input({type: 'text', placeholder: 'Optional, e.g. CS101'}), room: K.input({type: 'text', placeholder: 'L-101'}), instructor_id: K.select([[0, 'To be announced']].concat(ins.map(function (i) { return [i.id, i.name]; })), 0), description: K.input({type: 'text', placeholder: 'One line about the course'})};
      var labels = {code: 'Code', title: 'Title', dept: 'Department', credits: 'Credits', capacity: 'Capacity', level: 'Level', day: 'Day', start_time: 'Start', end_time: 'End', prereq_code: 'Prerequisite', room: 'Room', instructor_id: 'Instructor', description: 'Description'};
      f.dept.setAttribute('list', 'dept-options');
      var deptList = h('datalist', {id: 'dept-options'}, depts.map(function (d) { return h('option', {value: d}); }));
      var m = K.modal('New course', h('div', {class: 'stack'}, deptList, h('div', {class: 'form-grid'}, Object.keys(f).map(function (k) { return K.field(labels[k], f[k]); }))), [K.btn('Cancel', 'ghost', function () { m.close(); }), K.btn('Create course', 'primary', function () {
        var b = {}; Object.keys(f).forEach(function (k) { b[k] = f[k].value; });
        A('course/add', b).then(function () { m.close(); K.toast('Course created'); K.refresh(); }).catch(K.fail); }, 'check')], {wide: true});
    });
  }
  function pagePeople(root) {
    root.appendChild(title('Students', 'Profiles, advisers and registration holds', [wbtn('New student', 'primary', studentForm, 'plus')]));
    var box = h('div'); root.appendChild(box); K.loading(box);
    load('students').then(function (rows) {
      K.clear(box);
      box.appendChild(K.card(null, K.table({cols: [{key: 'name', label: 'Student', render: function (r) { return h('div', {class: 'cell'}, K.avatar(r.name, 34), h('div', null, h('b', null, r.name), h('small', null, r.email))); }}, {key: 'year', label: 'Year'}, {key: 'major', label: 'Major'},
        {key: 'gpa', label: 'GPA', render: function (r) { return r.gpa ? r.gpa.toFixed(2) : '-'; }}, {key: 'advisor', label: 'Advisor'}, {key: 'hold', label: 'Hold', render: function (r) { return r.hold ? K.badge('On hold', 'bad') : K.badge('Clear', 'ok'); }},
        {key: 'x', label: '', noSort: true, render: function (r) { return wbtn(r.hold ? 'Lift hold' : 'Place hold', 'soft sm', function () { holdModal(r); }, null, true); }}], rows: rows, pageSize: 10, search: true})));
    });
  }
  function holdModal(s) {
    var reason = K.input({type: 'text', value: s.hold || '', placeholder: 'Reason shown to the student'});
    var m = K.modal(s.hold ? 'Lift the hold of ' + s.name : 'Place a hold on ' + s.name, h('div', {class: 'stack'}, s.hold ? h('p', null, s.hold) : K.field('Reason', reason)), [K.btn('Cancel', 'ghost', function () { m.close(); }),
      K.btn(s.hold ? 'Lift hold' : 'Place hold', 'primary', function () { A('hold', {student_id: s.id, reason: s.hold ? '' : reason.value}).then(function () { m.close(); K.toast('Hold updated'); K.refresh(); }).catch(K.fail); })]);
  }
  function studentForm() {
    load('instructors').then(function (ins) {
      var name = K.input({type: 'text', placeholder: 'Full name'}), year = K.select([[1, 'Year 1'], [2, 'Year 2'], [3, 'Year 3'], [4, 'Year 4']], 1), major = K.input({type: 'text', value: 'Computer Science'}), adv = K.select(ins.map(function (i) { return [i.id, i.name]; }), ins[0] && ins[0].id);
      var m = K.modal('New student', h('div', {class: 'form-grid'}, K.field('Name', name), K.field('Year', year), K.field('Major', major), K.field('Advisor', adv)), [K.btn('Cancel', 'ghost', function () { m.close(); }),
        K.btn('Add student', 'primary', function () { A('student/add', {name: name.value, year: year.value, major: major.value, advisor_id: adv.value}).then(function (r) { m.close(); K.toast('Student added, ID ' + r.id); K.refresh(); }).catch(K.fail); }, 'check')]);
    });
  }
  function pageGradebook(root) {
    root.appendChild(title('Gradebook', 'Course work, marks and final grades'));
    var codes = state.gbCode, sel = h('select', {'aria-label': 'Course'}), box = h('div');
    load('catalog?q=').then(function (rows) {
      rows.forEach(function (c) { sel.appendChild(h('option', {value: c.code}, c.code + ' - ' + c.title)); });
      sel.value = codes || (rows[0] && rows[0].code); state.gbCode = sel.value; draw();
    });
    sel.addEventListener('change', function () { state.gbCode = sel.value; draw(); });
    root.appendChild(h('div', {style: {maxWidth: '420px', marginBottom: '16px'}}, K.field('Course', sel))); root.appendChild(box);
    function draw() {
      if (!sel.value) return; K.loading(box);
      Promise.all([A('gradebook?code=' + sel.value), A('course?code=' + sel.value)]).then(function (res) {
        var rows = res[0], c = res[1]; K.clear(box);
        box.appendChild(K.card('Coursework', h('div', {class: 'stack'}, c.assignments.length ? h('div', {class: 'list'}, c.assignments.map(function (a) { return h('div', {class: 'item'}, h('div', {class: 'grow'}, h('b', null, a.title), h('small', null, a.kind + ' - ' + a.weight + '% - ' + a.max_points + ' points')), h('small', null, fmtDate(a.due_date))); })) : h('p', {class: 'empty'}, 'No work yet'),
          h('div', null, wbtn('Add assignment', 'primary', function () { assignmentForm(c.code); }, 'plus')))));
        box.appendChild(h('div', {style: {height: '16px'}}));
        box.appendChild(K.card('Students (' + rows.length + ')', K.table({cols: [{key: 'name', label: 'Student'},
          {key: 'sc', label: 'Marks', noSort: true, render: function (r) { return h('div', {class: 'row', style: {gap: '6px'}}, c.assignments.map(function (a) { var sub = r.scores[a.id];
            if (!sub) return K.badge('-'); if (ro()) return h('span', {class: 'chip'}, sub.score === null ? '-' : String(sub.score)); return h('button', {class: 'chip', type: 'button', title: a.title, onclick: function () { scoreModal(a, r, sub); }}, sub.score === null ? 'grade' : String(sub.score)); })); }},
          {key: 'grade', label: 'Final', render: function (r) { if (r.grade) return K.badge(r.grade, 'ok'); if (ro()) return K.badge('-'); var gs = K.select([['', 'Set grade']].concat(GRADES.map(function (g) { return [g, g]; })), '');
            gs.addEventListener('change', function () { if (gs.value) post('grade', {enrollment_id: r.enrollment_id, grade: gs.value}, 'Final grade saved'); }); return gs; }}], rows: rows, pageSize: 10, search: true})));
      });
    }
  }
  function assignmentForm(code) {
    var t = K.input({type: 'text', placeholder: 'Title'}), kind = K.select([['homework', 'Homework'], ['quiz', 'Quiz'], ['exam', 'Exam'], ['project', 'Project']], 'homework'), due = K.input({type: 'date', value: K.addDays(K.today(), 7)}), pts = K.input({type: 'number', value: 100, min: 1}), w = K.input({type: 'number', value: 10, min: 1, max: 100});
    var m = K.modal('New assignment for ' + code, h('div', {class: 'form-grid'}, K.field('Title', t), K.field('Type', kind), K.field('Due date', due), K.field('Points', pts), K.field('Weight (%)', w)), [K.btn('Cancel', 'ghost', function () { m.close(); }),
      K.btn('Add', 'primary', function () { A('assignment/add', {code: code, title: t.value, kind: kind.value, due: due.value, max_points: pts.value, weight: w.value}).then(function () { m.close(); K.toast('Assignment added, students were notified'); K.refresh(); }).catch(K.fail); }, 'check')]);
  }
  function scoreModal(a, r, sub) {
    var sc = K.input({type: 'number', value: sub.score === null ? '' : sub.score, min: 0, max: a.max_points, step: '0.5'}), fb = K.input({type: 'text', value: sub.feedback || '', placeholder: 'Short feedback'});
    var m = K.modal(a.title + ' - ' + r.name, h('div', {class: 'stack'}, sub.late ? K.badge('Handed in late', 'warn') : null, K.field('Score (max ' + a.max_points + ')', sc), K.field('Feedback', fb)), [K.btn('Cancel', 'ghost', function () { m.close(); }),
      K.btn('Save score', 'primary', function () { A('score', {assignment_id: a.id, student_id: r.student_id, score: sc.value, feedback: fb.value}).then(function () { m.close(); K.toast('Score saved'); K.refresh(); }).catch(K.fail); }, 'check')]);
  }
  function pageAnnounce(root) {
    root.appendChild(title('Announcements', 'A message that every student receives'));
    var t = K.input({type: 'text', placeholder: 'Title'}), b = h('textarea', {placeholder: 'Message', 'aria-label': 'Message'}), box = h('div');
    root.appendChild(h('div', {class: 'grid cols-2'}, K.card('New announcement', h('div', {class: 'stack'}, K.field('Title', t), K.field('Message', b), h('div', null, wbtn('Send to all students', 'primary', function () {
      A('announce', {title: t.value, body: b.value}).then(function () { K.toast('Announcement sent'); K.refresh(); }).catch(K.fail); }, 'bell')))), K.card('Recent announcements', box)));
    load('registrar').then(function (r) { K.clear(box); box.appendChild(h('div', {class: 'list'}, r.announcements.length ? r.announcements.map(noteBox) : h('p', {class: 'empty'}, 'None yet'))); });
  }

  /* ------------------------------------------------------------- settings */
  function pageSettings(root) {
    root.appendChild(title('Settings', 'Language, appearance and rules'));
    var mode = localStorage.getItem('app_theme') || 'system', sel = K.select([['system', 'Follow my device'], ['light', 'Light'], ['dark', 'Dark']], mode);
    sel.addEventListener('change', function () { K.theme(sel.value); });
    var rules = ['A full course has no free seat (R1)', 'The prerequisite must be passed first (R2)', 'At most 18 credit hours per semester (R3)', 'The same course cannot be taken twice in a term (R4)', 'Courses can be dropped until the end of week 2 (R5)',
      'Stay at 12 credit hours or more when you drop (R6)', 'Two courses cannot share a time slot (R7)', 'Capacity can never go below the enrolled count (R8)', 'A full course has a waiting list, the first student in line gets a freed seat (R9)',
      'Work is handed in once, after the due date it counts as late (R10)', 'Scores stay between 0 and the maximum (R11)', 'Announcements need a title (R12)', 'A registration hold blocks registering (R13)'];
    root.appendChild(h('div', {class: 'grid cols-2'}, accountCard(), K.card('Appearance', h('div', {class: 'stack'}, K.field('Theme', sel), K.field('Language', K.langPicker()))),
      K.card('Shortcuts', h('div', {class: 'list'}, h('div', {class: 'item'}, h('kbd', null, 'Ctrl K'), h('span', null, 'Search courses and pages')), h('div', {class: 'item'}, h('kbd', null, 'Esc'), h('span', null, 'Close any window')))),
      K.card('Registration rules', h('ul', {class: 'muted'}, rules.map(function (t) { return h('li', null, t); })))));
  }

  /* The account, and the two things a visitor needs from it: carry it to another
     device, and put the made-up data back the way they found it. */
  function accountCard() {
    var s = session();
    var who = s.is_guest ? 'Demo student, private to this browser' : (s.email || 'Account');
    var keep = s.is_guest ? K.btn('Keep this account on another device', 'primary', function () {
      var em = K.input({type: 'email', placeholder: 'you@example.com'}), pw = K.input({type: 'password', placeholder: 'At least 8 characters'});
      var m = K.modal('Keep this account',
        h('div', {class: 'stack'}, h('p', {class: 'muted'}, 'Set an email and a password and this account, with everything you did in the demo, opens on any device.'),
          K.field('Email', em), K.field('Password', pw)),
        [K.btn('Cancel', 'ghost', function () { m.close(); }), K.btn('Save', 'primary', function () {
          A('auth/claim', {email: em.value, password: pw.value}).then(function (r) { m.close(); me = r; K.toast('Account kept: sign in with that email anywhere'); K.refresh(); buildProfile(); }).catch(function (e) { K.fail(e); });
        }, 'check')]);
    }, 'user') : h('p', {class: 'muted'}, 'Signed in as ' + who + '. Sign in with the same email on another device and this record is there.');
    return K.card('Account', h('div', {class: 'stack'},
      h('div', {class: 'item'}, K.icon('user', 20), h('div', {class: 'grow'}, h('b', null, s.name), h('small', null, who))),
      s.is_guest ? keep : null,
      h('div', {class: 'row', style: {gap: '10px', flexWrap: 'wrap'}},
        K.btn('Reset my demo data', 'soft', function () {
          K.confirm('Reset the demo data?', 'Your own courses and marks go back to how they were when the account was made. Nothing else changes, and nobody else is affected.', 'Reset', function () {
            A('auth/reset', {}).then(function (r) { me = r; K.toast('Demo data reset'); K.refresh(); }).catch(K.fail);
          }, true);
        }, 'scan'),
        K.btn('Sign out', 'ghost', signOut, 'logout'))));
  }

  var PAGES = {dashboard: pageDashboard, catalog: pageCatalog, calendar: pageCalendar, grades: pageGrades, progress: pageProgress, assignments: pageAssignments, notifications: pageNotifications, resources: pageResources,
    office: pageOffice, courses: pageCourses, people: pagePeople, gradebook: pageGradebook, announce: pageAnnounce, settings: pageSettings};
  var guarded = {};
  Object.keys(PAGES).forEach(function (k) {
    var fn = PAGES[k], staffOnly = ['office', 'courses', 'people', 'gradebook', 'announce'].indexOf(k) >= 0, studentOnly = ['dashboard', 'catalog', 'calendar', 'grades', 'progress', 'assignments', 'notifications', 'resources'].indexOf(k) >= 0;
    guarded[k] = function (root) {
      if (!session()) { showGate(); return; }
      if (staffOnly && !isStaff()) { go('dashboard'); return; }
      if (studentOnly && isStaff()) { go('office'); return; }
      return fn(root);
    };
  });
  PAGES = guarded;
  K.theme();
  document.addEventListener('click', function (e) {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    var a = e.target && e.target.closest ? e.target.closest('a[href^="/"]') : null;
    if (!a || a.target) return;
    e.preventDefault(); go(a.getAttribute('href').replace(/^\/+/, ''));
  });
  K.openPalette = function () {};
  A('auth/me').then(function (r) {
    demoRegistrar = r.demo_registrar || null;
    if (r.signed_in) { me = r; startPortal(); } else { showGate(); }
  }).catch(function () { showGate(); });
})();
