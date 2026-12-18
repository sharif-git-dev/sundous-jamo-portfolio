"""Seamless surface textures for the cinema. Writes <name>.webp (colour) and
<name>-n.webp (relief in red and green, roughness in blue).

python make_textures.py OUT_DIR
"""
import sys, os, math
import numpy as np
from PIL import Image, ImageDraw

OUT = sys.argv[1]
os.makedirs(OUT, exist_ok=True)
R = np.random.default_rng(20)


def noise(n, lo, hi, ax=1.0, ay=1.0, seed=None, slope=1.0):
    """periodic noise: a band of frequencies (cycles per tile), stretched by ax, ay"""
    r = np.random.default_rng(seed) if seed is not None else R
    f = np.fft.fft2(r.normal(size=(n, n)))
    fy = np.fft.fftfreq(n, 1 / n)[:, None] * ay
    fx = np.fft.fftfreq(n, 1 / n)[None] * ax
    k = np.hypot(fx, fy)
    w = np.where(k > 0, np.exp(-(np.maximum(k, 1e-6) / hi) ** 2) * (1 - np.exp(-(k / lo) ** 2)), 0) / np.maximum(k, 1) ** slope
    q = np.fft.ifft2(f * w).real
    q -= q.mean()
    return q / q.std()


def sample(a, x, y):
    """bilinear lookup that wraps round"""
    n, m = a.shape[:2]
    x, y = np.mod(x, m), np.mod(y, n)
    x0, y0 = np.floor(x).astype(int) % m, np.floor(y).astype(int) % n
    fx, fy = x - np.floor(x), y - np.floor(y)
    if a.ndim == 3:
        fx, fy = fx[..., None], fy[..., None]
    x1, y1 = (x0 + 1) % m, (y0 + 1) % n
    return (a[y0, x0] * (1 - fx) + a[y0, x1] * fx) * (1 - fy) + (a[y1, x0] * (1 - fx) + a[y1, x1] * fx) * fy


sm = lambda a, b, v: (lambda t: t * t * (3 - 2 * t))(np.clip((v - a) / (b - a), 0, 1))
mixc = lambda a, b, t: np.asarray(a) * (1 - t[..., None]) + np.asarray(b) * t[..., None]
srgb = lambda x: np.where(x <= .0031308, x * 12.92, 1.055 * np.clip(x, 1e-9, None) ** (1 / 2.4) - .055)


def save(name, col, h=None, strength=1.0, rough=0.5, q=88, size=None):
    if col is not None:
        im = Image.fromarray((np.clip(srgb(np.clip(col, 0, 1)), 0, 1) * 255 + 0.5).astype('u1'))
        if size:
            im = im.resize((size, size), Image.LANCZOS)
        im.save(os.path.join(OUT, name + '.webp'), quality=q, method=6)
    if h is not None:
        gx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * 0.5 * strength
        gy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * 0.5 * strength
        L = np.sqrt(gx * gx + gy * gy + 1)
        r = np.broadcast_to(rough, h.shape)
        n = np.stack([-gx / L * 0.5 + 0.5, gy / L * 0.5 + 0.5, np.clip(r, 0, 1)], 2)
        im = Image.fromarray((np.clip(n, 0, 1) * 255 + 0.5).astype('u1'))
        if size:
            im = im.resize((size, size), Image.LANCZOS)
        im.save(os.path.join(OUT, name + '-n.webp'), quality=92, method=6)


def wood():
    """walnut veneer, grain running up the tile (1 m)"""
    n = 1024
    y, x = np.mgrid[0:n, 0:n].astype(float)
    warp = noise(n, 1, 2.2, 1, 1.0, 1) * 17 + noise(n, 2, 7, 1, 1.6, 2) * 2.2
    rings = noise(n, 4, 44, 1.0, 22, 3, 0.75)
    rings = sample(rings, x + warp, y)
    fine = sample(noise(n, 40, 190, 1.0, 22, 4, 0.5), x + warp * 1.0, y)
    pores = sample(noise(n, 90, 330, 1.0, 13, 5, 0.0), x + warp, y)
    cloud = noise(n, 1, 4, 1, 1, 6)
    flame = sample(noise(n, 6, 34, 5.0, 1, 8, 0.6), x, y + warp * 0.6) * 0.5      # chatoyance across the grain
    t = sm(-1.6, 1.7, rings * 0.8 + fine * 0.34 + cloud * 0.35)
    col = mixc((0.040, 0.0155, 0.0075), (0.205, 0.092, 0.042), t)
    col = mixc(col, (0.255, 0.125, 0.058), sm(0.5, 2.4, rings + flame) * 0.55)
    p = sm(1.15, 2.0, pores)
    col = col * (1 - 0.62 * p[..., None])
    col *= (1 + 0.10 * flame)[..., None]
    save('wood', col, -p * 0.9 + fine * 0.07, 0.40, np.clip(0.30 + 0.14 * p + 0.05 * cloud + 0.04 * fine, 0.16, 0.8), 86)


def stage():
    """varnished boards, 2.4 m tile, running away from the audience"""
    n, boards = 1024, 16
    y, x = np.mgrid[0:n, 0:n].astype(float)
    w = n / boards
    b = np.floor(x / w).astype(int)
    r = np.random.default_rng(9)
    tone, off = r.uniform(0.72, 1.18, boards), r.uniform(0, n, boards)
    g = noise(n, 5, 60, 1, 16, 11, 0.7)
    fine = noise(n, 70, 300, 1, 18, 12, 0.4)
    gr = sample(g, x * 1.0, y + off[b])
    fr = sample(fine, x, y + off[b])
    t = sm(-1.8, 1.8, gr + 0.35 * fr)
    col = mixc((0.080, 0.036, 0.0165), (0.235, 0.118, 0.056), t) * tone[b][..., None]
    ex = np.minimum(x - b * w, (b + 1) * w - x)
    joint = np.mod(y + off[b], n)
    ey = np.minimum(joint, n - joint)
    gap = 1 - np.minimum(sm(0.0, 2.0, ex), sm(0.0, 2.2, ey))
    col *= (1 - 0.88 * gap)[..., None]
    scuff = noise(n, 2, 10, 1, 1, 13)
    scr = sm(1.9, 2.6, noise(n, 60, 260, 1, 9, 14, 0.2)) * 0.5
    col = mixc(col, (0.20, 0.13, 0.085), scr * 0.35)
    rough = 0.20 + 0.10 * sm(-0.4, 1.8, scuff) + 0.22 * scr + 0.35 * gap + 0.03 * fr
    save('stage', col, -gap * 3.0 + fr * 0.12 + gr * 0.12, 0.7, np.clip(rough, 0.1, 0.9), 86)


def carpet():
    """art deco fans, 1.9 m tile"""
    n, s = 1024, 2
    N = n * s
    c = lambda h: tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))
    field, gold, pale, teal, plum = c('#4a0e19'), c('#a9793a'), c('#c9a468'), c('#173f46'), c('#2c0912')
    im = Image.new('RGB', (N, N), field)
    d = ImageDraw.Draw(im)
    W, H = N // 4, N // 8
    for row in range(-3, 10):
        for col in range(-1, 6):
            cx = col * W + (W // 2 if row % 2 else 0)
            cy = row * H + H
            def ring(r, fill):
                d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=fill)
            R0 = W * 0.5
            ring(R0 * 1.00, gold); ring(R0 * 0.955, plum); ring(R0 * 0.90, field)
            for k in range(0, 181, 15):
                a = math.radians(180 + k)
                for q, wdt, colr in ((0.86, 5, gold),):
                    d.line([cx + R0 * 0.40 * math.cos(a), cy + R0 * 0.40 * math.sin(a), cx + R0 * q * math.cos(a), cy + R0 * q * math.sin(a)], fill=colr, width=int(wdt * s / 2))
                d.ellipse([cx + R0 * 0.80 * math.cos(a) - 5 * s, cy + R0 * 0.80 * math.sin(a) - 5 * s, cx + R0 * 0.80 * math.cos(a) + 5 * s, cy + R0 * 0.80 * math.sin(a) + 5 * s], fill=pale)
            ring(R0 * 0.46, gold); ring(R0 * 0.42, teal); ring(R0 * 0.23, gold); ring(R0 * 0.185, plum)
    a = (np.asarray(im.resize((n, n), Image.LANCZOS), 'f4') / 255) ** 2.2
    # loops of wool: the pattern breaks up into tufts
    y, x = np.mgrid[0:n, 0:n].astype(float)
    j = 1.3
    a = sample(a, x + noise(n, 80, 300, 1, 1, 21, 0) * j, y + noise(n, 80, 300, 1, 1, 22, 0) * j)
    tuft = noise(n, 120, 400, 1, 1, 23, 0.0)
    worn = noise(n, 1, 5, 1, 1, 24)
    a *= (0.80 + 0.22 * tuft)[..., None] * (1 + 0.10 * worn)[..., None]
    grey = a.mean(2, keepdims=True)
    a = a * 0.86 + grey * 0.14
    save('carpet', np.clip(a, 0, 1), q=80)


def pleat():
    """fabric gathered into soft folds, 0.6 m tile with eight folds"""
    n, k = 512, 8
    y, x = np.mgrid[0:n, 0:n].astype(float)
    r = np.random.default_rng(31)
    edges = (np.arange(k + 1) / k).copy()
    edges[1:-1] += r.uniform(-0.016, 0.016, k - 1)
    u = x / n
    i = np.clip(np.searchsorted(edges, u, side='right') - 1, 0, k - 1)
    f = (u - edges[i]) / (edges[i + 1] - edges[i])
    h = np.sin(np.pi * f) ** 0.62                           # round crowns, tight valleys
    weave = noise(n, 90, 240, 1, 1, 33, 0)
    slub = noise(n, 60, 220, 1, 12, 34, 0.2)
    ao = 0.20 + 0.80 * sm(0.0, 0.85, h)
    col = np.array([0.190, 0.0265, 0.0315])[None, None] * (ao * (1 + 0.05 * weave + 0.06 * slub))[..., None]
    save('pleat', col, h * 15 + weave * 0.10 + slub * 0.10, 1.0, np.clip(0.72 + 0.05 * weave, 0, 1), 88)


def velvet():
    n = 512
    nap = noise(n, 60, 250, 1, 1.6, 41, 0.1)
    crush = noise(n, 1, 5, 1, 0.6, 42, 0.9)
    col = np.array([0.180, 0.0165, 0.0225])[None, None] * (1 + 0.09 * nap + 0.05 * crush)[..., None]
    save('velvet', col, nap * 0.30 + crush * 0.5, 0.45, np.clip(0.78 + 0.05 * nap, 0, 1), 86)


def plaster():
    n = 512
    f, m, l = noise(n, 60, 230, 1, 1, 51, 0.2), noise(n, 8, 50, 1, 1, 52, 0.6), noise(n, 1, 5, 1, 1, 53)
    col = np.array([0.43, 0.325, 0.225])[None, None] * (1 + 0.025 * f + 0.05 * m + 0.07 * l)[..., None]
    save('plaster', col, f * 0.20 + m * 0.18, 0.6, np.clip(0.58 + 0.05 * m, 0, 1), 86)


def gold():
    """leaf laid in small squares over red clay"""
    n, k = 512, 5
    y, x = np.mgrid[0:n, 0:n].astype(float)
    wx, wy = noise(n, 3, 20, 1, 1, 61) * 4, noise(n, 3, 20, 1, 1, 62) * 4
    u, v = np.mod(x + wx, n) / n * k, np.mod(y + wy, n) / n * k
    iu, iv = np.floor(u).astype(int) % k, np.floor(v).astype(int) % k
    r = np.random.default_rng(63)
    tone = r.uniform(0.86, 1.08, (k, k))[iv, iu]
    eu, ev = np.minimum(u % 1, 1 - u % 1), np.minimum(v % 1, 1 - v % 1)
    lap = 1 - sm(0.0, 0.035, np.minimum(eu, ev))
    grain, mott = noise(n, 70, 250, 1, 1, 64, 0.2), noise(n, 4, 40, 1, 1, 65, 0.7)
    bole = sm(1.5, 2.5, mott + 0.45 * grain + 0.4 * lap)
    col = np.array([0.86, 0.575, 0.235])[None, None] * (tone * (1 + 0.05 * mott + 0.03 * grain))[..., None]
    col = mixc(col, (0.30, 0.085, 0.035), bole * 0.75)
    save('gold', col, mott * 0.42 + grain * 0.16 + lap * 0.9, 0.5, np.clip(0.33 + 0.07 * mott + 0.25 * bole + 0.05 * lap, 0.18, 0.9), 86)


for f in (wood, stage, carpet, pleat, velvet, plaster, gold):
    f()
for f in sorted(os.listdir(OUT)):
    print('%-18s %5d KB' % (f, os.path.getsize(os.path.join(OUT, f)) // 1024))
