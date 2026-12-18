"""Film look for the dusk footage, then a seamless loop.

python grade_film.py FRAMES_DIR OUT.mp4 [--fade 20] [--crf 19]

Reads f0000.png.. (16 bit), adds the bloom of bright light in a lens, splits the
tones (cool shadows, warm lights), dissolves the tail into the head so it loops,
and writes H.264 plus a still of the first frame.
"""
import argparse, subprocess, sys, os, glob
import numpy as np
from PIL import Image

ap = argparse.ArgumentParser()
ap.add_argument('src')
ap.add_argument('out')
ap.add_argument('--fade', type=int, default=20)
ap.add_argument('--crf', type=int, default=19)
ap.add_argument('--fps', type=int, default=24)
ap.add_argument('--only', type=int, default=-1, help='write one graded still instead')
A = ap.parse_args()
names = sorted(glob.glob(os.path.join(A.src, 'f*.png')))
W, H = Image.open(names[0]).size


def blur_setup(r, s):
    h, w = H // s, W // s
    r = r * W / 1920 / s
    pad = int(min(3 * r, 160)) + 1
    ph, pw = h + 2 * pad, w + 2 * pad
    fy, fx = np.fft.fftfreq(ph)[:, None], np.fft.rfftfreq(pw)[None]
    return s, h, w, pad, np.exp(-2 * np.pi ** 2 * r * r * (fx * fx + fy * fy))[..., None].astype('f4')


SETS = [(0.55, blur_setup(14, 4)), (0.75, blur_setup(60, 8)), (0.90, blur_setup(190, 12))]


def blur(x, st):
    s, h, w, pad, k = st
    small = x[:h * s, :w * s].reshape(h, s, w, s, 3).mean((1, 3))
    p = np.pad(small, ((pad, pad), (pad, pad), (0, 0)), mode='edge')
    p = np.fft.irfft2(np.fft.rfft2(p, axes=(0, 1)) * k, s=p.shape[:2], axes=(0, 1))[pad:-pad, pad:-pad].astype('f4')
    return np.stack([np.asarray(Image.fromarray(p[..., c]).resize((W, H), Image.BICUBIC)) for c in range(3)], 2)


def load(i):
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', names[i], '-f', 'rawvideo', '-pix_fmt', 'rgb48le', '-'], capture_output=True).stdout
    return np.frombuffer(raw, '<u2').reshape(H, W, 3).astype('f4') / 65535


def grade(a):
    lin = a ** 2.2
    l = lin.max(2, keepdims=True)
    br = lin * np.clip((l - 0.55) / 0.45, 0, 1) ** 1.2
    b = sum(k * blur(br, st) for k, st in SETS)
    lin = 1 - (1 - np.clip(lin, 0, 1)) * (1 - np.clip(b * np.array([1.0, 0.52, 0.22], 'f4'), 0, 1))
    Y = (lin @ np.array([.2126, .7152, .0722], 'f4'))[..., None]
    t = np.clip(Y / 0.35, 0, 1) ** 0.8
    g = lin * ((1 - t) * np.array([0.80, 0.93, 1.28], 'f4') + t * np.array([1.06, 0.99, 0.90], 'f4'))
    g = Y + (g - Y) * 1.12
    g = np.clip(g, 0, 1) ** (1 / 2.2)
    g = np.clip((g - 0.024) / (1 - 0.024), 0, 1)
    g = g * (1 - 0.13 * np.cos(np.pi * g) * (1 - g))
    return np.clip(g, 0, 1).astype('f4')


if A.only >= 0:
    Image.fromarray((grade(load(A.only)) * 255 + 0.5).astype('u1')).save(A.out, quality=93)
    sys.exit()

n = len(names)
m = n - A.fade                                         # length of the loop
head = []
enc = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb48le', '-s', '%dx%d' % (W, H), '-r', str(A.fps), '-i', '-',
                        '-vf', 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p', '-c:v', 'libx264', '-preset', 'veryslow', '-crf', str(A.crf),
                        '-profile:v', 'high', '-tune', 'film', '-g', '24', '-bf', '3', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709',
                        '-movflags', '+faststart', A.out], stdin=subprocess.PIPE)
rng = np.random.default_rng(4)
lin = lambda x: x ** 2.2
for i in range(m):
    g = grade(load(i))
    if i < A.fade:                                     # the tail dissolves into these frames
        k = (i + 1) / (A.fade + 1)
        k = k * k * (3 - 2 * k)
        g = (lin(grade(load(m + i))) * (1 - k) + lin(g) * k) ** (1 / 2.2)
    if i == 0:
        Image.fromarray((g * 255 + 0.5).astype('u1')).save(os.path.splitext(A.out)[0] + '.jpg', quality=86)
    g = g + rng.normal(0, 0.9 / 255, g.shape).astype('f4')
    enc.stdin.write((np.clip(g, 0, 1) * 65535).astype('<u2').tobytes())
    if i % 20 == 0:
        print('graded', i, 'of', m, flush=True)
enc.stdin.close()
enc.wait()
print('wrote', A.out, os.path.getsize(A.out) // 1024, 'KB', m, 'frames')
