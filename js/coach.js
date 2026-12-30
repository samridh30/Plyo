// Move coach: opens from any library card. Plays the Blender-animated athlete
// with a phase timeline, live cues, slow motion, frame stepping and camera angles.
import { BY_SLUG, LEVELS } from './moves-data.js';

const $ = (id) => document.getElementById(id);
const dlg = $('coach');
const fig = $('coach-fig');
if (dlg && fig) init();

function init() {
  const playIcon = '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M8 5.5v13a1 1 0 0 0 1.5.86l10-6.5a1 1 0 0 0 0-1.72l-10-6.5A1 1 0 0 0 8 5.5Z" fill="currentColor"/></svg>';
  const pauseIcon = '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><rect x="6" y="5" width="4" height="14" rx="1" fill="currentColor"/><rect x="14" y="5" width="4" height="14" rx="1" fill="currentColor"/></svg>';
  const playBtn = $('coach-play'), segs = $('coach-segs'), head = $('coach-head'), timeline = $('coach-timeline');
  let move = null, phases = [], duration = 1, lastFocus = null;

  // ---------- open / close ----------
  document.querySelectorAll('.move[data-slug]').forEach((card) =>
    card.addEventListener('click', () => open(card.dataset.slug, card)));

  function open(slug, from) {
    move = BY_SLUG[slug];
    if (!move) return;
    lastFocus = from || document.activeElement;
    fill(move);
    fig.exercise = slug;
    setSpeed(0.5);                 // slow motion by default: first time, watch the shape
    fig.loop = true;
    fig.seek(0);
    fig.play();
    if (!dlg.open) dlg.showModal();
    history.replaceState(null, '', `#move=${slug}`);
  }
  function close() { dlg.close(); }
  $('coach-close').addEventListener('click', close);
  dlg.addEventListener('click', (e) => { if (e.target === dlg) close(); });   // backdrop
  dlg.addEventListener('close', () => {
    fig.pause();
    history.replaceState(null, '', location.pathname + location.search + '#library');
    lastFocus?.focus?.();
  });

  function fill(m) {
    $('coach-title').textContent = m.title;
    const lvl = $('coach-level');
    lvl.textContent = LEVELS[m.level].label;
    dlg.dataset.level = m.level;
    $('coach-why').textContent = m.why;
    $('coach-dose').textContent = m.dose;
    $('coach-rest').textContent = m.rest;
    $('coach-gear').textContent = m.equipment;
    $('coach-steps').replaceChildren(...m.steps.map((s) => el('li', s)));
    $('coach-mistakes').replaceChildren(...m.mistakes.map(([bad, fix]) => {
      const li = el('li');
      li.append(el('strong', bad), el('span', fix));
      return li;
    }));
    const nx = $('coach-nextmove');
    const next = m.next && BY_SLUG[m.next];
    nx.hidden = !next;
    if (next) {
      nx.textContent = `Next up: ${next.title} →`;
      nx.onclick = () => open(next.slug);
    }
  }
  function el(tag, text) { const e = document.createElement(tag); if (text) e.textContent = text; return e; }

  // ---------- timeline ----------
  fig.addEventListener('ready', ({ detail }) => {
    phases = detail.phases; duration = detail.duration;
    segs.replaceChildren(...phases.map((p, i) => {
      const end = i + 1 < phases.length ? phases[i + 1].at : duration;
      const b = document.createElement('button');
      b.type = 'button'; b.className = 'coach-seg';
      b.style.flex = `${end - p.at} 1 0`;
      b.title = p.cue;
      b.setAttribute('aria-label', `Jump to step ${i + 1}: ${p.cue}`);
      b.addEventListener('click', (e) => { e.stopPropagation(); fig.seek(p.at + 0.001); });
      return b;
    }));
  });

  fig.addEventListener('phasechange', ({ detail }) => {
    $('coach-step').textContent = detail.index + 1;
    const txt = $('coach-cue-text');
    txt.textContent = detail.cue;
    const cue = $('coach-cue');
    cue.classList.remove('flash'); void cue.offsetWidth; cue.classList.add('flash');
    [...segs.children].forEach((s, i) => s.classList.toggle('on', i === detail.index));
  });

  fig.addEventListener('progress', ({ detail }) => {
    const pct = (detail.t / detail.duration) * 100;
    head.style.left = `${pct}%`;
    timeline.setAttribute('aria-valuenow', Math.round(pct));
  });

  // scrub by dragging along the timeline
  let scrubbing = false, wasPaused = false;
  const scrubTo = (e) => {
    const r = timeline.getBoundingClientRect();
    fig.seek(Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)) * duration);
  };
  timeline.addEventListener('pointerdown', (e) => {
    if (e.target.closest('.coach-seg') && e.pointerType === 'mouse' && e.detail > 1) return;
    scrubbing = true; wasPaused = fig.paused; fig.pause(); timeline.setPointerCapture(e.pointerId); scrubTo(e);
  });
  timeline.addEventListener('pointermove', (e) => scrubbing && scrubTo(e));
  const endScrub = () => { if (scrubbing) { scrubbing = false; if (!wasPaused) fig.play(); } };
  timeline.addEventListener('pointerup', endScrub);
  timeline.addEventListener('pointercancel', endScrub);

  // ---------- controls ----------
  const syncPlay = () => {
    playBtn.innerHTML = fig.paused ? playIcon : pauseIcon;
    playBtn.setAttribute('aria-label', fig.paused ? 'Play' : 'Pause');
  };
  fig.addEventListener('playstate', syncPlay);
  syncPlay();
  playBtn.addEventListener('click', () => fig.toggle());
  $('coach-prev').addEventListener('click', () => fig.step(-1));
  $('coach-next').addEventListener('click', () => fig.step(1));

  const speedBtns = dlg.querySelectorAll('[data-speed]');
  function setSpeed(v) {
    fig.speed = v;
    speedBtns.forEach((b) => b.classList.toggle('on', +b.dataset.speed === v));
  }
  speedBtns.forEach((b) => b.addEventListener('click', () => setSpeed(+b.dataset.speed)));

  const viewBtns = dlg.querySelectorAll('[data-view]');
  viewBtns.forEach((b) => b.addEventListener('click', () => {
    fig.view = b.dataset.view;
    viewBtns.forEach((x) => x.classList.toggle('on', x === b));
  }));
  fig.addEventListener('ready', () => viewBtns.forEach((x) => x.classList.remove('on')));

  // keyboard: space play/pause, arrows step frames (shift: whole phases), 1-3 speed
  dlg.addEventListener('keydown', (e) => {
    if (e.target.closest('input, textarea')) return;
    if (e.key === ' ' && !e.target.closest('button')) { e.preventDefault(); fig.toggle(); }
    else if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
      e.preventDefault();
      const dir = e.key === 'ArrowRight' ? 1 : -1;
      if (e.shiftKey) {
        const t = fig.time;
        const target = dir > 0 ? phases.find((p) => p.at > t + 0.01) : [...phases].reverse().find((p) => p.at < t - 0.05);
        fig.pause(); fig.seek(target ? target.at + 0.001 : (dir > 0 ? duration : 0));
      } else fig.step(dir * 2);
    } else if (['1', '2', '3'].includes(e.key)) setSpeed([0.25, 0.5, 1][+e.key - 1]);
  });

  // deep link: index.html#move=box-jump
  const m = location.hash.match(/^#move=([\w-]+)/);
  if (m && BY_SLUG[m[1]]) customElements.whenDefined('plyo-figure').then(() => open(m[1]));
}
