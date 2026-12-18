"""Packs the baked cinema for the website.

python cinema_export.py BAKE_DIR OUT_DIR [--small 1024]

cinema.bin   geometry, gzip, quantised and delta coded (read by js/world/cinema.js)
lm-*.webp    light maps, stored as (light / range) ^ 1/4
env-*.webp   panorama reflected by polished things, same encoding
"""
import argparse, gzip, json, os, struct, sys
import numpy as np
from PIL import Image

ap = argparse.ArgumentParser()
ap.add_argument('src')
ap.add_argument('out')
ap.add_argument('--small', type=int, default=1024, help='size of the phone versions')
ap.add_argument('--no-maps', action='store_true')
ap.add_argument('--only', default='', help='only files whose name starts with this')
A = ap.parse_args()
os.makedirs(A.out, exist_ok=True)

Z = np.load(os.path.join(A.src, 'geometry.npz'))
groups = {}
for k in Z.files:
    if '/' in k:
        g, m, a = k.split('/')
        groups.setdefault(g, {}).setdefault(m, {})[a] = Z[k]

# ------------------------------------------------------------------ geometry
blob = bytearray()


def stream(a, kind):
    """deltas, then low bytes followed by high bytes: gzip likes that"""
    a = np.asarray(a).ravel()
    if kind == 'u16':
        d = np.diff(a.astype('i4'), prepend=0).astype('i2').astype('i4')
        z = ((d << 1) ^ (d >> 31)).astype('u4') & 0xffff
        planes = 2
    elif kind == 'u32':
        d = np.diff(a.astype('i8'), prepend=0)
        z = ((d << 1) ^ (d >> 63)).astype('u8')
        planes = 3
        assert z.max() < 1 << 24
    else:
        d = np.diff(a.astype('i4'), prepend=0)
        z = (d & 0xff).astype('u4')
        planes = 1
    off = len(blob)
    for p in range(planes):
        blob.extend(((z >> (8 * p)) & 0xff).astype('u1').tobytes())
    return off


def quant(a, lo, span):
    return np.clip(np.round((a - lo) / span * 65535), 0, 65535).astype('u2')


head = {'groups': {}, 'tile': int(Z['tile']), 'spots': np.round(Z['spots'], 4).ravel().tolist()}
total = 0
for g, mats in groups.items():
    P = np.concatenate([v['P'] for v in mats.values()])
    lo, hi = P.min(0), P.max(0)
    span = np.maximum(hi - lo, 1e-6)
    head['groups'][g] = {'min': lo.round(6).tolist(), 'span': span.round(6).tolist(), 'mats': {}}
    for m, v in sorted(mats.items()):
        P, N, U, K, T = v['P'], v['N'], v['uv'], v['lm'], v['tri']
        # put vertices in the order the triangles use them, and share identical ones
        q = np.concatenate([quant(P, lo, span), np.round(N * 127).astype('i4') + 128, np.round(U * 2048).astype('i4') + (1 << 20), quant(K, 0, 1)], 1).astype('i4')
        _, first, inv = np.unique(q, axis=0, return_index=True, return_inverse=True)
        t = inv.ravel()[T]
        order, seen = np.unique(t.ravel(), return_index=True)
        rank = np.empty(len(first), 'i8')
        rank[:] = -1
        by = order[np.argsort(seen)]
        rank[by] = np.arange(len(by))
        idx = rank[t]
        src = first[by]
        P, N, U, K = P[src], N[src], U[src], K[src]
        ulo, uhi = U.min(0), U.max(0)
        uspan = np.maximum(uhi - ulo, 1e-6)
        qp, qu, qk = quant(P, lo, span), quant(U, ulo, uspan), quant(K, 0, 1)
        n8 = np.clip(np.round(N * 127), -127, 127).astype('i1').astype('i4')
        e = {'v': len(P), 'i': int(idx.size), 'uv': [*ulo.round(6).tolist(), *uspan.round(6).tolist()],
             'p': [stream(qp[:, k], 'u16') for k in range(3)], 'n': [stream(n8[:, k], 'u8') for k in range(3)],
             't': [stream(qu[:, k], 'u16') for k in range(2)], 'l': [stream(qk[:, k], 'u16') for k in range(2)],
             'x': stream(idx, 'u32')}
        head['groups'][g]['mats'][m] = e
        total += idx.size // 3
h = json.dumps(head, separators=(',', ':')).encode()
h += b' ' * (-len(h) % 4)
raw = struct.pack('<I', len(h)) + h + bytes(blob)
packed = gzip.compress(raw, 9, mtime=0)
open(os.path.join(A.out, 'cinema.bin'), 'wb').write(packed)
print('cinema.bin %d KB (%d KB unpacked), %d triangles' % (len(packed) // 1024, len(raw) // 1024, total))
if A.no_maps:
    sys.exit()

# ------------------------------------------------------------------ light
rng = np.random.default_rng(1)
ranges = json.load(open(os.path.join(A.out, 'light.json'))) if A.only else {}


def smooth(a, px):
    """quiets leftover noise without crossing strong edges (works on log light)"""
    e = np.log2(a + 0.004)
    out, w = np.zeros_like(a), np.zeros(a.shape[:2] + (1,), 'f4')
    r = 1
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            b, f = np.roll(a, (dy, dx), (0, 1)), np.roll(e, (dy, dx), (0, 1))
            k = np.exp(-(dx * dx + dy * dy) / 1.6 - ((f - e) ** 2).sum(2, keepdims=True) / (3 * 0.30 ** 2))
            out += b * k
            w += k
    return out / w


def despeckle(a):
    """stray bright texels come down to the level of the light around them"""
    l = a.max(2)
    ring = np.stack([np.roll(l, (dy, dx), (0, 1)) for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dy or dx])
    top = np.partition(ring, 5, axis=0)[5]                 # third brightest of the eight
    k = np.where(l > top * 1.12 + 1e-4, top / np.maximum(l, 1e-6), 1.0)
    return a * k[..., None]


def save(name, a, rmax, size=None, q=90):
    a = np.clip(a / rmax, 0, 1) ** 0.25
    im = (a[::-1] * 255 + rng.uniform(-0.5, 0.5, a.shape) + 0.5).clip(0, 255).astype('u1')      # dithered, top row first
    im = Image.fromarray(im)
    if size and im.size[0] != size:
        im = im.resize((size, size), Image.LANCZOS)
    p = os.path.join(A.out, name + '.webp')
    im.save(p, quality=q, method=6)
    return os.path.getsize(p) // 1024


for f in sorted(os.listdir(A.src)):
    if not f.endswith('.npy') or not f.startswith(A.only):
        continue
    a = np.load(os.path.join(A.src, f)).astype('f4')
    if f.startswith('lm_'):
        _, what, g = f[:-4].split('_')
        a = smooth(despeckle(a), 1)
        r = float(np.clip(np.percentile(a.max(2), 99.93) * 1.15, 0.05, 12.0))
        name = 'lm-%s-%s' % (what, g.lower())
        ranges['%s-%s' % (what, g.lower())] = round(r, 4)
        kb = save(name, a, r)
        small = save(name + '-s', a, r, A.small, 86)
        print('%-16s range %6.2f  %5d KB  phone %4d KB' % (name, r, kb, small))
    elif f.startswith('pano_'):
        g = f[5:-4].lower()
        r = float(min(40.0, a.max()))
        ranges['env-' + g] = round(r, 4)
        print('%-16s range %6.2f  %5d KB' % ('env-' + g, r, save('env-' + g, a, r, None, 92)))
json.dump(ranges, open(os.path.join(A.out, 'light.json'), 'w'))
print(ranges)
