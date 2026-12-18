// How much the site moves.
//
// The order of who decides: the address (?motion=full or ?motion=reduce), then
// what the visitor chose here before, then the device. A device that asks for
// less motion gets one question before the opening; the answer is remembered.

const KEY = 'sj-motion';
const html = document.documentElement;
const listeners = new Set();

function stored() {
  try { return localStorage.getItem(KEY); } catch (e) { return null; }
}
function store(v) {
  try { localStorage.setItem(KEY, v); } catch (e) { /* private window */ }
}

const param = new URLSearchParams(location.search).get('motion');
const deviceAsksForLess = matchMedia('(prefers-reduced-motion: reduce)').matches;
const known = param === 'full' || param === 'reduce' ? param : stored();

export const motion = {
  reduced: known ? known === 'reduce' : deviceAsksForLess,
  needsAnswer: !known && deviceAsksForLess,
  onChange(fn) { listeners.add(fn); },
  set(value) {
    const reduced = value === 'reduce';
    store(value);
    motion.needsAnswer = false;
    if (reduced === motion.reduced) return;
    motion.reduced = reduced;
    apply();
    listeners.forEach((fn) => fn(reduced));
  },
};

function apply() {
  html.classList.toggle('reduced-motion', motion.reduced);
  document.querySelectorAll('[data-motion-toggle]').forEach((b) => {
    b.setAttribute('aria-pressed', String(!motion.reduced));
    b.querySelector('b').textContent = motion.reduced ? 'off' : 'on';
  });
}

export function setupMotionSwitch() {
  document.querySelectorAll('[data-motion-toggle]').forEach((b) => {
    b.addEventListener('click', () => motion.set(motion.reduced ? 'full' : 'reduce'));
  });
  apply();
}

/** Ask once, only on devices set to show less motion. Resolves when answered. */
export function askAboutMotion() {
  const gate = document.querySelector('.gate');
  if (!motion.needsAnswer || !gate) return Promise.resolve();
  gate.hidden = false;
  html.classList.add('is-gated');
  const first = gate.querySelector('button');
  requestAnimationFrame(() => { gate.classList.add('is-on'); first.focus({ preventScroll: true }); });
  return new Promise((resolve) => {
    gate.querySelectorAll('button').forEach((b) => {
      b.addEventListener('click', () => {
        motion.set(b.dataset.choice);
        gate.classList.remove('is-on');
        html.classList.remove('is-gated');
        setTimeout(() => { gate.hidden = true; resolve(); }, 500);
      }, { once: true });
    });
  });
}
