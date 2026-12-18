"""Packs the three passes of the opening shot into one video.

python pack_opening.py RENDERS OUT.mp4 --aspect wide|tall [--crf 17] [--preset slow] [--proxy]

RENDERS holds key_w, spill_w and matte_w (or key_t ...), as written by slate.py.
The lit slate fills the top two thirds of the picture. Under it, at half size,
sit the light thrown on the slate by the film (left) and the window in which the
film shows (right). js/world/opening.js takes them apart again.

Key and spill are stored as light^(1/2.8), which keeps more steps for the dark
parts than a normal picture does. --proxy invents missing frames, for testing.
"""
import sys, os, argparse, subprocess
import numpy as np
from PIL import Image

ap = argparse.ArgumentParser()
ap.add_argument('renders')
ap.add_argument('out')
ap.add_argument('--aspect', default='wide')
ap.add_argument('--frames', type=int, default=365)
ap.add_argument('--crf', type=float, default=17)
ap.add_argument('--preset', default='slow')
ap.add_argument('--proxy', action='store_true')
A = ap.parse_args()

t = A.aspect[0]
W, H = (1920, 1080) if t == 'w' else (720, 1280)
w, h = W // 2, H // 2
x = np.arange(256) / 255
lin = np.where(x <= .04045, x / 12.92, ((x + .055) / 1.055) ** 2.4)
DARK = np.round(lin ** (1 / 2.8) * 65535).astype('<u2')
FLAT = np.round(x * 65535).astype('<u2')


def load(kind, f, size):
    p = os.path.join(A.renders, '%s_%s' % (kind, t), 'f%04d.png' % f)
    if not os.path.exists(p):
        return None
    im = Image.open(p).convert('RGB')
    if im.size != size:
        im = im.resize(size, Image.LANCZOS)
    return np.asarray(im)


enc = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb48le', '-s', '%dx%d' % (W, H + h), '-r', '60', '-i', '-',
                        '-vf', 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p', '-c:v', 'libx264', '-preset', A.preset, '-crf', str(A.crf),
                        '-profile:v', 'high', '-x264-params', 'aq-mode=3:aq-strength=1.1:deblock=-1,-1', '-g', '60', '-bf', '2',
                        '-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709', '-movflags', '+faststart', A.out], stdin=subprocess.PIPE)
last = None
missing = []
for f in range(A.frames):
    out = np.zeros((H + h, W, 3), '<u2')
    key, spill, matte = load('key', f, (W, H)), load('spill', f, (w, h)), load('matte', f, (w, h))
    if key is None:
        if not A.proxy:
            missing.append(('key', f))
        key = last
    last = key
    if key is not None:
        out[:H] = DARK[key]
    if f >= 214 and (spill is None or matte is None):
        if not A.proxy:
            missing.append(('spill/matte', f))
        else:
            yy, xx = np.mgrid[0:h, 0:w]
            g = min(1, max(0, (f / 60 - 3.62) / 1.7)) ** 2.2 * 1.25
            m = np.clip((g * h * (0.25 + 0.75 * xx / w) - np.abs(yy - h / 2)) / 3 + .5, 0, 1)
            matte = (np.repeat(m[..., None], 3, 2) * 255).astype('u1')
            spill = np.zeros_like(matte)
            out[:H] = (out[:H] * (1 - min(1, g))).astype('<u2')
    if spill is not None:
        out[H:, :w] = DARK[spill]
    if matte is not None:
        out[H:, w:] = FLAT[matte]
    enc.stdin.write(out.tobytes())
enc.stdin.close()
enc.wait()
print('%s  %dx%d  %.1f MB  missing: %s' % (A.out, W, H + h, os.path.getsize(A.out) / 1e6, missing[:6] or 'none'))
