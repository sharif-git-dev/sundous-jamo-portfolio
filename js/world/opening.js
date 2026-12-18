// The opening shot: a clapperboard falls out of the dark, lands upside down and
// opens. It was filmed in Blender (source/blender/slate.py) as three passes in
// one video: the lit slate, the light that comes out of it, and the window in it.
// The film itself is put in here, live, so a new reel appears inside as well.

import * as THREE from 'three';
import { TONE } from './post.js';
import { clamp } from './util.js';

const FPS = 60;
export const OPENING = {
  lands: 3.62,            // both ends on the floor; the board starts to lift
  through: 5.32,          // the slate has left the frame: the film fills it
  ends: 6.0,
};

const frag = (picture) => /* glsl */ `
uniform sampler2D tPack;
uniform sampler2D tLight;
uniform vec2 uPack;                         // size of the packed video
uniform float uTime;
uniform float uView;                        // aspect of the window
uniform float uPlate;                       // aspect of the shot
uniform float uLift;
uniform float uHold;
${picture}
${TONE}
in vec2 vUv;
out vec4 outColor;
vec3 pass(vec2 uv, vec2 lo, vec2 hi) {
  vec2 m = 1.5 / uPack;
  return texture(tPack, mix(lo + m, hi - m, clamp(uv, 0.0, 1.0))).rgb;
}
vec2 fold(vec2 q) { return 1.0 - abs(1.0 - mod(q, 2.0)); }
void main() {
  // the shot covers the window
  vec2 k = uView > uPlate ? vec2(1.0, uPlate / uView) : vec2(uView / uPlate, 1.0);
  vec2 p = (vUv - 0.5) * k + 0.5;
  vec3 slate = pow(pass(p, vec2(0.0, 1.0 / 3.0), vec2(1.0)), vec3(2.8));
  vec3 spill = pow(pass(p, vec2(0.0), vec2(0.5, 1.0 / 3.0)), vec3(2.8));
  float hole = plin(pass(p, vec2(0.5, 0.0), vec2(1.0, 1.0 / 3.0))).g;
  float on = smoothstep(${OPENING.lands.toFixed(2)}, ${(OPENING.lands + 0.5).toFixed(2)}, uTime);
  float out_ = smoothstep(${(OPENING.through - 0.15).toFixed(2)}, ${(OPENING.ends - 0.05).toFixed(2)}, uTime);

  // the film grows with the push in, until it covers the window exactly
  float s = 0.80 + 0.20 * (1.0 - pow(1.0 - clamp((uTime - 3.9) / 2.1, 0.0, 1.0), 2.5));
  const float FA = 2.3914;
  vec2 f = (vUv - 0.5) / s;
  f = uView < FA ? vec2(f.x * uView / FA, f.y) : vec2(f.x, f.y * FA / uView);
  vec3 film = picture(fold(f + 0.5), 1.0);

  // its light falls on the wood in the colours of the nearest part of the picture
  vec3 near = textureLod(tLight, clamp(f + 0.5, 0.05, 0.95), 5.0).rgb;
  vec3 avg = textureLod(tLight, vec2(0.5), 9.0).rgb;
  vec3 c = slate * (1.0 - out_) * uLift;
  c += spill * mix(avg, near, 0.65) * vec3(2.9, 2.5, 2.1) * on * (1.0 - out_);
  hole = mix(hole, 1.0, smoothstep(${(OPENING.through - 0.1).toFixed(2)}, ${(OPENING.through + 0.25).toFixed(2)}, uTime));
  c += film * hole * on;
  // the brightest wood is held back a little; by the end the film is exactly as on the screen
  outColor = vec4(toneInv(c / (1.0 + c * 0.06 * (1.0 - out_))) * uHold, 1.0);
}
`;

/** Reads a file that is on its way, and tells how much of it is here. */
async function receive(response, onProgress) {
  const r = await response;
  if (!r.ok) throw new Error(`${r.url}: ${r.status}`);
  const size = Number(r.headers.get('content-length')) || 3e6;
  const parts = [];
  let got = 0;
  for (const rd = r.body.getReader(); ;) {
    const { done, value } = await rd.read();
    if (done) break;
    parts.push(value);
    got += value.length;
    onProgress(Math.min(1, got / size));
  }
  return URL.createObjectURL(new Blob(parts, { type: 'video/mp4' }));
}

export class Opening {
  /** wanted: false when the visitor goes straight to a section and will not see the shot. */
  constructor({ reel, width, height, wanted = true, onProgress = () => {} }) {
    // the page's first script has begun the download already (see index.html)
    const slate = wanted ? window.fetchSlate() : { tall: width < height };
    this.tall = slate.tall;
    this.active = false;
    this.time = 0;
    const v = slate.video || document.createElement('video');
    v.muted = true;
    v.playsInline = true;
    v.setAttribute('muted', '');
    v.setAttribute('playsinline', '');
    this.video = v;
    const t = new THREE.VideoTexture(v);
    t.colorSpace = THREE.NoColorSpace;
    this.texture = t;
    this.material = new THREE.ShaderMaterial({
      glslVersion: THREE.GLSL3,
      vertexShader: 'out vec2 vUv;\nvoid main() { vUv = position.xy * 0.5 + 0.5; gl_Position = vec4(position.xy, 0.0, 1.0); }',
      fragmentShader: frag(reel.glsl), depthTest: false, depthWrite: false,
      uniforms: {
        ...reel.uniforms, tPack: { value: t }, tLight: { value: reel.light.texture }, uPack: { value: new THREE.Vector2(this.tall ? 720 : 1920, this.tall ? 1920 : 1620) },
        uTime: { value: 0 }, uView: { value: width / height }, uPlate: { value: this.tall ? 9 / 16 : 16 / 9 }, uLift: { value: 1 }, uHold: { value: 1 },
      },
    });
    this.follow(slate, onProgress);
    // the time of the frame on show, so the film inside never slips against the slate
    if ('requestVideoFrameCallback' in v) {
      const seen = (now, meta) => { this.frameTime = meta.mediaTime; if (!this.gone) v.requestVideoFrameCallback(seen); };
      v.requestVideoFrameCallback(seen);
    }
  }

  /** Follows the download. Sets two promises.
      loaded: can the shot play to its end without a stop?
      lineFree: the connection has room for the rest of the page. */
  follow({ video, file, began }, onProgress) {
    const v = this.video;
    let free;
    this.lineFree = new Promise((ok) => { free = ok; });
    this.letGo = free;
    if (!video && !file) { this.loaded = Promise.resolve(false); free(); return; }
    // if nothing more comes for a while, the rest of the page stops waiting for it
    let patience = setTimeout(free, 8000);
    // at this rate, would the whole shot arrive in a moment? then there is room for more beside it
    const look = (got) => {
      clearTimeout(patience);
      patience = setTimeout(free, 8000);
      onProgress(Math.min(1, got));
      if (got > 0.985 || (performance.now() - began) / got < 2500) free();
    };
    if (file) {
      this.byHand = true;
      this.loaded = receive(file, look).then((u) => { this.blob = u; v.src = u; v.load(); return true; }, () => false);
      this.loaded.then(free);
      return;
    }
    const buffered = () => { if (v.buffered.length && v.duration) look(v.buffered.end(v.buffered.length - 1) / v.duration); };
    this.loaded = new Promise((ok) => {
      const played = () => { buffered(); if (v.readyState >= 4) ok(true); };
      const failed = () => { ok(false); free(); };
      v.addEventListener('canplaythrough', played);
      v.addEventListener('error', failed, { once: true });
      if (v.error) failed(); else played();
    });
    for (const e of ['loadeddata', 'progress']) v.addEventListener(e, buffered);
    // the browser has all it wants for now
    const idle = () => { if (v.readyState > 0) { buffered(); free(); } };
    v.addEventListener('suspend', idle);
    if (v.networkState === v.NETWORK_IDLE) idle();
  }

  resize(w, h) { this.material.uniforms.uView.value = w / h; }

  /** Starts the shot. Resolves false if the browser will not play it. */
  async play() {
    this.active = true;
    try { await this.video.play(); return true; } catch (e) { this.active = false; return false; }
  }

  /** Shows one moment of the shot, for visitors who prefer less motion. */
  async hold(at) {
    const v = this.video;
    if (this.byHand) { try { await v.play(); v.pause(); } catch (e) { /* the seek may still work */ } }
    await new Promise((resolve) => {
      const t = setTimeout(resolve, 1500);
      v.addEventListener('seeked', () => { clearTimeout(t); resolve(); }, { once: true });
      v.currentTime = at + 0.5 / FPS;
    });
    this.frameTime = at;
    this.held = at;
    this.active = true;
  }

  update() {
    const t = this.held ?? this.frameTime ?? this.video.currentTime;
    this.time = this.video.ended ? OPENING.ends : clamp(t, 0, OPENING.ends);
    this.material.uniforms.uTime.value = this.time;
  }

  get finished() { return this.video.ended || this.time >= OPENING.ends - 0.5 / FPS; }

  dispose() {
    this.active = false;
    this.gone = true;
    this.letGo();
    this.video.pause();
    this.video.removeAttribute('src');
    this.video.load();
    if (this.blob) URL.revokeObjectURL(this.blob);
    this.texture.dispose();
    this.material.dispose();
  }
}
