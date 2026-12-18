// The picture house. Geometry and light were made in Blender (see source/blender):
// every group of lamps is baked into its own light map, so each one can be faded
// on its own while the film's colours play across the whole room.

import * as THREE from 'three';
import { SCREEN, BOOTH } from './layout.js';
import { makeCanvas, spacedText } from './util.js';
import { TONE } from './post.js';

const ASSETS = 'assets/cinema/';

/* ---------------- loading ---------------- */

async function unpack(buf) {
  const b = new Uint8Array(buf);
  if (b[0] !== 0x1f || b[1] !== 0x8b) return buf;           // the server already unpacked it
  return new Response(new Blob([buf]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();
}

function reader(buf) {
  const n = new DataView(buf).getUint32(0, true);
  const head = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, n)));
  const b = new Uint8Array(buf, 4 + n);
  const u16 = (off, len, fn) => {
    let acc = 0;
    for (let i = 0; i < len; i++) {
      const z = b[off + i] | (b[off + len + i] << 8);
      acc = (acc + ((z >>> 1) ^ -(z & 1))) & 0xffff;
      fn(i, acc);
    }
  };
  const i8 = (off, len, fn) => {
    let acc = 0;
    for (let i = 0; i < len; i++) { acc = (acc + b[off + i]) & 0xff; fn(i, (acc << 24) >> 24); }
  };
  const u24 = (off, len, out) => {
    let acc = 0;
    for (let i = 0; i < len; i++) {
      const z = b[off + i] | (b[off + len + i] << 8) | (b[off + 2 * len + i] << 16);
      acc += (z >>> 1) ^ -(z & 1);
      out[i] = acc;
    }
  };
  const geometry = (group, mat) => {
    const g = head.groups[group];
    const e = g.mats[mat];
    const pos = new Float32Array(e.v * 3);
    const nor = new Int8Array(e.v * 4);
    const uv = new Float32Array(e.v * 2);
    const lm = new Uint16Array(e.v * 2);
    for (let k = 0; k < 3; k++) {
      const lo = g.min[k], s = g.span[k] / 65535;
      u16(e.p[k], e.v, (i, v) => { pos[i * 3 + k] = lo + v * s; });
      i8(e.n[k], e.v, (i, v) => { nor[i * 4 + k] = v; });
    }
    for (let k = 0; k < 2; k++) {
      const lo = e.uv[k], s = e.uv[2 + k] / 65535;
      u16(e.t[k], e.v, (i, v) => { uv[i * 2 + k] = lo + v * s; });
      u16(e.l[k], e.v, (i, v) => { lm[i * 2 + k] = v; });
    }
    const idx = e.v < 65536 ? new Uint16Array(e.i) : new Uint32Array(e.i);
    u24(e.x, e.i, idx);
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    geo.setAttribute('normal', new THREE.BufferAttribute(nor, 4, true));
    geo.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
    geo.setAttribute('lm', new THREE.BufferAttribute(lm, 2, true));
    geo.setIndex(new THREE.BufferAttribute(idx, 1));
    return geo;
  };
  return { head, geometry };
}

async function bitmap(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url}: ${r.status}`);
  return createImageBitmap(await r.blob(), { imageOrientation: 'flipY', premultiplyAlpha: 'none', colorSpaceConversion: 'none' });
}

function texture(bmp, { repeat = false, srgb = false, mips = true, aniso = 1 } = {}) {
  const t = new THREE.Texture(bmp);
  t.flipY = false;
  t.generateMipmaps = mips;
  t.minFilter = mips ? THREE.LinearMipmapLinearFilter : THREE.LinearFilter;
  t.magFilter = THREE.LinearFilter;
  t.wrapS = t.wrapT = repeat ? THREE.RepeatWrapping : THREE.ClampToEdgeWrapping;
  t.colorSpace = srgb ? THREE.SRGBColorSpace : THREE.NoColorSpace;
  t.anisotropy = aniso;
  t.needsUpdate = true;
  return t;
}

const SURFACES = ['wood', 'stage', 'carpet', 'pleat', 'velvet', 'plaster', 'gold'];
const LIGHT = ['room-s', 'room-h', 'room-t', 'room-px', 'room-f', 'seats-s', 'seats-h', 'seats-px', 'seats-f'];
const PANOS = ['env-s', 'env-h', 'env-t', 'env-px', 'env-f'];

/** Everything the room needs, fetched and unpacked off the main thread. */
export async function loadCinema({ mobile, onProgress = () => {} }) {
  const jobs = [];
  let done = 0;
  const track = (p) => { jobs.push(p); p.then(() => onProgress(++done / jobs.length), () => {}); return p; };
  const suffix = mobile ? '-s' : '';
  const geo = track(fetch(`${ASSETS}cinema.bin`).then((r) => r.arrayBuffer()).then(unpack));
  const ranges = track(fetch(`${ASSETS}light.json`).then((r) => r.json()));
  const maps = {};
  for (const s of SURFACES) {
    track(bitmap(`${ASSETS}${s}.webp`).then((b) => { maps[s] = b; }));
    if (s !== 'carpet') track(bitmap(`${ASSETS}${s}-n.webp`).then((b) => { maps[`${s}-n`] = b; }));
  }
  for (const l of LIGHT) track(bitmap(`${ASSETS}lm-${l}${suffix}.webp`).then((b) => { maps[l] = b; }));
  for (const e of PANOS) track(bitmap(`${ASSETS}${e}.webp`).then((b) => { maps[e] = b; }));
  await Promise.all(jobs);
  return { geo: await geo, ranges: await ranges, maps };
}

/* ---------------- shading ---------------- */

const surfaceVert = /* glsl */ `
in vec2 lm;
#ifdef SEATS
in vec4 aSeat;
in vec2 aTile;
uniform float uTiles;
#endif
out vec3 vP;
out vec3 vN;
out vec2 vUv;
out vec2 vLm;
void main() {
  vec3 p = position, n = normal;
  vLm = lm;
  #ifdef SEATS
  float c = cos(aSeat.w), s = sin(aSeat.w);
  p = vec3(c * p.x + s * p.z, p.y, c * p.z - s * p.x) + aSeat.xyz;
  n = vec3(c * n.x + s * n.z, n.y, c * n.z - s * n.x);
  vLm = (lm + aTile) / uTiles;
  #endif
  vP = p;
  vN = n;
  vUv = uv;
  gl_Position = projectionMatrix * viewMatrix * vec4(p, 1.0);
}
`;

const LEVELS = /* glsl */ `
uniform float uHouse;
uniform float uWave;
uniform float uStage;
uniform float uPractical;
uniform float uPoster[5];
uniform vec3 uCove;
uniform vec3 uDown;
// the lamps along the walls come on in pairs, one after another
float houseAt(float z) { return uHouse * smoothstep(0.0, 3.2, uWave - z); }
float posterAt(float z) {
  float k = clamp((z + 5.0) / 2.8, 0.0, 4.0);
  float f = smoothstep(0.32, 0.68, fract(k));
  int i = int(floor(k));
  return mix(uPoster[i], uPoster[min(i + 1, 4)], f);
}
vec3 fillAt(float y) { return mix(uDown, uCove, smoothstep(5.2, 8.4, y)); }
`;

const ENV = /* glsl */ `
const vec3 BOX_LO = vec3(-8.95, 0.0, -11.82);
const vec3 BOX_HI = vec3(8.95, 9.9, 13.95);
const vec3 BOX_C = vec3(0.0, 4.4, 0.0);
vec3 boxHit(vec3 p, vec3 d) {
  vec3 inv = 1.0 / (d + vec3(1e-5) * step(abs(d), vec3(1e-5)));
  vec3 a = (BOX_LO - p) * inv, b = (BOX_HI - p) * inv;
  vec3 m = max(a, b);
  return p + d * max(0.0, min(m.x, min(m.y, m.z)));
}
vec2 dirToUv(vec3 d) {
  return vec2(atan(d.x, -d.z) / 6.2831853 + 0.5, asin(clamp(d.y / length(d), -1.0, 1.0)) / 3.1415927 + 0.5);
}
`;

const surfaceFrag = /* glsl */ `
uniform sampler2D tS;
uniform sampler2D tH;
uniform sampler2D tP;
uniform sampler2D tF;
#ifdef STAGE_LIGHT
uniform sampler2D tT;
uniform float uRangeT;
#endif
uniform vec4 uRange;
uniform sampler2D tFilm;
uniform sampler2D tEnv;
uniform float uFilmGain;
uniform vec3 uColor;
uniform vec4 uSurface;                     // roughness, reflectance, sheen, relief
uniform float uTile;
#ifdef MAP
uniform sampler2D tMap;
#endif
#ifdef RELIEF
uniform sampler2D tNrm;
#endif
${LEVELS}
${ENV}
in vec3 vP;
in vec3 vN;
in vec2 vUv;
in vec2 vLm;
out vec4 outColor;

vec3 lit(sampler2D t, float lod, float r) { vec3 c = textureLod(t, vLm, lod).rgb; c *= c; return c * c * r; }
float lum(vec3 c) { return dot(c, vec3(0.2126, 0.7152, 0.0722)); }
// how much a small relief turns a surface towards or away from a lamp
float relief(vec3 n, vec3 g, vec3 l, float k) {
  return clamp(1.0 - k + k * (max(dot(n, l), 0.0) + 0.06) / (max(dot(g, l), 0.0) + 0.06), 0.25, 2.2);
}
void main() {
  vec3 V = normalize(cameraPosition - vP);
  vec3 g = normalize(vN);
  if (!gl_FrontFacing) g = -g;
  vec3 n = g;
  float rough = uSurface.x;
  vec2 uv = vUv / uTile;
  #ifdef RELIEF
  {
    vec3 t = texture(tNrm, uv).rgb;
    vec2 nxy = (t.rg * 2.0 - 1.0) * uSurface.w;
    vec3 dp1 = dFdx(vP), dp2 = dFdy(vP);
    vec2 d1 = dFdx(uv), d2 = dFdy(uv);
    vec3 a = cross(dp2, g), b = cross(g, dp1);
    vec3 T = a * d1.x + b * d2.x, B = a * d1.y + b * d2.y;
    float inv = inversesqrt(max(max(dot(T, T), dot(B, B)), 1e-20));
    n = normalize(T * inv * nxy.x + B * inv * nxy.y + g * sqrt(max(0.05, 1.0 - dot(nxy, nxy))));
    #ifdef ROUGH_MAP
    rough = t.b;
    #endif
  }
  #endif
  vec3 base = uColor;
  #ifdef MAP
  base *= texture(tMap, uv).rgb;
  #endif

  // ---- light that reaches this spot, lamp group by lamp group
  vec2 px = vLm * vec2(textureSize(tS, 0));
  vec2 ax = dFdx(px), ay = dFdy(px);
  float lod = clamp(0.5 * log2(max(max(dot(ax, ax), dot(ay, ay)), 1e-6)), 0.0, MAX_LOD);
  vec3 film = textureLod(tFilm, vec2(0.5) + vec2(clamp(vP.x / 9.0, -1.0, 1.0) * 0.26, clamp((vP.y - 4.0) / 5.0, -1.0, 1.0) * 0.20), FILM_LOD).rgb * uFilmGain;
  float house = houseAt(vP.z);
  float zi = clamp(floor((vP.z + 6.4) / 2.8 + 0.5), 0.0, 6.0) * 2.8 - 6.4;
  vec3 lampPos = vec3(sign(vP.x) * 8.66, min(clamp((zi + 6.625) / 1.25, 0.0, 11.0) * 0.24 + 3.40, 6.6), zi);
  float pk = smoothstep(4.0, 7.0, vP.x);
  float pz = clamp(floor((vP.z + 5.0) / 2.8 + 0.5), 0.0, 4.0) * 2.8 - 5.0;
  vec3 toS = normalize(vec3(clamp(vP.x * 0.4, -4.5, 4.5), 4.95, -11.8) - vP);
  vec3 toH = normalize(lampPos - vP);
  vec3 toP = normalize(mix(vec3(vP.x * 0.9, vP.y + 4.0, vP.z - 0.5), vec3(8.70, clamp((pz + 6.625) / 1.25, 0.0, 11.0) * 0.24 + 4.25, pz), pk) - vP);

  vec3 L = lit(tS, lod, uRange.x) * film * relief(n, g, toS, 0.6);
  L += lit(tH, lod, uRange.y) * house * relief(n, g, toH, 0.75);
  L += lit(tP, lod, uRange.z) * mix(uPractical, posterAt(vP.z), pk) * relief(n, g, toP, 0.6);
  L += lit(tF, lod, uRange.w) * fillAt(vP.y) * relief(n, g, vec3(0.0, 1.0, 0.0), 0.3);
  #ifdef STAGE_LIGHT
  L += lit(tT, lod, uRangeT) * uStage * relief(n, g, normalize(vec3(vP.x, 0.96, -9.5) - vP), 0.75);
  #endif

  // ---- what it mirrors
  float nv = clamp(dot(n, V), 0.0, 1.0);
  vec3 col;
  float spec = uSurface.y;
  #if defined(METAL) || defined(GLOSS)
  vec3 R = reflect(-V, n);
  vec3 hit = boxHit(vP, R) - BOX_C;
  float al = rough * rough;
  float elod = clamp(log2(1.0 + al * ENV_W * 0.42), 0.0, 7.0);
  vec3 env = textureLod(tEnv, dirToUv(hit), elod).rgb;
  float around = lum(textureLod(tEnv, vec2(0.5), 9.0).rgb) + 1e-4;
  float open = clamp(lum(L) / around * 1.1 + 0.16, 0.0, 1.0);
  #endif
  #ifdef METAL
  vec3 F = base + (1.0 - base) * pow(1.0 - nv, 5.0) * (1.0 - rough);
  // right beside a lamp the metal would burn out: hold it back, as film does
  vec3 D = L / (1.0 + 0.30 * max(L.r, max(L.g, L.b)));
  col = F * mix(env * open, D, 0.30 + 0.35 * rough);
  #else
  col = base * L;
  #ifdef GLOSS
  vec4 r = rough * vec4(-1.0, -0.0275, -0.572, 0.022) + vec4(1.0, 0.0425, 1.04, -0.04);
  float a004 = min(r.x * r.x, exp2(-9.28 * nv)) * r.x + r.y;
  vec2 ab = vec2(-1.04, 1.04) * a004 + r.zw;
  col += env * open * (spec * ab.x + ab.y);
  #endif
  #endif
  #ifdef SHEEN
  // the nap of velvet catches light at its edges
  float f = pow(1.0 - nv, 2.6);
  col += uSurface.z * L * mix(base * 5.0, vec3(0.42, 0.13, 0.14), 0.5) * f;
  col *= 0.82 + 0.18 * nv;
  #endif
  #ifdef FRINGE
  // bullion: twisted threads hanging from a braid
  float th = vUv.x / 0.0125;
  float v = vUv.y;
  float id = floor(th);
  float rnd = fract(sin(id * 127.1) * 43758.5453);
  if (v < 0.006 + rnd * 0.010) discard;
  float x = fract(th) * 2.0 - 1.0;
  float twist = 0.72 + 0.28 * sin((v * 420.0 + x * 1.6) + rnd * 6.0);
  float round = sqrt(max(0.0, 1.0 - x * x));
  col *= mix(0.16 + 0.95 * round * twist, 0.75 + 0.25 * sin(vUv.x * 900.0) * sin(v * 700.0), smoothstep(0.100, 0.104, v));
  #endif
  outColor = vec4(max(col, 0.0), 1.0);
}
`;

const printFrag = /* glsl */ `
uniform sampler2D tS;
uniform sampler2D tH;
uniform sampler2D tP;
uniform sampler2D tF;
uniform vec4 uRange;
uniform sampler2D tFilm;
uniform sampler2D tEnv;
uniform float uFilmGain;
uniform sampler2D tMap;
uniform vec2 uSize;
uniform float uHover;
${LEVELS}
${ENV}
in vec3 vP;
in vec3 vN;
in vec2 vUv;
in vec2 vLm;
out vec4 outColor;
vec3 lit(sampler2D t, float r) { vec3 c = textureLod(t, vLm, 0.0).rgb; c *= c; return c * c * r; }
void main() {
  vec3 V = normalize(cameraPosition - vP);
  vec3 n = normalize(vN);
  vec3 film = textureLod(tFilm, vec2(0.62, 0.45), FILM_LOD).rgb * uFilmGain;
  vec3 L = lit(tS, uRange.x) * film + lit(tH, uRange.y) * houseAt(vP.z) + lit(tP, uRange.z) * posterAt(vP.z) * (1.0 + 0.35 * uHover) + lit(tF, uRange.w) * fillAt(vP.y);
  vec2 uv = vUv / uSize;
  vec3 ink = texture(tMap, uv).rgb;
  #ifdef PLATE
  // engraved brass: the letters are cut in and darkened
  float cut = ink.r;
  vec3 hit = boxHit(vP, reflect(-V, n)) - BOX_C;
  vec3 env = textureLod(tEnv, dirToUv(hit), 5.0).rgb;
  vec3 col = mix(vec3(0.78, 0.53, 0.24) * (L * 0.75 + env * 0.35), vec3(0.030, 0.018, 0.010) * L, cut);
  #else
  // a paper print behind glass
  vec3 col = (ink * 0.92 + 0.012) * L;
  float nv = clamp(dot(n, V), 0.0, 1.0);
  vec3 hit = boxHit(vP, reflect(-V, n)) - BOX_C;
  vec3 env = textureLod(tEnv, dirToUv(hit), 1.6).rgb;
  col += env * (0.035 + 0.965 * pow(1.0 - nv, 5.0)) * 0.85;
  #endif
  outColor = vec4(col, 1.0);
}
`;

const glowFrag = /* glsl */ `
uniform vec3 uColor;
uniform float uGain;
uniform sampler2D tFilm;
uniform float uFilmGain;
uniform float uBeam;
uniform float uExit;
uniform sampler2D tSign;
${LEVELS}
in vec3 vP;
in vec3 vN;
in vec2 vUv;
in vec2 vLm;
out vec4 outColor;
void main() {
  vec3 V = normalize(cameraPosition - vP);
  float nv = abs(dot(normalize(vN), V));
  vec3 c = uColor * uGain;
  #if GLOW == 0            // frosted glass on the walls: hottest where the bulb sits
  float zi = clamp(floor((vP.z + 6.4) / 2.8 + 0.5), 0.0, 6.0) * 2.8 - 6.4;
  float yi = min(clamp(floor((zi + 6.625) / 1.25), 0.0, 11.0) * 0.24 + 3.45, 6.6);
  vec2 q = vec2(length(vec2(abs(vP.x) - 8.804, vP.z - zi)), vP.y - yi - 0.02);
  float k = pow(0.029 / (0.0145 + dot(q, q)), 1.45) * (0.30 + 0.70 * pow(nv, 1.5));
  c = mix(vec3(1.0, 0.40, 0.11), vec3(1.0, 0.70, 0.40), clamp(k, 0.0, 1.0)) * k * uGain * houseAt(vP.z) + vec3(0.010, 0.007, 0.005);
  #elif GLOW == 1          // footlights
  c *= uStage;
  #elif GLOW == 2          // cove and ceiling lamps
  c = uGain * (uColor.r > 0.5 ? uDown : uCove);
  #elif GLOW == 3          // picture lights
  c *= posterAt(vP.z);
  #elif GLOW == 4          // steps and aisles
  c *= uPractical;
  #elif GLOW == 5          // the projector's window
  vec2 q = vP.xy - vec2(${BOOTH.x.toFixed(3)}, ${BOOTH.y.toFixed(3)});
  float lens = 40.0 * exp(-dot(q, q) * 190.0) + 3.2 * exp(-dot(q, q) * 14.0) + 0.5;
  c = (textureLod(tFilm, vec2(0.5), 9.0).rgb * uFilmGain * 1.6 + vec3(0.55, 0.50, 0.46)) * lens * uBeam + vec3(0.10, 0.065, 0.035) * uPractical;
  #elif GLOW == 6          // the way out
  vec3 s = texture(tSign, vUv / vec2(0.82, 0.30)).rgb;
  c = s * uGain * (0.55 + uExit) * uPractical;
  #endif
  outColor = vec4(c, 1.0);
}
`;

const envFrag = /* glsl */ `
uniform sampler2D tES;
uniform sampler2D tEH;
uniform sampler2D tET;
uniform sampler2D tEP;
uniform sampler2D tEF;
uniform float uER[5];
uniform sampler2D tFilm;
uniform float uFilmGain;
uniform float uScreenGain;
${LEVELS}
${ENV}
in vec2 vUv;
out vec4 outColor;
vec3 lit(sampler2D t, float r) { vec3 c = texture(t, vUv).rgb; c *= c; return c * c * r; }
void main() {
  float lon = (vUv.x - 0.5) * 6.2831853, lat = (vUv.y - 0.5) * 3.1415927;
  vec3 d = vec3(sin(lon) * cos(lat), sin(lat), -cos(lon) * cos(lat));
  vec3 h = boxHit(BOX_C, d);
  vec3 avg = textureLod(tFilm, vec2(0.5), 9.0).rgb * uFilmGain;
  vec2 s = (h.xy - vec2(${SCREEN.x.toFixed(2)}, ${SCREEN.y.toFixed(3)})) / vec2(${SCREEN.w.toFixed(3)}, ${SCREEN.h.toFixed(4)}) + 0.5;
  bool onScreen = h.z < -11.7 && all(greaterThan(s, vec2(0.0))) && all(lessThan(s, vec2(1.0)));
  vec3 c = onScreen ? textureLod(tFilm, s, 1.0).rgb * uScreenGain : lit(tES, uER[0]) * avg;
  if (!onScreen) {
    c += lit(tEH, uER[1]) * houseAt(h.z);
    c += lit(tET, uER[2]) * uStage;
    c += lit(tEP, uER[3]) * mix(uPractical, posterAt(h.z), smoothstep(4.0, 7.0, h.x));
    c += lit(tEF, uER[4]) * fillAt(h.y);
  }
  outColor = vec4(c, 1.0);
}
`;

const quadVert = /* glsl */ `
out vec2 vUv;
void main() { vUv = position.xy * 0.5 + 0.5; gl_Position = vec4(position.xy, 0.0, 1.0); }
`;

const screenVert = /* glsl */ `
out vec2 vUv;
out vec3 vP;
void main() { vUv = uv; vP = (modelMatrix * vec4(position, 1.0)).xyz; gl_Position = projectionMatrix * viewMatrix * vec4(vP, 1.0); }
`;

function signTexture() {
  const [c, x] = makeCanvas(820, 300);
  x.fillStyle = '#021008';
  x.fillRect(0, 0, 820, 300);
  x.fillStyle = '#39ff9a';
  x.font = '700 190px "Hanken Grotesk", sans-serif';
  x.textBaseline = 'middle';
  spacedText(x, 'EXIT', 410, 160, 26, 'center');
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 8;
  return t;
}

function plateTexture([title, sub]) {
  const [c, x] = makeCanvas(1024, 243);
  x.fillStyle = '#000';
  x.fillRect(0, 0, 1024, 243);
  x.fillStyle = '#fff';
  x.textBaseline = 'middle';
  let size = 92;
  do { x.font = `400 ${size}px "Gloock", serif`; size -= 2; } while (x.measureText(title).width > 900 && size > 30);
  spacedText(x, title, 512, 98, 1, 'center');
  x.font = '700 34px "Hanken Grotesk", sans-serif';
  spacedText(x, sub, 512, 180, 8, 'center');
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.NoColorSpace;
  t.anisotropy = 8;
  return t;
}

/* ---------------- paint ---------------- */

// colour map, metres per tile, roughness (0: from the map), reflectance, sheen, relief, flags
const PAINT = {
  velvet: { map: 'velvet', tile: 0.9, r: [0.8, 0.04, 1.0, 0.8], f: ['SHEEN'], tint: [1.05, 0.95, 0.95] },
  pleat: { map: 'pleat', tile: 0.62, r: [0.75, 0.04, 0.35, 1.0], f: ['SHEEN'], tint: [0.92, 1.0, 1.0] },
  wood: { map: 'wood', tile: 1.15, r: [0, 0.045, 0, 1.0], f: ['GLOSS'], tint: [0.95, 0.88, 0.82] },
  stage: { map: 'stage', tile: 2.4, r: [0, 0.05, 0, 0.8], f: ['GLOSS'] },
  carpet: { map: 'carpet', tile: 1.7, r: [1, 0, 0.25, 0], f: ['SHEEN'] },
  plaster: { map: 'plaster', tile: 1.4, r: [0.55, 0.035, 0, 0.7], f: ['GLOSS'] },
  ceiling: { map: 'plaster', tile: 2.2, r: [0.9, 0, 0, 0.5], f: [], tint: [0.44, 0.30, 0.40] },
  gold: { map: 'gold', tile: 0.55, r: [0, 1, 0, 0.8], f: ['METAL'], tint: [0.96, 0.93, 0.90] },
  brass: { tile: 0.25, nrm: 'gold', r: [0.24, 1, 0, 0.25], f: ['METAL'], tint: [0.74, 0.50, 0.225] },
  iron: { tile: 1, r: [0.42, 0.045, 0, 0], f: ['GLOSS'], tint: [0.018, 0.016, 0.016] },
  black: { tile: 1, r: [1, 0, 0.12, 0], f: ['SHEEN'], tint: [0.006, 0.005, 0.0055] },
  shell: { tile: 1, r: [0.5, 0.04, 0, 0], f: [], tint: [0.72, 0.64, 0.52] },
  fringe: { tile: 1, r: [0.5, 1, 0, 0], f: ['FRINGE'], tint: [0.62, 0.40, 0.15] },
};
const ROOM_PAINT = ['velvet', 'pleat', 'wood', 'stage', 'carpet', 'plaster', 'ceiling', 'gold', 'brass', 'black', 'shell', 'fringe'];
const SEAT_PAINT = ['velvet', 'wood', 'iron'];
// which glow, its colour and how strong
const LAMPS = {
  e_glass: [0, [1, 0.6, 0.3], 3.1], e_foot: [1, [1, 0.60, 0.28], 7], e_cove: [2, [0, 0, 0], 5], e_down: [2, [1, 1, 1], 14], e_lamp: [3, [1, 0.74, 0.46], 5],
  e_step: [4, [1, 0.55, 0.22], 1.5], e_aisle: [4, [1, 0.58, 0.25], 2.6], e_port: [4, [1, 0.50, 0.20], 0.10], e_booth: [5, [1, 1, 1], 1], e_exit: [6, [1, 1, 1], 1.5],
};
const FILM_LOD = '5.0';

/** An empty shape, laid out in memory like the real ones. */
function emptyShape(seats) {
  const g = seats ? new THREE.InstancedBufferGeometry() : new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(new Float32Array(9), 3));
  g.setAttribute('normal', new THREE.BufferAttribute(new Int8Array(12), 4, true));
  g.setAttribute('uv', new THREE.BufferAttribute(new Float32Array(6), 2));
  g.setAttribute('lm', new THREE.BufferAttribute(new Uint16Array(6), 2, true));
  if (seats) {
    g.setAttribute('aSeat', new THREE.InstancedBufferAttribute(new Float32Array(4), 4));
    g.setAttribute('aTile', new THREE.InstancedBufferAttribute(new Float32Array(2), 2));
    g.instanceCount = 1;
  }
  g.setIndex(new THREE.BufferAttribute(new Uint16Array([0, 1, 2]), 1));
  return g;
}

/** Every shader of the room, without the room. They need none of its files, so they are
    made ready while those are still on their way; fill() hands over the pictures. */
export function mixPaint({ renderer, reel, posterCanvases, films, mobile }) {
  const aniso = Math.min(mobile ? 4 : 12, renderer.capabilities.getMaxAnisotropy());
  const envW = mobile ? 512 : 1024;
  const env = new THREE.WebGLRenderTarget(envW, envW / 2, {
    type: THREE.HalfFloatType, depthBuffer: false, generateMipmaps: true,
    minFilter: THREE.LinearMipmapLinearFilter, magFilter: THREE.LinearFilter, wrapS: THREE.RepeatWrapping,
  });

  // one set of switches for the whole building
  const U = {
    uHouse: { value: 0 }, uWave: { value: 30 }, uStage: { value: 0 }, uPractical: { value: 0 }, uPoster: { value: [0, 0, 0, 0, 0] },
    uCove: { value: new THREE.Color(0, 0, 0) }, uDown: { value: new THREE.Color(0, 0, 0) },
    tFilm: { value: reel.light.texture }, uFilmGain: { value: 1 }, tEnv: { value: env.texture }, uBeam: { value: 0 }, uExit: { value: 0 }, uAir: { value: 0 },
  };
  const lightSet = () => ({ tS: { value: null }, tH: { value: null }, tP: { value: null }, tF: { value: null }, uRange: { value: new THREE.Vector4() } });
  const sets = { room: { ...lightSet(), tT: { value: null }, uRangeT: { value: 0 } }, seats: { ...lightSet(), uTiles: { value: 1 } } };

  const made = new Map();
  const slots = [];                       // which picture goes where once it is here
  const slot = (name) => { const u = { value: null }; if (name) slots.push([u, name]); return u; };
  const once = (id, make) => { if (!made.has(id)) made.set(id, make()); return made.get(id); };

  const surface = (name, seats) => once(`${name} ${seats}`, () => {
    const d = PAINT[name];
    const nrm = d.nrm || (d.map && d.map !== 'carpet' ? d.map : null);
    const defines = { MAX_LOD: seats ? '1.0' : '2.0', FILM_LOD, ENV_W: `${envW}.0`, [seats ? 'SEATS' : 'STAGE_LIGHT']: 1 };
    if (d.map) defines.MAP = 1;
    if (nrm && d.r[3] > 0) { defines.RELIEF = 1; if (d.r[0] === 0) defines.ROUGH_MAP = 1; }
    d.f.forEach((k) => { defines[k] = 1; });
    return new THREE.ShaderMaterial({
      glslVersion: THREE.GLSL3, vertexShader: surfaceVert, fragmentShader: surfaceFrag, defines,
      side: name === 'fringe' || name === 'shell' || (name === 'velvet' && !seats) ? THREE.DoubleSide : THREE.FrontSide,
      uniforms: {
        ...U, ...sets[seats ? 'seats' : 'room'],
        uColor: { value: new THREE.Color(...(d.tint || [1, 1, 1])) }, uSurface: { value: new THREE.Vector4(...d.r) }, uTile: { value: d.tile },
        tMap: slot(d.map), tNrm: slot(nrm && `${nrm}-n`),
      },
    });
  });

  const sign = signTexture();
  const glow = (name) => once(name, () => {
    const [kind, color, gain] = LAMPS[name];
    return new THREE.ShaderMaterial({
      glslVersion: THREE.GLSL3, vertexShader: surfaceVert, fragmentShader: glowFrag, defines: { GLOW: kind }, side: THREE.DoubleSide,
      uniforms: { ...U, uColor: { value: new THREE.Color(...color) }, uGain: { value: gain }, tSign: { value: sign } },
    });
  });

  // the posters and the brass plates under them
  const prints = films.map((film, i) => {
    const art = new THREE.CanvasTexture(posterCanvases[i]);
    art.colorSpace = THREE.SRGBColorSpace;
    art.anisotropy = aniso;
    return { poster: art, plate: plateTexture(film.plaque), hover: { value: 0 } };
  });
  const print = (kind, i) => once(`${kind} ${i}`, () => {
    const plate = kind === 'plate';
    return new THREE.ShaderMaterial({
      glslVersion: THREE.GLSL3, vertexShader: surfaceVert, fragmentShader: printFrag, defines: { FILM_LOD, ...(plate ? { PLATE: 1 } : {}) },
      uniforms: { ...U, ...sets.room, tMap: { value: prints[i][kind] }, uSize: { value: new THREE.Vector2(plate ? 0.8 : 1.5, plate ? 0.19 : 2.25) }, uHover: prints[i].hover },
    });
  });

  const picture = new THREE.ShaderMaterial({
    glslVersion: THREE.GLSL3, vertexShader: screenVert, uniforms: { ...reel.uniforms, uHouse: U.uHouse, uStage: U.uStage, uAir: U.uAir },
    fragmentShader: /* glsl */ `
      uniform float uHouse;
      uniform float uStage;
      uniform float uAir;
      ${reel.glsl}
      ${TONE}
      in vec2 vUv;
      in vec3 vP;
      out vec4 outColor;
      void main() {
        vec3 c = picture(vUv, 1.0);
        // the cloth is never quite black once the house lights are up
        // (and the lamp is strong enough to carry through the haze)
        c = toneInv(c) * exp(uAir * distance(cameraPosition, vP)) + vec3(0.0065, 0.0048, 0.0040) * (uHouse + 0.35 * uStage) + vec3(0.0012, 0.0011, 0.0014);
        outColor = vec4(c, 1.0);
      }`,
  });

  /* ---- reflections follow the lights ---- */
  const mirror = new THREE.ShaderMaterial({
    glslVersion: THREE.GLSL3, vertexShader: quadVert, fragmentShader: envFrag, depthTest: false, depthWrite: false,
    uniforms: { ...U, tES: slot('env-s'), tEH: slot('env-h'), tET: slot('env-t'), tEP: slot('env-px'), tEF: slot('env-f'), uER: { value: [0, 0, 0, 0, 0] }, uScreenGain: { value: 1.6 } },
  });
  const tri = new THREE.BufferGeometry();
  tri.setAttribute('position', new THREE.BufferAttribute(new Float32Array([-1, -1, 0, 3, -1, 0, -1, 3, 0]), 3));
  const envQuad = new THREE.Mesh(tri, mirror);
  envQuad.frustumCulled = false;
  const envScene = new THREE.Scene();
  envScene.add(envQuad);
  const envCam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);

  return {
    uniforms: U, surface, glow, print, picture, mirror,
    hovers: prints.map((p) => p.hover),

    /** One empty shape for every shader. */
    standIns() {
      const flat = emptyShape(false), seat = emptyShape(true);
      const scene = new THREE.Scene();
      const add = (mat, geo = flat) => { const m = new THREE.Mesh(geo, mat); m.frustumCulled = false; scene.add(m); };
      ROOM_PAINT.forEach((n) => add(surface(n, false)));
      SEAT_PAINT.forEach((n) => add(surface(n, true), seat));
      Object.keys(LAMPS).forEach((n) => add(glow(n)));
      add(print('poster', 0));
      add(print('plate', 0));
      add(picture);
      return scene;
    },

    /** Puts the pictures in place. Returns them all, for sending to the graphics card. */
    fill({ maps, ranges }, tiles) {
      const tex = {};
      for (const s of SURFACES) {
        tex[s] = texture(maps[s], { repeat: true, srgb: true, aniso });
        if (maps[`${s}-n`]) tex[`${s}-n`] = texture(maps[`${s}-n`], { repeat: true, aniso });
      }
      for (const l of LIGHT) tex[l] = texture(maps[l]);
      for (const e of PANOS) tex[e] = texture(maps[e], { mips: false });
      for (const g of ['room', 'seats']) {
        const groups = ['s', 'h', 'px', 'f'].map((k) => `${g}-${k}`);
        groups.forEach((k, i) => { sets[g][['tS', 'tH', 'tP', 'tF'][i]].value = tex[k]; });
        sets[g].uRange.value.set(...groups.map((k) => ranges[k]));
      }
      sets.room.tT.value = tex['room-t'];
      sets.room.uRangeT.value = ranges['room-t'];
      sets.seats.uTiles.value = tiles;
      mirror.uniforms.uER.value = PANOS.map((p) => ranges[p]);
      slots.forEach(([u, name]) => { u.value = tex[name]; });
      return [...Object.values(tex), sign, ...prints.flatMap((p) => [p.poster, p.plate])];
    },

    reflect() {
      const t = renderer.getRenderTarget();
      renderer.setRenderTarget(env);
      renderer.render(envScene, envCam);
      renderer.setRenderTarget(t);
    },
  };
}

/* ---------------- building ---------------- */

/** Puts the room together, piece by piece; pause() is awaited between the pieces. */
export async function buildCinema({ scene, data, paint, mobile, pause }) {
  const { head, geometry } = reader(data.geo);
  const textures = paint.fill(data, head.tile);
  const group = new THREE.Group();
  const pickables = [];
  const add = (geo, mat, name) => {
    const m = new THREE.Mesh(geo, mat);
    m.name = name;
    m.matrixAutoUpdate = false;
    group.add(m);
    return m;
  };
  for (const name of Object.keys(head.groups.room.mats)) {
    const geo = geometry('room', name);
    const [, kind, i] = /^(poster|plate)(\d)$/.exec(name) || [];
    const m = add(geo, LAMPS[name] ? paint.glow(name) : kind ? paint.print(kind, Number(i)) : paint.surface(name, false), name);
    if (kind === 'poster') {
      m.userData.pick = { kind, index: Number(i) };
      pickables[i] = m;
    }
    await pause();
  }

  // the way out can be clicked: the doors and the sign above them
  const exit = new THREE.Mesh(new THREE.BoxGeometry(0.5, 3.4, 2.1), new THREE.MeshBasicMaterial());
  exit.position.set(-8.75, 1.7, -7.8);
  exit.visible = false;
  exit.updateMatrixWorld();
  exit.userData.pick = { kind: 'exit' };

  /* ---- chairs: detailed ones near the lens, simple ones further away ---- */
  const spots = [];
  for (let i = 0; i < head.spots.length; i += 4) spots.push({ x: head.spots[i], y: head.spots[i + 1], z: head.spots[i + 2], a: head.spots[i + 3], tx: (i / 4) % head.tile, ty: Math.floor(i / 4 / head.tile) });
  const makeSet = (g) => {
    const seat = new THREE.InstancedBufferAttribute(new Float32Array(spots.length * 4), 4);
    const tile = new THREE.InstancedBufferAttribute(new Float32Array(spots.length * 2), 2);
    seat.setUsage(THREE.DynamicDrawUsage);
    tile.setUsage(THREE.DynamicDrawUsage);
    const geos = Object.keys(head.groups[g].mats).map((name) => {
      const src = geometry(g, name);
      const geo = new THREE.InstancedBufferGeometry();
      geo.index = src.index;
      for (const k of Object.keys(src.attributes)) geo.setAttribute(k, src.attributes[k]);
      geo.setAttribute('aSeat', seat);
      geo.setAttribute('aTile', tile);
      geo.instanceCount = 0;
      const m = add(geo, paint.surface(name, true), `${g}-${name}`);
      m.frustumCulled = false;
      return geo;
    });
    return { seat, tile, geos, n: 0 };
  };
  const near = makeSet('seat');
  const far = makeSet('seatlo');
  const frustum = new THREE.Frustum();
  const ball = new THREE.Sphere(new THREE.Vector3(), 0.85);
  const pm4 = new THREE.Matrix4();
  let reach = mobile ? 3.2 : 9;
  function placeSeats(camera) {
    pm4.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse);
    frustum.setFromProjectionMatrix(pm4);
    near.n = far.n = 0;
    const c = camera.position;
    for (const s of spots) {
      ball.center.set(s.x, s.y + 0.55, s.z);
      if (!frustum.intersectsSphere(ball)) continue;
      const d = (s.x - c.x) ** 2 + (s.y + 0.5 - c.y) ** 2 + (s.z - c.z) ** 2;
      const set = d < reach * reach ? near : far;
      const k = set.n++;
      set.seat.array.set([s.x, s.y, s.z, s.a], k * 4);
      set.tile.array.set([s.tx, s.ty], k * 2);
    }
    for (const set of [near, far]) {
      set.seat.needsUpdate = set.tile.needsUpdate = true;
      set.geos.forEach((g) => { g.instanceCount = set.n; });
    }
  }

  /* ---- the picture ---- */
  const screen = new THREE.Mesh(new THREE.PlaneGeometry(SCREEN.w, SCREEN.h), paint.picture);
  screen.position.set(SCREEN.x, SCREEN.y, SCREEN.z);
  screen.userData.pick = { kind: 'screen' };
  screen.updateMatrixWorld();

  group.updateMatrixWorld(true);
  scene.add(group, exit, screen);

  let hovered = -1;
  return {
    group, screen, textures, uniforms: paint.uniforms,
    pickables: [...pickables, exit, screen],
    setHover(i) { hovered = i; },
    setDetail(level) { reach = level >= 2 ? 9 : level === 1 ? 3.2 : 0; },
    update(camera, dt) {
      paint.hovers.forEach((h, i) => { h.value += ((i === hovered ? 1 : 0) - h.value) * (1 - Math.exp(-8 * dt)); });
      placeSeats(camera);
    },
    reflect: paint.reflect,
  };
}
