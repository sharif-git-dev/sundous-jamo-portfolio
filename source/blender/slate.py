"""The opening: a slate falls through the dark, lands upside down and opens.

blender -b --factory-startup -P slate.py -- --tex DIR --out DIR [--pass key|spill|matte]
        [--aspect wide|tall] [--frames 1,60,120 | --range 0 359] [--res 0.35] [--spp 64]
"""
import bpy, bmesh, math, sys, os, argparse, time
import numpy as np
from mathutils import Vector, Matrix, Euler

ap = argparse.ArgumentParser()
ap.add_argument('--tex'); ap.add_argument('--out')
ap.add_argument('--pass', dest='pas', default='key')
ap.add_argument('--floor', type=float, default=1.0, help='how much of the film the floor gives back (spill pass)')
ap.add_argument('--aspect', default='wide')
ap.add_argument('--frames', default='')
ap.add_argument('--range', nargs=2, type=int)
ap.add_argument('--step', type=int, default=1)
ap.add_argument('--res', type=float, default=1.0)
ap.add_argument('--spp', type=int, default=64)
ap.add_argument('--png', action='store_true')
ap.add_argument('--save', default='')
A = ap.parse_args(sys.argv[sys.argv.index('--') + 1:])

FPS = 60
rad = math.radians
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.preferences.edit.keyframe_new_interpolation_type = 'LINEAR'
scene = bpy.context.scene

# ------------------------------------------------------------------ size (metres)
W, BH, SH = 0.300, 0.220, 0.042      # width, board height, stick height
BT, ST = 0.010, 0.017                # board and stick thickness
X0 = -0.009                          # the hinge pin sits 9 mm in from the left end
X1 = X0 + W

# ------------------------------------------------------------------ the motion
T_C1 = 3.40                          # the free corner touches the ground
T_C2 = T_C1 + 0.22                   # the hinge end lands and the stick is flat
PH0, PH1 = rad(36), rad(171.5)       # tilt at the start, tilt at first contact
HX, HZ = 0.165, SH                   # where the hinge pin comes to rest
OPEN = rad(35)
COM = np.array([0.141, -0.105])      # centre of mass, upright, from the hinge pin


def rot2(phi, p):                    # clockwise as the camera sees it
    c, s = math.cos(phi), math.sin(phi)
    return np.array([p[0] * c + p[1] * s, -p[0] * s + p[1] * c])


def smooth(a, b, v):
    t = min(1, max(0, (v - a) / (b - a)))
    return t * t * (3 - 2 * t)


def smoother(a, b, v):
    t = min(1, max(0, (v - a) / (b - a)))
    return t ** 3 * (t * (6 * t - 15) + 10)


def mix(a, b, t):
    return a + (b - a) * t


free = (X1, SH)                                           # outer corner of the stick's free end
corner = np.array([HX, HZ]) + rot2(math.pi, free)         # its place on the ground
P_C1 = corner - rot2(PH1, free)
COM_C1 = P_C1 + rot2(PH1, COM)


def ramp(t):                         # slow motion that gathers speed
    u = t / T_C1
    return 0.44 * u + 0.56 * u * u


def pose(t):
    """hinge pin (x, z), tilt of the board, tilt of the stick, yaw, pitch"""
    if t < T_C1:
        s = ramp(t)
        left = 1 - s
        phi = mix(PH0, PH1, s)
        z = COM_C1[1] + 1.62 * left - 0.52 * left * left
        x = COM_C1[0] + 0.05 * left
        p = np.array([x, z]) - rot2(phi, COM)
        rattle = rad(2.6) * smooth(0.55, 1.0, s) * (1 - smooth(0.965, 1.0, s))
        yaw = rad(-31) * (1 - smoother(0.0, 1.0, s)) + rad(7)
        pitch = rad(15) * (1 - smoother(0.05, 0.95, s))
        return p, phi, phi - rattle, yaw, pitch
    if t < T_C2:
        k = (t - T_C1) / (T_C2 - T_C1)
        k = k * (0.75 + 0.25 * k)
        phi = mix(PH1, math.pi, k)
        return corner - rot2(phi, free), phi, phi, rad(7), 0.0
    d = t - T_C2
    swing = OPEN * (1 - (1 - min(1, d / 2.05)) ** 2.25) + rad(1.2) * smooth(1.6, 3.4, d)
    hop = 0.0022 * math.exp(-d * 9) * abs(math.sin(d * 17))
    return np.array([HX, HZ + hop]), math.pi + swing, math.pi + rad(0.5) * math.exp(-d * 8) * math.sin(d * 30), rad(7), 0.0


def point(t, local, depth=0.0):
    """world position of a point given in the upright slate's own plane"""
    p, phi, _, yaw, pitch = pose(t)
    o = rot2(phi, np.array(local) - COM)
    c = p + rot2(phi, COM)
    v = Euler((pitch, 0, yaw), 'XYZ').to_matrix() @ Vector((o[0], depth, o[1]))
    return Vector((c[0], 0, c[1])) + v


def track(keys, t):
    """smooth interpolation through (time, value) keys"""
    if t <= keys[0][0]:
        return np.array(keys[0][1], float)
    for (a, va), (b, vb) in zip(keys, keys[1:]):
        if t <= b:
            return mix(np.array(va, float), np.array(vb, float), smoother(a, b, t))
    return np.array(keys[-1][1], float)


TALL = A.aspect == 'tall'
END = T_C2 + 2.45


def cam(t):
    """camera position, aim, lens (mm), focus distance, f-number, roll"""
    # what the lens is interested in, on the slate
    spot = track([(0.0, (0.268, 0.024)), (0.85, (0.222, -0.022)), (1.95, (0.142, -0.085)),
                  (3.0, (0.110, 0.000)), (T_C1 + 0.35, (0.138, 0.004))], t)
    aim = point(min(t, T_C2), spot)
    # follows the fall with a little lag, and stops above the ground
    lag = point(max(0, min(t, T_C2) - 0.05 - 0.10 * smooth(2.4, 3.4, t)), spot)
    dist = float(track([(0.0, 0.27), (1.0, 0.36), (2.1, 0.60), (3.05, 0.50), (T_C2, 0.57), (T_C2 + 0.7, 0.56)], t))
    if TALL:
        dist *= 1.0 + 0.40 * smooth(0.6, 1.9, t)
    side = float(track([(0.0, 0.15), (1.8, -0.03), (T_C1, -0.06)], t))
    up = float(track([(0.0, -0.05), (1.6, 0.03), (2.9, 0.05), (T_C2, 0.012)], t))
    pos = Vector((lag.x + side, -dist, max(0.060, lag.z + up)))
    look = Vector((mix(lag.x, aim.x, 0.6), 0, mix(lag.z, aim.z, 0.72)))
    # as it opens, the aim lifts to the gap
    open_k = smoother(T_C1, T_C2 + 0.75, t)
    look = look.lerp(Vector((0.012, 0, 0.094)), open_k)
    pos = pos.lerp(Vector((-0.012, pos.y, 0.074)), open_k)
    # the push in, through the gap
    t0, t1 = T_C2 + 0.25, END
    k = min(1, max(0, (t - t0) / (t1 - t0))) ** 1.9
    gate = Vector((-0.040, -0.004, 0.108))
    if k > 0:
        pos = pos.lerp(gate, k)
        look = look.lerp(Vector((-0.040, 0.5, 0.112)), smooth(0, 0.8, k))
    lens = 62
    if k <= 0:
        aimv = (look - pos).normalized()
        sharp_at = point(min(t, T_C2), track([(0.0, (0.291, 0.022)), (0.9, (0.262, 0.010)), (1.7, (0.180, -0.040)),
                                              (2.6, (0.090, -0.015)), (T_C1, (0.100, 0.010))], t), -ST / 2)
        foc = mix((sharp_at - pos).dot(aimv), pos.y * -1 - 0.0085, smooth(T_C2, T_C2 + 0.2, t))
        foc *= 1 + 0.34 * (1 - smoother(0.0, 0.62, t))
    else:
        foc = max(0.02, -pos.y - 0.0085)
    fstop = float(track([(0.0, 5.0), (2.1, 7.1), (T_C1, 5.6), (5.2, 4.5)], t))
    # the knock of the landing travels through the camera
    sh = 0
    for c, a in ((T_C1, 0.0014), (T_C2, 0.0022)):
        if t > c:
            sh += a * math.exp(-(t - c) * 10) * math.sin((t - c) * 62)
    pos.z += sh
    look.z += sh * 0.5
    return pos, look, lens, foc, fstop, rad(-5) * (1 - smooth(0, 2.4, t))


# ------------------------------------------------------------------ node helpers
def mat(name):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    return m, nt, nt.nodes.new('ShaderNodeOutputMaterial')


class N:
    """tiny wrapper so shader graphs read like formulas"""

    def __init__(s, nt):
        s.nt = nt

    def node(s, t, **kw):
        n = s.nt.nodes.new(t)
        for k, v in kw.items():
            setattr(n, k, v)
        return n

    def put(s, sock, v):
        if v is None:
            return
        if isinstance(v, bpy.types.NodeSocket):
            s.nt.links.new(v, sock)
        else:
            sock.default_value = v

    def math(s, op, a, b=None, c=None, clamp=False):
        n = s.node('ShaderNodeMath', operation=op, use_clamp=clamp)
        for i, v in enumerate((a, b, c)):
            s.put(n.inputs[i], v)
        return n.outputs[0]

    def mixc(s, f, a, b):
        n = s.node('ShaderNodeMix', data_type='RGBA')
        s.put(n.inputs[0], f)
        s.put(n.inputs[6], a)
        s.put(n.inputs[7], b)
        return n.outputs[2]

    def mixf(s, f, a, b):
        n = s.node('ShaderNodeMix', data_type='FLOAT')
        s.put(n.inputs[0], f)
        s.put(n.inputs[2], a)
        s.put(n.inputs[3], b)
        return n.outputs[0]

    def rng(s, v, a, b, c=0.0, d=1.0):
        n = s.node('ShaderNodeMapRange', interpolation_type='SMOOTHSTEP')
        for i, x in enumerate((v, a, b, c, d)):
            s.put(n.inputs[i], x)
        return n.outputs[0]

    def coord(s, scale=(1, 1, 1), rot=(0, 0, 0)):
        t = s.node('ShaderNodeTexCoord')
        m = s.node('ShaderNodeMapping')
        m.inputs['Scale'].default_value = scale
        m.inputs['Rotation'].default_value = rot
        s.nt.links.new(t.outputs['Object'], m.inputs['Vector'])
        return m.outputs[0]

    def noise(s, vec, scale, detail=4, rough=0.55, dist=0.0):
        n = s.node('ShaderNodeTexNoise')
        s.put(n.inputs['Vector'], vec)
        n.inputs['Scale'].default_value = scale
        n.inputs['Detail'].default_value = detail
        n.inputs['Roughness'].default_value = rough
        n.inputs['Distortion'].default_value = dist
        return n.outputs[0]

    def edge(s, radius):
        """above 0 on sharp edges, 0 on flats"""
        b = s.node('ShaderNodeBevel', samples=6)
        b.inputs['Radius'].default_value = radius
        g = s.node('ShaderNodeNewGeometry')
        d = s.node('ShaderNodeVectorMath', operation='DOT_PRODUCT')
        s.nt.links.new(b.outputs[0], d.inputs[0])
        s.nt.links.new(g.outputs['Normal'], d.inputs[1])
        return s.math('SUBTRACT', 1.0, d.outputs['Value'])

    def bump(s, h, dist, strength=1.0, normal=None):
        b = s.node('ShaderNodeBump')
        b.inputs['Distance'].default_value = dist
        b.inputs['Strength'].default_value = strength
        s.put(b.inputs['Height'], h)
        s.put(b.inputs['Normal'], normal)
        return b.outputs[0]

    def bsdf(s, out, **kw):
        p = s.node('ShaderNodeBsdfPrincipled')
        for k, v in kw.items():
            s.put(p.inputs[k.replace('_', ' ')], v)
        s.nt.links.new(p.outputs[0], out.inputs['Surface'])
        return p

    def image(s, path, vec):
        n = s.node('ShaderNodeTexImage', interpolation='Cubic', extension='CLIP')
        n.image = bpy.data.images.load(path, check_existing=True)
        n.image.colorspace_settings.name = 'Non-Color'
        s.put(n.inputs['Vector'], vec)
        return n.outputs['Color']


BLACK = (0.0085, 0.008, 0.0082, 1)
IVORY = (0.66, 0.60, 0.49, 1)
WOOD = (0.36, 0.21, 0.105, 1)


def worn(n, radius, amount, seed):
    """where handling has rubbed the paint off"""
    e = n.edge(radius)
    k = n.noise(n.coord((1, 1, 1), (seed, 0, 0)), 130, 5, 0.65)
    k2 = n.noise(n.coord((1, 1, 1), (0, seed, 0)), 22, 3)
    v = n.math('MULTIPLY', e, n.math('ADD', n.math('MULTIPLY', k, 1.5), n.math('MULTIPLY', k2, 0.9)))
    return n.rng(v, amount, amount + 0.10)


def face_material():
    m, nt, out = mat('SlateFace')
    n = N(nt)
    uv = n.node('ShaderNodeUVMap', uv_map='UVMap').outputs[0]
    paint = n.image(os.path.join(A.tex, 'slate-paint.png'), uv)
    brass = n.image(os.path.join(A.tex, 'slate-brass.png'), uv)
    chalk = n.image(os.path.join(A.tex, 'slate-chalk.png'), uv)
    grain = n.noise(n.coord((6, 60, 260)), 5.0, 6, 0.6)
    fine = n.noise(n.coord(), 900, 3, 0.6)
    wear = worn(n, 0.0022, 0.20, 0.4)
    scr = n.noise(n.coord((30, 30, 900), (0, 0.6, 0)), 2.2, 2)
    scratch = n.rng(scr, 0.70, 0.74)
    chips = n.rng(n.noise(n.coord(), 310, 3, 0.7), 0.67, 0.72)
    paint_w = n.math('MULTIPLY', paint, n.math('SUBTRACT', 1.0, n.math('MULTIPLY', chips, 0.8)))
    base = n.mixc(n.math('MULTIPLY', grain, 0.5), BLACK, (0.019, 0.0172, 0.0165, 1))
    base = n.mixc(n.math('MULTIPLY', scratch, 0.25), base, (0.07, 0.065, 0.06, 1))
    base = n.mixc(wear, base, WOOD)
    base = n.mixc(paint_w, base, IVORY)
    patina = n.noise(n.coord(), 60, 5, 0.6)
    base = n.mixc(brass, base, n.mixc(n.rng(patina, 0.35, 0.75), (0.80, 0.545, 0.225, 1), (0.52, 0.315, 0.11, 1)))
    base = n.mixc(chalk, base, (0.83, 0.81, 0.77, 1))
    rough = n.mixf(n.rng(n.noise(n.coord(), 34, 5, 0.62), 0.3, 0.75), 0.33, 0.56)
    rough = n.mixf(paint_w, rough, 0.6)
    hair = n.noise(n.coord((700, 10, 18), (0, 0.35, 0)), 2.0, 2)
    rough = n.mixf(brass, rough, n.math('ADD', 0.19, n.math('MULTIPLY', hair, 0.2)))
    rough = n.mixf(chalk, rough, 1.0)
    h = n.math('ADD', n.math('MULTIPLY', grain, 0.16), n.math('MULTIPLY', fine, 0.05))
    h = n.math('SUBTRACT', h, n.math('MULTIPLY', paint, 0.5))
    h = n.math('SUBTRACT', h, n.math('MULTIPLY', brass, 0.42))
    h = n.math('ADD', h, n.math('MULTIPLY', n.math('MULTIPLY', chalk, fine), 0.55))
    h = n.math('SUBTRACT', h, n.math('MULTIPLY', scratch, 0.12))
    metal = n.math('MULTIPLY', brass, n.math('SUBTRACT', 1.0, chalk))
    n.bsdf(out, Base_Color=base, Metallic=metal, Roughness=rough, Normal=n.bump(h, 0.00030, 0.9))
    return m


def stick_material(sign, seed):
    m, nt, out = mat('Stick%d' % seed)
    n = N(nt)
    t = n.node('ShaderNodeTexCoord')
    sep = n.node('ShaderNodeSeparateXYZ')
    nt.links.new(t.outputs['Object'], sep.inputs[0])
    wob = n.math('MULTIPLY', n.math('SUBTRACT', n.noise(n.coord(), 240, 3), 0.5), 0.0012)
    d = n.math('ADD', sep.outputs['X'], n.math('MULTIPLY', sep.outputs['Z'], sign * 1.0))
    d = n.math('ADD', d, wob)
    f = n.math('FRACT', n.math('DIVIDE', n.math('ADD', d, 0.5), 0.0585))
    tri = n.math('ABSOLUTE', n.math('SUBTRACT', f, 0.5))
    stripe = n.rng(tri, 0.244, 0.256)
    grain = n.noise(n.coord((7, 90, 240)), 5.0, 6, 0.6)
    fine = n.noise(n.coord(), 800, 3)
    wear = worn(n, 0.0024, 0.155, seed)
    chips = n.rng(n.noise(n.coord(), 210, 4, 0.72), 0.655, 0.70)
    stain = n.noise(n.coord(), 18, 5, 0.6)
    ivory = n.mixc(n.rng(stain, 0.35, 0.8), IVORY, (0.50, 0.43, 0.33, 1))
    ivory = n.mixc(n.math('MULTIPLY', grain, 0.35), ivory, (0.42, 0.35, 0.26, 1))
    black = n.mixc(n.math('MULTIPLY', grain, 0.5), BLACK, (0.02, 0.018, 0.017, 1))
    base = n.mixc(stripe, black, ivory)
    wood = n.mixc(grain, WOOD, (0.22, 0.12, 0.055, 1))
    base = n.mixc(n.math('MAXIMUM', wear, n.math('MULTIPLY', chips, 0.75)), base, wood)
    rough = n.mixf(stripe, n.mixf(n.rng(stain, 0.3, 0.7), 0.30, 0.5), 0.46)
    h = n.math('ADD', n.math('MULTIPLY', grain, 0.22), n.math('MULTIPLY', fine, 0.05))
    h = n.math('SUBTRACT', h, n.math('MULTIPLY', n.math('MAXIMUM', wear, chips), 0.28))
    n.bsdf(out, Base_Color=base, Roughness=rough, Normal=n.bump(h, 0.00030, 0.9))
    return m


def brass_material():
    m, nt, out = mat('Brass')
    n = N(nt)
    pat = n.noise(n.coord(), 85, 6, 0.65)
    hair = n.noise(n.coord((900, 40, 30), (0, 0.9, 0)), 2.0, 2)
    e = n.edge(0.0012)
    base = n.mixc(n.rng(pat, 0.35, 0.72), (0.79, 0.54, 0.235, 1), (0.42, 0.25, 0.09, 1))
    base = n.mixc(n.rng(e, 0.05, 0.25), base, (0.92, 0.70, 0.38, 1))
    rough = n.math('ADD', n.mixf(n.rng(pat, 0.35, 0.75), 0.17, 0.42), n.math('MULTIPLY', hair, 0.10))
    n.bsdf(out, Base_Color=base, Metallic=1.0, Roughness=rough,
           Normal=n.bump(n.math('ADD', hair, n.math('MULTIPLY', pat, 0.6)), 0.00005, 0.6))
    return m


def floor_material():
    m, nt, out = mat('Floor')
    n = N(nt)
    big = n.noise(n.coord(), 3.2, 6, 0.6)
    mid = n.noise(n.coord(), 21, 6, 0.62)
    fine = n.noise(n.coord(), 260, 4, 0.7)
    s1 = n.rng(n.noise(n.coord((2, 260, 1), (0, 0, 0.35)), 1.6, 2), 0.66, 0.70)
    s2 = n.rng(n.noise(n.coord((2, 300, 1), (0, 0, -0.95)), 1.5, 2), 0.68, 0.72)
    scr = n.math('MAXIMUM', s1, s2)
    speck = n.rng(fine, 0.62, 0.70)
    base = n.mixc(mid, (0.010, 0.0088, 0.0085, 1), (0.026, 0.022, 0.020, 1))
    base = n.mixc(n.math('MULTIPLY', speck, 0.35), base, (0.11, 0.098, 0.088, 1))
    rough = n.mixf(n.rng(big, 0.3, 0.7), 0.16, 0.36)
    rough = n.math('ADD', rough, n.math('MULTIPLY', n.math('MAXIMUM', scr, speck), 0.22))
    h = n.math('ADD', n.math('MULTIPLY', mid, 0.5), n.math('MULTIPLY', fine, 0.16))
    h = n.math('SUBTRACT', h, n.math('MULTIPLY', scr, 0.2))
    n.bsdf(out, Base_Color=base, Roughness=rough, Normal=n.bump(h, 0.0006, 0.55))
    return m


# ------------------------------------------------------------------ geometry
def obj(name, bm, material, parent=None, smooth_=True):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    if smooth_:
        for p in me.polygons:
            p.use_smooth = True
    ob = bpy.data.objects.new(name, me)
    scene.collection.objects.link(ob)
    me.materials.append(material)
    if parent:
        ob.parent = parent
    return ob


def box(x0, x1, y0, y1, z0, z1, bevel, seg=3):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1)
    for v in bm.verts:
        v.co = Vector((mix(x0, x1, v.co.x + .5), mix(y0, y1, v.co.y + .5), mix(z0, z1, v.co.z + .5)))
    if bevel:
        bmesh.ops.bevel(bm, geom=bm.edges[:], offset=bevel, segments=seg, profile=0.5, affect='EDGES')
    return bm


def sharp(ob, angle=35):
    with bpy.context.temp_override(object=ob, active_object=ob, selected_editable_objects=[ob], selected_objects=[ob]):
        bpy.ops.object.shade_smooth_by_angle(angle=rad(angle))


def dome(x, z, r, y, height, seg=40):
    """a domed screw head facing the camera"""
    bm = bmesh.new()
    rings = 7
    prev = None
    for i in range(rings + 1):
        a = (math.pi / 2) * i / rings
        rr, yy = r * math.cos(a), y - height * math.sin(a)
        if i == rings:
            c = bm.verts.new((x, yy, z))
            for j in range(seg):
                bm.faces.new((prev[j], prev[(j + 1) % seg], c))
            break
        ring = [bm.verts.new((x + rr * math.cos(2 * math.pi * j / seg), yy, z + rr * math.sin(2 * math.pi * j / seg))) for j in range(seg)]
        if prev:
            for j in range(seg):
                bm.faces.new((prev[j], prev[(j + 1) % seg], ring[(j + 1) % seg], ring[j]))
        prev = ring
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return bm


def build():
    M = dict(face=face_material(), s1=stick_material(1, 1), s2=stick_material(-1, 2), brass=brass_material(), floor=floor_material())
    dark, nt, out = mat('Slot')
    N(nt).bsdf(out, Base_Color=(0.004, 0.003, 0.002, 1), Roughness=0.8)
    board = bpy.data.objects.new('Board', None)
    stick = bpy.data.objects.new('Clapstick', None)
    scene.collection.objects.link(board)
    scene.collection.objects.link(stick)
    zt = -SH
    b = obj('Panel', box(X0, X1, -BT / 2, BT / 2, zt - BH, zt + 0.004, 0.0014), M['face'], board)
    sharp(b)
    uv = b.data.uv_layers.new(name='UVMap')
    for poly in b.data.polygons:
        front = poly.normal.y < -0.5
        for li in poly.loop_indices:
            c = b.data.vertices[b.data.loops[li].vertex_index].co
            uv.data[li].uv = ((c.x - X0) / W, (c.z - (zt - BH)) / BH) if front else (-1, -1)
    sharp(obj('FixedStick', box(X0, X1, -ST / 2, ST / 2, -SH, -0.0003, 0.0016), M['s1'], board))
    sharp(obj('MovingStick', box(X0, X1, -ST / 2, ST / 2, 0.0003, SH, 0.0016), M['s2'], stick))
    yf = -ST / 2

    def screw(x, z, r, y, parent, ang):
        obj('Screw', dome(x, z, r, y, r * 0.42), M['brass'], parent)
        s = obj('Slot', box(-r * 0.86, r * 0.86, y - r * 0.5, y - r * 0.2, -r * 0.11, r * 0.11, 0), dark, parent, False)
        s.location = (x, 0, z)
        s.rotation_euler.y = ang

    for parent, sg in ((board, -1), (stick, 1)):
        z0, z1 = sorted((sg * 0.0042, sg * 0.0372))
        sharp(obj('Plate', box(0.0075, 0.0565, yf - 0.0013, yf + 0.0004, z0, z1, 0.0006), M['brass'], parent))
        for i, (x, z) in enumerate(((0.0165, 0.0125), (0.0475, 0.0125), (0.0320, 0.0290))):
            screw(x, sg * z, 0.0036, yf - 0.0013, parent, 0.5 + i * 1.1 + sg)
    # knuckle of the hinge
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=48, radius1=0.0082, radius2=0.0082, depth=ST + 0.0050)
    rim = [e for e in bm.edges if e.calc_face_angle(0) > 1]
    bmesh.ops.bevel(bm, geom=rim, offset=0.0009, segments=3, affect='EDGES')
    k = obj('Knuckle', bm, M['brass'], board)
    k.rotation_euler.x = math.pi / 2
    sharp(k)
    screw(0, 0, 0.0052, yf - 0.0024, board, 0.9)
    # brass caps on the board's lower corners, and small pins along the top rail
    for sx in (0, 1):
        x0, x1 = (X0 - 0.0008, X0 + 0.0235) if sx == 0 else (X1 - 0.0235, X1 + 0.0008)
        zb = zt - BH
        bm = box(x0, x1, -BT / 2 - 0.0009, BT / 2 + 0.0009, zb - 0.0008, zb + 0.0235, 0.0007)
        # cut the inner corner on the diagonal
        nrm = Vector((1 if sx == 0 else -1, 0, 1)).normalized()
        co = Vector(((x0 + x1) / 2 + (0.0015 if sx == 0 else -0.0015), 0, zb + 0.0125))
        g = bm.verts[:] + bm.edges[:] + bm.faces[:]
        cut = bmesh.ops.bisect_plane(bm, geom=g, plane_co=co, plane_no=nrm, clear_outer=True)
        edges = [e for e in cut['geom_cut'] if isinstance(e, bmesh.types.BMEdge)]
        bmesh.ops.holes_fill(bm, edges=edges)
        sharp(obj('Cap', bm, M['brass'], board))
        screw(x0 + 0.0085 if sx == 0 else x1 - 0.0085, zb + 0.0085, 0.0026, -BT / 2 - 0.0009, board, 0.4 + sx)
    for x in (0.085, 0.141, 0.197, 0.253):
        screw(x, -SH + 0.0075, 0.0021, yf - 0.0001, board, x * 40)
    # the ground
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=4)
    obj('Floor', bm, M['floor'], None, False)
    return board, stick


def portal():
    """the film inside the clapper: a soft-edged window between the two sticks"""
    m, nt, out = mat('Portal')
    n = N(nt)
    t = n.node('ShaderNodeTexCoord')
    sep = n.node('ShaderNodeSeparateXYZ')
    nt.links.new(t.outputs['Object'], sep.inputs[0])
    fade = n.math('MULTIPLY', n.rng(sep.outputs['X'], -0.300, -0.215), n.rng(sep.outputs['X'], 0.0, -0.030))
    e = n.node('ShaderNodeEmission')
    e.inputs[0].default_value = (1, 1, 1, 1)
    n.put(e.inputs[1], fade)
    nt.links.new(e.outputs[0], out.inputs['Surface'])
    bm = bmesh.new()
    L, seg = 0.31, 40
    rows = [[bm.verts.new((-L * i / seg, 0, (L * i / seg) * (math.tan(OPEN) * 1.10 + 0.02) * v)) for v in (0, 1)] for i in range(1, seg + 1)]
    tip = bm.verts.new((0, 0, 0))
    bm.faces.new((tip, rows[0][0], rows[0][1]))
    for a, b in zip(rows, rows[1:]):
        bm.faces.new((a[0], b[0], b[1], a[1]))
    return obj('Portal', bm, m, None, False), e


def area(name, loc, target, size, power, color, spread=180):
    d = bpy.data.lights.new(name, 'AREA')
    d.shape = 'RECTANGLE'
    d.size, d.size_y = size
    d.energy = power
    d.color = color
    d.spread = rad(spread)
    ob = bpy.data.objects.new(name, d)
    scene.collection.objects.link(ob)
    ob.location = loc
    ob.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
    ob.visible_camera = False
    return ob


WARM, COOL, KEY = (1.0, 0.74, 0.47), (0.55, 0.70, 1.0), (1.0, 0.87, 0.72)


def lights():
    # strips behind the fall draw the edges in light
    for i, (z, h, e) in enumerate(((1.66, 0.46, 6.6), (1.02, 0.50, 5.6), (0.40, 0.42, 5.4))):
        area('RimR%d' % i, (0.60, 0.46, z), (0.05, 0, z - 0.06), (0.09, h), e, WARM, 110)
    for i, (z, h, e) in enumerate(((1.42, 0.44, 3.0), (0.78, 0.46, 3.0), (0.22, 0.34, 2.2))):
        area('RimL%d' % i, (-0.64, 0.40, z), (0.0, 0, z - 0.04), (0.06, h), e, COOL, 110)
    # short grazing strips read the surface, then let it go dark again
    for i, (x, z, h, e) in enumerate(((0.60, 1.62, 0.34, 0.46), (-0.50, 1.16, 0.40, 0.42), (0.56, 0.66, 0.36, 0.42), (-0.52, 0.30, 0.30, 0.36))):
        area('Graze%d' % i, (x, -0.17, z), (0.04, 0.02, z - 0.10), (0.04, h), e, KEY, 80)
    # cards behind the camera: the brass finds them as the slate turns
    for i, (x, z, w, e) in enumerate(((0.52, 1.46, 0.10, 0.95), (-0.40, 0.98, 0.07, 0.95), (0.34, 0.58, 0.08, 0.85), (-0.30, 0.20, 0.08, 0.5))):
        area('Card%d' % i, (x, -1.15, z), (0, 0, z - 0.04), (w, 0.34), e, KEY, 120)
    # the pool of light where it lands
    s = bpy.data.lights.new('Pool', 'SPOT')
    s.energy = 52
    s.color = WARM
    s.spot_size = rad(24)
    s.spot_blend = 1.0
    s.shadow_soft_size = 0.05
    ob = bpy.data.objects.new('Pool', s)
    scene.collection.objects.link(ob)
    ob.location = (0.46, 1.05, 1.20)
    ob.rotation_euler = (Vector((0.03, -0.04, 0)) - ob.location).to_track_quat('-Z', 'Y').to_euler()


# ------------------------------------------------------------------ dust
def dust_nodes(name, material):
    """points that drift, or burst outward and settle, as a function of time"""
    ng = bpy.data.node_groups.new(name, 'GeometryNodeTree')
    ng.interface.new_socket('Geometry', in_out='INPUT', socket_type='NodeSocketGeometry')
    ng.interface.new_socket('Geometry', in_out='OUTPUT', socket_type='NodeSocketGeometry')
    nd, ln = ng.nodes, ng.links
    gi, go = nd.new('NodeGroupInput'), nd.new('NodeGroupOutput')

    def attr(nm, ty):
        a = nd.new('GeometryNodeInputNamedAttribute')
        a.data_type = ty
        a.inputs['Name'].default_value = nm
        return a.outputs['Attribute']

    def m(op, a, b=None):
        x = nd.new('ShaderNodeMath')
        x.operation = op
        for i, v in enumerate((a, b)):
            if v is None:
                continue
            if isinstance(v, (int, float)):
                x.inputs[i].default_value = v
            else:
                ln.new(v, x.inputs[i])
        return x.outputs[0]

    def vs(v, f):
        x = nd.new('ShaderNodeVectorMath')
        x.operation = 'SCALE'
        ln.new(v, x.inputs[0])
        ln.new(f, x.inputs['Scale'])
        return x.outputs[0]

    def va(a, b):
        x = nd.new('ShaderNodeVectorMath')
        x.operation = 'ADD'
        ln.new(a, x.inputs[0])
        ln.new(b, x.inputs[1])
        return x.outputs[0]

    sec = nd.new('GeometryNodeInputSceneTime').outputs['Seconds']
    age = m('MAXIMUM', m('SUBTRACT', sec, attr('birth', 'FLOAT')), 0.0)
    drag = attr('drag', 'FLOAT')
    travel = m('DIVIDE', m('SUBTRACT', 1.0, m('EXPONENT', m('MULTIPLY', m('MULTIPLY', age, drag), -1.0))), drag)
    off = va(vs(attr('vel', 'FLOAT_VECTOR'), travel), vs(attr('drift', 'FLOAT_VECTOR'), age))
    sp = nd.new('GeometryNodeSetPosition')
    ln.new(gi.outputs[0], sp.inputs['Geometry'])
    ln.new(off, sp.inputs['Offset'])
    life = attr('life', 'FLOAT')
    grow = m('MULTIPLY', m('MINIMUM', m('MULTIPLY', m('MULTIPLY', age, age), 34.0), 1.0),
             m('MAXIMUM', m('SUBTRACT', 1.0, m('DIVIDE', age, life)), 0.0))
    mp = nd.new('GeometryNodeMeshToPoints')
    ln.new(sp.outputs[0], mp.inputs['Mesh'])
    ln.new(m('MULTIPLY', attr('size', 'FLOAT'), grow), mp.inputs['Radius'])
    sm = nd.new('GeometryNodeSetMaterial')
    sm.inputs['Material'].default_value = material
    ln.new(mp.outputs[0], sm.inputs['Geometry'])
    ln.new(sm.outputs[0], go.inputs[0])
    return ng


def points(name, data, ng):
    me = bpy.data.meshes.new(name)
    n = len(data['pos'])
    me.vertices.add(n)
    me.vertices.foreach_set('co', data['pos'].astype('f4').ravel())
    for k in ('birth', 'drag', 'life', 'size'):
        a = me.attributes.new(k, 'FLOAT', 'POINT')
        a.data.foreach_set('value', np.broadcast_to(data[k], n).astype('f4').copy())
    for k in ('vel', 'drift'):
        a = me.attributes.new(k, 'FLOAT_VECTOR', 'POINT')
        a.data.foreach_set('vector', data[k].astype('f4').ravel())
    ob = bpy.data.objects.new(name, me)
    scene.collection.objects.link(ob)
    md = ob.modifiers.new('Dust', 'NODES')
    md.node_group = ng
    return ob


def dust():
    m, nt, out = mat('Dust')
    n = N(nt)
    d = n.node('ShaderNodeBsdfDiffuse')
    d.inputs[0].default_value = (0.80, 0.72, 0.62, 1)
    tr = n.node('ShaderNodeBsdfTranslucent')
    tr.inputs[0].default_value = (0.9, 0.82, 0.72, 1)
    mx = n.node('ShaderNodeMixShader')
    mx.inputs[0].default_value = 0.6
    nt.links.new(d.outputs[0], mx.inputs[1])
    nt.links.new(tr.outputs[0], mx.inputs[2])
    nt.links.new(mx.outputs[0], out.inputs['Surface'])
    ng = dust_nodes('DustNodes', m)
    r = np.random.default_rng(5)
    k = 4200
    pos = np.stack([r.uniform(-0.42, 0.42, k), r.uniform(-0.40, 0.55, k), r.uniform(0.002, 1.75, k)], 1)
    points('Motes', dict(pos=pos, birth=np.full(k, -5.0), drag=np.full(k, 1.0), life=np.full(k, 1e6),
                         size=0.00008 + 0.00028 * r.random(k) ** 3.4, vel=np.zeros((k, 3)), drift=r.normal(0, 0.006, (k, 3))), ng)

    def burst(k, t, x, spread, speed, up, seed, smin, smax):
        r = np.random.default_rng(seed)
        side = r.choice([-1, 1], k)
        a = r.uniform(-0.42, 0.42, k) * math.pi
        sp = speed * r.random(k) ** 1.7
        pos = np.stack([x + r.normal(0, spread, k), side * (ST / 2 + r.uniform(0.001, 0.016, k)), np.full(k, 0.0012)], 1)
        vel = np.stack([np.sin(a) * sp * 1.1, side * np.cos(a) * sp * 0.85, up * r.random(k) ** 1.6], 1)
        drift = np.stack([r.normal(0, .006, k), r.normal(0, .006, k), r.normal(-0.003, .005, k)], 1)
        points('Burst%d' % seed, dict(pos=pos, birth=np.full(k, t) + r.uniform(0, 0.02, k), drag=r.uniform(2.6, 6.0, k),
                                      life=r.uniform(1.8, 5.5, k), size=smin + (smax - smin) * r.random(k) ** 3.5, vel=vel, drift=drift), ng)

    burst(700, T_C1, corner[0] + 0.012, 0.016, 0.42, 0.20, 21, 0.00007, 0.00034)
    burst(2200, T_C2, HX - 0.07, 0.085, 0.55, 0.24, 22, 0.00007, 0.00036)


def puff():
    """the soft cloud that rolls out from under the landing"""
    m, nt, out = mat('Puff')
    n = N(nt)
    geo = n.node('ShaderNodeNewGeometry').outputs['Position']
    sep = n.node('ShaderNodeSeparateXYZ')
    nt.links.new(geo, sep.inputs[0])
    vals = {}
    for nm in ('Age', 'R', 'H', 'K'):
        v = n.node('ShaderNodeValue')
        v.name = nm
        vals[nm] = v.outputs[0]
    dx = n.math('MAXIMUM', n.math('SUBTRACT', n.math('ABSOLUTE', n.math('SUBTRACT', sep.outputs['X'], HX - 0.14)), 0.125), 0.0)
    dy = sep.outputs['Y']
    r = n.math('SQRT', n.math('ADD', n.math('MULTIPLY', dx, dx), n.math('MULTIPLY', dy, dy)))
    q = n.math('DIVIDE', n.math('SUBTRACT', r, vals['R']), n.math('ADD', n.math('MULTIPLY', vals['R'], 0.42), 0.010))
    ringd = n.math('EXPONENT', n.math('MULTIPLY', n.math('MULTIPLY', q, q), -1.0))
    hz = n.math('EXPONENT', n.math('MULTIPLY', n.math('DIVIDE', sep.outputs['Z'], vals['H']), -1.0))
    off = n.node('ShaderNodeCombineXYZ')
    n.put(off.inputs[2], n.math('MULTIPLY', vals['Age'], -0.10))
    ad = n.node('ShaderNodeVectorMath', operation='ADD')
    nt.links.new(geo, ad.inputs[0])
    nt.links.new(off.outputs[0], ad.inputs[1])
    ns = n.noise(ad.outputs[0], 19.0, 5, 0.62, 0.9)
    dens = n.math('MULTIPLY', n.math('MULTIPLY', ringd, hz), n.rng(ns, 0.40, 0.72))
    dens = n.math('MULTIPLY', dens, vals['K'])
    v = n.node('ShaderNodeVolumeScatter')
    v.inputs['Color'].default_value = (0.92, 0.84, 0.74, 1)
    n.put(v.inputs['Density'], dens)
    v.inputs['Anisotropy'].default_value = 0.35
    nt.links.new(v.outputs[0], out.inputs['Volume'])
    return obj('PuffBox', box(-0.42, 0.50, -0.34, 0.36, 0.0005, 0.20, 0), m, None, False), m


# ------------------------------------------------------------------ assemble
board, stick = build()
port, port_e = portal()
lights()
dust()
puff_ob, puff_m = puff()
cam_d = bpy.data.cameras.new('Cam')
cam_o = bpy.data.objects.new('Cam', cam_d)
scene.collection.objects.link(cam_o)
scene.camera = cam_o
cam_d.sensor_width = 36
cam_d.sensor_height = 36
cam_d.sensor_fit = 'HORIZONTAL' if not TALL else 'VERTICAL'
cam_d.clip_start = 0.0015
cam_d.clip_end = 30
cam_d.dof.use_dof = True
cam_d.dof.aperture_blades = 9
scene.render.fps = FPS

LAST = int(round(END * FPS))
last_q = {}


def key_quat(ob, q, f):
    if ob.name in last_q and last_q[ob.name].dot(q) < 0:
        q.negate()
    last_q[ob.name] = q.copy()
    ob.rotation_mode = 'QUATERNION'
    ob.rotation_quaternion = q
    ob.keyframe_insert('rotation_quaternion', frame=f)
    ob.keyframe_insert('location', frame=f)


for f in range(-1, LAST + 2):
    t = f / FPS
    p, pb, ps, yaw, pitch = pose(max(0, t))
    c = p + rot2(pb, COM)
    tumble = Euler((pitch, 0, yaw), 'XYZ').to_matrix()
    for ob, ph in ((board, pb), (stick, ps)):
        ob.location = Vector((c[0], 0, c[1])) + tumble @ Vector((p[0] - c[0], 0, p[1] - c[1]))
        key_quat(ob, (tumble @ Matrix.Rotation(ph, 3, 'Y')).to_quaternion(), f)
    port.scale.z = max(0.0005, math.tan(max(0, pb - ps)) / math.tan(OPEN))
    port.keyframe_insert('scale', frame=f)
    pos, look, lens, foc, fst, roll = cam(max(0, t))
    cam_o.location = pos
    key_quat(cam_o, (look - pos).to_track_quat('-Z', 'Y') @ Matrix.Rotation(roll, 3, 'Z').to_quaternion(), f)
    cam_d.lens = lens
    cam_d.dof.focus_distance = foc
    cam_d.dof.aperture_fstop = fst
    for path in ('lens', 'dof.focus_distance', 'dof.aperture_fstop'):
        cam_d.keyframe_insert(path, frame=f)
    ag = max(0.0, t - T_C2 + 0.05)
    nd = puff_m.node_tree.nodes
    nd['Age'].outputs[0].default_value = ag
    nd['R'].outputs[0].default_value = 0.008 + 0.135 * (1 - math.exp(-ag * 2.3))
    nd['H'].outputs[0].default_value = 0.006 + 0.030 * (1 - math.exp(-ag * 2.0))
    nd['K'].outputs[0].default_value = 26 * smooth(0, 0.06, ag) * math.exp(-ag * 0.85)
    for k in ('Age', 'R', 'H', 'K'):
        nd[k].outputs[0].keyframe_insert('default_value', frame=f)
port.rotation_euler = (0, 0, rad(7))
port.location = Vector((HX, 0, HZ - 0.002)) + Euler((0, 0, rad(7))).to_matrix() @ Vector((0, ST / 2 + 0.0015, 0))

# ------------------------------------------------------------------ passes
film = A.pas in ('spill', 'matte')
port.hide_render = not film
if film:
    for ob in scene.objects:
        if ob.type == 'LIGHT':
            ob.hide_render = True
if A.pas == 'spill':
    port.visible_camera = False
    tree = port_e.id_data
    mul = tree.nodes.new('ShaderNodeMath')
    mul.operation = 'MULTIPLY'
    mul.inputs[1].default_value = 9.0
    src = port_e.inputs[1].links[0].from_socket
    tree.links.new(src, mul.inputs[0])
    tree.links.new(mul.outputs[0], port_e.inputs[1])
if A.pas == 'spill' and A.floor < 1:
    # the film shines far brighter here than it looks, so that the wood catches it;
    # a floor that fills the frame, as on phones, would glare
    nt = bpy.data.materials['Floor'].node_tree
    end = next(n for n in nt.nodes if n.type == 'OUTPUT_MATERIAL')
    lit = end.inputs['Surface'].links[0].from_socket
    dark, mx = nt.nodes.new('ShaderNodeBsdfDiffuse'), nt.nodes.new('ShaderNodeMixShader')
    dark.inputs[0].default_value = (0, 0, 0, 1)
    mx.inputs[0].default_value = A.floor
    nt.links.new(dark.outputs[0], mx.inputs[1])
    nt.links.new(lit, mx.inputs[2])
    nt.links.new(mx.outputs[0], end.inputs['Surface'])
if A.pas == 'matte':
    for at in ('visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter', 'visible_shadow'):
        setattr(port, at, False)
    puff_ob.hide_render = True
    for ob in scene.objects:
        if ob.name.startswith(('Motes', 'Burst')):
            ob.hide_render = True

# ------------------------------------------------------------------ render settings
w = bpy.data.worlds.new('Void')
scene.world = w
w.use_nodes = True
w.node_tree.nodes['Background'].inputs[1].default_value = 0.0
prefs = bpy.context.preferences.addons['cycles'].preferences
prefs.compute_device_type = 'HIP'
prefs.get_devices()
for d in prefs.devices:
    d.use = d.type == 'HIP'
scene.render.engine = 'CYCLES'
cy = scene.cycles
cy.device = 'GPU'
cy.samples = A.spp
cy.use_adaptive_sampling = True
cy.adaptive_threshold = 0.012
cy.use_denoising = A.pas != 'matte'
cy.denoiser = 'OPENIMAGEDENOISE'
cy.denoising_use_gpu = True
cy.denoising_input_passes = 'RGB_ALBEDO_NORMAL'
cy.denoising_prefilter = 'ACCURATE'
cy.max_bounces = 6
cy.diffuse_bounces = 3
cy.glossy_bounces = 4
cy.volume_bounces = 1
cy.transmission_bounces = 2
cy.sample_clamp_indirect = 4
cy.caustics_reflective = False
cy.caustics_refractive = False
scene.render.use_motion_blur = True
scene.render.motion_blur_shutter = 0.5
scene.render.use_persistent_data = True
RW, RH = (1920, 1080) if not TALL else (1080, 1920)
scene.render.resolution_x = int(RW * A.res) // 2 * 2
scene.render.resolution_y = int(RH * A.res) // 2 * 2
scene.render.resolution_percentage = 100
scene.view_settings.view_transform = 'Standard'
im = scene.render.image_settings
im.file_format = 'PNG'
im.color_mode = 'RGB'
im.color_depth = '8' if A.png else '16'
im.compression = 30
os.makedirs(A.out, exist_ok=True)
if A.save:
    bpy.ops.wm.save_as_mainfile(filepath=A.save)
if A.frames:
    frames = [int(x) for x in A.frames.split(',') if x]
elif A.range:
    frames = range(A.range[0], A.range[1] + 1, A.step)
else:
    frames = []
halt = os.path.join(os.path.dirname(os.path.abspath(A.out)), 'STOP')   # drop a file here to pause; run again to resume
for f in frames:
    if os.path.exists(halt):
        print('PAUSED before', f, flush=True)
        break
    path = os.path.join(A.out, 'f%04d.png' % f)
    if not A.png and os.path.exists(path) and os.path.getsize(path) > 2000:
        continue
    t0 = time.time()
    scene.frame_set(f)
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    print('FRAME', f, '%.1fs' % (time.time() - t0), flush=True)
