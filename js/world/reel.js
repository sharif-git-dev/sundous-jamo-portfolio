// What the projector is showing: the film, a title card or the credits.
//
// One small shader draws the picture. It is used at full size on the screen and
// inside the clapperboard, and once more at stamp size with mipmaps: that little
// copy colours the light on the walls, the beam and every reflection.

import * as THREE from 'three';
import { SCREEN } from './layout.js';
import { makeCanvas, spacedText, clamp, mulberry32 } from './util.js';

const glsl = /* glsl */ `
uniform float uMode;
uniform float uFade;
uniform float uPause;
uniform float uFlash;
uniform float uSeed;
uniform sampler2D uCard;
uniform sampler2D uCredits;
uniform float uCreditsY;
uniform float uCreditsWin;
uniform sampler2D uVideo;
uniform vec2 uVideoScale;
float phash(vec2 p) {
  vec3 p3 = fract(vec3(p.xyx) * .1031);
  p3 += dot(p3, p3.yzx + 33.33);
  return fract((p3.x + p3.y) * p3.z);
}
vec3 plin(vec3 c) { return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(0.04045, c)); }
/** The picture in linear light; detail adds the weave and grain of a print. */
vec3 picture(vec2 uv, float detail) {
  vec2 weave = (vec2(phash(vec2(uSeed, 1.7)), phash(vec2(2.3, uSeed))) - 0.5) * 0.0007 * detail;
  vec3 col;
  if (uMode < 0.5) {
    col = texture(uVideo, (uv + weave - 0.5) * uVideoScale + 0.5).rgb;
    float l = dot(col, vec3(0.299, 0.587, 0.114));
    // a stopped frame dims a little, and its lights go to amber
    col = mix(col, vec3(l) * vec3(1.06, 1.0, 0.92), uPause * 0.10);
    col *= mix(vec3(1.0), mix(vec3(0.91), vec3(0.97, 0.90, 0.74), smoothstep(0.62, 0.95, l)), uPause);
  } else if (uMode < 1.5) {
    col = texture(uCard, uv + weave * 0.5).rgb;
  } else {
    float v = uCreditsY * (1.0 - uCreditsWin) + (1.0 - uv.y) * uCreditsWin;
    col = texture(uCredits, vec2(uv.x, 1.0 - v)).rgb;
  }
  vec2 q = (uv - 0.5) * vec2(1.15, 1.0);
  col *= 1.0 - 0.38 * dot(q, q) * detail;
  col += (phash(floor(uv * vec2(1500.0, 628.0)) + uSeed * 37.0) - 0.5) * 0.022 * detail;
  col = plin(clamp(col, 0.0, 1.0)) * uFade;
  return mix(col, vec3(1.0, 0.94, 0.86), uFlash);
}
`;

// Cards and credits are drawn in design units (2048 wide) and scaled to the
// device: 1536 px on desktop, 1024 px on phones, to keep GPU memory modest.
const DW = 2048;
const DH = Math.round(DW / 2.39);

function cardCanvas(S, draw) {
  const [c, x] = makeCanvas(Math.round(DW * S), Math.round(DH * S));
  x.scale(S, S);
  const g = x.createRadialGradient(DW / 2, DH * 0.45, 0, DW / 2, DH * 0.45, DW * 0.6);
  g.addColorStop(0, '#1c1215');
  g.addColorStop(1, '#0a0608');
  x.fillStyle = g;
  x.fillRect(0, 0, DW, DH);
  x.textAlign = 'center';
  x.textBaseline = 'middle';
  draw(x);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.NoColorSpace;
  t.anisotropy = 8;
  return t;
}

function cardTitle(x, lines, size = 150, y = DH / 2, sub) {
  x.fillStyle = '#efe3d2';
  x.font = `400 ${size}px "Gloock", serif`;
  const lh = size * 1.08;
  const y0 = y - ((lines.length - 1) * lh) / 2 - (sub ? 40 : 0);
  lines.forEach((l, i) => x.fillText(l, DW / 2, y0 + i * lh));
  if (sub) {
    x.font = '700 34px "Hanken Grotesk", sans-serif';
    x.fillStyle = '#c8963e';
    spacedText(x, sub.toUpperCase(), DW / 2, y0 + (lines.length - 1) * lh + size * 0.95, 12, 'center');
  }
}

/** Projector leader: the lamp on, no picture yet. Warm, blank, a few marks. */
function drawLeader(x) {
  const g = x.createRadialGradient(DW / 2, DH * 0.48, 0, DW / 2, DH * 0.5, DW * 0.62);
  g.addColorStop(0, '#a39079');
  g.addColorStop(0.55, '#76644f');
  g.addColorStop(1, '#3b3027');
  x.fillStyle = g;
  x.fillRect(0, 0, DW, DH);
  x.strokeStyle = 'rgba(32, 22, 15, .14)';
  x.lineWidth = 5;
  for (const r of [250, 292]) {
    x.beginPath();
    x.arc(DW / 2, DH / 2, r, 0, Math.PI * 2);
    x.stroke();
  }
  x.beginPath();
  x.moveTo(DW / 2, 70); x.lineTo(DW / 2, DH - 70);
  x.moveTo(DW / 2 - 470, DH / 2); x.lineTo(DW / 2 + 470, DH / 2);
  x.stroke();
  const rand = mulberry32(77);
  for (let i = 0; i < 9; i++) {
    const sx = rand() * DW;
    x.strokeStyle = `rgba(255, 246, 230, ${0.05 + rand() * 0.08})`;
    x.lineWidth = 1 + rand() * 2;
    x.beginPath();
    x.moveTo(sx, rand() * DH * 0.3);
    x.lineTo(sx + (rand() - 0.5) * 12, DH * (0.6 + rand() * 0.4));
    x.stroke();
  }
  for (let i = 0; i < 60; i++) {
    x.fillStyle = `rgba(28, 20, 14, ${0.1 + rand() * 0.25})`;
    x.beginPath();
    x.arc(rand() * DW, rand() * DH, 1 + rand() * 3.5, 0, Math.PI * 2);
    x.fill();
  }
}

function makeCards(S) {
  return {
    black: cardCanvas(S, () => {}),
    now: cardCanvas(S, (x) => cardTitle(x, ['Now showing'], 190, DH / 2, 'On the wall to your right')),
    about: cardCanvas(S, (x) => cardTitle(x, ['Every film begins', 'long before the camera rolls.'], 128)),
    leader: cardCanvas(S, drawLeader),
    // a quieter leader for narrow screens, where text crosses the picture
    dim: cardCanvas(S, (x) => { drawLeader(x); x.fillStyle = 'rgba(8, 5, 4, .62)'; x.fillRect(0, 0, DW, DH); }),
  };
}

const CREDIT_ROLES = [
  'Documentary research',
  'Script & editorial research',
  'Story research & narrative development',
  'Interview research & question writing',
  'Podcast & TV programme preparation',
  'Production & project coordination',
  'Creative team communication',
  'Research documentation & reporting',
  'Media monitoring & analysis',
  'Workshop & activity coordination',
];

function makeCredits(S) {
  const H = 4800;
  const [c, x] = makeCanvas(Math.round(DW * S), Math.round(H * S));
  x.scale(S, S);
  x.fillStyle = '#070405';
  x.fillRect(0, 0, DW, H);
  x.textBaseline = 'middle';
  const mid = DW / 2;
  let y = DH + 260;
  const ivory = '#efe3d2';
  const soft = '#b59f8a';
  const brass = '#c8963e';

  x.textAlign = 'center';
  x.font = '700 34px "Hanken Grotesk", sans-serif';
  x.fillStyle = soft;
  spacedText(x, 'A PORTFOLIO OF THE WORK OF', mid, y, 12, 'center');
  y += 120;
  x.font = '400 150px "Gloock", serif';
  x.fillStyle = ivory;
  x.fillText('Sundous Jamo', mid, y);
  y += 260;

  for (const role of CREDIT_ROLES) {
    x.font = '700 32px "Hanken Grotesk", sans-serif';
    x.fillStyle = soft;
    spacedText(x, role.toUpperCase(), mid - 46, y, 6, 'right');
    x.font = '400 58px "Gloock", serif';
    x.fillStyle = ivory;
    x.textAlign = 'left';
    x.fillText('Sundous Jamo', mid + 46, y + 2);
    x.textAlign = 'center';
    y += 112;
  }

  y += 120;
  x.font = '700 32px "Hanken Grotesk", sans-serif';
  x.fillStyle = brass;
  spacedText(x, 'LANGUAGES', mid, y, 12, 'center');
  y += 90;
  x.font = '400 66px "Gloock", serif';
  x.fillStyle = ivory;
  x.fillText('Arabic · Turkish · English', mid, y);

  y += 200;
  x.font = '700 32px "Hanken Grotesk", sans-serif';
  x.fillStyle = brass;
  spacedText(x, 'SELECTED COLLABORATIONS', mid, y, 12, 'center');
  y += 90;
  x.font = '400 62px "Gloock", serif';
  x.fillStyle = ivory;
  for (const org of ['Syrian Film Initiative', 'Sawt', 'Heinrich Böll Foundation, Beirut Office', 'Manbarhun']) {
    x.fillText(org, mid, y);
    y += 92;
  }

  // the end card sits alone, centred in the final window
  const endY = H - DH / 2;
  x.font = '400 170px "Gloock", serif';
  x.fillStyle = ivory;
  x.fillText('To be continued…', mid, endY - 24);
  x.font = '700 32px "Hanken Grotesk", sans-serif';
  x.fillStyle = brass;
  spacedText(x, 'THANK YOU FOR WATCHING', mid, endY + 118, 12, 'center');

  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.NoColorSpace;
  t.anisotropy = 8;
  return { texture: t, win: DH / H };
}

/** @param reel  a video of your own; without one the built-in dusk film plays */
export function buildReel({ renderer, reel, mobile }) {
  const K = mobile ? 0.5 : 0.75;
  const cards = makeCards(K);
  const credits = makeCredits(K);
  const own = !!reel;
  const url = reel || 'assets/film/reel.mp4';

  const blank = new THREE.DataTexture(new Uint8Array([0, 0, 0, 255]), 1, 1);
  blank.needsUpdate = true;
  const uniforms = {
    uMode: { value: 1 }, uFade: { value: 1 }, uPause: { value: 0 }, uFlash: { value: 0 }, uSeed: { value: 0 },
    uCard: { value: cards.black }, uCredits: { value: credits.texture }, uCreditsY: { value: 0 }, uCreditsWin: { value: credits.win },
    uVideo: { value: blank }, uVideoScale: { value: new THREE.Vector2(1, 1) },
  };
  const fit = (w, h) => {
    const va = w / h, sa = SCREEN.w / SCREEN.h;
    uniforms.uVideoScale.value.set(va > sa ? sa / va : 1, va > sa ? 1 : va / sa);
  };

  const video = document.createElement('video');
  Object.assign(video, { muted: true, loop: true, playsInline: true, preload: 'none', src: url });
  video.setAttribute('muted', '');
  video.setAttribute('playsinline', '');
  const moving = new THREE.VideoTexture(video);
  moving.colorSpace = THREE.NoColorSpace;
  let live = false;
  const useVideo = () => {
    if (live || !video.videoWidth) return;
    live = true;
    fit(video.videoWidth, video.videoHeight);
    uniforms.uVideo.value = moving;
  };
  video.addEventListener('playing', useVideo);
  video.addEventListener('timeupdate', () => { if (video.readyState >= 2) useVideo(); });

  // a still stands in until the film can run, and if it never does
  const still = new Image();
  const ready = new Promise((resolve) => {
    still.onload = () => {
      const t = new THREE.Texture(still);
      t.colorSpace = THREE.NoColorSpace;
      t.generateMipmaps = false;
      t.minFilter = THREE.LinearFilter;
      t.needsUpdate = true;
      if (!live) { fit(still.naturalWidth, still.naturalHeight); uniforms.uVideo.value = t; }
      resolve();
    };
    still.onerror = resolve;
    if (own) { video.addEventListener('loadeddata', () => { useVideo(); resolve(); }, { once: true }); video.addEventListener('error', resolve, { once: true }); } else still.src = 'assets/film/reel.jpg';
  });

  // the stamp-size copy that lights the room
  const light = new THREE.WebGLRenderTarget(256, 108, {
    type: THREE.HalfFloatType, depthBuffer: false, generateMipmaps: true,
    minFilter: THREE.LinearMipmapLinearFilter, magFilter: THREE.LinearFilter,
  });
  const tri = new THREE.BufferGeometry();
  tri.setAttribute('position', new THREE.BufferAttribute(new Float32Array([-1, -1, 0, 3, -1, 0, -1, 3, 0]), 3));
  const quad = new THREE.Mesh(tri, new THREE.ShaderMaterial({
    glslVersion: THREE.GLSL3, uniforms, depthTest: false, depthWrite: false,
    vertexShader: 'out vec2 vUv;\nvoid main() { vUv = position.xy * 0.5 + 0.5; gl_Position = vec4(position.xy, 0.0, 1.0); }',
    fragmentShader: `${glsl}\nin vec2 vUv;\nout vec4 outColor;\nvoid main() { outColor = vec4(picture(vUv, 0.0), 1.0); }`,
  }));
  quad.frustumCulled = false;
  const qs = new THREE.Scene();
  qs.add(quad);
  const qc = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);

  const state = { mode: 'card', card: 'black', playing: false, filmTime: 0, flash: 0, clock: 0 };
  const cut = (v = 0.16) => { state.flash = Math.max(state.flash, v); };

  return {
    glsl, uniforms, light, video, state, ready, copy: quad.material,
    textures: [...Object.values(cards), credits.texture],
    /** Starts the download; the slate goes first. */
    load() { if (video.preload !== 'auto') { video.preload = 'auto'; if (video.paused) video.load(); } },
    setFilm() {
      if (state.mode !== 'film') { state.mode = 'film'; uniforms.uMode.value = 0; cut(); }
    },
    setCard(key) {
      if (state.mode !== 'card' || state.card !== key) {
        state.mode = 'card';
        state.card = key;
        uniforms.uMode.value = 1;
        uniforms.uCard.value = cards[key];
        cut();
      }
    },
    setCredits(p) {
      if (state.mode !== 'credits') { state.mode = 'credits'; uniforms.uMode.value = 2; cut(); }
      uniforms.uCreditsY.value = clamp(p);
    },
    play() {
      state.playing = true;
      return video.play().then(() => true, () => false);
    },
    pause() {
      state.playing = false;
      video.pause();
    },
    flash: cut,
    /** Moves the film on and redraws the copy that lights the room. */
    update(dt) {
      if (state.playing) state.filmTime += dt;
      state.clock += dt;
      uniforms.uSeed.value = Math.floor(state.clock * 24) % 997;
      state.flash = Math.max(0, state.flash - dt * 2.2);
      uniforms.uFlash.value = state.flash * state.flash * 4;
      const t = renderer.getRenderTarget();
      renderer.setRenderTarget(light);
      renderer.render(qs, qc);
      renderer.setRenderTarget(t);
    },
  };
}
