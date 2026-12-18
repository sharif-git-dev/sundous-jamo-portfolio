// Puts the picture house together: renderer, film, room, lens, and the opening shot.

import * as THREE from 'three';
import { Post } from './post.js';
import { buildReel } from './reel.js';
import { loadCinema, mixPaint, buildCinema } from './cinema.js';
import { Opening } from './opening.js';
import { renderPosterCanvases, FILMS } from './posters.js';
import { SCREEN } from './layout.js';
import { damp, smoothstep } from './util.js';

/** The drawing context, or an error where the room cannot be drawn. */
function context(canvas) {
  const gl = canvas.getContext('webgl2', { alpha: false, depth: false, stencil: false, antialias: false, powerPreference: 'high-performance' });
  if (!gl) throw new Error('no WebGL 2');
  if (!gl.getExtension('EXT_color_buffer_float') && !gl.getExtension('EXT_color_buffer_half_float')) throw new Error('no float colour');
  if (!('DecompressionStream' in window)) throw new Error('no gzip');
  return gl;
}

// How bright each group of lamps is, in the units the light was baked in.
const GAIN = { film: 3.4, house: 2.1, stage: 1.5, practical: 2.0, poster: 1.75 };

export class Theatre {
  constructor(canvas, { mobile, reel }) {
    this.mobile = mobile;
    const renderer = new THREE.WebGLRenderer({ canvas, context: context(canvas), antialias: false, depth: false, stencil: false, alpha: false });
    renderer.outputColorSpace = THREE.LinearSRGBColorSpace;      // the last pass writes display colours itself
    renderer.toneMapping = THREE.NoToneMapping;
    renderer.autoClear = false;
    renderer.setClearColor(0x000000, 1);
    renderer.setPixelRatio(1);
    this.renderer = renderer;
    this.scene = new THREE.Scene();
    this.scene.matrixWorldAutoUpdate = false;
    this.camera = new THREE.PerspectiveCamera(42, 1, 0.05, 60);
    this.camera.position.set(0, 4.95, -5.8);
    this.post = new Post(renderer, { mobile });
    this.reel = buildReel({ renderer, reel, mobile });
    this.posterCanvases = renderPosterCanvases();
    this.paint = mixPaint({ renderer, reel: this.reel, posterCanvases: this.posterCanvases, films: FILMS, mobile });
    this.cinema = null;
    this.ready = false;        // true once the room is built and warmed up
    this.opening = null;

    // what the lamps are doing; main.js sets these, update() eases the posters
    this.light = { house: 0, wave: 30, stage: 0, practical: 1, exit: 0, beam: 0, air: 1, fade: 1, flash: 0, vignette: 1 };
    this.poster = [0, 0, 0, 0, 0];
    this.posterGoal = [0, 0, 0, 0, 0];

    this.raycaster = new THREE.Raycaster();
    this._v = new THREE.Vector3();
    this._corners = [[-1, 1], [1, 1], [1, -1], [-1, -1]].map(([x, y]) => new THREE.Vector3(SCREEN.x + (x * SCREEN.w) / 2, SCREEN.y + (y * SCREEN.h) / 2, SCREEN.z));
    this.nowhere = new THREE.WebGLRenderTarget(4, 4, { depthBuffer: false });
    this.scale = 1;
    this.tier = 0;
    this.times = [];
    this.resize();
  }

  /** The falling slate; cheap to set up, so it can play while the room loads. */
  prepareOpening({ wanted, onProgress }) {
    this.opening = new Opening({ reel: this.reel, width: this.width, height: this.height, wanted, onProgress });
    return this.opening.loaded;
  }

  /** Fetches the room. onProgress gets 0..1. */
  fetchRoom(onProgress) { return loadCinema({ mobile: this.mobile, onProgress }); }

  /** Gets every shader ready on empty shapes, while the files are still on their way. */
  async warm() {
    const r = this.renderer;
    const { paint, post, reel } = this;
    const empties = paint.standIns();
    const lens = new THREE.Scene();
    for (const m of [this.opening.material, reel.copy, paint.mirror, ...post.passes]) lens.add(new THREE.Mesh(post.quad.geometry, m));
    try { await Promise.all([r.compileAsync(lens, post.qcam), r.compileAsync(empties, this.camera)]); } catch (e) { /* they compile on first use instead */ }
    reel.update(0);
    paint.reflect();
    this.unseen(empties);
    post.render(null, null, { time: 0, source: this.opening.material, out: this.nowhere });
  }

  /** Draws a whole frame that is not shown. */
  unseen(scene) {
    this.post.render(scene, this.camera, { film: this.reel.light.texture, time: 0, out: this.nowhere });
  }

  /** Builds the room and gets it ready to draw, one small step at a time. pause() is
      awaited between the steps, so the page can hold the work back. */
  async build(data, pause) {
    await pause();
    this.cinema = await buildCinema({ scene: this.scene, data, paint: this.paint, mobile: this.mobile, pause });
    this.pickables = this.cinema.pickables;
    this.cinema.setDetail(this.mobile ? 1 : 2);
    this.cinema.update(this.camera, 0);
    for (const t of [...this.cinema.textures, ...this.reel.textures]) {
      this.renderer.initTexture(t);
      await pause();
    }
    // send the shapes over as well, a few at a time
    const { children } = this.cinema.group;
    const culled = children.map((m) => m.frustumCulled);
    children.forEach((m) => { m.visible = false; m.frustumCulled = false; });
    for (const m of children) {
      m.visible = true;
      this.renderer.setRenderTarget(this.post.main);
      this.renderer.render(this.scene, this.camera);
      m.visible = false;
      await pause();
    }
    children.forEach((m, i) => { m.visible = true; m.frustumCulled = culled[i]; });
    this.cinema.reflect();
    this.unseen(this.scene);
    await pause();
    this.ready = true;
  }

  resize() {
    const w = Math.max(1, window.innerWidth);
    const h = Math.max(1, window.innerHeight);
    this.width = w;
    this.height = h;
    const budget = (this.mobile ? 1.9e6 : 4.4e6) * this.scale;
    const dpr = Math.min(window.devicePixelRatio || 1, 2, Math.sqrt(budget / (w * h)));
    this.dpr = dpr;
    this.renderer.setSize(Math.round(w * dpr), Math.round(h * dpr), false);
    this.post.setSize(w, h, dpr);
    const aspect = w / h;
    this.camera.aspect = aspect;
    // keep the horizontal field generous on tall screens
    this.baseFov = aspect >= 1 ? 42 : Math.min(72, 42 + (1 / aspect - 1) * 22);
    this.camera.fov = this.baseFov;
    this.camera.updateProjectionMatrix();
    if (this.opening) this.opening.resize(w, h);
  }

  /** How far from the screen the lens sees the picture fill the window exactly. */
  coverDistance(fov = this.baseFov) {
    const t = Math.tan((fov * Math.PI) / 360);
    return Math.min(SCREEN.h / 2 / t, SCREEN.w / 2 / (t * this.camera.aspect));
  }

  /** On slow graphics hardware, gives up the costliest effects first. */
  adaptQuality(dt) {
    this.times.push(dt);
    if (this.times.length < 90) return;
    const sorted = this.times.slice().sort((a, b) => a - b);
    const typical = sorted[Math.floor(sorted.length * 0.6)];
    this.times.length = 0;
    if (typical < 1 / 42 || this.tier >= 5) return;
    this.tier++;
    if (this.tier === 1) this.post.setQuality(Math.min(1, this.post.quality));
    else if (this.tier === 2) { this.scale = 0.7; this.resize(); this.cinema.setDetail(1); } else if (this.tier === 3) { this.scale = 0.48; this.resize(); this.cinema.setDetail(0); } else if (this.tier === 4) this.post.setQuality(0);
    else { this.scale = 0.34; this.resize(); }
  }

  /** CSS-pixel rectangle covered by the cinema screen. */
  screenRect() {
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    let behind = false;
    for (const c of this._corners) {
      const v = this._v.copy(c).project(this.camera);
      if (v.z > 1) behind = true;
      const x = (v.x * 0.5 + 0.5) * this.width, y = (0.5 - v.y * 0.5) * this.height;
      x0 = Math.min(x0, x); x1 = Math.max(x1, x);
      y0 = Math.min(y0, y); y1 = Math.max(y1, y);
    }
    return { x: x0, y: y0, w: x1 - x0, h: y1 - y0, behind };
  }

  pick(ndc) {
    if (!this.cinema) return null;
    this.raycaster.setFromCamera(ndc, this.camera);
    const hit = this.raycaster.intersectObjects(this.pickables, false)[0];
    return hit ? hit.object.userData.pick || null : null;
  }

  render(dt, time) {
    const { light: l, post, reel, cinema } = this;
    reel.update(dt);
    const p = post.mPrint.uniforms;
    p.uFade.value = l.fade;
    p.uFlash.value = l.flash;
    p.uVignette.value = l.vignette;
    if (this.opening && this.opening.active) {
      this.opening.update();
      post.render(null, null, { time, source: this.opening.material });
      return;
    }
    if (!this.ready) {                     // nothing to show yet
      this.renderer.setRenderTarget(null);
      this.renderer.clear();
      return;
    }
    for (let i = 0; i < 5; i++) this.poster[i] = damp(this.poster[i], this.posterGoal[i], 4.5, dt);
    const U = cinema.uniforms;
    const full = smoothstep(0.55, 1, l.house);
    U.uFilmGain.value = GAIN.film;
    U.uHouse.value = GAIN.house * l.house;
    U.uWave.value = l.wave;
    U.uStage.value = GAIN.stage * l.stage;
    U.uPractical.value = GAIN.practical * l.practical;
    for (let i = 0; i < 5; i++) U.uPoster.value[i] = GAIN.poster * this.poster[i];
    // a blue cove against the amber lamps; warm white once the show is over
    const c = l.practical;
    const cv = c * (1 - 0.6 * full);
    U.uCove.value.setRGB(0.082 * cv + 0.46 * full, 0.064 * cv + 0.31 * full, 0.25 * cv + 0.20 * full);
    U.uDown.value.setRGB(0.012 * c + 0.52 * full, 0.011 * c + 0.38 * full, 0.020 * c + 0.26 * full);
    U.uBeam.value = l.beam;
    U.uExit.value = l.exit;
    U.uAir.value = 0.016 * l.air;
    cinema.update(this.camera, dt);
    cinema.reflect();
    post.beam = l.beam * l.air;
    post.haze = 0.016 * l.air;
    post.house = l.house;
    post.render(this.scene, this.camera, { film: reel.light.texture, time });
  }
}
