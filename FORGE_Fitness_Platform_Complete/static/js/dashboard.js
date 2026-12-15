(function () {
  'use strict';
  function setRing(id, pct, text) { var r = document.getElementById(id); if (!r) return; r.dataset.pct = pct; r.querySelector('.fg').style.strokeDashoffset = 314 - 314 * Math.min(100, pct) / 100; if (text !== undefined) r.querySelector('.val').firstChild.textContent = text; }
  document.querySelectorAll('[data-track]').forEach(function (b) {
    b.addEventListener('click', function () {
      var kind = b.dataset.track, value = b.dataset.value;
      if (value === 'prompt') { value = prompt(b.dataset.prompt || 'Enter value'); if (value === null || value === '') return; }
      b.disabled = true;
      window.api('/api/track/', { kind: kind, value: value, mode: b.dataset.mode }).then(function (r) {
        var t = window.TARGETS || {};
        if (kind === 'water') { setRing('ring-water', 100 * r.water / t.water, r.water + ''); }
        if (kind === 'steps') { setRing('ring-steps', 100 * r.steps / t.steps, r.steps.toLocaleString()); }
        if (kind === 'sleep') { var s = document.getElementById('sleep-val'); if (s) s.textContent = r.sleep + ' h'; }
        if (kind === 'weight') { var w = document.getElementById('weight-val'); if (w) w.textContent = value + ' kg'; }
        if (window.FX) FX.play(r.fx);
      }).catch(function (e) { alert(e.message); }).then(function () { b.disabled = false; });
    });
  });
})();
