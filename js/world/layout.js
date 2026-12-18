// Dimensions of the picture house, in metres. The screen wall is at -z,
// the projection booth at +z, the poster wall at +x.

export const ROOM = { halfW: 9, front: -12, back: 14, height: 9.8 };

export const ROWS = { z0: -6, step: 1.25, count: 12, rise: 0.24 };

export const STAGE = { front: -9.4, height: 0.9 };

export const SCREEN = { w: 11, h: 11 / 2.39, x: 0, y: 4.95, z: -11.82 };

export const BOOTH = { x: 0, y: 7.55, z: 13.94, w: 0.95, h: 0.55 };

/** Height of the stepped (raked) floor at depth z. */
export function floorY(z) {
  const start = ROWS.z0 - ROWS.step / 2;
  if (z < start) return 0;
  const i = Math.min(ROWS.count - 1, Math.floor((z - start) / ROWS.step));
  return i * ROWS.rise;
}

export const SCONCE_Z = [-6.4, -3.6, -0.8, 2.0, 4.8, 7.6, 10.4];
export const sconceY = (z) => Math.min(floorY(z) + 3.45, 6.6);

export const POSTER = { w: 1.5, h: 2.25, x: 8.9 };
export const POSTERS_Z = [-5.0, -2.2, 0.6, 3.4, 6.2];
export const posterY = (z) => floorY(z) + 2.95;

// on the left wall, by the front of the house
export const EXIT = { x: -8.94, y: 3.55, z: -8.2 };
