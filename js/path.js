// The camera's journey through the picture house.
//
// Each key pins a camera pose to a scroll position. Between keys every channel
// follows a monotone cubic, so speed changes gradually: the camera slows down
// in front of something worth reading, but never stops dead and never jumps.

const CHANNELS = ['x', 'y', 'z', 'yaw', 'pitch', 'fov', 'house', 'stage', 'lens', 'aperture'];
const TAU = Math.PI * 2;

/** Build a key from a position and a point to look at. */
export function key(y, pos, look, extra = {}) {
  const dx = look.x - pos.x;
  const dy = look.y - pos.y;
  const dz = look.z - pos.z;
  return {
    at: y,
    x: pos.x, y: pos.y, z: pos.z,
    yaw: Math.atan2(-dx, -dz),
    pitch: Math.atan2(dy, Math.hypot(dx, dz)),
    fov: extra.fov ?? null,
    house: extra.house ?? 0.3,
    stage: extra.stage ?? 0.5,
    // how far away the lens is focused, in metres
    lens: extra.lens ?? Math.hypot(dx, dy, dz),
    aperture: extra.aperture ?? 1,
    rest: !!extra.rest,
  };
}

export class CameraPath {
  constructor() {
    this.keys = [];
    this.slopes = {};
  }

  set(keys, baseFov) {
    const k = keys.slice().sort((a, b) => a.at - b.at);
    // two keys on the same pixel would make an infinite slope
    for (let i = 1; i < k.length; i++) if (k[i].at - k[i - 1].at < 1) k[i].at = k[i - 1].at + 1;
    // always turn the short way round, without wrapping
    for (let i = 1; i < k.length; i++) {
      let d = k[i].yaw - k[i - 1].yaw;
      d -= TAU * Math.round(d / TAU);
      k[i].yaw = k[i - 1].yaw + d;
    }
    k.forEach((e) => { if (e.fov === null) e.fov = baseFov; });
    this.keys = k;
    const n = k.length;
    for (const c of CHANNELS) {
      const m = new Float64Array(n);
      for (let i = 1; i < n - 1; i++) {
        const h0 = k[i].at - k[i - 1].at;
        const h1 = k[i + 1].at - k[i].at;
        const d0 = (k[i][c] - k[i - 1][c]) / h0;
        const d1 = (k[i + 1][c] - k[i][c]) / h1;
        if (d0 * d1 > 0) {
          const w0 = 2 * h1 + h0;
          const w1 = h1 + 2 * h0;
          m[i] = (w0 + w1) / (w0 / d0 + w1 / d1);
        }
      }
      this.slopes[c] = m;
    }
  }

  index(y) {
    const k = this.keys;
    let lo = 0;
    let hi = k.length - 1;
    while (hi - lo > 1) {
      const mid = (lo + hi) >> 1;
      if (k[mid].at <= y) lo = mid; else hi = mid;
    }
    return lo;
  }

  sample(y, out = {}) {
    const k = this.keys;
    if (!k.length) return out;
    const i = this.index(y);
    const a = k[i];
    const b = k[Math.min(i + 1, k.length - 1)];
    const h = b.at - a.at;
    const t = h > 0 ? Math.min(1, Math.max(0, (y - a.at) / h)) : 0;
    const t2 = t * t;
    const t3 = t2 * t;
    const h00 = 2 * t3 - 3 * t2 + 1;
    const h10 = t3 - 2 * t2 + t;
    const h01 = -2 * t3 + 3 * t2;
    const h11 = t3 - t2;
    for (const c of CHANNELS) {
      const m = this.slopes[c];
      out[c] = h00 * a[c] + h10 * h * m[i] + h01 * b[c] + h11 * h * m[Math.min(i + 1, k.length - 1)];
    }
    return out;
  }

  /** The closest resting view, for visitors who prefer less motion. */
  restIndex(y) {
    let best = 0;
    let dist = Infinity;
    this.keys.forEach((e, i) => {
      const d = Math.abs(e.at - y);
      if (e.rest && d < dist) { dist = d; best = i; }
    });
    return best;
  }
}

/** Follows a target like a camera on a fluid head: no steps, no overshoot. */
export class Follower {
  constructor(channels, speed) {
    this.channels = channels;
    this.speed = speed;
    this.pos = {};
    this.vel = {};
    this.ready = false;
  }

  snap(target) {
    for (const c of this.channels) { this.pos[c] = target[c]; this.vel[c] = 0; }
    this.ready = true;
  }

  update(target, dt) {
    if (!this.ready) { this.snap(target); return this.pos; }
    const w = this.speed;
    const e = Math.exp(-w * dt);
    for (const c of this.channels) {
      const d = this.pos[c] - target[c];
      const v = this.vel[c];
      const j = v + w * d;
      this.pos[c] = target[c] + (d + j * dt) * e;
      this.vel[c] = (v - j * w * dt) * e;
    }
    return this.pos;
  }
}
