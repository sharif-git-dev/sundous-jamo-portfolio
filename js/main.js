import * as THREE from 'three';
import gsap from 'gsap';
import Lenis from 'lenis';
import { SITE } from './config.js';
import { Theatre } from './world/theatre.js';
import { OPENING } from './world/opening.js';
import { renderPosterCanvases, FILMS } from './world/posters.js';
import { SCREEN, POSTERS_Z, posterY, floorY } from './world/layout.js';
import { clamp, lerp, damp, smootherstep, invLerp } from './world/util.js';
import { motion, setupMotionSwitch, askAboutMotion } from './motion.js';
import { CameraPath, Follower, key } from './path.js';

window.__booted = true;

const html = document.documentElement;
const coarse = matchMedia('(pointer: coarse)').matches;
const mobile = coarse || window.innerWidth < 860;
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

/* ------------------------------------------------------------------
   Page bits that do not need the 3D room
   ------------------------------------------------------------------ */

function setupStatic() {
  setupMotionSwitch();
  $$('[data-year]').forEach((el) => { el.textContent = String(new Date().getFullYear()); });

  $$('[data-email]').forEach((a) => {
    a.href = `mailto:${SITE.email}`;
    a.textContent = SITE.email;
  });

  const status = $('.contact-status');
  $$('[data-copy]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      let ok = false;
      try {
        await navigator.clipboard.writeText(SITE.email);
        ok = true;
      } catch (e) {
        const ta = document.createElement('textarea');
        ta.value = SITE.email;
        ta.setAttribute('readonly', '');
        ta.style.position = 'fixed';
        ta.style.opacity = '0';
        document.body.appendChild(ta);
        ta.select();
        try { ok = document.execCommand('copy'); } catch (err) { ok = false; }
        ta.remove();
      }
      status.textContent = ok ? 'Address copied' : `Copy failed. The address is ${SITE.email}`;
      btn.textContent = ok ? 'Copied' : 'Copy address';
      clearTimeout(btn._t);
      btn._t = setTimeout(() => { btn.textContent = 'Copy address'; status.textContent = ''; }, 3200);
    });
  });

  if (SITE.portrait) {
    const fig = $('[data-portrait]');
    const img = new Image();
    img.alt = 'Portrait of Sundous Jamo';
    img.decoding = 'async';
    img.onload = () => fig.classList.add('has-photo');
    img.src = SITE.portrait;
    $('.portrait-frame', fig).appendChild(img);
  }

  // stagger index for the reveal of each block
  $$('[data-reveal]').forEach((el) => {
    [...el.children].forEach((c, i) => c.style.setProperty('--i', i));
  });
}

/** From now on each block fades in when it is scrolled to. */
function watchReveals() {
  const io = new IntersectionObserver((entries) => {
    entries.forEach((e) => {
      if (e.isIntersecting) {
        e.target.classList.add('is-in');
        io.unobserve(e.target);
      }
    });
  }, { threshold: 0.18, rootMargin: '0px 0px -8% 0px' });
  $$('[data-reveal]').forEach((el) => io.observe(el));
}

function setPosterImages(canvases) {
  $$('.film').forEach((li) => {
    const i = Number(li.dataset.film);
    const img = $('.film-art', li);
    if (img && canvases[i]) {
      img.loading = 'eager';
      img.src = canvases[i].toDataURL('image/jpeg', 0.86);
      img.alt = `Title card for ${FILMS[i].title}`;
    }
  });
}

function fallback(reason) {
  if (reason) console.warn('[site] 3D room unavailable:', reason);
  html.classList.remove('is-intro', 'is-loading');
  html.classList.add('no-webgl', 'is-ready', 'ui-on');
  const slate = window.__slate;
  if (slate && slate.video) { slate.video.removeAttribute('src'); slate.video.load(); }
  try { setPosterImages(renderPosterCanvases()); } catch (e) { /* canvas unavailable */ }
  $$('[data-reveal]').forEach((el) => el.classList.add('is-in'));
  buildScrubber(null);
  // without the room there is no frame loop, so the chapter bar follows scroll directly
  const fill = $('.scrub-track');
  const label = $('.scrub-label');
  const chapters = $$('main > .scene');
  const onScroll = () => {
    const max = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
    const p = clamp(window.scrollY / max);
    fill.style.setProperty('--p', p.toFixed(4));
    scrubTicks.forEach((t) => t.el.classList.toggle('is-passed', p >= t.at - 0.001));
    const mid = window.scrollY + window.innerHeight * 0.5;
    let name = chapters[0].dataset.chapter;
    chapters.forEach((el) => { if (el.getBoundingClientRect().top + window.scrollY <= mid) name = el.dataset.chapter; });
    label.textContent = name;
  };
  window.addEventListener('scroll', onScroll, { passive: true });
  window.addEventListener('resize', () => { layoutScrubber(); onScroll(); });
  onScroll();
}

/* ------------------------------------------------------------------
   Chapter scrubber
   ------------------------------------------------------------------ */

let scrubTicks = [];
function buildScrubber(scrollToFn) {
  const track = $('.scrub-track');
  const chapters = $$('[data-chapter]');
  scrubTicks.forEach((t) => t.el.remove());
  scrubTicks = chapters.map((sec) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'scrub-tick';
    b.setAttribute('aria-label', `Go to ${sec.dataset.chapter}`);
    b.innerHTML = `<span>${sec.dataset.chapter}</span>`;
    b.addEventListener('click', () => {
      if (scrollToFn) scrollToFn(sec);
      else sec.scrollIntoView({ behavior: motion.reduced ? 'auto' : 'smooth' });
    });
    track.appendChild(b);
    return { el: b, sec, at: 0 };
  });
  layoutScrubber();
}
function layoutScrubber() {
  const max = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
  scrubTicks.forEach((t) => {
    const top = t.sec.getBoundingClientRect().top + window.scrollY;
    t.at = clamp(top / max);
    t.el.style.left = `${t.at * 100}%`;
    t.el.classList.toggle('is-end', t.at > 0.82);
    t.el.classList.toggle('is-start', t.at < 0.1);
  });
}

/* ------------------------------------------------------------------
   Boot
   ------------------------------------------------------------------ */

async function boot() {
  setupStatic();
  // The scripts took so long that the plain page is showing already (see index.html).
  // On a line this slow it stays: the room would be minutes away.
  if (html.classList.contains('no-webgl')) return fallback();

  // posters, title cards and credits are drawn with the site's own fonts
  await Promise.race([
    Promise.all([document.fonts.load('400 100px "Gloock"'), document.fonts.load('700 40px "Hanken Grotesk"')]),
    wait(3000),
  ]);

  let theatre;
  try {
    theatre = new Theatre($('#stage'), { mobile, reel: SITE.reel });
  } catch (e) {
    return fallback(e);
  }

  // The slate is seen first, so it comes first: on a slow line the film and the room
  // wait for it. What can be prepared without any files is done in the meantime.
  const loader = $('.loader');
  const got = { slate: 0, room: 0 };
  const progress = (part) => (p) => { got[part] = p; loader.style.setProperty('--p', (got.slate * 0.5 + got.room * 0.5).toFixed(3)); };
  setTimeout(() => { if (html.classList.contains('is-intro') && !html.classList.contains('has-slate')) html.classList.add('is-loading'); }, 700);
  const work = turns();
  const entry = entryTarget();
  const slate = theatre.prepareOpening({ wanted: !entry, onProgress: progress('slate') });
  const warm = Promise.all([theatre.warm(), rehearse()]);
  const room = theatre.opening.lineFree.then(() => {
    theatre.reel.load();
    return theatre.fetchRoom(progress('room'));
  }).then(async (data) => { await warm; return theatre.build(data, work.next); });
  room.catch(() => {});

  if (motion.needsAnswer) await Promise.race([warm, wait(2500)]);
  await askAboutMotion();
  run(theatre, { slate, warm, room, work, entry });
}

const frames = (n) => new Promise((ok) => { const step = () => (n-- > 0 ? requestAnimationFrame(step) : ok()); step(); });

const wordsEl = $('.screen-ui');
/** Lays the words of the cinema screen over a part of the window: always the same
    layout, scaled as a whole, so they move with the picture. */
function fitWords(x, y, w, h) {
  const unit = window.innerWidth < window.innerHeight ? 420 : 1000;
  wordsEl.style.width = `${unit}px`;
  wordsEl.style.height = `${((unit * h) / w).toFixed(2)}px`;
  wordsEl.style.transform = `translate(${x.toFixed(2)}px, ${y.toFixed(2)}px) scale(${(w / unit).toFixed(5)})`;
}

/** Paints the page's words and lines once behind the black (see the style sheet). */
async function rehearse() {
  fitWords(0, 0, window.innerWidth, window.innerHeight);
  html.classList.add('is-rehearsal', 'is-half');
  await frames(3);
  html.classList.remove('is-half');
  await frames(3);
  html.classList.remove('is-rehearsal');
  await frames(1);
  watchReveals();
}

/** The section named in the address, if there is one. */
function entryTarget() {
  try { return location.hash.length > 1 ? document.querySelector(location.hash) : null; } catch (e) { return null; }
}

/** Heavy steps take turns, and wait while something is moving, so they never make it stutter. */
function turns() {
  const queue = [];
  let held = false;
  return {
    next: () => new Promise((go) => { if (held) queue.push(go); else setTimeout(go, 0); }),
    hold() { held = true; },
    release() { held = false; queue.splice(0).forEach((go) => go()); },
  };
}

/* ------------------------------------------------------------------
   The screening
   ------------------------------------------------------------------ */

function run(theatre, { slate, warm, room, work, entry }) {
  const { reel, light, camera, post } = theatre;
  const P = (x, y, z) => new THREE.Vector3(x, y, z);

  /* ---------------- smooth scroll ---------------- */
  let lenis = null;
  const startSmoothScroll = () => {
    if (lenis) return;
    lenis = new Lenis({ lerp: 0.085, wheelMultiplier: 0.95, touchMultiplier: 1.4 });
  };
  gsap.ticker.add((time) => { if (lenis) lenis.raf(time * 1000); });
  gsap.ticker.lagSmoothing(0);
  if (!motion.reduced) { startSmoothScroll(); lenis.stop(); }
  motion.onChange((less) => {
    if (less) { if (lenis) lenis.destroy(); lenis = null; } else startSmoothScroll();
    window.__site.lenis = lenis;
  });
  const scrollToEl = (el, opts = {}) => {
    const top = el.getBoundingClientRect().top + window.scrollY + (opts.offset || 0);
    if (lenis) lenis.scrollTo(top, { duration: opts.immediate ? 0 : 2.2, immediate: !!opts.immediate, easing: (t) => 1 - Math.pow(1 - t, 4), force: true });
    else window.scrollTo({ top, behavior: 'auto' });
  };

  // in-page links glide instead of jumping
  $$('a[href^="#"]').forEach((a) => {
    a.addEventListener('click', (e) => {
      const id = a.getAttribute('href');
      const el = id === '#top' ? $('#top') : $(id);
      if (!el) return;
      e.preventDefault();
      if (!introDone) finishIntro();
      scrollToEl(el);
      history.replaceState(null, '', id === '#top' ? location.pathname : id);
      if (id !== '#top') {
        const focusTarget = $('h2, h3', el) || el;
        focusTarget.setAttribute('tabindex', '-1');
        setTimeout(() => focusTarget.focus({ preventScroll: true }), motion.reduced ? 0 : 900);
      }
    });
  });

  buildScrubber((sec) => { if (!introDone) finishIntro(); scrollToEl(sec); });

  /* ---------------- the camera's path, tied to scroll ---------------- */
  const path = new CameraPath();
  const docTop = (el) => el.getBoundingClientRect().top + window.scrollY;
  const centred = (el) => docTop(el) + el.offsetHeight / 2 - window.innerHeight / 2;
  const along = (el, f) => docTop(el) + f * Math.max(0, el.offsetHeight - window.innerHeight);

  function computePath() {
    const vh = window.innerHeight;
    const aspect = window.innerWidth / vh;
    const wide = aspect >= 1;
    // portrait screens: dolly back along the view so the frame still fits
    const portrait = clamp((1 / aspect - 1) / 1.1);
    const k = [];
    const add = (y, pos, look, extra = {}) => {
      const p = pos.clone();
      if (extra.pull && portrait > 0) {
        p.addScaledVector(look.clone().sub(pos).normalize(), -extra.pull * portrait);
        p.z = Math.min(p.z, 13.2);
      }
      // never below seated eye height on the raked floor
      p.y = Math.max(p.y, floorY(p.z) + 1.25);
      k.push(key(y, p, look, extra));
    };

    add(0, P(0, 3.2, 3.5), P(0, 3.72, SCREEN.z), { house: 0.55, stage: 0.9, pull: 5, rest: true });
    add(vh * 0.3, P(0.25, 3.22, 2.9), P(0.3, 3.9, SCREEN.z), { house: 0.5, stage: 0.85, pull: 5 });

    // the poster wall: always travelling, slower in front of each frame
    const ci = centred($('.block-intro'));
    add(ci - vh * 0.26, P(3.1, 3.5, 0.3), P(8.9, 3.55, -5.9), { house: 0.42, stage: 0.6, pull: 1.5, lens: 7.4 });
    add(ci + vh * 0.26, P(3.6, 3.5, -0.9), P(8.9, 3.55, -5.5), { house: 0.42, stage: 0.6, pull: 1.5, lens: 6.6, rest: true });
    $$('.film').forEach((li, i) => {
      const c = centred(li);
      const z = POSTERS_Z[i];
      const px = wide ? 4.3 : 4.1;
      const lift = wide ? 2.9 : 2.85;
      const aimY = wide ? posterY(z) - 0.05 : posterY(z) - 1.3;
      const aimZ = wide ? z - 1.2 : z - 0.05;
      const eye = floorY(z) + lift;
      const o = { house: 0.3, stage: 0.4, lens: 8.9 - px, aperture: 0.85 };
      add(c - vh * 0.3, P(px - 0.12, eye, z - 0.42), P(8.9, aimY, aimZ - 0.16), o);
      add(c, P(px, eye, z - 0.14), P(8.9, aimY, aimZ), { ...o, rest: true });
      add(c + vh * 0.3, P(px - 0.12, eye, z + 0.16), P(8.9, aimY, aimZ + 0.16), o);
    });

    // On wide screens these views aim left of the screen, so the picture sits
    // in the right half and the text has the dark left half to itself.
    const aim = (deskX, y) => P(wide ? deskX : 0, y, SCREEN.z);
    const about = $('#about .block');
    add(along(about, 0.0), P(-0.4, 7.3, 12.8), aim(-6.6, 4.4), { house: 0.32, stage: 0.45, lens: 24.6 });
    add(along(about, 0.5), P(0.1, 7.1, 12.1), aim(-6.3, 4.4), { house: 0.32, stage: 0.45, lens: 24, rest: true });
    add(along(about, 1.0), P(0.6, 6.9, 11.4), aim(-6.0, 4.4), { house: 0.28, stage: 0.36, lens: 23.3 });

    // behind the scenes: from the projection booth, down the beam
    const exp = $('#experience');
    add(along(exp, 0.0), P(0.15, 7.42, 13.35), aim(-7.0, 4.55), { house: 0.12, stage: 0.14, lens: 25.2 });
    add(along(exp, 0.5), P(-0.8, 6.75, 10.5), aim(-6.4, 4.42), { house: 0.12, stage: 0.14, lens: 22.4, rest: true });
    add(along(exp, 1.0), P(-1.8, 6.0, 7.5), aim(-5.8, 4.3), { house: 0.12, stage: 0.14, lens: 19.5 });

    const craft = $('#craft .block');
    // facing the projector, with the aisle to the right of the words
    const back = (deskX, y) => P(wide ? deskX : -0.4, wide ? y : y - 1.5, 6.0);
    add(along(craft, 0.1), P(3.9, 2.95, -9.5), back(2.15, 2.4), { house: 0.22, stage: 0.1, pull: 0.6, lens: 6.6, aperture: 0.6 });
    add(along(craft, 0.5), P(3.4, 3.2, -9.65), back(1.65, 2.45), { house: 0.22, stage: 0.1, pull: 0.6, lens: 6.9, aperture: 0.6, rest: true });
    add(along(craft, 0.9), P(2.9, 3.42, -9.8), back(1.15, 2.5), { house: 0.22, stage: 0.1, pull: 0.6, lens: 7.2, aperture: 0.6 });

    const credits = $('#credits');
    const cTop = docTop(credits);
    add(cTop - vh * 0.05, P(0, 3.05, 1.8), P(0, 4.85, SCREEN.z), { house: 0.06, stage: 0.1, pull: 6 });
    add(cTop + (credits.offsetHeight - vh) * 0.5, P(0, 3.03, 1.2), P(0, 4.85, SCREEN.z), { house: 0.06, stage: 0.1, pull: 6, rest: true });
    add(cTop + credits.offsetHeight - vh * 0.75, P(0, 3.0, 0.6), P(0, 4.85, SCREEN.z), { house: 0.06, stage: 0.1, pull: 6 });

    // house lights up: the whole room from the back row, the words over the empty seats
    const max = document.documentElement.scrollHeight - vh;
    add(max, P(0.25, 6.95, 12.95), P(0, wide ? 0.75 : -1.1, SCREEN.z), { house: 1.0, stage: 1, aperture: 0.45, rest: true });
    path.set(k, theatre.baseFov);
  }

  const target = {};
  const rig = new Follower(['x', 'y', 'z', 'yaw', 'pitch', 'fov', 'lens', 'aperture'], 8.5);

  // Less motion: the camera holds one view per section and dissolves to the next.
  const calm = { shown: -1, busy: false, dim: { v: 1 } };
  function calmView(y) {
    const want = path.restIndex(y);
    if (calm.shown < 0 || !path.keys[calm.shown]) calm.shown = want;
    if (want !== calm.shown && !calm.busy) {
      calm.busy = true;
      gsap.timeline({ onComplete: () => { calm.busy = false; } })
        .to(calm.dim, { v: 0, duration: 0.28, ease: 'power1.in' })
        .add(() => { calm.shown = path.restIndex(window.scrollY); })
        .to(calm.dim, { v: 1, duration: 0.5, ease: 'power1.out' });
    }
    return Object.assign(target, path.keys[calm.shown]);
  }

  /* ---------------- sections ---------------- */
  const sectionEls = $$('main > .scene');
  let current = 'opening';
  const navLinks = $$('.topnav a');
  const scrimEl = $('.scrim');
  const scrubLabel = $('.scrub-label');
  const scrubFill = $('.scrub-fill');
  const tcNum = $('.tc-num');

  function sectionAt(y) {
    const mid = y + window.innerHeight * 0.5;
    let name = 'opening';
    for (const el of sectionEls) {
      if (docTop(el) <= mid) name = el.dataset.scene;
    }
    return name;
  }

  let userPlaying = false;
  const narrowScreen = () => window.innerWidth / window.innerHeight < 1;
  function applySection(name) {
    if (name === current) return;
    const prev = current;
    current = name;
    html.dataset.scene = name;
    scrimEl.classList.toggle('is-on', ['work', 'about', 'experience', 'craft'].includes(name));
    navLinks.forEach((a) => {
      const id = a.getAttribute('href').slice(1);
      const on = (id === 'work' && name === 'work') || (id === 'about' && ['about', 'experience', 'craft'].includes(name)) || (id === 'contact' && name === 'contact');
      a.classList.toggle('is-current', on);
      if (on) a.setAttribute('aria-current', 'true'); else a.removeAttribute('aria-current');
    });
    const chapter = sectionEls.find((el) => el.dataset.scene === name)?.dataset.chapter || '';
    scrubLabel.textContent = chapter;

    if (prev === 'craft' || prev === 'opening') {
      reel.pause();
      html.classList.remove('is-playing');
    }
    if (name === 'opening') {
      reel.setFilm();
      gsap.to(reel.uniforms.uPause, { value: userPlaying ? 0 : 1, duration: 0.6 });
      if (userPlaying) { reel.play(); html.classList.add('is-playing'); }
    } else if (name === 'work') {
      reel.setCard('now');
    } else if (name === 'about') {
      // on narrow screens the text runs across the picture, so the screen stays wordless
      reel.setCard(narrowScreen() ? 'dim' : 'about');
    } else if (name === 'experience') {
      reel.setCard(narrowScreen() ? 'dim' : 'leader');
    } else if (name === 'craft') {
      reel.setFilm();
      gsap.to(reel.uniforms.uPause, { value: 0, duration: 0.5 });
      reel.play();
      html.classList.add('is-playing');
    } else if (name === 'credits') {
      reel.setCredits(0);
    } else if (name === 'contact') {
      // the show is over: the projector goes dark and the house lights come up
      reel.setCard('black');
    }
  }

  /* ---------------- pointer: parallax, hover, click ---------------- */
  const pointer = { x: 0, y: 0, sx: 0, sy: 0, ndc: new THREE.Vector2(), moved: false, cx: 0, cy: 0 };
  const hint = $('.poster-hint');
  let hovered = null;
  window.addEventListener('pointermove', (e) => {
    pointer.x = (e.clientX / window.innerWidth) * 2 - 1;
    pointer.y = (e.clientY / window.innerHeight) * 2 - 1;
    pointer.cx = e.clientX;
    pointer.cy = e.clientY;
    pointer.ndc.set(pointer.x, -pointer.y);
    pointer.moved = true;
  }, { passive: true });

  const blocksPick = (el) => !!el.closest('a, button, input, .panel, .contact, .topbar, .scrubber, .footer, .gate');

  function hoverLabel(pick) {
    if (!pick) return '';
    if (pick.kind === 'poster') return current === 'work' ? FILMS[pick.index].title : `View ${FILMS[pick.index].title}`;
    if (pick.kind === 'exit') return 'Exit to contact';
    if (pick.kind === 'screen' && current === 'opening' && introDone) return userPlaying ? 'Pause' : 'Keep watching';
    return '';
  }

  window.addEventListener('click', (e) => {
    if (blocksPick(e.target) || !introDone || !theatre.ready) return;
    const pick = theatre.pick(new THREE.Vector2((e.clientX / window.innerWidth) * 2 - 1, -(e.clientY / window.innerHeight) * 2 + 1));
    if (!pick) return;
    if (pick.kind === 'poster') {
      const li = $(`.film[data-film="${pick.index}"]`);
      if (li) scrollToEl(li, { offset: li.offsetHeight / 2 - window.innerHeight / 2 });
    } else if (pick.kind === 'exit') {
      scrollToEl($('#contact'));
    } else if (pick.kind === 'screen' && current === 'opening') {
      togglePlay();
    }
  });

  /* ---------------- the film on the screen ---------------- */
  const plaque = $('.plaque');
  const cue = $('.scroll-cue');
  const prompt = $$('.prompt > *');

  // how much of the room has appeared; 0 is the bare film in the dark
  const rev = { pull: 0, air: 0, stage: 0, wave: 0, practical: 0, ui: 0 };
  // the lamps sink a little while the visitor watches
  const show = { house: 1, stage: 1 };
  let introDone = false;
  let revealing = null;
  let sequence = 0;

  function ask(on, instant) {
    html.classList.add('screen-ui-on');
    // the hint to scroll waits until there is somewhere to go
    const lines = on && !introDone && !mayLeave ? prompt.slice(0, 1) : prompt;
    gsap.to(lines, { opacity: on ? 1 : 0, y: on ? 0 : -6, duration: instant ? 0 : on ? 1.1 : 0.45, stagger: instant ? 0 : on ? 0.16 : 0.04, ease: on ? 'expo.out' : 'power2.out', overwrite: true });
    gsap.to(wordsEl, { '--scrim-o': on ? 1 : 0, duration: instant ? 0 : 0.9, overwrite: 'auto' });
  }

  function startFilm() {
    reel.setFilm();
    reel.state.flash = 0;
    reel.uniforms.uPause.value = 0;
    reel.play();
    html.classList.add('is-playing');
    html.classList.remove('is-paused-film');
  }

  /** The film runs down like a projector that has been switched off. */
  function stopFilm(instant) {
    const v = reel.video;
    html.classList.remove('is-playing');
    html.classList.add('is-paused-film');
    gsap.to(reel.uniforms.uPause, { value: 1, duration: instant ? 0 : 1.1, ease: 'power2.out' });
    if (instant) { reel.pause(); return; }
    const steps = [0.7, 0.45, 0.25, 0.12];
    steps.forEach((r, i) => setTimeout(() => { if (html.classList.contains('is-paused-film')) v.playbackRate = r; }, i * 130));
    setTimeout(() => { if (html.classList.contains('is-paused-film')) reel.pause(); v.playbackRate = 1; }, steps.length * 130);
  }

  function togglePlay() {
    userPlaying = !userPlaying;
    pointer.moved = true;                        // the label under the pointer changes with it
    if (userPlaying) {
      reel.video.playbackRate = 1;
      reel.play();
      html.classList.add('is-playing');
      html.classList.remove('is-paused-film');
      gsap.to(reel.uniforms.uPause, { value: 0, duration: 0.5 });
      ask(false);
      gsap.to(show, { house: 0.12, stage: 0.22, duration: 1.6, ease: 'power2.inOut', overwrite: true });
    } else {
      stopFilm();
      ask(true);
      gsap.to(show, { house: 1, stage: 1, duration: 2, ease: 'power2.inOut', overwrite: true });
    }
  }

  /* ---------------- the opening ----------------
     Black. A clapperboard falls through one beam of light, lands upside down
     and opens. The lens pushes through the gap into the film; it plays for two
     seconds and stops, and only then does the picture house come out of the dark. */

  const waiting = [];
  /** Resolves on the first frame where the test holds. */
  const until = (test) => new Promise((ok) => waiting.push({ test, ok }));
  const skipBtn = $('.skip-opening');
  let hurried = false;
  let asked = false;                             // the question is up while the room is still on its way
  let mayLeave = false;                          // and has been for a while, so a scroll goes ahead without the room

  // an impatient scroll speeds things up instead of cutting them off
  const hurry = (e) => {
    if (e.type === 'keydown') {
      if (e.key === 'Escape') { finishIntro(); return; }
      if (!['ArrowDown', 'PageDown', ' ', 'End'].includes(e.key)) return;
    }
    if (mayLeave) { finishIntro(); return; }
    if (hurried || introDone) return;
    hurried = true;
    if (theatre.opening.active) theatre.opening.video.playbackRate = 2;
  };
  const hurryEvents = ['wheel', 'touchmove', 'keydown'];
  hurryEvents.forEach((ev) => window.addEventListener(ev, hurry, { passive: true }));
  skipBtn.addEventListener('click', () => finishIntro());
  html.classList.add('can-skip');
  document.addEventListener('visibilitychange', () => {
    const o = theatre.opening;
    if (!document.hidden && o.active && o.held === undefined && !o.video.ended) o.video.play().catch(() => {});
  });

  function leaveSlate() {
    const o = theatre.opening;
    work.release();
    asked = mayLeave = false;
    if (o.left) return;
    o.left = true;
    if (o.active) { o.active = false; rig.ready = false; }
    setTimeout(() => o.dispose(), 400);
  }

  /** From here on the visitor can scroll. */
  function unlock() {
    introDone = true;
    html.classList.add('is-ready');
    html.classList.remove('is-intro', 'is-loading');
    hurryEvents.forEach((ev) => window.removeEventListener(ev, hurry));
    if (lenis) lenis.start();
  }

  function reveal() {
    const tl = gsap.timeline({ onComplete: () => { revealing = null; } });
    tl.to(rev, { pull: 1, duration: 7.6, ease: 'sine.inOut' }, 0.8)
      .to(rev, { air: 1, duration: 5, ease: 'sine.inOut' }, 1.2)
      .to(rev, { stage: 1, duration: 3.4, ease: 'sine.inOut' }, 1.7)
      .to(rev, { wave: 1, duration: 5.2, ease: 'none' }, 3.1)
      .to(rev, { practical: 1, duration: 3.2, ease: 'sine.inOut' }, 3.9)
      .add(() => html.classList.add('ui-on'), 6.4)
      .to(rev, { ui: 1, duration: 1.8, ease: 'power2.out' }, 6.6);
    if (hurried) tl.timeScale(1.8);
    revealing = tl;
  }

  /** Resolves once the page runs evenly, so nothing stumbles into the first frames. */
  const steady = () => new Promise((ok) => {
    const end = performance.now() + 1200;
    let before = performance.now(), even = 0;
    const look = () => {
      const now = performance.now();
      even = now - before < 45 ? even + 1 : 0;
      before = now;
      if (even > 8 || now > end) ok(); else requestAnimationFrame(look);
    };
    requestAnimationFrame(look);
  });

  async function playIntro() {
    const me = ++sequence;
    const gone = () => me !== sequence;
    const o = theatre.opening;

    // On a quick line the room gets a moment to be ready before the slate falls. On a
    // slow one the slate does not wait for it: the room is finished behind the film.
    // Only if the room is here first, the slate is left out.
    const slateOk = await Promise.race([slate, room.then(() => wait(1500), () => {}).then(() => false)]);
    await warm;
    await Promise.race([room.catch(() => {}), wait(Math.max(0, 4500 - performance.now()))]);
    if (gone()) return;
    html.classList.remove('is-loading');
    work.hold();
    await steady();
    if (gone()) return;
    html.classList.add('is-ready', 'has-slate');
    reel.setFilm();
    reel.state.flash = 0;

    if (motion.reduced && slateOk) {
      // no fall and no push: one still moment of the open slate, then the film
      work.release();
      light.fade = 0;
      await o.hold(4.35);
      if (gone()) return;
      gsap.to(light, { fade: 1, duration: 0.9 });
      await wait(2600);
      await until(() => theatre.ready);
      if (gone()) return;
      await gsap.to(light, { fade: 0, duration: 0.5 });
      if (gone()) return;
    } else if (slateOk && await o.play()) {
      if (hurried) o.video.playbackRate = 2;
      await until(() => o.time >= OPENING.lands - 0.12);
      if (gone()) return;
      startFilm();
      await until(() => o.finished);
      if (gone()) return;
      if (theatre.ready) leaveSlate();
      await wait(hurried ? 700 : 1500);
      if (gone()) return;
      stopFilm();
      if (!theatre.ready) {
        // the question is asked on time; the room is finished behind the stopped film
        asked = true;
        ask(true);
        await wait(1400);
        work.release();
        const ready = until(() => theatre.ready);
        await Promise.race([ready, wait(2600)]);
        if (gone()) return;
        if (!theatre.ready) { mayLeave = true; ask(true); }
        await ready;
        if (gone()) return;
        leaveSlate();
      }
      unlock();
      ask(true);
      reveal();
      return;
    } else {
      work.release();
      light.fade = 0;
      await until(() => theatre.ready);
      if (gone()) return;
    }

    // without the fall: the film fades in, plays for two seconds and stops
    leaveSlate();
    if (motion.reduced) Object.assign(rev, { pull: 1, air: 1, stage: 1, wave: 1, practical: 1 });
    startFilm();
    gsap.to(light, { fade: 1, duration: 1 });
    await wait(2400);
    if (gone()) return;
    unlock();
    stopFilm();
    ask(true);
    if (motion.reduced) {
      html.classList.add('ui-on');
      gsap.to(rev, { ui: 1, duration: 0.8 });
    } else reveal();
  }

  /** Straight to the paused film with the room lit. */
  function finishIntro() {
    if (introDone) return;
    sequence++;
    leaveSlate();
    Object.assign(rev, { pull: 1, air: 1, stage: 1, wave: 1, practical: 1 });
    gsap.to(rev, { ui: 1, duration: 0.9 });
    reel.setFilm();
    reel.state.flash = 0;
    stopFilm(true);
    unlock();
    ask(true, true);
    html.classList.add('ui-on', 'has-slate');
    gsap.killTweensOf(light);
    light.fade = 0;
    if (!theatre.ready) html.classList.add('is-loading');
    until(() => theatre.ready).then(() => {
      html.classList.remove('is-loading');
      rig.ready = false;
      gsap.to(light, { fade: 1, duration: 0.9, ease: 'power1.out' });
    });
  }

  /* ---------------- layout + resize ---------------- */
  function layout() {
    theatre.resize();
    computePath();
    layoutScrubber();
  }
  let resizeT;
  window.addEventListener('resize', () => {
    clearTimeout(resizeT);
    resizeT = setTimeout(layout, 120);
  });
  if ('ResizeObserver' in window) {
    let lastH = 0;
    new ResizeObserver(() => {
      const h = document.documentElement.scrollHeight;
      if (Math.abs(h - lastH) > 2) { lastH = h; computePath(); layoutScrubber(); }
    }).observe(document.body);
  }
  computePath();

  /* ---------------- per-frame ---------------- */
  const workEl = $('#work');
  const creditsEl = $('#credits');
  const filmEls = $$('.film');
  const playerTc = $('.player-tc');
  const parQ = new THREE.Quaternion();
  const parE = new THREE.Euler();
  const camE = new THREE.Euler();
  const stageEl = $('#stage');
  let time = 0;
  let last = performance.now();
  let frame = 0;
  let settled = 0;            // seconds of steady running, before judging the speed

  /** Lays the words over the picture on the cinema screen, but never outside the window. */
  function placeWords(r, alpha) {
    const vw = window.innerWidth, vh = window.innerHeight;
    if (alpha > 0.001) {
      const x0 = Math.max(r.x, 0), y0 = Math.max(r.y, 0);
      fitWords(x0, y0, Math.min(r.x + r.w, vw) - x0, Math.min(r.y + r.h, vh) - y0);
    }
    wordsEl.style.opacity = alpha > 0.001 ? String(alpha) : '0';
    const ft = reel.state.filmTime;
    playerTc.textContent = `${String(Math.floor(ft / 60)).padStart(2, '0')}:${String(Math.floor(ft % 60)).padStart(2, '0')}`;
    wordsEl.style.setProperty('--fp', `${clamp(ft / (92 * 60)) * 100 + 0.6}%`);
  }

  /** Between the bare film and the first view, the lens backs away from the screen. */
  function backAway(t) {
    const d0 = theatre.coverDistance();
    const d1 = Math.max(d0 + 0.1, t.z - SCREEN.z);
    // even steps in apparent size, so the pull feels steady from start to end
    const k = (d0 * Math.pow(d1 / d0, rev.pull) - d0) / (d1 - d0);
    t.x *= k;
    t.y = lerp(SCREEN.y, t.y, k);
    t.z = lerp(SCREEN.z + d0, t.z, k);
    t.yaw *= k;
    t.pitch *= k;
    t.fov = lerp(theatre.baseFov, t.fov, k);
    t.lens = lerp(t.z - SCREEN.z, t.lens, smootherstep(k));
  }

  function tick() {
    const now = performance.now();
    const dt = Math.min(0.05, (now - last) / 1000);
    last = now;
    time += dt;
    frame++;
    if (document.hidden) return;
    for (let i = waiting.length - 1; i >= 0; i--) if (waiting[i].test()) waiting.splice(i, 1)[0].ok();

    if (theatre.opening.active) {
      theatre.render(dt, time);
      if (asked) placeWords({ x: 0, y: 0, w: window.innerWidth, h: window.innerHeight }, 1);
      return;
    }

    const vh = window.innerHeight;
    const y = lenis ? lenis.animatedScroll : window.scrollY;
    if (revealing && y > 8) revealing.timeScale(3.2);

    // camera
    const reduced = motion.reduced;
    if (reduced) calmView(y); else path.sample(y, target);
    if (rev.pull < 1) backAway(target);
    if (reduced) rig.snap(target);
    const cam = rig.update(target, dt);
    const dim = reduced ? calm.dim.v.toFixed(3) : '1';
    if (stageEl.style.opacity !== dim) stageEl.style.opacity = dim;
    pointer.sx = damp(pointer.sx, coarse || reduced ? 0 : pointer.x, 3, dt);
    pointer.sy = damp(pointer.sy, coarse || reduced ? 0 : pointer.y, 3, dt);
    parE.set(-pointer.sy * 0.028 * rev.pull, -pointer.sx * 0.045 * rev.pull, 0, 'YXZ');
    parQ.setFromEuler(parE);
    camera.position.set(cam.x, cam.y, cam.z);
    camE.set(cam.pitch, cam.yaw, 0, 'YXZ');
    camera.quaternion.setFromEuler(camE).multiply(parQ);
    camera.updateMatrixWorld();
    if (Math.abs(camera.fov - cam.fov) > 0.001) { camera.fov = cam.fov; camera.updateProjectionMatrix(); }
    post.lens.focus = cam.lens;
    post.lens.aperture = cam.aperture;

    // sections and the lamps: the path says how bright, the reveal how much has come on
    if (introDone) applySection(sectionAt(y));
    const atTop = 1 - smootherstep(clamp(y / (vh * 0.9)));
    light.house = target.house * clamp(rev.wave * 2.5) * lerp(1, show.house, atTop);
    light.stage = target.stage * rev.stage * lerp(1, show.stage, atTop);
    light.wave = lerp(-13, 18, rev.wave);
    light.practical = rev.practical;
    light.air = rev.air;
    light.exit = damp(light.exit, current === 'contact' ? 1 : hovered && hovered.kind === 'exit' ? 0.6 : 0, 5, dt);

    // posters
    let active = -1;
    if (current === 'work') {
      let best = Infinity;
      filmEls.forEach((li, k) => {
        const d = Math.abs(centred(li) - y);
        if (d < best && d < vh * 0.6) { best = d; active = k; }
      });
    }
    for (let i = 0; i < 5; i++) theatre.posterGoal[i] = rev.practical * (current !== 'work' ? 0.5 : active < 0 ? 0.85 : i === active ? 1.2 : 0.3);
    if (theatre.cinema) theatre.cinema.setHover(hovered && hovered.kind === 'poster' ? hovered.index : -1);

    // credits roll
    if (current === 'credits') {
      // the roll finishes early so "To be continued…" holds before the lights come up
      reel.setCredits(invLerp(docTop(creditsEl) - vh * 0.1, docTop(creditsEl) + creditsEl.offsetHeight - vh * 1.05, y));
    }

    // the beam follows what is projected
    const st = reel.state;
    let beam = 0.42;
    if (st.mode === 'film') beam = st.playing ? 1 : 0.75;
    else if (st.mode === 'card') beam = st.card === 'black' ? 0.03 : st.card === 'leader' ? 0.95 : st.card === 'dim' ? 0.5 : 0.34;
    light.beam = damp(light.beam, beam, 4, dt);

    theatre.render(dt, time);
    if (theatre.ready && !revealing && introDone) { settled += dt; if (settled > 1.5) theatre.adaptQuality(dt); } else settled = 0;

    // hover picking (throttled)
    if (introDone && theatre.ready && pointer.moved && frame % 3 === 0 && !coarse) {
      pointer.moved = false;
      const el = document.elementFromPoint(pointer.cx, pointer.cy);
      hovered = el && !blocksPick(el) ? theatre.pick(pointer.ndc) : null;
      const label = hoverLabel(hovered);
      document.body.style.cursor = label ? 'pointer' : '';
      hint.textContent = label;
      hint.classList.toggle('is-on', !!label);
    }
    if (hint.classList.contains('is-on')) {
      hint.style.setProperty('--hx', `${pointer.cx + 18}px`);
      hint.style.setProperty('--hy', `${pointer.cy + 16}px`);
    }

    // the words on the screen move with it; the name and the scroll cue leave with them
    const openFade = introDone ? 1 - smootherstep(clamp(y / (vh * 0.3))) : 0;
    placeWords(theatre.screenRect(), openFade * light.fade);
    plaque.style.opacity = String(openFade * rev.ui);
    cue.style.opacity = String(openFade * rev.ui);
    cue.style.visibility = openFade > 0.001 ? 'visible' : 'hidden';

    // timecode and scrubber
    const max = Math.max(1, document.documentElement.scrollHeight - vh);
    const prog = clamp(y / max);
    scrubFill.parentElement.style.setProperty('--p', prog.toFixed(4));
    scrubTicks.forEach((t) => t.el.classList.toggle('is-passed', prog >= t.at - 0.001));
    const secs = introDone ? 4 + prog * 266 : reel.state.filmTime;
    const f = Math.floor((secs % 1) * 24);
    const tcS = Math.floor(secs);
    tcNum.textContent = `00:${String(Math.floor(tcS / 60)).padStart(2, '0')}:${String(tcS % 60).padStart(2, '0')}:${String(f).padStart(2, '0')}`;
  }
  gsap.ticker.add(tick);
  // small handle for checking the page from the console
  window.__site = { world: theatre, lenis, path, finishIntro, rev, show, light };

  // a room that cannot be built leaves a plain, readable page
  room.catch((e) => {
    sequence++;
    gsap.ticker.remove(tick);
    if (lenis) { lenis.destroy(); lenis = null; }
    leaveSlate();
    fallback(e);
  });

  /* ---------------- start ---------------- */
  history.scrollRestoration = 'manual';
  window.scrollTo(0, 0);
  if (entry) {
    finishIntro();
    requestAnimationFrame(() => scrollToEl(entry, { immediate: true }));
  } else {
    playIntro();
  }
}

boot().catch((e) => fallback(e));
