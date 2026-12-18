// Everything that happens between the lens and the viewer's eye:
// haze and the projector's beam, depth of field, glow, film stock.

import * as THREE from 'three';
import { SCREEN, BOOTH } from './layout.js';

const tri = /* glsl */ `
out vec2 vUv;
void main() {
  vUv = position.xy * 0.5 + 0.5;
  gl_Position = vec4(position.xy, 0.0, 1.0);
}
`;

// The tone curve, and its inverse. The film on the screen is passed through the
// inverse first, so it reaches the viewer with the colours it was graded with.
export const TONE = /* glsl */ `
// Channels lean on each other before the curve, as dye layers do: very bright
// light turns pale instead of burning out in one pure colour.
const float T_IN = 0.18;
const float T_OUT = 0.12;
vec3 toneCurve(vec3 x) { return clamp((x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14), 0.0, 1.0); }
vec3 toneMap(vec3 x) {
  x = mix(x, vec3(dot(x, vec3(0.30, 0.50, 0.20))), T_IN);
  x = toneCurve(x);
  float g = dot(x, vec3(0.2126, 0.7152, 0.0722));
  return clamp(g + (x - g) * (1.0 + T_OUT), 0.0, 1.0);
}
vec3 toneInv(vec3 y) {
  float g = dot(y, vec3(0.2126, 0.7152, 0.0722));
  y = clamp(g + (y - g) / (1.0 + T_OUT), 0.0, 0.94);
  vec3 a = 2.51 - 2.43 * y;
  vec3 b = 0.03 - 0.59 * y;
  vec3 x = (-b + sqrt(b * b + 4.0 * a * 0.14 * y)) / (2.0 * a);
  return max(vec3(0.0), (x - dot(x, vec3(0.30, 0.50, 0.20)) * T_IN) / (1.0 - T_IN));
}
vec3 toLinear(vec3 c) { return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(0.04045, c)); }
vec3 toSRGB(vec3 c) { return mix(c * 12.92, 1.055 * pow(max(c, 1e-5), vec3(1.0 / 2.4)) - 0.055, step(0.0031308, c)); }
`;

const HASH = /* glsl */ `
float hash12(vec2 p) {
  vec3 p3 = fract(vec3(p.xyx) * .1031);
  p3 += dot(p3, p3.yzx + 33.33);
  return fract((p3.x + p3.y) * p3.z);
}
float ign(vec2 p, float f) {
  p += 5.588238 * mod(f, 64.0);
  return fract(52.9829189 * fract(dot(p, vec2(0.06711056, 0.00583715))));
}
`;

/* ---------------- haze and the beam ---------------- */
const volumeFrag = /* glsl */ `
precision highp sampler3D;
uniform sampler2D tDepth;
uniform sampler2D tFilm;
uniform sampler3D tNoise;
uniform mat4 uProjInv;
uniform mat4 uViewInv;
uniform vec3 uCam;
uniform float uTime;
uniform float uFrame;
uniform float uBeam;
uniform float uHouse;
uniform float uHaze;
uniform float uFilmGain;
in vec2 vUv;
out vec4 outColor;
${HASH}
const vec3 BOOTH_C = vec3(${BOOTH.x.toFixed(3)}, ${BOOTH.y.toFixed(3)}, ${(BOOTH.z - 0.1).toFixed(3)});
const vec3 SCREEN_C = vec3(${SCREEN.x.toFixed(3)}, ${SCREEN.y.toFixed(3)}, ${SCREEN.z.toFixed(3)});
const vec2 BOOTH_H = vec2(0.10, 0.045);
const vec2 SCREEN_H = vec2(${(SCREEN.w / 2).toFixed(4)}, ${(SCREEN.h / 2).toFixed(4)});

// keeps the part of the ray where n.p + d < 0
void clip(inout vec2 seg, float f0, float df) {
  if (abs(df) < 1e-6) { if (f0 > 0.0) seg = vec2(1.0, 0.0); return; }
  float t = -f0 / df;
  if (df > 0.0) seg.y = min(seg.y, t); else seg.x = max(seg.x, t);
}
void main() {
  float z = textureLod(tDepth, vUv, 0.0).r;
  vec4 h = uProjInv * vec4(vUv * 2.0 - 1.0, z * 2.0 - 1.0, 1.0);
  vec3 p = (uViewInv * vec4(h.xyz / h.w, 1.0)).xyz;
  vec3 ray = p - uCam;
  float len = length(ray);
  vec3 dir = ray / len;

  vec3 avg = textureLod(tFilm, vec2(0.5), 9.0).rgb * uFilmGain;
  // the air of the room: a little of every light in it
  float fog = 1.0 - exp(-uHaze * len);
  vec3 air = avg * 0.085 + vec3(1.0, 0.52, 0.24) * uHouse * 0.030;
  vec3 sum = air * fog;

  // the beam, clipped to its own pyramid
  float L = BOOTH_C.z - SCREEN_C.z;
  vec2 seg = vec2(0.0, len);
  float s0 = (BOOTH_C.z - uCam.z) / L, ds = -dir.z / L;
  clip(seg, -s0, -ds);
  clip(seg, s0 - 1.0, ds);
  vec2 c0 = mix(BOOTH_C.xy, SCREEN_C.xy, s0), dc = (SCREEN_C.xy - BOOTH_C.xy) * ds;
  vec2 h0 = mix(BOOTH_H, SCREEN_H, s0), dh = (SCREEN_H - BOOTH_H) * ds;
  vec2 q0 = uCam.xy - c0, dq = dir.xy - dc;
  clip(seg, q0.x - h0.x, dq.x - dh.x);
  clip(seg, -q0.x - h0.x, -dq.x - dh.x);
  clip(seg, q0.y - h0.y, dq.y - dh.y);
  clip(seg, -q0.y - h0.y, -dq.y - dh.y);
  if (uBeam > 0.001 && seg.y > seg.x) {
    float span = seg.y - seg.x;
    float stepLen = span / float(STEPS);
    float j = ign(gl_FragCoord.xy, uFrame);
    // light travels towards the screen; haze throws it mostly forwards
    float ct = dot(-dir, normalize(SCREEN_C - BOOTH_C));
    const float g = 0.62;
    float phase = (1.0 - g * g) / pow(1.0 + g * g - 2.0 * g * ct, 1.5);
    vec3 beam = vec3(0.0);
    for (int i = 0; i < STEPS; i++) {
      float t = seg.x + (float(i) + j) * stepLen;
      vec3 q = uCam + dir * t;
      float s = clamp(s0 + ds * t, 0.0, 1.0);
      vec2 hs = mix(BOOTH_H, SCREEN_H, s);
      vec2 uv = (q.xy - mix(BOOTH_C.xy, SCREEN_C.xy, s)) / hs * 0.5 + 0.5;
      vec3 col = textureLod(tFilm, uv, 0.6 + 3.2 * (1.0 - s)).rgb * uFilmGain;
      vec2 e = smoothstep(vec2(0.0), vec2(0.05), uv) * smoothstep(vec2(0.0), vec2(0.05), 1.0 - uv);
      float n = texture(tNoise, q * vec3(0.075, 0.11, 0.05) + vec3(uTime * 0.008, -uTime * 0.005, uTime * 0.011)).r;
      n = n * 0.65 + 0.35 * texture(tNoise, q * vec3(0.27, 0.34, 0.20) - vec3(uTime * 0.013, uTime * 0.010, 0.0)).r;
      float dens = 0.35 + 1.5 * smoothstep(0.30, 0.75, n);
      float spread = pow(0.10 / (hs.x * 0.16 + 0.10), 1.05);
      beam += col * (e.x * e.y * dens * spread) * smoothstep(0.25, 1.6, t);
    }
    beam *= stepLen * uBeam * phase * 0.62;
    sum += beam / (1.0 + dot(beam, vec3(0.3, 0.5, 0.2)) * 0.55);
  }
  outColor = vec4(sum, 1.0 - fog);
}
`;

/* ---------------- depth of field ---------------- */
const DEPTH = /* glsl */ `
uniform float uNear;
uniform float uFar;
float viewZ(float d) { return uNear * uFar / (uFar - d * (uFar - uNear)); }
`;

const cocFrag = /* glsl */ `
uniform sampler2D tColor;
uniform sampler2D tDepth;
uniform sampler2D tVolume;
uniform float uFocus;
uniform float uAperture;
uniform float uMaxCoc;
${DEPTH}
in vec2 vUv;
out vec4 outColor;
void main() {
  vec2 px = 0.5 / vec2(textureSize(tColor, 0));
  vec3 c = vec3(0.0);
  float w = 0.0;
  for (int i = 0; i < 4; i++) {
    vec2 o = vec2(i & 1, i >> 1) * 2.0 - 1.0;
    vec3 s = textureLod(tColor, vUv + o * px, 0.0).rgb;
    float k = 1.0 / (1.0 + max(s.r, max(s.g, s.b)));
    c += s * k; w += k;
  }
  c /= w;
  vec4 v = textureLod(tVolume, vUv, 0.0);
  c = c * v.a + v.rgb;
  float z = viewZ(textureLod(tDepth, vUv, 0.0).r);
  float coc = clamp(uAperture * (z - uFocus) / z, -uMaxCoc, uMaxCoc);
  outColor = vec4(c, coc);
}
`;

const bokehFrag = /* glsl */ `
uniform sampler2D tHalf;
uniform float uMaxCoc;
uniform vec2 uPx;
in vec2 vUv;
out vec4 outColor;
void main() {
  vec4 c0 = textureLod(tHalf, vUv, 0.0);
  float r0 = abs(c0.a);
  vec3 sum = c0.rgb;
  float tot = 1.0, near = 0.0;
  float radius = SCALE;
  int n = 0;
  for (float a = 0.0; radius < MAXR; a += 2.39996323) {
    vec2 o = vec2(cos(a) * 0.82, sin(a)) * radius;       // slightly oval, like a scope lens
    vec4 s = textureLod(tHalf, vUv + o * uPx, 0.0);
    float rs = abs(s.a);
    if (s.a > c0.a) rs = min(rs, r0 * 2.0);               // what lies behind cannot spill forward
    float m = smoothstep(radius - 0.75, radius + 0.75, rs);
    sum += mix(sum / tot, s.rgb, m);
    tot += 1.0;
    if (s.a < -0.5) near += m;
    radius += SCALE / radius;
    n++;
  }
  outColor = vec4(sum / tot, clamp(near / float(n) * 2.6, 0.0, 1.0));
}
`;

const mergeFrag = /* glsl */ `
uniform sampler2D tColor;
uniform sampler2D tDepth;
uniform sampler2D tVolume;
uniform sampler2D tBokeh;
uniform float uFocus;
uniform float uAperture;
uniform float uMaxCoc;
uniform float uDof;
${DEPTH}
in vec2 vUv;
out vec4 outColor;
void main() {
  vec3 c = textureLod(tColor, vUv, 0.0).rgb;
  // a small blur hides the dither of the half-size haze
  vec2 px = 1.0 / vec2(textureSize(tVolume, 0));
  vec4 v = vec4(0.0);
  for (int i = 0; i < 4; i++) v += textureLod(tVolume, vUv + (vec2(i & 1, i >> 1) - 0.5) * px * 1.5, 0.0) * 0.25;
  c = c * v.a + v.rgb;
  #ifdef DOF
  float z = viewZ(textureLod(tDepth, vUv, 0.0).r);
  float coc = clamp(uAperture * (z - uFocus) / z, -uMaxCoc, uMaxCoc);
  vec4 b = textureLod(tBokeh, vUv, 0.0);
  float k = max(smoothstep(0.35, 1.3, abs(coc)), b.a) * uDof;
  c = mix(c, b.rgb, k);
  #endif
  outColor = vec4(c, 1.0);
}
`;

/* ---------------- glow ---------------- */
const downFrag = /* glsl */ `
uniform sampler2D tSrc;
uniform vec2 uPx;
uniform float uFirst;
in vec2 vUv;
out vec4 outColor;
vec3 S(vec2 o) { return min(textureLod(tSrc, vUv + o * uPx, 0.0).rgb, vec3(60.0)); }
float W(vec3 c) { return 1.0 / (1.0 + max(c.r, max(c.g, c.b))); }
void main() {
  vec3 a = S(vec2(-2, 2)), b = S(vec2(0, 2)), c = S(vec2(2, 2));
  vec3 d = S(vec2(-2, 0)), e = S(vec2(0, 0)), f = S(vec2(2, 0));
  vec3 g = S(vec2(-2, -2)), h = S(vec2(0, -2)), i = S(vec2(2, -2));
  vec3 j = S(vec2(-1, 1)), k = S(vec2(1, 1)), l = S(vec2(-1, -1)), m = S(vec2(1, -1));
  if (uFirst > 0.5) {
    vec3 q0 = (a + b + d + e) * 0.25, q1 = (b + c + e + f) * 0.25, q2 = (d + e + g + h) * 0.25, q3 = (e + f + h + i) * 0.25, q4 = (j + k + l + m) * 0.25;
    float w0 = W(q0) * 0.125, w1 = W(q1) * 0.125, w2 = W(q2) * 0.125, w3 = W(q3) * 0.125, w4 = W(q4) * 0.5;
    outColor = vec4((q0 * w0 + q1 * w1 + q2 * w2 + q3 * w3 + q4 * w4) / (w0 + w1 + w2 + w3 + w4), 1.0);
  } else {
    outColor = vec4(e * 0.125 + (a + c + g + i) * 0.03125 + (b + d + f + h) * 0.0625 + (j + k + l + m) * 0.125, 1.0);
  }
}
`;
const upFrag = /* glsl */ `
uniform sampler2D tSrc;
uniform sampler2D tBase;
uniform vec2 uPx;
uniform float uMix;
in vec2 vUv;
out vec4 outColor;
vec3 S(float x, float y) { return textureLod(tSrc, vUv + vec2(x, y) * uPx, 0.0).rgb; }
void main() {
  vec3 c = S(0., 0.) * 4.0 + (S(-1., 0.) + S(1., 0.) + S(0., -1.) + S(0., 1.)) * 2.0 + S(-1., -1.) + S(1., -1.) + S(-1., 1.) + S(1., 1.);
  outColor = vec4(mix(textureLod(tBase, vUv, 0.0).rgb, c / 16.0, uMix), 1.0);
}
`;

/* ---------------- print ---------------- */
const printFrag = /* glsl */ `
uniform sampler2D tColor;
uniform sampler2D tGlow;
uniform vec2 uRes;
uniform float uTime;
uniform float uExposure;
uniform float uGlow;
uniform float uGrain;
uniform float uVignette;
uniform float uFade;
uniform float uFlash;
in vec2 vUv;
out vec4 outColor;
${TONE}
${HASH}
float grain(vec2 p, float s) {
  return hash12(p + s * 19.19) + hash12(p + s * 7.7 + 41.3) - 1.0;
}
void main() {
  vec2 d = vUv - 0.5;
  float asp = uRes.x / uRes.y;
  float r2 = dot(d * vec2(min(asp, 1.8) / 1.8, 1.0), d * vec2(min(asp, 1.8) / 1.8, 1.0)) * 4.0;
  // the lens parts the colours a hair towards its edge
  vec2 ca = d * r2 * 0.0011;
  vec3 c = vec3(textureLod(tColor, vUv + ca, 0.0).r, textureLod(tColor, vUv, 0.0).g, textureLod(tColor, vUv - ca, 0.0).b);
  vec3 b = textureLod(tGlow, vUv, 0.0).rgb;
  c = mix(c, b, uGlow);
  // halation: bright light bleeds red through the film base
  c += max(b - 0.35, 0.0) * vec3(0.060, 0.014, 0.004);
  c *= mix(1.0, 1.0 / (1.0 + 0.85 * r2 * r2 + 0.22 * r2), uVignette);
  c = toneMap(c * uExposure);
  // split tone: cool the deep shadows, warm the lights
  float y = dot(c, vec3(0.2126, 0.7152, 0.0722));
  c *= mix(vec3(0.90, 0.96, 1.16), vec3(1.025, 1.0, 0.965), smoothstep(0.0, 0.22, y));
  vec3 g = toSRGB(clamp(c, 0.0, 1.0));
  // grain lives in the middle tones and changes 24 times a second
  float f = floor(uTime * 24.0);
  vec2 gp = floor(gl_FragCoord.xy / uGrainSize);
  vec3 n = vec3(grain(gp, f), grain(gp + 13.7, f), grain(gp + 71.1, f));
  n = mix(vec3(n.r), n, 0.35);
  float yy = dot(g, vec3(0.299, 0.587, 0.114));
  g += n * uGrain * (0.30 + 0.70 * smoothstep(0.0, 0.30, yy)) * (1.0 - 0.60 * yy);
  g = mix(g, vec3(1.0, 0.975, 0.93), uFlash);
  g *= uFade;
  g += (hash12(gl_FragCoord.xy + fract(uTime) * 61.0) - 0.5) / 255.0;
  outColor = vec4(g, 1.0);
}
`;

function noise3D(n = 32) {
  // tiling value noise, two octaves, smooth enough for drifting haze
  const lattice = (m, seed) => {
    const a = new Float32Array(m * m * m);
    let s = seed;
    for (let i = 0; i < a.length; i++) { s = (Math.imul(s, 1664525) + 1013904223) >>> 0; a[i] = s / 4294967296; }
    const at = (x, y, z) => a[(x % m) + (y % m) * m + (z % m) * m * m];
    const f = (t) => t * t * (3 - 2 * t);
    return (u, v, w) => {
      const x = u * m, y = v * m, z = w * m;
      const i = Math.floor(x), j = Math.floor(y), k = Math.floor(z);
      const fx = f(x - i), fy = f(y - j), fz = f(z - k);
      const l = (p, q, t) => p + (q - p) * t;
      return l(l(l(at(i, j, k), at(i + 1, j, k), fx), l(at(i, j + 1, k), at(i + 1, j + 1, k), fx), fy),
        l(l(at(i, j, k + 1), at(i + 1, j, k + 1), fx), l(at(i, j + 1, k + 1), at(i + 1, j + 1, k + 1), fx), fy), fz);
    };
  };
  const a = lattice(4, 11), b = lattice(8, 23), c = lattice(16, 5);
  const d = new Uint8Array(n * n * n);
  for (let z = 0, o = 0; z < n; z++) for (let y = 0; y < n; y++) for (let x = 0; x < n; x++, o++) {
    const u = x / n, v = y / n, w = z / n;
    d[o] = Math.min(255, (a(u, v, w) * 0.5 + b(u, v, w) * 0.32 + c(u, v, w) * 0.18) * 255);
  }
  const t = new THREE.Data3DTexture(d, n, n, n);
  t.format = THREE.RedFormat;
  t.type = THREE.UnsignedByteType;
  t.minFilter = t.magFilter = THREE.LinearFilter;
  t.wrapS = t.wrapT = t.wrapR = THREE.RepeatWrapping;
  t.unpackAlignment = 1;
  t.needsUpdate = true;
  return t;
}

export class Post {
  constructor(renderer, { mobile }) {
    this.renderer = renderer;
    this.mobile = mobile;
    this.quality = mobile ? 1 : 2;          // 2 everything, 1 no depth of field, 0 no haze either
    this.frame = 0;
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(new Float32Array([-1, -1, 0, 3, -1, 0, -1, 3, 0]), 3));
    this.quad = new THREE.Mesh(g);
    this.quad.frustumCulled = false;
    this.qscene = new THREE.Scene();
    this.qscene.add(this.quad);
    this.qcam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);

    const half = { type: THREE.HalfFloatType, depthBuffer: false, minFilter: THREE.LinearFilter, magFilter: THREE.LinearFilter };
    const rt = (opts = {}) => new THREE.WebGLRenderTarget(4, 4, { ...half, ...opts });
    this.main = rt({ samples: 4, depthBuffer: true });
    this.main.depthTexture = new THREE.DepthTexture(4, 4, THREE.UnsignedIntType);
    this.volume = rt();
    this.half = rt();
    this.bokeh = rt();
    this.merged = rt();
    this.down = [];
    this.up = [];
    for (let i = 0; i < 6; i++) { this.down.push(rt()); this.up.push(rt()); }

    const mat = (fragmentShader, uniforms, defines = {}) => new THREE.ShaderMaterial({
      glslVersion: THREE.GLSL3, vertexShader: tri, fragmentShader, defines, depthTest: false, depthWrite: false,
      uniforms: Object.fromEntries(Object.entries(uniforms).map(([k, v]) => [k, { value: v }])),
    });
    const lens = { uNear: 0.05, uFar: 90, uFocus: 10, uAperture: 5, uMaxCoc: 9 };
    this.mVolume = mat(volumeFrag, {
      tDepth: null, tFilm: null, tNoise: noise3D(), uProjInv: new THREE.Matrix4(), uViewInv: new THREE.Matrix4(), uCam: new THREE.Vector3(),
      uTime: 0, uFrame: 0, uBeam: 0, uHouse: 0, uHaze: 0.02, uFilmGain: 1,
    }, { STEPS: mobile ? 12 : 26 });
    this.mCoc = mat(cocFrag, { tColor: null, tDepth: null, tVolume: null, ...lens });
    this.mBokeh = mat(bokehFrag, { tHalf: null, uMaxCoc: 9, uPx: new THREE.Vector2() }, { SCALE: '0.95', MAXR: '9.5' });
    this.mMerge = mat(mergeFrag, { tColor: null, tDepth: null, tVolume: null, tBokeh: null, uDof: 1, ...lens });
    this.mDown = mat(downFrag, { tSrc: null, uPx: new THREE.Vector2(), uFirst: 0 });
    this.mUp = mat(upFrag, { tSrc: null, tBase: null, uPx: new THREE.Vector2(), uMix: 0.5 });
    this.mPrint = mat(printFrag.replaceAll('uGrainSize', 'float(GRAIN)'), {
      tColor: null, tGlow: null, uRes: new THREE.Vector2(), uTime: 0, uExposure: 1, uGlow: 0.075, uGrain: 0.026, uVignette: 1, uFade: 1, uFlash: 0,
    }, { GRAIN: '1.0' });

    // what the lens is doing; main.js steers these
    this.lens = { focus: 12, aperture: 1, dof: 1 };
    this.beam = 0;
    this.house = 0;
    this.haze = 0.016;
    this.filmGain = 1;
  }

  setQuality(q) {
    if (q === this.quality) return;
    this.quality = q;
    this.setSize(this.w, this.h, this.scale);
  }

  setSize(w, h, scale) {
    this.w = w; this.h = h; this.scale = scale;
    const W = Math.max(2, Math.round(w * scale)), H = Math.max(2, Math.round(h * scale));
    if (this.main.width !== W || this.main.height !== H) {
      this.main.setSize(W, H);
      this.merged.setSize(W, H);
    }
    const hw = Math.ceil(W / 2), hh = Math.ceil(H / 2);
    this.volume.setSize(this.quality > 0 ? hw : 2, this.quality > 0 ? hh : 2);
    this.half.setSize(this.quality > 1 ? hw : 2, this.quality > 1 ? hh : 2);
    this.bokeh.setSize(this.quality > 1 ? hw : 2, this.quality > 1 ? hh : 2);
    let bw = hw, bh = hh;
    this.levels = 0;
    for (let i = 0; i < this.down.length; i++) {
      if (Math.min(bw, bh) < 6) break;
      this.down[i].setSize(bw, bh);
      this.up[i].setSize(bw, bh);
      bw = Math.ceil(bw / 2); bh = Math.ceil(bh / 2);
      this.levels++;
    }
    const merge = this.quality > 1;
    if (!!this.mMerge.defines.DOF !== merge) {
      if (merge) this.mMerge.defines.DOF = 1; else delete this.mMerge.defines.DOF;
      this.mMerge.needsUpdate = true;
    }
    const grain = Math.max(1, Math.round(H / 1100));
    if (this.mPrint.defines.GRAIN !== `${grain}.0`) { this.mPrint.defines.GRAIN = `${grain}.0`; this.mPrint.needsUpdate = true; }
    this.mPrint.uniforms.uRes.value.set(W, H);
  }

  pass(material, target) {
    this.quad.material = material;
    this.renderer.setRenderTarget(target);
    this.renderer.render(this.qscene, this.qcam);
  }

  get passes() { return [this.mVolume, this.mCoc, this.mBokeh, this.mMerge, this.mDown, this.mUp, this.mPrint]; }

  /** source: optional material drawn instead of the 3D scene (the opening).
      out: where the finished frame goes; the window if left out. */
  render(scene, camera, { film, time, source = null, out = null }) {
    const r = this.renderer;
    const u = (m) => m.uniforms;
    this.frame++;
    let lit;
    if (source) {
      this.pass(source, this.merged);
      lit = this.merged;
    } else {
      r.setRenderTarget(this.main);
      r.clear();
      r.render(scene, camera);
      const depth = this.main.depthTexture;
      if (this.quality > 0) {
        const v = u(this.mVolume);
        v.tDepth.value = depth;
        v.tFilm.value = film;
        v.uProjInv.value.copy(camera.projectionMatrixInverse);
        v.uViewInv.value.copy(camera.matrixWorld);
        v.uCam.value.setFromMatrixPosition(camera.matrixWorld);
        v.uTime.value = time;
        v.uFrame.value = this.frame;
        v.uBeam.value = this.beam;
        v.uHouse.value = this.house;
        v.uHaze.value = this.haze;
        v.uFilmGain.value = this.filmGain;
        this.pass(this.mVolume, this.volume);
      }
      // a lens wide open: blur is measured in half-size pixels
      const hh = this.main.height / 2;
      const maxCoc = Math.min(9, hh * 0.0165);
      const ap = hh * 0.0105 * this.lens.aperture;
      for (const m of [this.mCoc, this.mMerge]) {
        const q = u(m);
        q.tColor.value = this.main.texture;
        q.tDepth.value = depth;
        q.tVolume.value = this.volume.texture;
        q.uNear.value = camera.near;
        q.uFar.value = camera.far;
        q.uFocus.value = this.lens.focus;
        q.uAperture.value = ap;
        q.uMaxCoc.value = maxCoc;
      }
      if (this.quality > 1) {
        this.pass(this.mCoc, this.half);
        u(this.mBokeh).tHalf.value = this.half.texture;
        u(this.mBokeh).uPx.value.set(1 / this.half.width, 1 / this.half.height);
        this.pass(this.mBokeh, this.bokeh);
        u(this.mMerge).tBokeh.value = this.bokeh.texture;
        u(this.mMerge).uDof.value = this.lens.dof;
      }
      if (this.quality === 0) {            // no haze: clear air
        r.setRenderTarget(this.volume);
        r.clear(true, false, false);
      }
      this.pass(this.mMerge, this.merged);
      lit = this.merged;
    }
    // glow
    let src = lit;
    for (let i = 0; i < this.levels; i++) {
      u(this.mDown).tSrc.value = src.texture;
      u(this.mDown).uPx.value.set(1 / src.width, 1 / src.height);
      u(this.mDown).uFirst.value = i === 0 ? 1 : 0;
      this.pass(this.mDown, this.down[i]);
      src = this.down[i];
    }
    let prev = this.down[this.levels - 1];
    for (let i = this.levels - 2; i >= 0; i--) {
      u(this.mUp).tSrc.value = prev.texture;
      u(this.mUp).tBase.value = this.down[i].texture;
      u(this.mUp).uPx.value.set(1.1 / prev.width, 1.1 / prev.height);
      u(this.mUp).uMix.value = 0.62;
      this.pass(this.mUp, this.up[i]);
      prev = this.up[i];
    }
    const p = u(this.mPrint);
    p.tColor.value = lit.texture;
    p.tGlow.value = prev.texture;
    p.uTime.value = time;
    this.pass(this.mPrint, out);
  }
}
