(function () {
  'use strict';
  var root = document.getElementById('workout-app'); if (!root) return;
  var items = JSON.parse(document.getElementById('items-data').textContent), sid = root.dataset.session, elapsed = parseInt(root.dataset.elapsed, 10) || 0;
  var cur = 0, $ = function (s) { return root.querySelector(s); };
  function esc(s) { var d = document.createElement('div'); d.textContent = s == null ? '' : s; return d.innerHTML; }
  items.forEach(function (it) { it.sets_state = []; for (var i = 1; i <= it.sets; i++) { var d = it.done.filter(function (x) { return x.n === i; })[0]; it.sets_state.push(d ? { done: true, skipped: d.skipped, reps: d.reps, w: d.w } : { done: false }); } });
  var first = items.findIndex(function (it) { return !isComplete(it); }); cur = first < 0 ? 0 : first;
  function isComplete(it) { return it.sets_state.every(function (s) { return s.done; }); }

  /* ---------- timer engine: start / pause / resume / reset / skip ---------- */
  var T = { left: 0, total: 0, running: false, id: null, label: 'Rest', endAt: 0 };
  function fmt(s) { s = Math.max(0, Math.round(s)); return Math.floor(s / 60) + ':' + ('0' + (s % 60)).slice(-2); }
  function paintTimer() { var el = $('#timer'); if (!el) return; el.textContent = fmt(T.left); el.classList.toggle('rest', T.label === 'Rest'); $('#timer-label').textContent = T.label + (T.running ? '' : (T.left === 0 ? '' : ' (paused)')); var b = $('#t-toggle'); if (b) b.textContent = T.running ? 'Pause' : (T.left > 0 && T.left < T.total ? 'Resume' : 'Start'); }
  function tick() { T.left = Math.max(0, (T.endAt - Date.now()) / 1000); if (T.left <= 0) { stop(); T.left = 0; beep(); if (navigator.vibrate) navigator.vibrate([200, 100, 200]); if (T.onDone) T.onDone(); } paintTimer(); }
  function stop() { T.running = false; clearInterval(T.id); }
  function startTimer(sec, label, onDone) { stop(); T.total = T.left = sec; T.label = label; T.onDone = onDone; T.endAt = Date.now() + sec * 1000; T.running = true; T.id = setInterval(tick, 250); paintTimer(); }
  function toggleTimer() { if (T.running) { stop(); T.left = Math.max(0, (T.endAt - Date.now()) / 1000); } else if (T.left > 0) { T.endAt = Date.now() + T.left * 1000; T.running = true; T.id = setInterval(tick, 250); } else if (T.total) { startTimer(T.total, T.label, T.onDone); } paintTimer(); }
  function resetTimer() { stop(); T.left = T.total; paintTimer(); }
  function skipTimer() { stop(); T.left = 0; if (T.onDone) { var f = T.onDone; T.onDone = null; f(); } paintTimer(); }
  function beep() { try { var c = new (window.AudioContext || window.webkitAudioContext)(), o = c.createOscillator(), g = c.createGain(); o.connect(g); g.connect(c.destination); o.frequency.value = 880; g.gain.value = .08; o.start(); setTimeout(function () { o.stop(); c.close(); }, 250); } catch (e) {} }
  setInterval(function () { elapsed++; var e = document.getElementById('elapsed'); if (e) e.textContent = fmt(elapsed); }, 1000);

  /* ---------- rendering ---------- */
  function nav() { $('#ex-nav').innerHTML = items.map(function (it, i) { return '<button type="button" class="btn sm ' + (i === cur ? 'cur' : (isComplete(it) ? 'ok' : '')) + '" data-go="' + i + '">' + (i + 1) + '. ' + esc(it.name) + '</button>'; }).join(''); }
  function render() {
    var it = items[cur], done = items.filter(isComplete).length; $('#prog').style.width = (100 * done / items.length) + '%'; $('#prog-text').textContent = done + ' / ' + items.length + ' exercises';
    var h = '<div class="row between"><div><span class="pill acc">' + esc(it.muscle) + '</span> ' + (it.warmup ? '<span class="pill">Warm-up / cool-down</span>' : '') + '<h2 style="margin:.4rem 0">' + esc(it.name) + '</h2><p class="muted">' + it.sets + ' sets × ' + esc(it.reps) + ' · rest ' + it.rest + 's' + (it.weight ? ' · target ' + it.weight + ' kg' : '') + '</p></div></div>';
    if (it.note) h += '<p class="pill ok" style="white-space:normal">💡 ' + esc(it.note) + '</p>';
    h += '<div class="stack">';
    it.sets_state.forEach(function (s, i) {
      h += '<div class="set-row ' + (s.done ? 'done' : '') + '" data-set="' + (i + 1) + '"><b>' + (i + 1) + '</b>' +
        '<input type="number" inputmode="numeric" min="0" max="500" aria-label="Reps set ' + (i + 1) + '" placeholder="Reps" value="' + (s.done ? s.reps : (parseInt(it.reps, 10) || '')) + '">' +
        '<input type="number" inputmode="decimal" step="0.5" min="0" aria-label="Weight kg set ' + (i + 1) + '" placeholder="kg" value="' + (s.done ? s.w : (it.weight || '')) + '">' +
        '<select aria-label="RPE set ' + (i + 1) + '"><option value="">RPE</option>' + [6, 7, 8, 9, 10].map(function (r) { return '<option>' + r + '</option>'; }).join('') + '</select>' +
        '<button type="button" class="chk" data-check="' + (i + 1) + '" aria-label="Complete set ' + (i + 1) + '">' + (s.done ? '✓' : '') + '</button></div>';
    });
    h += '</div><div class="row" style="margin-top:1rem"><button type="button" class="btn sm" data-act="skip">Skip exercise</button><button type="button" class="btn sm" data-act="replace">Replace</button><button type="button" class="btn sm ghost" data-act="info">Form tips</button></div><div id="info" hidden class="stack small muted" style="margin-top:1rem"><p>' + esc(it.instructions) + '</p>' + (it.mistakes.length ? '<p><b>Common mistakes:</b> ' + it.mistakes.map(esc).join(' · ') + '</p>' : '') + (it.safety ? '<p><b>Safety:</b> ' + esc(it.safety) + '</p>' : '') + '</div><div id="swap"></div>';
    $('#current').innerHTML = h; nav();
    $('#prev').disabled = cur === 0; $('#next').textContent = cur === items.length - 1 ? 'Last exercise' : 'Next exercise →'; $('#next').disabled = cur === items.length - 1;
    var tb = $('#t-timed'); tb.hidden = !(it.timed && !isComplete(it)); tb.textContent = 'Start ' + it.duration + 's timer';
  }
  function save(it, n, payload) { payload.we = it.id; payload.set = n; return window.api('/api/workout/' + sid + '/set/', payload); }
  function advance() { if (isComplete(items[cur]) && cur < items.length - 1) { cur++; } render(); }
  root.addEventListener('click', function (e) {
    var t = e.target, it = items[cur];
    if (t.dataset.go !== undefined) { cur = +t.dataset.go; render(); return; }
    if (t.dataset.check) {
      var n = +t.dataset.check, row = t.closest('.set-row'), inp = row.querySelectorAll('input'), rpe = row.querySelector('select').value, st = it.sets_state[n - 1];
      var payload = { reps: inp[0].value, weight: inp[1].value, rpe: rpe, skipped: false };
      if (st.done) { st.done = false; render(); return; }
      t.disabled = true; save(it, n, payload).then(function () {
        st.done = true; st.reps = +payload.reps || 0; st.w = +payload.weight || 0; st.skipped = false; render();
        var last = isComplete(it); var restSec = it.warmup ? 15 : it.rest;
        if (!last || cur < items.length - 1) startTimer(restSec, 'Rest', function () { if (last) advance(); });
        if (last && cur === items.length - 1) FX && FX.toast('All exercises done - finish your workout!');
      }).catch(function (er) { alert(er.message); t.disabled = false; }); return;
    }
    if (t.dataset.act === 'info') { var i = $('#info'); i.hidden = !i.hidden; }
    if (t.dataset.act === 'skip') {
      if (!confirm('Skip this exercise?')) return; var ps = [];
      it.sets_state.forEach(function (s, i) { if (!s.done) { ps.push(save(it, i + 1, { reps: 0, weight: 0, skipped: true }).then(function () { s.done = true; s.skipped = true; })); } });
      Promise.all(ps).then(function () { stop(); T.left = 0; advance(); });
    }
    if (t.dataset.act === 'replace') {
      window.api('/api/workout/' + sid + '/replace/', { we: it.id, options: 1 }).then(function (r) {
        $('#swap').innerHTML = r.options.length ? '<p class="small muted" style="margin-top:1rem">Replace with:</p><div class="row">' + r.options.map(function (o) { return '<button type="button" class="btn sm" data-swap="' + o.id + '">' + esc(o.name) + ' <span class="muted">(' + esc(o.equipment) + ')</span></button>'; }).join('') + '</div>' : '<p class="muted small">No alternatives available for your equipment.</p>';
      });
    }
    if (t.dataset.swap) {
      window.api('/api/workout/' + sid + '/replace/', { we: it.id, exercise: +t.dataset.swap }).then(function (r) { it.name = r.name; it.instructions = r.instructions; it.weight = r.weight; it.note = r.note; it.muscle = r.muscle; it.sets_state.forEach(function (s) { s.done = false; }); render(); FX && FX.toast('Exercise replaced'); }).catch(function (er) { alert(er.message); });
    }
  });
  $('#prev').addEventListener('click', function () { if (cur > 0) { cur--; render(); } });
  $('#next').addEventListener('click', function () { if (cur < items.length - 1) { cur++; render(); } });
  $('#t-toggle').addEventListener('click', toggleTimer); $('#t-reset').addEventListener('click', resetTimer); $('#t-skip').addEventListener('click', skipTimer);
  $('#t-timed').addEventListener('click', function () { var it = items[cur]; startTimer(it.duration, it.name, function () { FX && FX.toast('Time! Log your set.'); }); });
  $('#finish').addEventListener('click', function () {
    var left = items.filter(function (i) { return !isComplete(i); }).length;
    if (left && !confirm(left + ' exercise(s) not finished. Finish the workout anyway?')) return;
    var b = this; b.disabled = true; b.textContent = 'Saving…';
    window.api('/api/workout/' + sid + '/finish/', {}).then(function (r) {
      var go = function () { location.href = r.redirect; };
      if (window.FX) FX.play(r.fx || [], go); else go();
    }).catch(function (er) { alert(er.message); b.disabled = false; b.textContent = 'Finish workout'; });
  });
  paintTimer(); render();
})();
