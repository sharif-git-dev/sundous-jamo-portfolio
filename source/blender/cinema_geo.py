"""The picture house, as geometry. Pure numpy: no Blender needed to import this.

Everything is made of patches: small grids of points with their own flat chart,
so the ray-traced light can be stored without seams. Coordinates match the site:
x to the right, y up, z towards the projection booth. The screen is at -z.
"""
import math
import numpy as np

PI, TAU = math.pi, 2 * math.pi
A = lambda *v: np.array(v, float)
lerp = lambda a, b, t: a + (b - a) * t

HALF, FRONT, BACK, TOP = 9.0, -12.0, 14.0, 9.8
Z0, STEP, ROWS, RISE = -6.0, 1.25, 12, 0.24
START = Z0 - STEP / 2
LAST_Y = (ROWS - 1) * RISE
STAGE_Z, STAGE_Y = -9.4, 0.9
SCR_W, SCR_H, SCR_Y, SCR_Z = 11.0, 11 / 2.39, 4.95, -11.82
BOOTH = (0.0, 7.55, 13.94, 0.95, 0.55)
PILASTERS = [-9.2 + 2.8 * i for i in range(9)]
SCONCE_Z = PILASTERS[1:8]
POSTERS_Z = [-5.0, -2.2, 0.6, 3.4, 6.2]
EXIT_Z = -7.8
FOOT_X = [-6.05 + 1.1 * i for i in range(12)]
ARCH_X, ARCH_Y, ARCH_R, ARCH_Z = 6.55, 8.38, 1.25, -10.1


def floorY(z):
    return 0.0 if z < START else min(ROWS - 1, math.floor((z - START) / STEP)) * RISE


def rake(z):
    return float(np.clip((z - START) / STEP, 0, ROWS - 1)) * RISE


def sconceY(z):
    return min(floorY(z) + 3.45, 6.6)


def posterY(z):
    return floorY(z) + 2.95


# ------------------------------------------------------------------ patches
class Patch:
    """one chart: several grids that lie side by side on the same flat sheet"""

    def __init__(s, mat, dens=1.0):
        s.mat, s.dens, s.parts, s.w, s.h = mat, dens, [], 0.0, 0.0


def seg_len(P, axis):
    d = np.linalg.norm(np.diff(P, axis=axis), axis=2)
    return d.mean(axis=1 - axis)


def normals(P):
    """smooth normals of a grid, u x v"""
    def grad(Q, ax):
        g = np.empty_like(Q)
        n = Q.shape[ax]
        sl = lambda i: tuple(slice(None) if a != ax else i for a in range(3))
        g[sl(0)] = Q[sl(1)] - Q[sl(0)]
        g[sl(n - 1)] = Q[sl(n - 1)] - Q[sl(n - 2)]
        if n > 2:
            g[sl(slice(1, n - 1))] = Q[sl(slice(2, n))] - Q[sl(slice(0, n - 2))]
        return g
    N = np.cross(grad(P, 0), grad(P, 1))
    L = np.linalg.norm(N, axis=2, keepdims=True)
    bad = L[..., 0] < 1e-12
    if bad.any():                                  # poles: borrow a neighbour
        good = N[~bad].mean(0) if (~bad).any() else A(0, 1, 0)
        for i, j in zip(*np.where(bad)):
            row = N[i][~bad[i]] if (~bad[i]).any() else N[:, j][~bad[:, j]] if (~bad[:, j]).any() else good[None]
            N[i, j] = row.mean(0)
        L = np.linalg.norm(N, axis=2, keepdims=True)
    return N / np.maximum(L, 1e-12)


class Builder:
    def __init__(s):
        s.patches = []
        s.M = [(np.eye(3), np.zeros(3))]

    # -- transforms
    def push(s, R=None, t=(0, 0, 0)):
        R0, t0 = s.M[-1]
        R = np.eye(3) if R is None else R
        s.M.append((R0 @ R, R0 @ np.asarray(t, float) + t0))

    def pop(s):
        s.M.pop()

    def xf(s, P):
        R, t = s.M[-1]
        return P @ R.T + t

    # -- primitives
    def grids(s, mat, parts, w=None, h=None, dens=1.0, flip=False, uvrot=False, uvoff=(0, 0), toward=None):
        """parts: list of (P, N or None, cu, cv) with chart coordinates in metres;
        toward: a point the surface should face, instead of working out flip by hand"""
        if toward is not None:
            t = s.xf(np.asarray(toward, float))
            side = 0.0
            for P, N, cu, cv in parts:
                Q = s.xf(P)
                C = np.cross(Q[1:, :-1] - Q[:-1, :-1], Q[:-1, 1:] - Q[:-1, :-1])
                D = t - (Q[:-1, :-1] + Q[1:, 1:]) / 2
                side += float((C * D / np.linalg.norm(D, axis=2, keepdims=True)).sum())
            flip = side < 0
        pt = Patch(mat, dens)
        pt.w = w if w is not None else max(p[2].max() for p in parts)
        pt.h = h if h is not None else max(p[3].max() for p in parts)
        mirrored = np.linalg.det(s.M[-1][0]) < 0
        for P, N, cu, cv in parts:
            P = s.xf(P)
            if N is None:
                N = normals(P)
                if flip:
                    N = -N
            else:
                N = N @ s.M[-1][0].T
            # triangles must wind the same way as the normals
            nu, nv = P.shape[:2]
            G = np.cross(P[1:, :-1] - P[:-1, :-1], P[:-1, 1:] - P[:-1, :-1]).sum((0, 1))
            wind = float((np.cross(P[1:, :-1] - P[:-1, :-1], P[:-1, 1:] - P[:-1, :-1]) * N[:-1, :-1]).sum())
            CU, CV = np.meshgrid(cu, cv, indexing='ij')
            uv = np.stack([CV if uvrot else CU, CU if uvrot else CV], 2) + np.asarray(uvoff, float)
            pt.parts.append(dict(P=P, N=N, c=np.stack([CU, CV], 2), uv=uv, rev=wind < 0))
        s.patches.append(pt)
        return pt

    def grid(s, mat, P, flip=False, N=None, **kw):
        P = np.asarray(P, float)
        cu = np.concatenate([[0], np.cumsum(seg_len(P, 0))])
        cv = np.concatenate([[0], np.cumsum(seg_len(P, 1))])
        return s.grids(mat, [(P, N, cu, cv)], flip=flip, **kw)

    def quad(s, mat, a, b, c, d, nu=1, nv=1, **kw):
        """corners a-b along u, a-d along v; faces towards (b-a) x (d-a)"""
        a, b, c, d = (np.asarray(v, float) for v in (a, b, c, d))
        u = np.linspace(0, 1, nu + 1)[:, None, None]
        v = np.linspace(0, 1, nv + 1)[None, :, None]
        return s.grid(mat, (a * (1 - u) + b * u) * (1 - v) + (d * (1 - u) + c * u) * v, **kw)

    def sweep(s, mat, prof, path, flip=False, crease=28, dens=1.0, **kw):
        """prof: (n,2) points; path(p2)->(m,3) places a profile point along the path.
        Sharp corners of the profile keep sharp normals but share one chart."""
        prof = np.asarray(prof, float)
        d = np.diff(prof, axis=0)
        L = np.linalg.norm(d, axis=1)
        cum = np.concatenate([[0], np.cumsum(L)])
        cuts = [0]
        for i in range(1, len(prof) - 1):
            ca = np.dot(d[i - 1], d[i]) / max(1e-12, L[i - 1] * L[i])
            if ca < math.cos(math.radians(crease)):
                cuts.append(i)
        cuts.append(len(prof) - 1)
        parts = []
        mid = path(prof.mean(0))
        cv = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(mid, axis=0), axis=1))])
        for a, b in zip(cuts, cuts[1:]):
            P = np.stack([path(p) for p in prof[a:b + 1]], 0)
            parts.append((P, None, cum[a:b + 1], cv))
        return s.grids(mat, parts, w=cum[-1], h=cv[-1], flip=flip, dens=dens, **kw)

    def tube(s, mat, pts, r, seg=8, closed=False, dens=1.0, **kw):
        pts = np.asarray(pts, float)
        n = len(pts)
        T = np.roll(pts, -1, 0) - np.roll(pts, 1, 0) if closed else np.gradient(pts, axis=0)
        T /= np.linalg.norm(T, axis=1, keepdims=True)
        ref = A(0, 1, 0) if abs(T[0][1]) < 0.9 else A(1, 0, 0)
        B = np.cross(T[0], ref)
        B /= np.linalg.norm(B)
        rings = []
        idx = list(range(n)) + ([0] if closed else [])
        r = np.broadcast_to(r, (n,))
        frames = []
        for i in range(n):
            B = B - T[i] * np.dot(B, T[i])
            B /= np.linalg.norm(B)
            frames.append((B.copy(), np.cross(T[i], B)))
        ang = np.linspace(0, TAU, seg + 1)
        P = np.empty((seg + 1, len(idx), 3))
        N = np.empty_like(P)
        for k, i in enumerate(idx):
            b, c = frames[i]
            N[:, k] = np.cos(ang)[:, None] * b + np.sin(ang)[:, None] * c
            P[:, k] = pts[i] + N[:, k] * r[i]
        cu = ang * float(r.mean())
        cv = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(pts[idx], axis=0), axis=1))])
        return s.grids(mat, [(P, N, cu, cv)], dens=dens, **kw)

    def lathe(s, mat, prof, c, seg=24, a0=0.0, a1=TAU, axis='y', dens=1.0, flip=False, crease=40, **kw):
        """prof: (radius, height) points"""
        c = np.asarray(c, float)
        ang = np.linspace(a0, a1, seg + 1)

        def path(p):
            x, z = np.cos(ang) * p[0], np.sin(ang) * p[0]
            h = np.full_like(x, p[1])
            return c + (np.stack([x, h, z], 1) if axis == 'y' else np.stack([x, z, h], 1) if axis == 'z' else np.stack([h, x, z], 1))
        prof = np.asarray(prof, float)
        # give the chart a sensible height even where the radius is zero
        return s.sweep(mat, prof, path, dens=dens, crease=crease, flip=flip, **kw)

    def rbox(s, mat, c, size, r=0.01, seg=2, faces='xXyYzZ', n=(1, 1, 1), dens=1.0, bend=None, uvrot=False):
        """box with rounded edges; bend(P)->P deforms it afterwards"""
        c, h = np.asarray(c, float), np.asarray(size, float) / 2
        r = min(r, h.min() * 0.999)
        t = np.tan(np.linspace(-PI / 4, PI / 4, 2 * seg + 1)[seg:]) if seg else np.zeros(1)

        def nodes(k, m):
            e = (h[k] - r) + r * t                        # rounded zone, corner to face
            flat = np.linspace(-(h[k] - r), h[k] - r, m + 1)
            return np.unique(np.round(np.concatenate([-e[::-1], flat, e]), 9))
        for f in faces:
            k = 'xyz'.index(f.lower())
            sg = 1 if f.isupper() else -1
            a, b = [(1, 2), (2, 0), (0, 1)][k]
            U, V = np.meshgrid(nodes(a, n[a]), nodes(b, n[b]), indexing='ij')
            Q = np.empty(U.shape + (3,))
            Q[..., k], Q[..., a], Q[..., b] = sg * h[k], U, V
            inner = np.clip(Q, -(h - r), h - r)
            D = Q - inner
            L = np.linalg.norm(D, axis=2, keepdims=True)
            N = np.where(L > 1e-9, D / np.maximum(L, 1e-9), 0)
            flatn = np.zeros(3)
            flatn[k] = sg
            N = np.where(L > 1e-9, N, flatn)
            P = inner + N * r + c
            if bend is not None:
                P = bend(P)
                N = None
            s.grid(mat, P, N=N, flip=sg < 0 if N is None else False, dens=dens, uvrot=uvrot)

    def mirror_copy(s, patches, fix=None):
        """the same patches on the other side of the room"""
        for p in patches:
            q = Patch(p.mat, p.dens)
            q.w, q.h = p.w, p.h
            for g in p.parts:
                P, N = g['P'].copy(), g['N'].copy()
                P[..., 0] *= -1
                N[..., 0] *= -1
                uv = g['uv'].copy()
                q.parts.append(dict(P=P, N=N, c=g['c'], uv=uv, rev=not g['rev']))
            s.patches.append(q)


def arc(cx, cy, r, a0, a1, n):
    a = np.radians(np.linspace(a0, a1, n))
    return [(cx + r * math.cos(t), cy + r * math.sin(t)) for t in a]


def bead(x, y, r, n=7, up=True):
    """half round along a vertical (up) or horizontal line, for profiles"""
    return arc(x, y, r, -90, 90, n) if up else arc(x, y, r, 180, 0, n)


rotY = lambda a: np.array([[math.cos(a), 0, math.sin(a)], [0, 1, 0], [-math.sin(a), 0, math.cos(a)]])
rotX = lambda a: np.array([[1, 0, 0], [0, math.cos(a), -math.sin(a)], [0, math.sin(a), math.cos(a)]])


# ------------------------------------------------------------------ the room
def floors(b):
    X = HALF
    b.quad('carpet', (-X, 0, START), (X, 0, START), (X, 0, STAGE_Z), (-X, 0, STAGE_Z), uvoff=(0, 0))
    for i in range(ROWS):
        z0 = START + i * STEP
        z1 = BACK if i == ROWS - 1 else z0 + STEP
        y = i * RISE
        if i:
            b.quad('carpet', (-X, y, z1), (X, y, z1), (X, y, z0), (-X, y, z0), uvoff=(0, -z1))
            b.quad('carpet', (X, y - RISE, z0), (-X, y - RISE, z0), (-X, y, z0), (X, y, z0), dens=0.8)
        else:
            continue
    b.quad('carpet', (-X, 0, START + STEP), (X, 0, START + STEP), (X, 0, START), (-X, 0, START))
    # brass edges on the aisle steps, and the light under each one
    for i in range(1, ROWS):
        z, y = START + i * STEP, i * RISE
        for x0, x1 in ((-1.10, 1.10), (7.24, 8.93), (-8.93, -7.24)):
            prof = [(0.050, 0.001), (0.048, 0.006), (0.004, 0.007), (-0.004, 0.003), (-0.006, -0.004), (-0.005, -0.024)]
            xs = np.array([x0, x1])
            b.sweep('brass', prof, lambda p: np.stack([xs, np.full(2, y + p[1]), np.full(2, z + p[0])], 1), flip=True, dens=0.6)
            b.quad('e_step', (x1, y - 0.036, z - 0.003), (x0, y - 0.036, z - 0.003), (x0, y - 0.025, z - 0.004), (x1, y - 0.025, z - 0.004), dens=0.1)


def along(zs, yf=None):
    """path along the right-hand wall; profile is (distance from wall, height)"""
    zs = np.asarray(zs, float)
    off = np.zeros(len(zs)) if yf is None else np.array([yf(z) for z in zs])
    return lambda p: np.stack([np.full(len(zs), HALF - p[0]), off + p[1], zs], 1)


def wall(b):
    """the right-hand wall; the left is its mirror"""
    first = len(b.patches)
    brk = [START, START + (ROWS - 1) * STEP]
    zz = np.unique(np.concatenate([[-9.5], brk, np.linspace(-9.5, BACK, 20)]))
    # walnut dado, following the rake
    prof = [(0.050, -0.32), (0.050, 0.15), (0.044, 0.165), (0.030, 0.185), (0.014, 0.19), (0.014, 0.915), (0.030, 0.925),
            (0.040, 0.945), (0.040, 1.035), (0.052, 1.05), *arc(0.060, 1.085, 0.026, -60, 90, 6), (0.0, 1.115)]
    b.sweep('wood', prof, along(zz, rake), uvrot=True, toward=(0, 4, 2))
    for z in np.arange(-9.1, BACK - 0.2, 0.70):
        y = rake(z)
        b.rbox('wood', (HALF - 0.016, y + 0.55, z), (0.032, 0.76, 0.085), r=0.006, seg=1, faces='xzZ', uvrot=True, dens=0.7)
    # handrail
    rail = np.unique(np.concatenate([brk, np.linspace(-9.0, BACK - 0.5, 26)]))
    b.tube('brass', [(HALF - 0.135, rake(z) + 0.90, z) for z in rail], 0.021, 10, dens=0.6)
    for z in np.arange(-8.7, BACK - 0.5, 1.4):
        y = rake(z) + 0.90
        b.tube('brass', [(HALF - 0.012, y - 0.075, z), (HALF - 0.085, y - 0.072, z), (HALF - 0.128, y - 0.045, z), (HALF - 0.135, y - 0.018, z)], 0.0085, 6, dens=0.5)

    # bays of pleated fabric between the pilasters
    hw = 0.31
    for k in range(len(PILASTERS) - 1):
        za, zb = PILASTERS[k] + hw, PILASTERS[k + 1] - hw
        zs = np.unique(np.concatenate([[za, zb], [q for q in brk if za < q < zb]]))
        lo = np.array([rake(z) + 1.10 for z in zs])
        P = np.stack([np.stack([np.full(len(zs), HALF - 0.006), lo, zs], 1), np.stack([np.full(len(zs), HALF - 0.006), np.full(len(zs), 7.92), zs], 1)], 1)
        b.grid('pleat', P, flip=False, uvoff=(k * 0.37, 0), dens=1.25)
        # gilded bead framing each bay
        m = 0.045
        ya, yb = rake(za) + 1.17, rake(zb) + 1.17
        for p, q in (((za + m, ya), (zb - m, yb)), ((zb - m, yb), (zb - m, 7.84)), ((zb - m, 7.84), (za + m, 7.84)), ((za + m, 7.84), (za + m, ya))):
            b.tube('gold', [(HALF - 0.010, p[1], p[0]), (HALF - 0.010, q[1], q[0])], 0.017, 8, dens=0.5)

    # fluted pilasters
    fl = [(-hw, 0.0), (-hw, 0.150), (-hw + 0.012, 0.162)]
    nf, fr = 5, 0.0415
    pitch = (2 * hw - 0.10) / nf
    for i in range(nf):
        c = -hw + 0.05 + pitch * (i + 0.5)
        fl += [(c - fr, 0.162)] + [(c + fr * math.cos(t), 0.162 - fr * 0.80 * math.sin(t)) for t in np.linspace(PI, 0, 9)[1:-1]] + [(c + fr, 0.162)]
    fl += [(hw - 0.012, 0.162), (hw, 0.150), (hw, 0.0)]
    for z in PILASTERS:
        y0 = rake(z - hw) + 1.0
        ys = np.array([y0, 7.42])
        b.sweep('plaster', fl, lambda p: np.stack([np.full(2, HALF - p[1]), ys, np.full(2, z + p[0])], 1), dens=1.15, crease=24, toward=(0, 4, z))
        # plinth in walnut, gilded cap
        yb = rake(z - hw) - 0.30
        b.rbox('wood', (HALF - 0.095, (yb + rake(z + hw) + 1.16) / 2, z), (0.19, rake(z + hw) + 1.16 - yb, 2 * hw + 0.05), r=0.010, seg=1, faces='xYzZ', uvrot=True)
        y = rake(z + hw) + 1.16
        b.rbox('gold', (HALF - 0.093, y + 0.020, z), (0.205, 0.040, 2 * hw + 0.065), r=0.016, seg=2, faces='xYyzZ', dens=0.6)
        for (w, d, h, yy) in ((0.70, 0.205, 0.045, 7.440), (0.665, 0.185, 0.200, 7.555), (0.72, 0.215, 0.050, 7.675), (0.79, 0.250, 0.060, 7.730), (0.87, 0.290, 0.140, 7.835)):
            b.rbox('gold', (HALF - d / 2, yy, z), (d, h, w), r=0.011, seg=2, faces='xyYzZ', dens=0.7)
        # reeds standing in the cap
        for i in range(11):
            zz_ = z - 0.30 + 0.06 * i
            b.tube('gold', [(HALF - 0.187, 7.468, zz_), (HALF - 0.187, 7.640, zz_)], 0.020, 6, dens=0.4)

    # entablature, cornice with its hidden trough, and the cove
    prof = [(0.0, 7.90), (0.185, 7.90), (0.185, 8.05), (0.205, 8.06), (0.205, 8.12), (0.215, 8.13), *arc(0.215, 8.155, 0.022, -90, 90, 6), (0.085, 8.18), (0.085, 8.46)]
    b.sweep('plaster', prof, along(zz), dens=0.9, toward=(0, 4, 2))
    prof = [(0.085, 8.46), (0.115, 8.465), (0.130, 8.49), *[(0.13 + 0.33 * (0.5 - 0.5 * math.cos(PI * t)), 8.49 + 0.20 * t) for t in np.linspace(0, 1, 10)[1:]],
            (0.485, 8.70), (0.485, 8.80), (0.455, 8.81), (0.44, 8.80), (0.43, 8.70), (0.02, 8.69)]
    b.sweep('gold', prof, along(zz), dens=0.9, toward=(0, 4, 2))
    b.quad('e_cove', (HALF - 0.27, 8.695, -9.4), (HALF - 0.27, 8.695, BACK - 0.05), (HALF - 0.18, 8.695, BACK - 0.05), (HALF - 0.18, 8.695, -9.4), dens=0.05, flip=True)
    prof = [(0.02, 8.69), (0.0, 8.72)] + [(1.16 * (1 - math.cos(t)), 8.72 + 1.08 * math.sin(t)) for t in np.linspace(0, PI / 2, 14)][1:] + [(3.50, 9.80)]
    b.sweep('ceiling', prof, along([-10.1, BACK]), dens=0.8, toward=(0, 4, 2))
    prof = [(3.50, 9.80), *arc(3.535, 9.80, 0.035, 180, 360, 9)]
    b.sweep('gold', prof, along([-10.1, BACK]), dens=0.5, toward=(0, 4, 2))
    prof = [(3.57, 9.80), (3.62, 9.80), (3.62, 9.90), (3.70, 9.90), (3.70, 10.02), (3.78, 10.05), (3.78, 10.12), (HALF, 10.12)]
    b.sweep('ceiling', prof, along([-10.1, BACK]), dens=0.7, toward=(0, 4, 2))
    # little fans along the frieze
    for z in np.arange(-9.1, BACK - 0.1, 0.35):
        ang = np.linspace(0, PI, 9)
        rr = np.array([0.02, 0.135])
        P = np.empty((9, 2, 3))
        for i, t in enumerate(ang):
            for j, q in enumerate(rr):
                lift = 0.022 * (0.35 + 0.65 * (i % 2)) * (j * 0.6 + 0.4)
                P[i, j] = (HALF - 0.087 - lift, 8.225 + q * math.sin(t) * 1.45, z - q * math.cos(t))
        b.grid('gold', P, toward=(0, 8.3, z), dens=0.6)
    # beams across the outer ceiling and the coffer
    for z in PILASTERS[1:]:
        b.rbox('ceiling', (6.66, 9.755, z), (2.36, 0.13, 0.42), r=0.02, seg=1, faces='yzZ', dens=0.6)
    b.mirror_copy(b.patches[first:])


def beams(b):
    for z in PILASTERS[1:]:
        b.rbox('ceiling', (0, 10.065, z), (10.46, 0.14, 0.34), r=0.02, seg=1, faces='yzZ', dens=0.6)
    for k in range(len(PILASTERS) - 1):
        z = (PILASTERS[k] + PILASTERS[k + 1]) / 2
        for x in (-6.55, -2.6, 2.6, 6.55):
            y = 9.80 if abs(x) > 5 else 10.12
            b.lathe('brass', [(0.085, y - 0.002), (0.090, y - 0.012), (0.118, y - 0.012), (0.124, y)], (x, 0, z), 20, dens=0.4, toward=(x, 0, z))
            b.lathe('e_down', [(0.001, y - 0.004), (0.086, y - 0.004)], (x, 0, z), 16, dens=0.1, toward=(x, 0, z))


def sconces(b):
    """frosted glass tiers held by brass, one on every pilaster"""
    for side in (1, -1):
        for z in SCONCE_Z:
            y = sconceY(z)
            b.push(rotY(-PI / 2 if side > 0 else PI / 2), (side * (HALF - 0.162), y, z))
            # local: +z out of the wall, x along it
            b.rbox('brass', (0, -0.02, 0.011), (0.150, 0.70, 0.022), r=0.008, seg=2, faces='XxYyZ', dens=0.6)
            b.rbox('brass', (0, -0.02, 0.026), (0.050, 0.80, 0.016), r=0.006, seg=2, faces='XxYyZ', dens=0.5)
            half = dict(a0=0.0, a1=PI)
            for (r0, r1, y0, y1) in ((0.058, 0.098, -0.205, -0.085), (0.098, 0.138, -0.055, 0.075), (0.138, 0.182, 0.105, 0.245)):
                b.lathe('e_glass', [(r0, y0), (r0 * 0.72 + r1 * 0.28 + 0.004, y0 + 0.3 * (y1 - y0)), (r0 * 0.36 + r1 * 0.64 + 0.005, y0 + 0.65 * (y1 - y0)), (r1, y1)], (0, 0, 0.034), 20, dens=0.2, toward=(0, 0, 6), **half)
            for (r, yy) in ((0.102, -0.070), (0.142, 0.090), (0.186, 0.258)):
                b.lathe('brass', [(r - 0.012, yy - 0.015), (r, yy - 0.015), (r + 0.006, yy), (r, yy + 0.015), (r - 0.012, yy + 0.015)], (0, 0, 0.034), 20, dens=0.4, toward=(0, 0, 6), **half)
            b.lathe('brass', [(0.0005, -0.300), (0.014, -0.292), (0.018, -0.275), (0.012, -0.258), (0.030, -0.240), (0.056, -0.222), (0.062, -0.205)], (0, 0, 0.034), 16, dens=0.4, toward=(0, 0, 6), **half)
            b.pop()


def slit(b, x, y, dens):
    """a tall, narrow pane in a brass surround"""
    w, h = 0.105, 0.82
    b.quad('e_port', (x - w / 2, y - h / 2, 0.1085), (x + w / 2, y - h / 2, 0.1085), (x + w / 2, y + h / 2, 0.1085), (x - w / 2, y + h / 2, 0.1085), dens=0.15)
    for (cx, cy, sx, sy) in ((0, h / 2 + 0.012, w + 0.048, 0.024), (0, -h / 2 - 0.012, w + 0.048, 0.024), (-w / 2 - 0.012, 0, 0.024, h), (w / 2 + 0.012, 0, 0.024, h)):
        b.rbox('brass', (x + cx, y + cy, 0.115), (sx, sy, 0.018), r=0.005, seg=1, faces='xXyYZ', dens=0.6 * dens)


def door(b, z, side, sign=True):
    b.push(rotY(-PI / 2 if side > 0 else PI / 2), (side * (HALF - 0.0), 0, z))
    for s in (-1, 1):
        b.rbox('wood', (s * 0.395, 1.175, 0.085), (0.780, 2.350, 0.045), r=0.006, seg=1, faces='XxYZ', uvrot=True, dens=1.2)
        for (yc, hh) in ((0.55, 0.78),):
            b.rbox('wood', (s * 0.395, yc, 0.112), (0.52, hh, 0.016), r=0.012, seg=2, faces='XxYyZ', uvrot=True)
        slit(b, s * 0.395, 1.62, 1.0)
        b.rbox('brass', (s * 0.085, 1.12, 0.1105), (0.085, 0.36, 0.006), r=0.002, seg=1, faces='XxYyZ', dens=0.6)
        b.tube('brass', [(s * 0.12, 1.00, 0.112), (s * 0.12, 1.00, 0.155), (s * 0.66, 1.00, 0.155), (s * 0.66, 1.00, 0.112)], 0.0135, 8, dens=0.6)
    for (x, w) in ((-0.855, 0.14), (0.855, 0.14)):
        b.rbox('wood', (x, 1.21, 0.065), (w, 2.42, 0.13), r=0.012, seg=2, faces='XxZ', uvrot=True)
    b.rbox('wood', (0, 2.44, 0.070), (1.90, 0.17, 0.14), r=0.014, seg=2, faces='XxYyZ')
    b.rbox('gold', (0, 2.545, 0.075), (1.98, 0.045, 0.16), r=0.016, seg=2, faces='XxYyZ', dens=0.6)
    if sign:
        b.rbox('black', (0, 3.02, 0.085), (0.86, 0.34, 0.12), r=0.012, seg=2, faces='XxYyZ')
        b.rbox('brass', (0, 3.02, 0.142), (0.90, 0.38, 0.010), r=0.004, seg=1, faces='XxYyZ', dens=0.5)
        b.quad('e_exit', (-0.41, 2.87, 0.1505), (0.41, 2.87, 0.1505), (0.41, 3.17, 0.1505), (-0.41, 3.17, 0.1505), dens=0.2)
    b.pop()


def arch_path(step=0.25):
    """outline of the stage opening, from the stage up, over, and down; returns points and outward normals"""
    pts, nrm = [], []
    for y in np.arange(STAGE_Y, ARCH_Y - ARCH_R, step):
        pts.append((-ARCH_X, y)); nrm.append((-1, 0))
    for a in np.linspace(PI, PI / 2, 15):
        pts.append((-ARCH_X + ARCH_R + ARCH_R * math.cos(a), ARCH_Y - ARCH_R + ARCH_R * math.sin(a))); nrm.append((math.cos(a), math.sin(a)))
    for x in np.arange(-ARCH_X + ARCH_R + step, 0, step):
        pts.append((x, ARCH_Y)); nrm.append((0, 1))
    pts, nrm = np.array(pts), np.array(nrm, float)
    P = np.concatenate([pts, [[0, ARCH_Y]], pts[::-1] * [-1, 1]])
    N = np.concatenate([nrm, [[0, 1]], nrm[::-1] * [-1, 1]])
    return P, N


def proscenium(b):
    P, N = arch_path()
    path = lambda p: np.concatenate([P + N * p[0], np.full((len(P), 1), p[1])], 1)
    z = ARCH_Z
    # stepped, gilded frame: deep inside edge first
    prof = [(0.0, z - 0.75), (0.0, z - 0.52), *[(0.030 - 0.030 * math.cos(t), z - 0.52 + 0.030 * math.sin(t)) for t in np.linspace(0, PI, 8)][1:],
            (0.115, z - 0.52), (0.115, z - 0.40), (0.135, z - 0.385), (0.255, z - 0.385), (0.255, z - 0.30),
            *[(0.285 - 0.030 * math.cos(t), z - 0.30 + 0.032 * math.sin(t)) for t in np.linspace(0, PI, 8)][1:], (0.330, z - 0.30)]
    b.sweep('gold', prof, path, dens=1.3, flip=True)
    prof = [(0.660, z - 0.30), *[(0.690 - 0.030 * math.cos(t), z - 0.30 + 0.034 * math.sin(t)) for t in np.linspace(0, PI, 8)][1:], (0.735, z - 0.30), (0.735, z - 0.14), (0.750, z - 0.125),
            (0.860, z - 0.125), (0.860, z - 0.02), *[(0.905 - 0.045 * math.cos(t), z - 0.02 + 0.045 * math.sin(t)) for t in np.linspace(0, PI, 9)][1:], (0.965, z - 0.02), (1.020, z - 0.06), (1.020, z - 0.30)]
    b.sweep('gold', prof, path, dens=1.3, flip=True)
    # the band between them is reeded across
    L = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    n = int(L[-1] / 0.115) * 8
    t = np.linspace(0, L[-1], n + 1)
    px, py = np.interp(t, L, P[:, 0]), np.interp(t, L, P[:, 1])
    nx, ny = np.interp(t, L, N[:, 0]), np.interp(t, L, N[:, 1])
    wave = np.abs(np.sin(PI * t / (L[-1] / (n // 8)))) ** 0.62
    G = np.empty((n + 1, 4, 3))
    for j, (o, k) in enumerate(((0.328, 0.0), (0.352, 1.0), (0.638, 1.0), (0.662, 0.0))):
        G[:, j, 0], G[:, j, 1], G[:, j, 2] = px + nx * o, py + ny * o, z - 0.305 + 0.048 * wave * k
    b.grid('gold', G, dens=1.6, toward=(0, 4, 2))
    # wall above the arch and behind it
    b.quad('ceiling', (-HALF, 8.6, z - 0.04), (HALF, 8.6, z - 0.04), (HALF, 10.4, z - 0.04), (-HALF, 10.4, z - 0.04), dens=0.6)
    # crest: a fan over the middle of the arch
    for s in range(13):
        a = math.radians(8 + s * 164 / 12)
        r1 = 0.62 + 0.10 * math.cos((s - 6) / 6 * PI / 2)
        d = A(math.cos(a), math.sin(a), 0)
        o = A(0, ARCH_Y + 0.62, z + 0.05)
        b.tube('gold', [o + d * 0.14, o + d * r1 * 0.6, o + d * r1], np.array([0.016, 0.034, 0.030]), 8, dens=0.6)
    b.lathe('gold', [(0.001, 0.12), (0.06, 0.112), (0.12, 0.085), (0.15, 0.04), (0.16, 0.0)], (0, ARCH_Y + 0.62, z - 0.02), 24, axis='z', dens=0.6, toward=(0, ARCH_Y, 5))

    # reeded quarter-turn between the arch and the side walls
    first = len(b.patches)
    u = np.linspace(0, 1, 1 + 13 * 7)
    cx = lerp(7.55, 8.86, u)
    cz = lerp(z - 0.02, -9.46, u ** 1.7)
    tx, tz = np.gradient(cx), np.gradient(cz)
    ln = np.hypot(tx, tz)
    rx, rz = -tz / ln, tx / ln
    bump_ = np.abs(np.sin(PI * 13 * u)) ** 0.7 * 0.050
    G = np.empty((len(u), 2, 3))
    for j, y in enumerate((STAGE_Y * 0, 10.2)):
        G[:, j] = np.stack([cx + rx * bump_, np.full(len(u), y), cz + rz * bump_], 1)
    b.grid('plaster', G, flip=False, dens=1.0)
    ring = lambda y, r: b.tube('gold', np.stack([cx[::6] + rx[::6] * 0.05, np.full(len(cx[::6]), y), cz[::6] + rz[::6] * 0.05], 1), r, 8, dens=0.5)
    ring(1.02, 0.030); ring(1.12, 0.018); ring(7.96, 0.034); ring(7.84, 0.018); ring(8.10, 0.018)
    b.mirror_copy(b.patches[first:])


def stage(b):
    X = HALF
    b.quad('stage', (-X, STAGE_Y, STAGE_Z), (X, STAGE_Y, STAGE_Z), (X, STAGE_Y, FRONT), (-X, STAGE_Y, FRONT), dens=1.2)
    xs = np.array([-X, X])
    path = lambda p: np.stack([xs, np.full(2, p[1]), np.full(2, STAGE_Z + p[0])], 1)
    b.sweep('brass', [(0.0, STAGE_Y), (0.020, STAGE_Y), (0.034, STAGE_Y - 0.008), (0.040, STAGE_Y - 0.022), (0.034, STAGE_Y - 0.038), (0.016, STAGE_Y - 0.044)], path, dens=0.8)
    b.sweep('wood', [(0.016, STAGE_Y - 0.044), (0.016, STAGE_Y - 0.115), (-0.010, STAGE_Y - 0.130), (-0.010, 0.175), (0.016, 0.16), (0.022, 0.0)], path, uvrot=True)
    for x in np.arange(-8.4, 8.5, 1.2):
        b.rbox('wood', (x, 0.47, STAGE_Z + 0.004), (0.11, 0.64, 0.026), r=0.005, seg=1, faces='xXZ', uvrot=True, dens=0.8)
    for x in np.arange(-7.8, 7.9, 1.2):
        b.tube('gold', [(x - 0.44, 0.25, STAGE_Z - 0.006), (x + 0.44, 0.25, STAGE_Z - 0.006), (x + 0.44, 0.70, STAGE_Z - 0.006), (x - 0.44, 0.70, STAGE_Z - 0.006)], 0.010, 6, closed=True, dens=0.5)
    # footlights in brass shells
    for x in FOOT_X:
        c = (x, STAGE_Y + 0.004, STAGE_Z - 0.10)
        prof = [(0.105 * math.cos(t), 0.135 * math.sin(t)) for t in np.linspace(0, PI / 2, 9)]
        b.lathe('brass', prof, c, 18, a0=0.0, a1=PI, dens=0.7, toward=(x, 1.2, 0))
        prof = [(0.098 * math.cos(t), 0.126 * math.sin(t)) for t in np.linspace(0, PI / 2, 9)]
        b.lathe('shell', prof, c, 18, a0=0.0, a1=PI, dens=0.4, toward=(x, 1.2, -12))
        b.lathe('e_foot', [(0.001, 0.078), (0.020, 0.074), (0.031, 0.055), (0.032, 0.038), (0.020, 0.018), (0.013, 0.0)], (x, STAGE_Y + 0.004, STAGE_Z - 0.115), 14, dens=0.1, flip=True)
    # black velvet around the picture
    b.quad('black', (-X, 0.9, SCR_Z - 0.05), (X, 0.9, SCR_Z - 0.05), (X, 9.6, SCR_Z - 0.05), (-X, 9.6, SCR_Z - 0.05), dens=0.4)
    w, h, m = SCR_W / 2, SCR_H / 2, 0.055
    for (x, y, sx, sy) in ((0, h + m, 2 * w + 4 * m, 2 * m), (0, -h - m, 2 * w + 4 * m, 2 * m), (-w - m, 0, 2 * m, 2 * h), (w + m, 0, 2 * m, 2 * h)):
        b.rbox('black', (x, SCR_Y + y, SCR_Z + 0.01), (sx, sy, 0.07), r=0.02, seg=2, faces='xXyYZ', dens=0.6)


def skirt(b):
    """gathered velvet between the stage and the picture"""
    nu, nv, folds = 620, 14, 47
    S, T = np.meshgrid(np.linspace(0, 1, nu + 1), np.linspace(0, 1, nv + 1), indexing='ij')
    x = lerp(-6.35, 6.35, S)
    ph = TAU * folds * (S + 0.0022 * np.sin(S * 61) + 0.0016 * np.sin(S * 137 + 2)) + 0.5 * np.sin(T * 2.2 + S * 31)
    amp = (0.040 + 0.030 * T) * (0.82 + 0.18 * np.sin(S * 83 + 1))
    z = -11.46 + amp * (np.sin(ph) + 0.20 * np.sin(2 * ph + 0.8)) + 0.07 * T
    y = lerp(2.50, STAGE_Y + 0.010, T) - 0.012 * np.cos(ph) * T
    b.grid('velvet', np.stack([x + 0.010 * np.cos(ph), y, z], 2)[:, ::-1], dens=1.1, flip=False)
    xs = np.array([-6.4, 6.4])
    path = lambda p: np.stack([xs, np.full(2, 2.50 + p[1]), np.full(2, -11.46 + p[0])], 1)
    b.sweep('gold', [(0.065, -0.030), *arc(0.065, 0.0, 0.030, -90, 90, 7), (-0.06, 0.030)], path, dens=0.8, toward=(0, 4, 2))


def drapes(b):
    """heavy velvet: two gathered curtains and a row of swags"""
    first = len(b.patches)
    nu, nv, folds = 264, 46, 11
    s = np.linspace(0, 1, nu + 1)
    t = np.linspace(0, 1, nv + 1)
    S, T = np.meshgrid(s, t, indexing='ij')
    y = lerp(8.75, STAGE_Y + 0.012, T)
    tie = np.exp(-((y - 2.75) / 0.62) ** 2)                 # gathered by a cord here
    low = np.clip((2.75 - y) / 1.85, 0, 1)
    up = np.clip((y - 2.75) / 6.0, 0, 1)
    inner = 6.95 - 1.22 * up ** 0.62 - 0.34 * np.sin(low * PI / 2) ** 1.2
    outer = 7.62 + 0.10 * up + 0.05 * low
    ph = TAU * folds * (S + 0.018 * np.sin(S * 9 + T * 2.1)) + 0.55 * np.sin(T * 3.7 + S * 5)
    amp = (0.060 + 0.085 * (1 - tie)) * (0.80 + 0.20 * np.sin(S * 17.0 + 1.0)) * (0.55 + 0.45 * np.clip(T * 9, 0, 1))
    wave = np.sin(ph) + 0.22 * np.sin(2 * ph + 0.6) + 0.10 * np.sin(0.5 * ph + T * 3)
    x = lerp(inner, outer, S) + 0.012 * np.cos(ph)
    z = -11.08 + amp * wave + 0.10 * tie * np.cos((S - 0.5) * PI) + 0.03 * np.sin(T * 5 + S * 3)
    b.grid('velvet', np.stack([x, y, z], 2)[:, ::-1], dens=1.7, flip=False)
    a = np.linspace(0, TAU, 28)[:-1]
    for k, r in ((0, 0.026), (1, 0.026)):
        ring = np.stack([7.285 + 0.385 * np.cos(a), 2.74 - 0.05 * k + 0.10 * np.cos(a), -11.06 + 0.235 * np.sin(a)], 1)
        b.tube('gold', ring, r, 8, closed=True, dens=0.7)
    for (dx, L) in ((0.0, 0.52), (0.09, 0.60)):
        c = (6.93 + dx, 2.62, -10.84)
        b.lathe('gold', [(0.001, 0.04), (0.030, 0.02), (0.040, -0.01), (0.026, -0.045), (0.034, -0.065), (0.050, -0.12), (0.062, -L * 0.72), (0.066, -L)], c, 18, dens=0.7, flip=True)
    b.mirror_copy(b.patches[first:])
    # swags
    n, x0, w = 9, -6.75, 1.5
    for k in range(n):
        mu, mv = 34, 44
        u = np.linspace(0, 1, mu + 1)
        v = np.linspace(0, 1, mv + 1)
        U, Vv = np.meshgrid(u, v, indexing='ij')
        hang = 4 * U * (1 - U)
        yy = 8.70 - Vv * (0.42 + 0.98 * hang ** 0.85) - 0.05 * hang
        fold = np.sin(Vv * TAU * 5.2 + 0.6 * np.sin(U * 5 + k)) * 0.5 + 0.5
        zz = -10.93 + (0.17 * hang ** 0.7 * np.sin(Vv * PI * 0.62) + 0.075 * fold ** 1.4 * hang ** 0.55 * (0.35 + 0.65 * Vv)) + (0.035 if k % 2 else 0.0)
        xx = x0 + w * k + U * w + 0.06 * (U - 0.5) * (1 - Vv)
        b.grid('velvet', np.stack([xx, yy, zz], 2)[:, ::-1], dens=1.5)
        # bullion fringe along the lower edge
        e = np.stack([xx[:, -1], yy[:, -1], zz[:, -1] + 0.004], 1)
        G = np.stack([e + A(0, -0.115, 0.004), e + A(0, 0.018, 0.010)], 1)
        b.grid('fringe', G, dens=1.0)
    for k in range(n + 1):
        cxk = x0 + w * k
        mu, mv = 46, 14
        U, Vv = np.meshgrid(np.linspace(0, 1, mu + 1), np.linspace(0, 1, mv + 1), indexing='ij')
        wd = 0.125 + 0.195 * Vv
        L = 0.84 - 0.36 * np.abs(U * 2 - 1)
        ph = TAU * 4 * U
        # the tails hang clear in front of the swags, so the two cloths never cut through each other
        P = np.stack([cxk + (U - 0.5) * 2 * wd, 8.42 - Vv * L, -10.645 + 0.045 * np.sin(ph) * (0.35 + 0.65 * Vv) + 0.03 * Vv], 2)
        b.grid('velvet', P[:, ::-1], dens=1.5)
        G = np.stack([P[:, -1] + A(0, -0.115, 0.004), P[:, -1] + A(0, 0.018, 0.008)], 1)
        b.grid('fringe', G)


def back_wall(b):
    X, z = HALF, BACK
    xs = np.array([X, -X])
    path = lambda p: np.stack([xs, np.full(2, LAST_Y + p[1]), np.full(2, z - p[0])], 1)
    prof = [(0.050, -0.02), (0.050, 0.15), (0.030, 0.185), (0.014, 0.19), (0.014, 0.915), (0.030, 0.925), (0.040, 0.945), (0.040, 1.035), (0.060, 1.06), (0.060, 1.10), (0.0, 1.115)]
    b.sweep('wood', prof, path, uvrot=True, dens=0.7, toward=(0, 5, 0))
    bx, by, _, bw, bh = BOOTH
    ports = [(bx, by, bw, bh), (-2.1, by, 0.55, 0.42), (2.1, by, 0.55, 0.42)]
    b.quad('pleat', (X, LAST_Y + 1.1, z - 0.004), (-X, LAST_Y + 1.1, z - 0.004), (-X, 7.92, z - 0.004), (X, 7.92, z - 0.004), dens=0.5)
    b.quad('plaster', (X, 7.92, z - 0.06), (-X, 7.92, z - 0.06), (-X, 10.4, z - 0.06), (X, 10.4, z - 0.06), dens=0.5)
    b.rbox('plaster', (0, by, z - 0.06), (6.0, 1.30, 0.12), r=0.03, seg=2, faces='xXyYz', dens=0.6)
    for i, (px, py, w, h) in enumerate(ports):
        b.quad('e_booth' if i == 0 else 'e_port', (px + w / 2, py - h / 2, z - 0.1225), (px - w / 2, py - h / 2, z - 0.1225), (px - w / 2, py + h / 2, z - 0.1225), (px + w / 2, py + h / 2, z - 0.1225), dens=0.2)
        for (cx, cy, sx, sy) in ((0, h / 2 + 0.03, w + 0.12, 0.06), (0, -h / 2 - 0.03, w + 0.12, 0.06), (-w / 2 - 0.03, 0, 0.06, h), (w / 2 + 0.03, 0, 0.06, h)):
            b.rbox('brass', (px + cx, py + cy, z - 0.135), (sx, sy, 0.05), r=0.012, seg=2, faces='xXyYz', dens=0.5)
    for x in (-4.2, 4.2):
        b.push(rotY(PI), (x, LAST_Y, z + 0.0))
        for s in (-1, 1):
            b.rbox('wood', (s * 0.395, 1.175, 0.085), (0.780, 2.350, 0.045), r=0.006, seg=1, faces='XxYZ', uvrot=True, dens=0.6)
            slit(b, s * 0.395, 1.62, 0.5)
        for (px, w) in ((-0.855, 0.14), (0.855, 0.14)):
            b.rbox('wood', (px, 1.21, 0.065), (w, 2.42, 0.13), r=0.012, seg=1, faces='XxZ', uvrot=True, dens=0.6)
        b.rbox('gold', (0, 2.46, 0.075), (1.94, 0.10, 0.16), r=0.016, seg=2, faces='XxYyZ', dens=0.5)
        b.pop()


def posters(b):
    """moulded frames, a picture light over each one, and the prints themselves"""
    W, H = 1.5, 2.25
    for i, z in enumerate(POSTERS_Z):
        y = posterY(z)
        b.push(rotY(-PI / 2), (HALF, y, z))
        # frame profile: outward offset from the print, height off the wall
        prof = [(-0.012, 0.052), (0.004, 0.058), (0.012, 0.064), (0.020, 0.064), (0.026, 0.072), *[(0.052 + 0.026 * math.cos(t), 0.074 + 0.020 * math.sin(t)) for t in np.linspace(PI, 0, 8)],
                (0.084, 0.066), (0.096, 0.070), (0.108, 0.066), (0.116, 0.052), (0.118, 0.0)]
        cs = [(-1, -1), (1, -1), (1, 1), (-1, 1)]
        for k in range(4):
            (ax, ay), (bx, by) = cs[k], cs[(k + 1) % 4]
            path = lambda p, a=(ax, ay), q=(bx, by): np.array([[a[0] * (W / 2 + p[0]), a[1] * (H / 2 + p[0]), p[1]], [q[0] * (W / 2 + p[0]), q[1] * (H / 2 + p[0]), p[1]]])
            b.sweep('gold', prof, path, dens=1.6)
        b.quad('poster%d' % i, (-W / 2, -H / 2, 0.050), (W / 2, -H / 2, 0.050), (W / 2, H / 2, 0.050), (-W / 2, H / 2, 0.050), dens=1.6)
        # picture light
        ty = H / 2 + 0.275
        for x in (-0.20, 0.20):
            b.tube('brass', [(x, H / 2 + 0.085, 0.05), (x, H / 2 + 0.16, 0.10), (x, ty + 0.03, 0.17), (x, ty + 0.045, 0.235)], 0.0085, 8, dens=0.5)
        ang = np.linspace(math.radians(-35), math.radians(205), 14)
        xs = np.array([-0.46, 0.46])
        out = lambda r: (lambda p: np.stack([xs, np.full(2, ty + math.sin(p[0]) * r), np.full(2, 0.265 + math.cos(p[0]) * r)], 1))
        P = np.stack([np.stack([xs, np.full(2, ty + math.sin(t) * 0.040), np.full(2, 0.265 + math.cos(t) * 0.040)], 1) for t in ang], 0)
        b.grid('brass', P, dens=0.8, toward=(0, ty + 3, 0.265))
        P = np.stack([np.stack([xs, np.full(2, ty + math.sin(t) * 0.036), np.full(2, 0.265 + math.cos(t) * 0.036)], 1) for t in ang], 0)
        b.grid('shell', P, dens=0.4, toward=(0, ty - 3, 0.265))
        for sx in (-0.46, 0.46):
            b.lathe('brass', [(0.0005, 0), (0.040, 0)], (sx, ty, 0.265), 14, axis='x', dens=0.4, toward=(sx * 9, ty, 0.265))
        b.quad('e_lamp', (-0.44, ty - 0.012, 0.280), (0.44, ty - 0.012, 0.280), (0.44, ty - 0.012, 0.250), (-0.44, ty - 0.012, 0.250), dens=0.1, flip=True)
        # engraved plate
        b.rbox('brass', (0, -H / 2 - 0.335, 0.020), (0.80, 0.190, 0.016), r=0.004, seg=1, faces='XxYy', dens=0.6)
        b.quad('plate%d' % i, (-0.40, -H / 2 - 0.430, 0.0283), (0.40, -H / 2 - 0.430, 0.0283), (0.40, -H / 2 - 0.240, 0.0283), (-0.40, -H / 2 - 0.240, 0.0283), dens=1.2)
        b.pop()


def seat_spots():
    out = []
    for r in range(ROWS):
        for s in range(10):
            for x in (-1.45 - 0.6 * s, 1.45 + 0.6 * s):
                z = Z0 + r * STEP - 0.0055 * x * x
                out.append((x, r * RISE, z, math.atan2(x, z - SCR_Z) * 0.6))
    return out


def row_ends(b):
    """walnut standards at the end of every row, with a small light for the aisle"""
    for r in range(ROWS):
        for x, inner in ((-1.135, 1), (1.135, -1), (-7.165, -1), (7.165, 1)):
            z = Z0 + r * STEP - 0.0055 * x * x
            b.push(rotY(math.atan2(x, z - SCR_Z) * 0.6), (x, r * RISE, z))
            b.rbox('wood', (0, 0.475, 0.06), (0.052, 0.95, 0.50), r=0.024, seg=2, faces='xXYzZ', uvrot=True, dens=0.9)
            b.rbox('brass', (0, 0.012, 0.06), (0.085, 0.024, 0.54), r=0.006, seg=1, faces='xXYzZ', dens=0.4)
            s = inner
            b.rbox('brass', (s * 0.0275, 0.70, 0.06), (0.006, 0.115, 0.115), r=0.0025, seg=1, faces='xXyYzZ', dens=0.6)
            xx = s * 0.0275
            b.tube('brass', [(xx, 0.10, -0.135), (xx, 0.10, 0.255), (xx, 0.86, 0.255), (xx, 0.86, -0.135)], 0.004, 5, closed=True, dens=0.3)
            b.rbox('brass', (s * 0.034, 0.345, 0.06), (0.026, 0.040, 0.16), r=0.008, seg=2, faces='xXYzZ', dens=0.4)
            f = s > 0
            b.quad('e_aisle', (s * 0.024, 0.3245, -0.010), (s * 0.044, 0.3245, -0.010), (s * 0.044, 0.3245, 0.130), (s * 0.024, 0.3245, 0.130), dens=0.05, flip=not f)
            b.pop()


def seat(lo=False):
    """one chair, facing -z, its cushion folded up"""
    b = Builder()
    sg = 1 if lo else 2
    nx, ny = (10, 4) if lo else (30, 8)

    def curve(P, k=0.55):                              # wrap gently round the sitter
        P = P.copy()
        P[..., 2] -= k * P[..., 0] ** 2
        return P

    def tilt(P, a=-0.19, o=(0, 0.42, 0.20)):
        return (P - A(*o)) @ rotX(a).T.T @ np.eye(3) + A(*o) if False else (P - A(*o)) @ rotX(-a).T + A(*o)

    def pad(P):
        P = P.copy()
        front = np.clip((0.205 - P[..., 2]) / 0.05, 0, 1)
        fade = np.clip((0.235 - np.abs(P[..., 0])) / 0.03, 0, 1) * np.clip((P[..., 1] - 0.45) / 0.05, 0, 1) * np.clip((1.015 - P[..., 1]) / 0.05, 0, 1)
        ch = np.abs(np.sin(PI * (P[..., 0] / 0.094 + 0.5))) ** 0.55
        P[..., 2] -= front * fade * (0.030 * ch - 0.006) + front * 0.022 * np.cos(np.clip((P[..., 1] - 0.62) / 0.30, -1, 1) * PI / 2) ** 2
        return tilt(curve(P))
    b.rbox('velvet', (0, 0.735, 0.225), (0.515, 0.640, 0.085), r=0.036, seg=sg, faces='xXYyz', n=(nx, ny, 1), bend=pad, dens=1.0)
    b.rbox('velvet', (0, 0.735, 0.225), (0.515, 0.640, 0.085), r=0.036, seg=sg, faces='Z', n=(4, 2, 1), bend=lambda P: tilt(curve(P)), dens=0.25)

    def shell(P):
        P = P.copy()
        top = np.clip((P[..., 1] - 0.86) / 0.14, 0, 1)
        P[..., 0] *= 1 - 0.10 * top ** 2.4
        return tilt(curve(P))
    b.rbox('wood', (0, 0.690, 0.2775), (0.540, 0.600, 0.020), r=0.0095, seg=1, faces='xXYyZ', n=(5 if lo else 10, 2 if lo else 5, 1), bend=shell, dens=1.15, uvrot=True)
    # the folded seat: upholstery towards the back, a wooden pan towards us
    Rf = rotX(1.36)
    hinge = A(0, 0.445, 0.115)
    fold = lambda P: (P - A(0, 0, 0)) @ Rf.T + hinge
    b.rbox('velvet', (0, 0.040, -0.205), (0.485, 0.105, 0.425), r=0.040, seg=sg, faces='xXYzZ', n=(3, 1, 3), bend=fold, dens=0.75)
    b.rbox('velvet', (0, 0.040, -0.205), (0.485, 0.105, 0.425), r=0.040, seg=sg, faces='y', n=(1, 1, 1), bend=fold, dens=0.2)
    b.rbox('wood', (0, -0.0175, -0.205), (0.470, 0.018, 0.405), r=0.008, seg=1, faces='xXyzZ', n=(1, 1, 1), bend=fold, dens=1.0)
    b.rbox('wood', (0, -0.0175, -0.205), (0.470, 0.018, 0.405), r=0.008, seg=1, faces='Y', n=(1, 1, 1), bend=fold, dens=0.2)
    # arm and standard, shared with the neighbour
    b.rbox('wood', (0.30, 0.655, 0.030), (0.066, 0.030, 0.345), r=0.013, seg=sg, faces='xXyYzZ', dens=1.0)
    b.rbox('iron', (0.30, 0.345, 0.070), (0.030, 0.600, 0.270), r=0.010, seg=1, faces='xXzZ', dens=0.6)
    b.rbox('iron', (0.30, 0.016, 0.070), (0.070, 0.032, 0.340), r=0.010, seg=1, faces='xXYzZ', dens=0.4)
    return b.patches


# ------------------------------------------------------------------ chart packing
def pack(patches, size, pad=3, start=None):
    """places every chart on a square sheet; returns pixels per metre"""
    def attempt(d, place=False):
        rects = []
        for i, p in enumerate(patches):
            w = max(1.0, p.w * d * p.dens) + 2 * pad
            h = max(1.0, p.h * d * p.dens) + 2 * pad
            rot = h > w
            rects.append((i, int(math.ceil(max(w, h))), int(math.ceil(min(w, h))), rot))
        if max(r[1] for r in rects) > size:
            return None
        rects.sort(key=lambda r: (-r[2], -r[1]))
        sky = [(0, 0, size)]                            # x, y, width
        out = {}
        for i, w, h, rot in rects:
            best = None
            for k in range(len(sky)):
                x, y, _ = sky[k]
                if x + w > size:
                    break
                rem, yy, j = w, 0, k
                while rem > 0:
                    yy = max(yy, sky[j][1])
                    rem -= sky[j][2]
                    j += 1
                if yy + h <= size and (best is None or yy + h < best[0] or (yy + h == best[0] and x < best[1])):
                    best = (yy + h, x, yy, k)
            if best is None:
                return None
            top, x, y, k = best
            out[i] = (x, y, rot)
            new, rem = [(x, top, w)], w
            j = k
            while rem > 0:
                sx, sy, sw = sky[j]
                if sw <= rem:
                    rem -= sw
                    j += 1
                else:
                    sky[j] = (sx + rem, sy, sw - rem)
                    rem = 0
            sky[k:j] = new
            m = []
            for q in sky:
                if m and m[-1][1] == q[1]:
                    m[-1] = (m[-1][0], q[1], m[-1][2] + q[2])
                else:
                    m.append(q)
            sky = m
        return out
    lo, hi = 1.0, start or size / 4
    while attempt(hi) is not None:
        hi *= 1.5
    for _ in range(13):
        mid = (lo + hi) / 2
        if attempt(mid) is not None:
            lo = mid
        else:
            hi = mid
    spots = attempt(lo)
    places = [(*spots[i], max(1.0, p.w * lo * p.dens), max(1.0, p.h * lo * p.dens)) for i, p in enumerate(patches)]
    place(patches, places, size, pad)
    return lo, places


def place(patches, places, size, pad=3):
    for p, (x, y, rot, w, h) in zip(patches, places):
        for g in p.parts:
            cu, cv = g['c'][..., 0] / max(p.w, 1e-9) * w + pad, g['c'][..., 1] / max(p.h, 1e-9) * h + pad
            g['lm'] = np.stack([x + (cv if rot else cu), y + (cu if rot else cv)], 2) / size


def merge(patches):
    """one vertex list per material: position, normal, uv, light uv, triangles"""
    out = {}
    for p in patches:
        for g in p.parts:
            nu, nv = g['P'].shape[:2]
            idx = np.arange(nu * nv).reshape(nu, nv)
            a, b_, c, d = idx[:-1, :-1].ravel(), idx[1:, :-1].ravel(), idx[1:, 1:].ravel(), idx[:-1, 1:].ravel()
            tri = np.concatenate([np.stack([a, b_, c], 1), np.stack([a, c, d], 1)])
            if g['rev']:
                tri = tri[:, ::-1]
            out.setdefault(p.mat, []).append((g['P'].reshape(-1, 3), g['N'].reshape(-1, 3), g['uv'].reshape(-1, 2), g['lm'].reshape(-1, 2), tri))
    res = {}
    for m, L in out.items():
        n = np.cumsum([0] + [len(q[0]) for q in L])
        P, N, U, K = (np.concatenate([q[j] for q in L]) for j in range(4))
        T = np.concatenate([q[4] + n[i] for i, q in enumerate(L)])
        ar = np.linalg.norm(np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]]), axis=1)
        res[m] = dict(P=P, N=N, uv=U, lm=K, tri=T[ar > 1e-9])
    return res


def room():
    b = Builder()
    floors(b)
    wall(b)
    beams(b)
    sconces(b)
    door(b, EXIT_Z, -1, True)
    door(b, EXIT_Z, 1, False)
    proscenium(b)
    stage(b)
    skirt(b)
    drapes(b)
    back_wall(b)
    posters(b)
    row_ends(b)
    return b.patches


if __name__ == '__main__':
    import time
    t = time.time()
    r = room()
    d, _ = pack(r, 2048)
    m = merge(r)
    print('room: %d charts, %.1f px/m, %d tris, %d verts, %.1fs' % (len(r), d, sum(len(v['tri']) for v in m.values()), sum(len(v['P']) for v in m.values()), time.time() - t))
    for k, v in sorted(m.items()):
        print('  %-10s %6d tris' % (k, len(v['tri'])))
    for lo in (False, True):
        s = seat(lo)
        d, _ = pack(s, 136, pad=2)
        m = merge(s)
        print('seat%s: %d charts, %.1f px/m, %d tris, %d verts' % (' lo' if lo else '', len(s), d, sum(len(v['tri']) for v in m.values()), sum(len(v['P']) for v in m.values())))
