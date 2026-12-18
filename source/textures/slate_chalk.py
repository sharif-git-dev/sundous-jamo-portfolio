"""Chalk handwriting for the slate, built from pen strokes and board grain.

python slate_chalk.py OUT_DIR        writes slate-chalk.png (read by blender/slate.py)
"""
import os, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
Image.MAX_IMAGE_PIXELS = None
MM = 27; W, H = 300 * MM, 220 * MM
rng = np.random.default_rng(11)

def catmull(pts, n=26):
    p = np.array(pts, float); p = np.vstack([2 * p[0] - p[1], p, 2 * p[-1] - p[-2]])
    out = []
    for i in range(1, len(p) - 2):
        t = np.linspace(0, 1, n, endpoint=False)[:, None]
        a, b, c, d = p[i - 1], p[i], p[i + 1], p[i + 2]
        out.append(0.5 * ((2 * b) + (-a + c) * t + (2 * a - 5 * b + 4 * c - d) * t**2 + (-a + 3 * b - 3 * c + d) * t**3))
    out.append(p[-2][None]); return np.vstack(out)

def noise(cell_x, cell_y, seed):
    r = np.random.default_rng(seed)
    w, h = max(2, int(W / (cell_x * MM))), max(2, int(H / (cell_y * MM)))
    im = Image.fromarray((r.random((h, w)) * 255).astype('uint8'))
    return np.asarray(im.resize((W, H), Image.BICUBIC), np.float32) / 255

press = Image.new('L', (W, H), 0); d = ImageDraw.Draw(press)
def stroke(pts, width, p0=0.95, p1=0.8, straight=False):
    q = np.array(pts, float) if straight else catmull(pts)
    if straight:
        q = np.vstack([q[i] + (q[i + 1] - q[i]) * np.linspace(0, 1, 40)[:, None] for i in range(len(q) - 1)])
    n = len(q); wob = np.cumsum(rng.normal(0, 0.018, (n, 2)), 0); q = q + wob - wob.mean(0)
    for i in range(n - 1):
        f = i / max(1, n - 1)
        v = int(255 * np.clip(p0 + (p1 - p0) * f + 0.05 * np.sin(f * 9), 0, 1))
        ww = width * (0.9 + 0.16 * np.sin(f * 5.1 + width)) * MM
        a, b = q[i] * MM, q[i + 1] * MM
        d.line([tuple(a), tuple(b)], fill=v, width=int(ww))
        r = ww / 2; d.ellipse([b[0] - r, b[1] - r, b[0] + r, b[1] + r], fill=v)

def at(ox, oy, w, h, pts): return [(ox + x * w, oy + y * h) for x, y in pts]
w = 4.3
# ROLL: A
stroke(at(38, 90, 34, 42, [(0.02, 1.02), (0.26, 0.5), (0.5, 0.0)]), w)
stroke(at(38, 90, 34, 42, [(0.49, 0.02), (0.72, 0.48), (0.98, 1.0)]), w, 0.98, 0.7)
stroke(at(38, 90, 34, 42, [(0.14, 0.68), (0.5, 0.63), (0.9, 0.62)]), w * 0.92, 0.85, 0.6)
# SCENE: 1
stroke(at(136, 89, 24, 43, [(0.08, 0.26), (0.36, 0.12), (0.62, -0.02)]), w, 0.8, 0.95)
stroke(at(136, 89, 24, 43, [(0.62, -0.01), (0.6, 0.5), (0.57, 1.02)]), w, 1.0, 0.85)
# TAKE: 1
stroke(at(231, 88, 24, 44, [(0.04, 0.28), (0.34, 0.13), (0.6, -0.01)]), w, 0.82, 0.96)
stroke(at(231, 88, 24, 44, [(0.6, 0.0), (0.59, 0.5), (0.54, 1.0)]), w, 1.0, 0.82)
# rings round DUSK and EXT
def ring(cx, cy, rx, ry, start, sweep, width):
    t = np.linspace(start, start + sweep, 13); k = np.linspace(0.97, 1.07, 13)
    stroke([(cx + rx * np.cos(a) * s, cy + ry * np.sin(a) * s) for a, s in zip(t, k)], width, 0.95, 0.55)
ring(74, 160.2, 16.5, 10.6, -2.1, 6.85, 2.3)
ring(194, 160.0, 13.6, 10.2, -1.7, 6.75, 2.3)

P = np.asarray(press.filter(ImageFilter.GaussianBlur(0.30 * MM)), np.float32) / 255
grain = 0.50 * noise(0.16, 0.16, 1) + 0.28 * noise(0.45, 0.4, 2) + 0.22 * noise(2.4, 0.2, 3)
grain = (grain - grain.min()) / (grain.max() - grain.min())
g = np.clip((P * 1.22 - 0.16 - grain * 0.92) / 0.2, 0, 1); cover = g * g * (3 - 2 * g)
# loose powder around the strokes, and the ghosts of takes wiped off before
img = Image.fromarray((cover * 255).astype('uint8'))
halo = np.asarray(img.resize((W // 8, H // 8)).filter(ImageFilter.GaussianBlur(5)).resize((W, H), Image.BICUBIC), np.float32) / 255
ghost = Image.new('L', (W // 4, H // 4), 0); gd = ImageDraw.Draw(ghost); s = MM / 4
def gline(pts, wd, v):
    q = catmull(pts, 14) * s; gd.line([tuple(a) for a in q], fill=v, width=int(wd * s), joint='curve')
for k in range(26):
    cx, cy = rng.uniform(20, 280), rng.uniform(84, 170); a = rng.uniform(-0.5, 0.35); l = rng.uniform(24, 74)
    gline([(cx - l / 2, cy - a * l / 2), (cx, cy + rng.uniform(-4, 4)), (cx + l / 2, cy + a * l / 2)], rng.uniform(9, 22), int(rng.uniform(26, 70)))
gline(at(148, 92, 22, 38, [(0.05, 0.2), (0.5, 0), (0.95, 0.25), (0.5, 0.7), (0.02, 1), (1, 0.98)]), 4.2, 150)
gline(at(243, 92, 22, 38, [(0.05, 0.1), (0.6, 0), (0.85, 0.25), (0.4, 0.48), (0.92, 0.72), (0.5, 1.0), (0.02, 0.9)]), 4.2, 140)
gh = np.asarray(ghost.filter(ImageFilter.GaussianBlur(1.1 * s)).resize((W, H), Image.BICUBIC), np.float32) / 255
streak = 0.55 * noise(5.5, 0.22, 5) + 0.45 * noise(0.2, 0.2, 6)
dust = gh * (0.35 + 0.9 * np.clip(streak * 1.8 - 0.55, 0, 1))
out = np.clip(cover * 0.96 + halo * 0.10 * (0.4 + grain) + dust * 0.17, 0, 1)
os.makedirs(sys.argv[1], exist_ok=True)
Image.fromarray((out * 255).astype('uint8')).save(os.path.join(sys.argv[1], 'slate-chalk.png'))
