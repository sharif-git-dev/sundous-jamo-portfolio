import { makeCanvas, addGrain, spacedText, mulberry32 } from './util.js';

const PW = 1024, PH = 1536;
const IVORY = '#f6ead8';

// Title cards for each project. Every credit line matches the CV exactly.
export const FILMS = [
  { key: 'uno', title: 'UNO', plaque: ['UNO', 'SCREENPLAY · 2026'], draw: drawUno },
  { key: 'bic', title: 'Black Ice Cream', plaque: ['Black Ice Cream', 'DOCUMENTARY'], draw: drawBlackIceCream },
  { key: 'fic', title: 'Future in Cinema', plaque: ['Future in Cinema', 'SHORT DOCUMENTARY · 2020'], draw: drawFuture },
  { key: 'hts', title: 'How to Shoot a Documentary', plaque: ['How to Shoot a Documentary', 'SHORT DOCUMENTARY · 2019'], draw: drawHowTo },
  { key: 'myl', title: 'My Life', plaque: ['My Life', 'SHORT FILM · 2018'], draw: drawMyLife },
];

function label(x, text, px, y, color, spacing = 9, align = 'left', weight = 700) {
  x.font = `${weight} ${px}px "Hanken Grotesk", sans-serif`;
  x.fillStyle = color;
  x.textBaseline = 'alphabetic';
  spacedText(x, text, align === 'center' ? PW / 2 : align === 'right' ? PW - 84 : 84, y, spacing, align);
}

function billing(x, lines, color, y0) {
  lines.forEach((l, i) => label(x, l, i === 0 ? 24 : 34, y0 + i * 48, color, i === 0 ? 7 : 6, 'left', i === 0 ? 600 : 700));
}

function drawUno(x) {
  let g = x.createLinearGradient(0, 0, 0, PH);
  g.addColorStop(0, '#11444a');
  g.addColorStop(0.6, '#0a2b2f');
  g.addColorStop(1, '#061c1f');
  x.fillStyle = g;
  x.fillRect(0, 0, PW, PH);
  // the sun, the one
  const sx = 600, sy = 610, r = 228;
  g = x.createRadialGradient(sx, sy, r * 0.6, sx, sy, r * 2.6);
  g.addColorStop(0, 'rgba(244, 170, 84, .38)');
  g.addColorStop(1, 'rgba(244, 170, 84, 0)');
  x.fillStyle = g;
  x.fillRect(0, 0, PW, PH);
  g = x.createLinearGradient(0, sy - r, 0, sy + r);
  g.addColorStop(0, '#f7c46c');
  g.addColorStop(1, '#e0702c');
  x.fillStyle = g;
  x.beginPath();
  x.arc(sx, sy, r, 0, Math.PI * 2);
  x.fill();
  // horizon and reflection
  const hy = 930;
  x.fillStyle = '#061a1d';
  x.fillRect(0, hy, PW, PH - hy);
  x.fillStyle = 'rgba(247, 186, 100, .55)';
  x.fillRect(0, hy, PW, 3);
  for (let i = 0; i < 14; i++) {
    const w = 300 - i * 18 + Math.sin(i * 1.7) * 30;
    x.fillStyle = `rgba(240, 150, 70, ${0.42 - i * 0.026})`;
    x.fillRect(sx - w / 2 + Math.sin(i * 2.3) * 14, hy + 18 + i * 22, w, 7);
  }
  label(x, 'AN ORIGINAL SCREENPLAY', 26, 118, 'rgba(246, 234, 216, .8)', 10);
  x.font = '400 400px "Gloock", serif';
  x.fillStyle = IVORY;
  x.textBaseline = 'alphabetic';
  x.fillText('UNO', 70, 1290);
  billing(x, ['SCREENPLAY BY', 'SUNDOUS JAMO'], 'rgba(246, 234, 216, .86)', 1385);
  label(x, 'IN DEVELOPMENT · 2026', 24, 1490, '#f2a65a', 8, 'right');
}

function drawBlackIceCream(x) {
  const rand = mulberry32(42);
  let g = x.createLinearGradient(0, 0, 0, PH);
  g.addColorStop(0, '#07070c');
  g.addColorStop(0.55, '#1a0f12');
  g.addColorStop(0.66, '#5a2412');
  g.addColorStop(0.70, '#0c0807');
  g.addColorStop(1, '#070505');
  x.fillStyle = g;
  x.fillRect(0, 0, PW, PH);
  const hy = 1060;
  // flare glow
  const fx = 700, fy = 760;
  g = x.createRadialGradient(fx, fy, 0, fx, fy, 520);
  g.addColorStop(0, 'rgba(255, 150, 60, .55)');
  g.addColorStop(0.4, 'rgba(255, 90, 30, .16)');
  g.addColorStop(1, 'rgba(255, 90, 30, 0)');
  x.fillStyle = g;
  x.fillRect(0, 0, PW, PH);
  // smoke drifting right
  for (let i = 0; i < 26; i++) {
    const px = fx + i * 26 + rand() * 30, py = fy - 60 - i * 18 + rand() * 30, pr = 40 + i * 9;
    g = x.createRadialGradient(px, py, 0, px, py, pr);
    g.addColorStop(0, `rgba(70, 52, 48, ${0.16 - i * 0.005})`);
    g.addColorStop(1, 'rgba(70, 52, 48, 0)');
    x.fillStyle = g;
    x.fillRect(px - pr, py - pr, pr * 2, pr * 2);
  }
  // refinery silhouette
  x.fillStyle = '#040303';
  x.fillRect(0, hy, PW, PH - hy);
  const towers = [
    [60, 120, 70], [150, 220, 40], [210, 160, 90], [330, 300, 26], [380, 140, 120],
    [530, 240, 60], [610, 110, 140], [fx - 9, 300, 18], [790, 190, 70], [880, 130, 110],
  ];
  for (const [tx, th, tw] of towers) x.fillRect(tx, hy - th, tw, th + 2);
  // spherical tanks
  for (const [cx, cr] of [[470, 46], [960, 38]]) {
    x.beginPath();
    x.arc(cx, hy - cr, cr, 0, Math.PI * 2);
    x.fill();
  }
  // pipes
  x.fillRect(0, hy - 40, PW, 6);
  x.fillRect(0, hy - 72, 520, 4);
  // flame atop the flare stack
  const flameY = hy - 300;
  g = x.createRadialGradient(fx, flameY - 30, 0, fx, flameY - 30, 70);
  g.addColorStop(0, 'rgba(255, 236, 180, 1)');
  g.addColorStop(0.3, 'rgba(255, 160, 60, .95)');
  g.addColorStop(1, 'rgba(255, 70, 20, 0)');
  x.fillStyle = g;
  x.beginPath();
  x.moveTo(fx - 18, flameY);
  x.quadraticCurveTo(fx - 30, flameY - 60, fx + 6, flameY - 120);
  x.quadraticCurveTo(fx + 30, flameY - 60, fx + 18, flameY);
  x.closePath();
  x.fill();
  x.fillRect(fx - 70, flameY - 100, 140, 100);
  label(x, 'A DOCUMENTARY', 26, 118, 'rgba(246, 234, 216, .78)', 10);
  x.font = '400 196px "Gloock", serif';
  x.fillStyle = IVORY;
  x.textBaseline = 'alphabetic';
  ['BLACK', 'ICE', 'CREAM'].forEach((w, i) => x.fillText(w, 72, 350 + i * 184));
  billing(x, ['RESEARCH & PRODUCTION CONSULTATION', 'SUNDOUS JAMO'], 'rgba(246, 234, 216, .86)', 1385);
}

function drawFuture(x) {
  let g = x.createLinearGradient(0, 0, 0, PH);
  g.addColorStop(0, '#33227a');
  g.addColorStop(1, '#140d33');
  x.fillStyle = g;
  x.fillRect(0, 0, PW, PH);
  const cx = 512, cy = 660;
  g = x.createRadialGradient(cx, cy, 0, cx, cy, 420);
  g.addColorStop(0, 'rgba(225, 214, 255, .55)');
  g.addColorStop(0.35, 'rgba(150, 125, 255, .18)');
  g.addColorStop(1, 'rgba(150, 125, 255, 0)');
  x.fillStyle = g;
  x.fillRect(0, 0, PW, PH);
  for (let i = 0; i < 13; i++) {
    const r = 70 + i * 33;
    x.strokeStyle = `rgba(200, 186, 255, ${0.62 - i * 0.04})`;
    x.lineWidth = i % 3 === 0 ? 3 : 1.4;
    x.beginPath();
    x.arc(cx, cy, r, 0, Math.PI * 2);
    x.stroke();
  }
  // iris blades
  const n = 7, ir = 120;
  x.strokeStyle = 'rgba(236, 228, 255, .85)';
  x.lineWidth = 2.5;
  for (let i = 0; i < n; i++) {
    const a = (i / n) * Math.PI * 2 + 0.3;
    const px = cx + Math.cos(a) * ir, py = cy + Math.sin(a) * ir;
    const tx = -Math.sin(a), ty = Math.cos(a);
    x.beginPath();
    x.moveTo(px - tx * 260, py - ty * 260);
    x.lineTo(px + tx * 120, py + ty * 120);
    x.stroke();
  }
  label(x, 'A SHORT DOCUMENTARY · 2020', 26, 118, 'rgba(236, 228, 255, .8)', 10);
  x.font = '400 168px "Gloock", serif';
  x.fillStyle = '#f3eeff';
  x.textBaseline = 'alphabetic';
  x.fillText('FUTURE', 70, 1190);
  x.fillText('IN CINEMA', 70, 1340);
  billing(x, ['RESEARCH, WRITING & PREPARATION', 'SUNDOUS JAMO'], 'rgba(236, 228, 255, .88)', 1420);
}

function drawHowTo(x) {
  let g = x.createLinearGradient(0, 0, PW, PH);
  g.addColorStop(0, '#dcaa36');
  g.addColorStop(1, '#b7801c');
  x.fillStyle = g;
  x.fillRect(0, 0, PW, PH);
  const ink = '#1c1308';
  const L = 92, T = 190, R = PW - 92, B = 1230;
  // rule of thirds
  x.strokeStyle = 'rgba(28, 19, 8, .22)';
  x.lineWidth = 2;
  for (let i = 1; i < 3; i++) {
    const vx = L + ((R - L) * i) / 3, hy = T + ((B - T) * i) / 3;
    x.beginPath(); x.moveTo(vx, T); x.lineTo(vx, B); x.stroke();
    x.beginPath(); x.moveTo(L, hy); x.lineTo(R, hy); x.stroke();
  }
  // corner brackets
  x.strokeStyle = ink;
  x.lineWidth = 9;
  const k = 110;
  for (const [cx, cy, dx, dy] of [[L, T, 1, 1], [R, T, -1, 1], [L, B, 1, -1], [R, B, -1, -1]]) {
    x.beginPath();
    x.moveTo(cx, cy + dy * k);
    x.lineTo(cx, cy);
    x.lineTo(cx + dx * k, cy);
    x.stroke();
  }
  // centre cross, on the upper third where the eye goes first
  const mx = (L + R) / 2, my = T + (B - T) / 3;
  x.lineWidth = 4;
  x.beginPath(); x.moveTo(mx - 34, my); x.lineTo(mx + 34, my); x.moveTo(mx, my - 34); x.lineTo(mx, my + 34); x.stroke();
  // REC
  x.font = '700 30px "Hanken Grotesk", sans-serif';
  x.textBaseline = 'alphabetic';
  x.fillStyle = '#b3243a';
  x.beginPath(); x.arc(L + 54, T + 61, 13, 0, Math.PI * 2); x.fill();
  x.fillStyle = ink;
  spacedText(x, 'REC', L + 82, T + 71, 5);
  x.textAlign = 'right';
  x.fillText('00:19:20:19', R - 42, T + 71);
  x.textAlign = 'left';
  // the title fills the lower part of the frame, every line set to its width
  let base = B - 62;
  for (const w of ['DOCUMENTARY', 'SHOOT A', 'HOW TO']) {
    x.font = '400 100px "Gloock", serif';
    const m = x.measureText(w);
    const size = Math.min(196, (100 * (R - L - 92)) / (m.actualBoundingBoxRight + m.actualBoundingBoxLeft));
    x.font = `400 ${size}px "Gloock", serif`;
    x.fillText(w, L + 46 + (m.actualBoundingBoxLeft * size) / 100, base);
    base -= size * 0.86 + 14;
  }
  label(x, 'A SHORT DOCUMENTARY · 2019', 26, 118, ink, 10);
  billing(x, ['RESEARCH & WRITING', 'SUNDOUS JAMO'], ink, 1385);
}

function drawMyLife(x) {
  let g = x.createLinearGradient(0, 0, 0, PH);
  g.addColorStop(0, '#c8707d');
  g.addColorStop(0.55, '#8a3349');
  g.addColorStop(1, '#4a1729');
  x.fillStyle = g;
  x.fillRect(0, 0, PW, PH);
  const wx = 300, wy = 250, ww = 380, wh = 540;
  // light falling on the floor
  x.fillStyle = 'rgba(255, 220, 180, .22)';
  x.beginPath();
  x.moveTo(wx - 40, wy + wh + 120);
  x.lineTo(wx + ww - 40, wy + wh + 120);
  x.lineTo(wx + ww + 260, wy + wh + 470);
  x.lineTo(wx + 60, wy + wh + 470);
  x.closePath();
  x.fill();
  // window glow
  g = x.createRadialGradient(wx + ww / 2, wy + wh / 2, 50, wx + ww / 2, wy + wh / 2, 560);
  g.addColorStop(0, 'rgba(255, 226, 186, .45)');
  g.addColorStop(1, 'rgba(255, 226, 186, 0)');
  x.fillStyle = g;
  x.fillRect(0, 0, PW, PH);
  g = x.createLinearGradient(0, wy, 0, wy + wh);
  g.addColorStop(0, '#fff1d8');
  g.addColorStop(1, '#ffc993');
  x.fillStyle = g;
  x.fillRect(wx, wy, ww, wh);
  x.fillStyle = '#5a1d33';
  x.fillRect(wx + ww / 2 - 7, wy, 14, wh);
  x.fillRect(wx, wy + wh * 0.42, ww, 14);
  x.strokeStyle = '#5a1d33';
  x.lineWidth = 16;
  x.strokeRect(wx, wy, ww, wh);
  label(x, 'A SHORT FILM · 2018', 26, 118, 'rgba(255, 238, 226, .82)', 10);
  x.font = '400 250px "Gloock", serif';
  x.fillStyle = '#fff1e4';
  x.textBaseline = 'alphabetic';
  x.fillText('MY LIFE', 62, 1300);
  billing(x, ['PRODUCED & DIRECTED BY', 'SUNDOUS JAMO'], 'rgba(255, 238, 226, .9)', 1395);
}

/** Renders every title card to a canvas (also used as images in the page). */
export function renderPosterCanvases() {
  return FILMS.map((f, i) => {
    const [c, x] = makeCanvas(PW, PH);
    f.draw(x);
    addGrain(x, PW, PH, 20, 100 + i);
    return c;
  });
}
