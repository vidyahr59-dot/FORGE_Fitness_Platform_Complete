/* FORGE animation system. Native JS/CSS first; GSAP/ScrollTrigger/Lenis are optional enhancements. */
(function () {
  'use strict';
  var reduce = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
  var lowPower = (navigator.hardwareConcurrency && navigator.hardwareConcurrency <= 2) || (navigator.deviceMemory && navigator.deviceMemory <= 2) || (navigator.connection && navigator.connection.saveData);
  if (lowPower) document.documentElement.classList.add('low-power');
  var FX = window.FX = { reduce: reduce, lowPower: !!lowPower };
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var ease = function (t) { return 1 - Math.pow(1 - t, 4); };

  /* count-up numbers: <span data-count="1234" data-decimals="0"> */
  FX.countUp = function (el) {
    var end = parseFloat(el.dataset.count), dec = parseInt(el.dataset.decimals || 0, 10);
    var suffix = el.dataset.suffix || '', fmt = function (v) { return v.toLocaleString(undefined, { minimumFractionDigits: dec, maximumFractionDigits: dec }) + suffix; };
    if (reduce || isNaN(end)) { el.textContent = fmt(isNaN(end) ? 0 : end); return; }
    var t0 = null, dur = 1400;
    (function step(ts) { if (!t0) t0 = ts; var p = Math.min((ts - t0) / dur, 1); el.textContent = fmt(end * ease(p)); if (p < 1) requestAnimationFrame(step); })(performance.now());
  };
  /* progress rings: <div class="ring" data-pct="64" data-color="..."> */
  FX.ring = function (el) {
    var pct = Math.max(0, Math.min(100, parseFloat(el.dataset.pct || 0)));
    var fg = el.querySelector('.fg'); if (!fg) return;
    if (el.dataset.color) el.style.setProperty('--c', el.dataset.color);
    requestAnimationFrame(function () { fg.style.strokeDashoffset = 314 - 314 * pct / 100; });
  };
  FX.bar = function (el) { el.style.width = Math.min(100, parseFloat(el.dataset.w || 0)) + '%'; };
  FX.splitText = function (el) {
    if (el.dataset.split) return; el.dataset.split = 1;
    var words = el.textContent.trim().split(/\s+/); el.setAttribute('aria-label', el.textContent.trim()); el.innerHTML = '';
    words.forEach(function (w, i) { var s = document.createElement('span'); s.className = 'w'; s.setAttribute('aria-hidden', 'true'); s.innerHTML = '<span style="--i:' + i + '">' + w + '</span>'; el.appendChild(s); el.appendChild(document.createTextNode(' ')); });
    el.classList.add('split');
  };
  /* one IntersectionObserver drives reveals, counters, rings and bars */
  FX.observe = function (root) {
    root = root || document;
    $$('[data-split-text]', root).forEach(FX.splitText);
    var items = $$('[data-reveal],[data-count],.ring[data-pct],.bar>i[data-w],.split', root);
    if (!('IntersectionObserver' in window) || reduce) {
      items.forEach(function (el) { el.classList.add('in'); if (el.dataset.count) FX.countUp(el); if (el.classList.contains('ring')) FX.ring(el); if (el.dataset.w) FX.bar(el); });
      return;
    }
    var io = new IntersectionObserver(function (es) {
      es.forEach(function (e) {
        if (!e.isIntersecting) return; var el = e.target; io.unobserve(el); el.classList.add('in');
        if (el.dataset.count) FX.countUp(el); if (el.classList.contains('ring')) FX.ring(el); if (el.dataset.w) FX.bar(el);
      });
    }, { threshold: 0.15, rootMargin: '0px 0px -5% 0px' });
    items.forEach(function (el) { io.observe(el); });
  };
  /* magnetic buttons */
  FX.magnetic = function () {
    if (reduce || lowPower || !window.matchMedia('(hover:hover)').matches) return;
    $$('.btn.primary,[data-magnetic]').forEach(function (b) {
      b.addEventListener('mousemove', function (e) { var r = b.getBoundingClientRect(); b.style.setProperty('--bx', ((e.clientX - r.left - r.width / 2) * .22) + 'px'); b.style.setProperty('--by', ((e.clientY - r.top - r.height / 2) * .3) + 'px'); });
      b.addEventListener('mouseleave', function () { b.style.setProperty('--bx', '0px'); b.style.setProperty('--by', '0px'); });
    });
  };
  /* mouse-driven depth layers: <div data-depth="0.04"> inside .hero */
  FX.depth = function (scope) {
    if (reduce || lowPower || !scope) return;
    var layers = $$('[data-depth]', scope), tx = 0, ty = 0, cx = 0, cy = 0, raf = null;
    scope.addEventListener('mousemove', function (e) { tx = e.clientX / innerWidth - .5; ty = e.clientY / innerHeight - .5; if (!raf) raf = requestAnimationFrame(loop); });
    function loop() { cx += (tx - cx) * .08; cy += (ty - cy) * .08; layers.forEach(function (l) { var d = parseFloat(l.dataset.depth); l.style.transform = 'translate3d(' + (-cx * d * 400) + 'px,' + (-cy * d * 400) + 'px,0)'; }); raf = (Math.abs(tx - cx) > .001 || Math.abs(ty - cy) > .001) ? requestAnimationFrame(loop) : null; }
    window.addEventListener('scroll', function () { var y = scrollY * .15; if (y < innerHeight) scope.style.setProperty('--sy', y + 'px'); }, { passive: true });
  };
  FX.tilt = function () {
    if (reduce || lowPower || !window.matchMedia('(hover:hover)').matches) return;
    $$('[data-tilt]').forEach(function (c) {
      c.addEventListener('mousemove', function (e) { var r = c.getBoundingClientRect(), x = (e.clientX - r.left) / r.width - .5, y = (e.clientY - r.top) / r.height - .5; c.style.transform = 'perspective(800px) rotateY(' + x * 8 + 'deg) rotateX(' + -y * 8 + 'deg) translateY(-4px)'; });
      c.addEventListener('mouseleave', function () { c.style.transform = ''; });
    });
  };
  /* scroll-driven story: .story with [data-stage] articles; sets --p and active stage */
  FX.story = function () {
    var s = $('.story'); if (!s) return;
    var arts = $$('.story-text article', s), dots = $$('.story-dots i', s), chips = $$('.chip', s), fg = $('.ring .fg', s), val = $('#story-val', s), lab = $('#story-lab', s), cur = -1, ticking = false;
    var pct = [8, 22, 38, 56, 72, 88, 100], vals = ['YOU', 'GOAL', 'PLAN', 'LIVE', 'DATA', '+1', '100%'], labs = ['KNOW YOURSELF', 'FIND YOUR GOAL', 'BUILD YOUR PLAN', 'TAKE ACTION', 'TRACK', 'ADAPT', 'TRANSFORM'];
    function update() {
      ticking = false; var r = s.getBoundingClientRect(), total = r.height - innerHeight, p = Math.max(0, Math.min(1, -r.top / total));
      var idx = Math.min(arts.length - 1, Math.floor(p * arts.length));
      s.style.setProperty('--p', p.toFixed(3));
      if (fg) fg.style.strokeDashoffset = 314 - 314 * (pct[idx] / 100) * (reduce ? 1 : (.6 + .4 * ((p * arts.length) % 1)));
      if (idx === cur) return; cur = idx;
      arts.forEach(function (a, i) { a.classList.toggle('on', i === idx); }); dots.forEach(function (d, i) { d.classList.toggle('on', i === idx); });
      chips.forEach(function (c) { c.classList.toggle('on', parseInt(c.dataset.stage, 10) === idx); });
      if (val) val.textContent = vals[idx]; if (lab) lab.textContent = labs[idx];
    }
    window.addEventListener('scroll', function () { if (!ticking) { ticking = true; requestAnimationFrame(update); } }, { passive: true }); update();
  };
  FX.timeline = function () {
    var j = $('.journey'); if (!j) return;
    function u() { var r = j.getBoundingClientRect(); j.style.setProperty('--tl', Math.max(0, Math.min(1, (innerHeight * .85 - r.top) / (r.height + 200)))); }
    window.addEventListener('scroll', function () { requestAnimationFrame(u); }, { passive: true }); u();
  };
  /* page transitions: quick fade between internal navigations */
  FX.pageTransitions = function () {
    if (reduce) return; document.body.classList.add('loaded');
    document.addEventListener('click', function (e) {
      var a = e.target.closest && e.target.closest('a[href]'); if (!a || a.target || e.metaKey || e.ctrlKey || a.origin !== location.origin || a.hash && a.pathname === location.pathname || a.hasAttribute('download')) return;
      document.body.style.transition = 'opacity .18s'; document.body.style.opacity = .0; setTimeout(function () { document.body.style.opacity = ''; }, 1200);
    });
    window.addEventListener('pageshow', function () { document.body.style.opacity = ''; });
  };
  /* ===== celebrations ===== */
  var layer; function getLayer() { if (!layer) { layer = document.createElement('div'); layer.id = 'fx-layer'; document.body.appendChild(layer); } return layer; }
  FX.confetti = function (n) {
    if (reduce) return; var c = document.createElement('canvas'), ctx = c.getContext('2d'); c.style.cssText = 'position:fixed;inset:0;pointer-events:none;z-index:230'; c.width = innerWidth; c.height = innerHeight; document.body.appendChild(c);
    var cols = ['#c6ff3d', '#35d6ff', '#ff7a3d', '#ffffff', '#ff3d81'], ps = []; n = lowPower ? Math.min(n || 90, 40) : (n || 140);
    for (var i = 0; i < n; i++) ps.push({ x: innerWidth / 2, y: innerHeight * .4, vx: (Math.random() - .5) * 16, vy: -Math.random() * 15 - 4, s: Math.random() * 7 + 4, c: cols[i % 5], r: Math.random() * 6, vr: (Math.random() - .5) * .4 });
    var t = 0; (function f() { t++; ctx.clearRect(0, 0, c.width, c.height); ps.forEach(function (p) { p.vy += .35; p.x += p.vx; p.y += p.vy; p.r += p.vr; ctx.save(); ctx.translate(p.x, p.y); ctx.rotate(p.r); ctx.fillStyle = p.c; ctx.fillRect(-p.s / 2, -p.s / 4, p.s, p.s / 2); ctx.restore(); }); if (t < 130) requestAnimationFrame(f); else c.remove(); })();
  };
  FX.toast = function (text) { var el = document.createElement('div'); el.className = 'xp-toast'; el.textContent = text; el.setAttribute('role', 'status'); document.body.appendChild(el); setTimeout(function () { el.remove(); }, 2300); };
  FX.modal = function (opts) {
    var b = document.createElement('div'); b.className = 'modal-back'; b.setAttribute('role', 'dialog'); b.setAttribute('aria-modal', 'true');
    b.innerHTML = '<div class="modal"><span class="emoji">' + opts.emoji + '</span><p class="small muted" style="letter-spacing:.2em;text-transform:uppercase">' + (opts.kicker || '') + '</p><h2>' + opts.title + '</h2><p class="muted">' + (opts.text || '') + '</p><button class="btn primary" type="button">Continue</button></div>';
    document.body.appendChild(b); requestAnimationFrame(function () { b.classList.add('in'); }); var btn = b.querySelector('button'); btn.focus();
    function close() { b.classList.remove('in'); setTimeout(function () { b.remove(); if (opts.done) opts.done(); }, 350); } btn.addEventListener('click', close); b.addEventListener('keydown', function (e) { if (e.key === 'Escape') close(); });
    if (opts.confetti) FX.confetti();
  };
  /* play a queue of server events (xp, badge, levelup, pr, streak, workout, milestone) */
  FX.play = function (events, cb) {
    events = (events || []).slice(); (function next() {
      var e = events.shift(); if (!e) { if (cb) cb(); return; }
      switch (e.type) {
        case 'xp': FX.toast('+' + e.amount + ' XP · ' + e.reason); setTimeout(next, 500); break;
        case 'badge': FX.modal({ emoji: e.icon, kicker: 'Achievement unlocked', title: e.name, text: e.desc, confetti: true, done: next }); break;
        case 'levelup': FX.modal({ emoji: '⚡', kicker: 'Level up', title: 'Level ' + e.level, text: 'Your consistency is paying off. New level reached!', confetti: true, done: next }); break;
        case 'pr': FX.modal({ emoji: '🏆', kicker: 'New personal record', title: e.exercise, text: e.value + ' - your strongest yet.', confetti: true, done: next }); break;
        case 'streak': FX.modal({ emoji: '🔥', kicker: 'Streak', title: e.days + ' workouts in a row', text: 'Rest when you need to - recovery protects your streak.', done: next }); break;
        case 'milestone': FX.modal({ emoji: '⛰️', kicker: 'Milestone reached', title: e.title, text: 'You are moving toward your goal at a healthy pace.', confetti: true, done: next }); break;
        case 'workout': FX.modal({ emoji: '✅', kicker: 'Workout complete', title: e.minutes + ' min · ' + e.sets + ' sets', text: '≈' + e.calories + ' kcal (estimate) · ' + e.volume + ' kg total volume', confetti: true, done: next }); break;
        default: next();
      }
    })();
  };
  /* optional library enhancements (never required) */
  FX.enhance = function () {
    try {
      if (window.Lenis && !reduce && !lowPower && $('.land')) { var l = new Lenis({ lerp: .09 }); (function raf(t) { l.raf(t); requestAnimationFrame(raf); })(0); }
      if (window.gsap && !reduce && $('.hero')) { gsap.from('.hero .lead,.hero .cta-row,.hero .stats', { y: 30, opacity: 0, duration: 1, stagger: .15, delay: .5, ease: 'power3.out' }); gsap.from('.float-card', { scale: .6, opacity: 0, duration: 1.2, stagger: .2, delay: 1, ease: 'back.out(1.7)' }); }
    } catch (e) { /* libraries failed - native effects already active */ }
  };
  FX.init = function () {
    document.documentElement.classList.remove('no-js'); FX.observe(); FX.magnetic(); FX.tilt(); FX.depth($('.hero')); FX.story(); FX.timeline(); FX.pageTransitions();
    var q = $('#fx-data'); if (q) { try { FX.play(JSON.parse(q.textContent)); } catch (e) {} }
    window.addEventListener('load', FX.enhance);
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', FX.init); else FX.init();
})();
