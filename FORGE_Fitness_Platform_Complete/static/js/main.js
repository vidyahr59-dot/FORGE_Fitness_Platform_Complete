(function () {
  'use strict';
  var $ = function (s, r) { return (r || document).querySelector(s); }, $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  function cookie(n) { var m = document.cookie.match('(^|;)\\s*' + n + '=([^;]+)'); return m ? decodeURIComponent(m[2]) : ''; }
  window.csrf = function () { var el = $('input[name=csrfmiddlewaretoken]'); return (el && el.value) || cookie('csrftoken'); };
  window.api = function (url, data, method) {
    return fetch(url, { method: method || 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': window.csrf() }, body: data ? JSON.stringify(data) : undefined })
      .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || 'Request failed'); return j; }); });
  };
  // theme
  var saved = null; try { saved = localStorage.getItem('theme'); } catch (e) {}
  if (saved) document.documentElement.setAttribute('data-theme', saved);
  var tb = $('#theme-toggle'); if (tb) tb.addEventListener('click', function () { var n = document.documentElement.getAttribute('data-theme') === 'light' ? 'dark' : 'light'; document.documentElement.setAttribute('data-theme', n); try { localStorage.setItem('theme', n); } catch (e) {} });
  // range inputs show live value
  $$('input[type=range]').forEach(function (r) { var o = document.createElement('div'); o.className = 'range-out'; r.parentNode.insertBefore(o, r); var u = r.name.indexOf('minutes') > -1 ? ' min' : r.name.indexOf('sleep') > -1 ? ' h' : r.name.indexOf('days') > -1 ? ' days/week' : ''; function s() { o.textContent = r.value + u; } r.addEventListener('input', s); s(); });
  // submit micro-interaction (prevents double submit)
  $$('form').forEach(function (f) { f.addEventListener('submit', function () { var b = f.querySelector('button[type=submit],button:not([type])'); if (b && !f.dataset.keep) { setTimeout(function () { b.disabled = true; b.textContent = 'Working…'; }, 0); } }); });
  // confirm dialogs
  $$('[data-confirm]').forEach(function (b) { b.addEventListener('click', function (e) { if (!confirm(b.dataset.confirm)) e.preventDefault(); }); });
  // auto-dismiss messages
  setTimeout(function () { $$('.msg').forEach(function (m) { m.style.transition = 'opacity .6s'; m.style.opacity = 0; setTimeout(function () { m.remove(); }, 700); }); }, 6000);
  // ===== local reminders via the free browser Notification API =====
  var rb = $('#enable-reminders');
  function schedule() {
    if (!('Notification' in window) || Notification.permission !== 'granted') return;
    fetch('/api/reminders/', { credentials: 'same-origin' }).then(function (r) { return r.json(); }).then(function (d) {
      var fired = {}; try { fired = JSON.parse(sessionStorage.getItem('fired') || '{}'); } catch (e) {}
      function tick() {
        var n = new Date(), hm = ('0' + n.getHours()).slice(-2) + ':' + ('0' + n.getMinutes()).slice(-2), key = n.toDateString();
        d.reminders.forEach(function (r) {
          if (r.time !== hm) return; if (r.weekday !== undefined && ((n.getDay() + 6) % 7) !== r.weekday) return;
          var k = key + r.id; if (fired[k]) return; fired[k] = 1; try { sessionStorage.setItem('fired', JSON.stringify(fired)); } catch (e) {}
          new Notification(r.title, { body: r.body });
        });
      } tick(); setInterval(tick, 30000);
    }).catch(function () {});
  }
  if (rb) rb.addEventListener('click', function () { if (!('Notification' in window)) { alert('This browser does not support notifications.'); return; } Notification.requestPermission().then(function (p) { rb.textContent = p === 'granted' ? 'Reminders enabled ✓' : 'Notifications blocked in browser settings'; schedule(); }); });
  if (document.body.dataset.auth === '1') schedule();
})();
