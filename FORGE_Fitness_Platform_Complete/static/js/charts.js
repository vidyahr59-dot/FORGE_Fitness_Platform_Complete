/* Dependency-free animated canvas charts (line / bar) with targets, tooltips and range tabs. */
(function () {
  'use strict';
  var reduce = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
  function css(n) { return getComputedStyle(document.documentElement).getPropertyValue(n).trim() || '#c6ff3d'; }
  function draw(canvas, data, kind, progress, hover) {
    var dpr = window.devicePixelRatio || 1, w = canvas.clientWidth, h = canvas.clientHeight; if (canvas.width !== w * dpr) { canvas.width = w * dpr; canvas.height = h * dpr; }
    var c = canvas.getContext('2d'); c.setTransform(dpr, 0, 0, dpr, 0, 0); c.clearRect(0, 0, w, h);
    var vals = data.values, pad = { l: 42, r: 12, t: 14, b: 28 }; c.font = '11px sans-serif'; c.fillStyle = css('--muted'); c.strokeStyle = css('--line');
    if (!vals.length) { c.textAlign = 'center'; c.fillText('No data yet - log some entries to see this chart.', w / 2, h / 2); return; }
    var all = vals.concat(data.target ? [data.target] : []), min = Math.min.apply(null, all), max = Math.max.apply(null, all); if (kind === 'bar') min = Math.min(0, min); if (min === max) { min -= 1; max += 1; } var span = max - min; min -= span * .08; max += span * .08;
    var X = function (i) { return pad.l + (vals.length === 1 ? (w - pad.l - pad.r) / 2 : i * (w - pad.l - pad.r) / (vals.length - 1)); }, Y = function (v) { return pad.t + (1 - (v - min) / (max - min)) * (h - pad.t - pad.b); };
    c.textAlign = 'right'; for (var g = 0; g <= 4; g++) { var gv = min + (max - min) * g / 4, gy = Y(gv); c.beginPath(); c.moveTo(pad.l, gy); c.lineTo(w - pad.r, gy); c.globalAlpha = .6; c.stroke(); c.globalAlpha = 1; c.fillText(Math.round(gv * 10) / 10, pad.l - 6, gy + 4); }
    c.textAlign = 'center'; var stepL = Math.ceil(vals.length / 6); data.labels.forEach(function (l, i) { if (i % stepL === 0) c.fillText(l, X(i), h - 8); });
    if (data.target) { var ty = Y(data.target); c.setLineDash([5, 5]); c.strokeStyle = css('--warm'); c.beginPath(); c.moveTo(pad.l, ty); c.lineTo(w - pad.r, ty); c.stroke(); c.setLineDash([]); c.fillStyle = css('--warm'); c.textAlign = 'left'; c.fillText('target', pad.l + 4, ty - 4); }
    var acc = css('--accent'), a2 = css('--accent2');
    if (kind === 'bar') {
      var bw = Math.max(4, Math.min(34, (w - pad.l - pad.r) / vals.length * .6)); vals.forEach(function (v, i) { var y0 = Y(Math.max(min, 0)), y = y0 + (Y(v) - y0) * progress, gr = c.createLinearGradient(0, y, 0, y0); gr.addColorStop(0, acc); gr.addColorStop(1, a2); c.fillStyle = gr; c.beginPath(); (c.roundRect ? c.roundRect(X(i) - bw / 2, Math.min(y, y0), bw, Math.abs(y0 - y), 5) : c.rect(X(i) - bw / 2, Math.min(y, y0), bw, Math.abs(y0 - y))); c.fill(); });
    } else {
      var n = Math.max(1, Math.floor((vals.length - 1) * progress)); var gr2 = c.createLinearGradient(0, pad.t, 0, h - pad.b); gr2.addColorStop(0, 'rgba(198,255,61,.28)'); gr2.addColorStop(1, 'rgba(198,255,61,0)');
      c.beginPath(); vals.forEach(function (v, i) { if (i > n) return; i ? c.lineTo(X(i), Y(v)) : c.moveTo(X(i), Y(v)); }); c.strokeStyle = acc; c.lineWidth = 2.5; c.lineJoin = 'round'; c.stroke();
      if (vals.length > 1) { c.lineTo(X(Math.min(n, vals.length - 1)), h - pad.b); c.lineTo(X(0), h - pad.b); c.closePath(); c.fillStyle = gr2; c.fill(); }
      c.fillStyle = acc; vals.forEach(function (v, i) { if (i <= n) { c.beginPath(); c.arc(X(i), Y(v), vals.length > 40 ? 1.5 : 3.5, 0, 7); c.fill(); } });
    }
    if (hover != null && hover >= 0) { c.fillStyle = css('--text'); c.beginPath(); c.arc(X(hover), Y(vals[hover]), 5, 0, 7); c.fill(); var txt = data.labels[hover] + ': ' + vals[hover] + ' ' + data.unit, tw = c.measureText(txt).width + 16, tx = Math.min(Math.max(X(hover) - tw / 2, 4), w - tw - 4); c.fillStyle = css('--bg2'); c.strokeStyle = css('--accent'); c.fillRect(tx, 4, tw, 22); c.strokeRect(tx, 4, tw, 22); c.fillStyle = css('--text'); c.textAlign = 'left'; c.fillText(txt, tx + 8, 19); }
    canvas._geom = { X: X, n: vals.length };
  }
  function render(canvas, data, kind) {
    var t0 = null, hover = null; function frame(ts) { if (!t0) t0 = ts; var p = reduce ? 1 : Math.min((ts - t0) / 900, 1); draw(canvas, data, kind, 1 - Math.pow(1 - p, 3), hover); if (p < 1) requestAnimationFrame(frame); } requestAnimationFrame(frame);
    canvas.onmousemove = canvas.ontouchmove = function (e) { if (!canvas._geom) return; var r = canvas.getBoundingClientRect(), x = (e.touches ? e.touches[0].clientX : e.clientX) - r.left, best = 0, bd = 1e9; for (var i = 0; i < canvas._geom.n; i++) { var d = Math.abs(canvas._geom.X(i) - x); if (d < bd) { bd = d; best = i; } } hover = best; draw(canvas, data, kind, 1, hover); };
    canvas.onmouseleave = function () { hover = null; draw(canvas, data, kind, 1, null); };
  }
  window.ForgeChart = {
    load: function (canvas, metric, range) {
      var box = canvas.parentNode; box.classList.add('skeleton');
      fetch('/api/chart/' + metric + '/?range=' + range, { credentials: 'same-origin' }).then(function (r) { return r.json(); }).then(function (d) { box.classList.remove('skeleton'); render(canvas, d, (metric === 'frequency' || metric === 'steps' || metric === 'water' || metric === 'calories' || metric === 'protein') ? 'bar' : 'line'); }).catch(function () { box.classList.remove('skeleton'); });
    }
  };
  var tabs = document.getElementById('chart-tabs'); if (tabs) {
    var canvas = document.getElementById('chart-canvas'), state = { m: tabs.dataset.first, r: '30' };
    function go() { document.getElementById('chart-title').textContent = document.querySelector('[data-m="' + state.m + '"]').textContent; ForgeChart.load(canvas, state.m, state.r); }
    tabs.addEventListener('click', function (e) { var b = e.target.closest('button[data-m]'); if (!b) return; state.m = b.dataset.m; tabs.querySelectorAll('button').forEach(function (x) { x.classList.toggle('on', x === b); }); go(); });
    document.getElementById('range-tabs').addEventListener('click', function (e) { var b = e.target.closest('button[data-r]'); if (!b) return; state.r = b.dataset.r; this.querySelectorAll('button').forEach(function (x) { x.classList.toggle('on', x === b); }); go(); });
    window.addEventListener('resize', function () { go(); }); go();
  }
  document.querySelectorAll('canvas[data-chart]').forEach(function (cv) { ForgeChart.load(cv, cv.dataset.chart, cv.dataset.range || '30'); });
})();
