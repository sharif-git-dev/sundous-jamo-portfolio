"""The placeholder film: a cinema camera waiting at the end of a pier, at dusk.

blender -b --factory-startup -P film.py -- --out DIR [--frames 0,48 | --range 0 239] [--res 0.5] [--spp 96]
"""
import bpy, bmesh, math, sys, os, argparse, time, random
from mathutils import Vector, Matrix, Euler, noise as mnoise

ap = argparse.ArgumentParser()
ap.add_argument('--out')
ap.add_argument('--frames', default='')
ap.add_argument('--range', nargs=2, type=int)
ap.add_argument('--res', type=float, default=1.0)
ap.add_argument('--spp', type=int, default=96)
ap.add_argument('--png', action='store_true')
ap.add_argument('--monitor', default='')
A = ap.parse_args(sys.argv[sys.argv.index('--') + 1:])

FPS, LAST = 24, 204
rad = math.radians
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.preferences.edit.keyframe_new_interpolation_type = 'LINEAR'
scene = bpy.context.scene
random.seed(11)

DECK = 1.15                       # height of the pier above the water
SUN_AZ, SUN_EL = rad(6.0), rad(0.95)     # a little right of centre, just above the sea
SUN = Vector((math.sin(SUN_AZ) * math.cos(SUN_EL), math.cos(SUN_AZ) * math.cos(SUN_EL), math.sin(SUN_EL)))
TRI = Vector((-0.16, 9.2, DECK))  # where the tripod stands


# ------------------------------------------------------------------ shader helpers
class G:
    def __init__(s, nt):
        s.nt = nt

    def n(s, t, **kw):
        x = s.nt.nodes.new(t)
        for k, v in kw.items():
            setattr(x, k, v)
        return x

    def put(s, sock, v):
        if v is None:
            return
        if isinstance(v, bpy.types.NodeSocket):
            s.nt.links.new(v, sock)
        else:
            sock.default_value = v

    def m(s, op, a, b=None, c=None):
        x = s.n('ShaderNodeMath', operation=op)
        for i, v in enumerate((a, b, c)):
            s.put(x.inputs[i], v)
        return x.outputs[0]

    def vm(s, op, a, b=None, scale=None):
        x = s.n('ShaderNodeVectorMath', operation=op)
        s.put(x.inputs[0], a)
        s.put(x.inputs[1], b)
        if scale is not None:
            s.put(x.inputs['Scale'], scale)
        return x.outputs['Value'] if op in ('DOT_PRODUCT', 'LENGTH') else x.outputs[0]

    def mix(s, f, a, b, kind='MIX'):
        x = s.n('ShaderNodeMix', data_type='RGBA', blend_type=kind)
        s.put(x.inputs[0], f)
        s.put(x.inputs[6], a)
        s.put(x.inputs[7], b)
        return x.outputs[2]

    def mixf(s, f, a, b):
        x = s.n('ShaderNodeMix', data_type='FLOAT')
        s.put(x.inputs[0], f)
        s.put(x.inputs[2], a)
        s.put(x.inputs[3], b)
        return x.outputs[0]

    def rng(s, v, a, b, c=0.0, d=1.0):
        x = s.n('ShaderNodeMapRange', interpolation_type='SMOOTHSTEP')
        for i, k in enumerate((v, a, b, c, d)):
            s.put(x.inputs[i], k)
        return x.outputs[0]

    def noise(s, vec, scale, detail=5, rough=0.55, dist=0.0, w=None):
        x = s.n('ShaderNodeTexNoise')
        if w is not None:
            x.noise_dimensions = '4D'
            s.put(x.inputs['W'], w)
        s.put(x.inputs['Vector'], vec)
        x.inputs['Scale'].default_value = scale
        x.inputs['Detail'].default_value = detail
        x.inputs['Roughness'].default_value = rough
        x.inputs['Distortion'].default_value = dist
        return x.outputs[0]

    def xyz(s, v):
        x = s.n('ShaderNodeSeparateXYZ')
        s.put(x.inputs[0], v)
        return x.outputs

    def vec(s, x=0.0, y=0.0, z=0.0):
        c = s.n('ShaderNodeCombineXYZ')
        for i, v in enumerate((x, y, z)):
            s.put(c.inputs[i], v)
        return c.outputs[0]

    def clock(s, speed):
        """a value that runs with time"""
        v = s.n('ShaderNodeValue')
        for f in (0, LAST + 40):
            v.outputs[0].default_value = f / FPS * speed
            v.outputs[0].keyframe_insert('default_value', frame=f)
        return v.outputs[0]


def mat(name):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    m.node_tree.nodes.clear()
    return m, G(m.node_tree), m.node_tree.nodes.new('ShaderNodeOutputMaterial')


def principled(g, out, **kw):
    p = g.n('ShaderNodeBsdfPrincipled')
    for k, v in kw.items():
        g.put(p.inputs[k.replace('_', ' ')], v)
    g.nt.links.new(p.outputs[0], out.inputs['Surface'])
    return p


def bump(g, h, dist, strength=1.0):
    b = g.n('ShaderNodeBump')
    b.inputs['Distance'].default_value = dist
    b.inputs['Strength'].default_value = strength
    g.put(b.inputs['Height'], h)
    return b.outputs[0]


def obj(name, bm, m=None, smooth=False):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = smooth
    ob = bpy.data.objects.new(name, me)
    scene.collection.objects.link(ob)
    if m:
        me.materials.append(m)
    return ob


# ------------------------------------------------------------------ sky
def sky():
    w = bpy.data.worlds.new('Dusk')
    scene.world = w
    w.use_nodes = True
    nt = w.node_tree
    nt.nodes.clear()
    g = G(nt)
    out = g.n('ShaderNodeOutputWorld')
    st = g.n('ShaderNodeTexSky')
    st.sky_type = 'MULTIPLE_SCATTERING'
    st.sun_disc = True
    st.sun_size = rad(1.45)
    st.sun_intensity = 0.9
    st.sun_elevation = rad(1.6)
    st.sun_rotation = SUN_AZ
    st.altitude = 20
    st.air_density = 1.35
    st.aerosol_density = 2.2
    st.ozone_density = 5.0
    d = g.n('ShaderNodeTexCoord').outputs['Generated']
    x, y, z = g.xyz(d)
    # two decks of cloud, seen in perspective and drifting
    zc = g.m('MAXIMUM', z, 0.0)
    inv = g.m('DIVIDE', 1.0, g.m('ADD', zc, 0.055))
    drift = g.clock(0.010)
    px, py = g.m('MULTIPLY', x, inv), g.m('MULTIPLY', y, inv)
    cosang = g.m('MAXIMUM', g.vm('DOT_PRODUCT', d, tuple(SUN)), 0.0)

    def deck(sx, sy, scale, lo, hi, seed, dist):
        p = g.vec(g.m('ADD', g.m('MULTIPLY', px, sx), drift), g.m('MULTIPLY', py, sy), seed)
        n0 = g.noise(p, scale, 9, 0.56, dist)
        # the same cloud sampled a step towards the sun: the difference is its lit edge
        q = g.vm('ADD', p, (SUN.x * 0.05 * sx, 0.10 * sy, 0.0))
        n1 = g.noise(q, scale, 9, 0.56, dist)
        return g.rng(n0, lo, hi), g.rng(g.m('SUBTRACT', n0, n1), -0.045, 0.075)

    d1, l1 = deck(0.30, 0.60, 0.95, 0.485, 0.66, 5.4, 0.9)
    d2, l2 = deck(0.70, 1.30, 2.40, 0.52, 0.71, 8.7, 0.5)
    horizon = g.rng(z, 0.010, 0.085)
    warm = g.m('POWER', cosang, 5.0)
    hot = g.m('POWER', cosang, 60.0)
    lit = g.mix(warm, (0.215, 0.070, 0.125, 1), (1.25, 0.290, 0.085, 1))
    lit = g.mix(hot, lit, (3.6, 1.35, 0.45, 1))
    shade = g.mix(warm, (0.030, 0.026, 0.062, 1), (0.130, 0.042, 0.066, 1))
    c1 = g.mix(l1, shade, lit)
    c2 = g.mix(l2, shade, lit)
    base = g.mix(1.0, st.outputs[0], (0.105, 0.100, 0.115, 1), 'MULTIPLY')
    # a violet wash overhead, rose toward the horizon
    veil = g.mix(g.rng(z, 0.02, 0.42), (0.175, 0.044, 0.050, 1), (0.020, 0.020, 0.070, 1))
    base = g.mix(0.50, base, veil, 'ADD')
    col = g.mix(g.m('MULTIPLY', g.m('MULTIPLY', d2, horizon), 0.55), base, c2)
    col = g.mix(g.m('MULTIPLY', g.m('MULTIPLY', d1, horizon), 0.90), col, c1)
    # haze sitting on the water
    haze = g.m('EXPONENT', g.m('MULTIPLY', g.m('ABSOLUTE', z), -26.0))
    hcol = g.mix(g.m('POWER', cosang, 14.0), (0.190, 0.060, 0.078, 1), (1.35, 0.370, 0.085, 1))
    glowr = g.m('MULTIPLY', g.m('POWER', cosang, 420.0), 1.0)
    col = g.mix(g.m('MULTIPLY', haze, 0.62), col, hcol)
    col = g.mix(glowr, col, (2.6, 0.86, 0.20, 1), 'ADD')
    bg = g.n('ShaderNodeBackground')
    g.put(bg.inputs[0], col)
    bg.inputs[1].default_value = 1.0
    nt.links.new(bg.outputs[0], out.inputs[0])


# ------------------------------------------------------------------ sea
def water_material():
    m, g, out = mat('Water')
    geo = g.n('ShaderNodeNewGeometry').outputs['Position']
    t = g.clock(0.35)
    ripple = g.noise(g.vm('MULTIPLY', geo, (1.0, 1.7, 1.0)), 2.6, 6, 0.6, 0.3, t)
    fine = g.noise(geo, 11.0, 4, 0.6, 0.0, g.clock(0.8))
    depth = g.n('ShaderNodeCameraData').outputs['View Distance']
    near = g.rng(depth, 160.0, 12.0)
    h = g.m('ADD', ripple, g.m('MULTIPLY', fine, 0.28))
    b = g.n('ShaderNodeBump')
    b.inputs['Distance'].default_value = 0.035
    g.put(b.inputs['Strength'], g.mixf(near, 0.25, 0.75))
    g.put(b.inputs['Height'], h)
    p = g.n('ShaderNodeBsdfPrincipled')
    p.inputs['Base Color'].default_value = (0.0045, 0.011, 0.019, 1)
    g.put(p.inputs['Roughness'], g.mixf(near, 0.16, 0.045))
    p.inputs['IOR'].default_value = 1.333
    g.nt.links.new(b.outputs[0], p.inputs['Normal'])
    # air between us and the far water
    e = g.n('ShaderNodeEmission')
    x, y, z = g.xyz(geo)
    ang = g.m('DIVIDE', x, g.m('MAXIMUM', y, 1.0))
    glow = g.m('EXPONENT', g.m('MULTIPLY', g.m('POWER', g.m('DIVIDE', g.m('SUBTRACT', ang, math.tan(SUN_AZ)), 0.20), 2.0), -1.0))
    g.put(e.inputs[0], g.mix(glow, (0.135, 0.045, 0.066, 1), (0.95, 0.265, 0.070, 1)))
    ms = g.n('ShaderNodeMixShader')
    g.put(ms.inputs[0], g.m('MULTIPLY', g.rng(depth, 90.0, 1700.0), 0.86))
    g.nt.links.new(p.outputs[0], ms.inputs[1])
    g.nt.links.new(e.outputs[0], ms.inputs[2])
    g.nt.links.new(ms.outputs[0], out.inputs['Surface'])
    return m


def sea():
    m = water_material()
    size = 70.0
    col = bpy.data.collections.new('Tile')
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=1)
    me = bpy.data.meshes.new('Tile')
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new('Tile', me)
    col.objects.link(ob)
    me.materials.append(m)
    o = ob.modifiers.new('Ocean', 'OCEAN')
    o.geometry_mode = 'GENERATE'
    o.repeat_x = o.repeat_y = 1
    o.resolution = o.viewport_resolution = 24
    o.spatial_size = int(size)
    o.size = 1.0
    o.depth = 60
    o.wave_scale = 0.62
    o.wave_scale_min = 0.02
    o.choppiness = 1.15
    o.wind_velocity = 7.2
    o.wave_alignment = 0.30
    o.wave_direction = rad(250)
    o.damping = 0.35
    o.random_seed = 4
    for f in (0, LAST + 40):
        o.time = 6.0 + f / FPS * 0.85
        o.keyframe_insert('time', frame=f)
    for j in range(0, 22):
        half = 2 if j < 2 else 3 + j // 2
        for i in range(-half, half + 1):
            e = bpy.data.objects.new('Sea', None)
            e.instance_type = 'COLLECTION'
            e.instance_collection = col
            e.location = (i * size, j * size - 10.0, 0)
            scene.collection.objects.link(e)
    # beyond the tiles, a flat sheet to the horizon
    bm = bmesh.new()
    vs = [bm.verts.new(v) for v in ((-9000, 1500, -0.12), (9000, 1500, -0.12), (9000, 9000, -0.12), (-9000, 9000, -0.12))]
    bm.faces.new(vs)
    obj('FarSea', bm, m)


# ------------------------------------------------------------------ pier
def wood_material():
    m, g, out = mat('Planks')
    oc = g.n('ShaderNodeTexCoord').outputs['Object']
    rnd = g.n('ShaderNodeObjectInfo').outputs['Random']
    att = g.n('ShaderNodeAttribute', attribute_name='tone').outputs['Fac']
    shift = g.vm('ADD', oc, g.vec(0.0, 0.0, g.m('MULTIPLY', att, 40.0)))
    grain = g.noise(g.vm('MULTIPLY', shift, (1.2, 26.0, 26.0)), 3.2, 7, 0.62, 0.4)
    fine = g.noise(g.vm('MULTIPLY', shift, (3.0, 150.0, 150.0)), 2.0, 4, 0.6)
    crack = g.rng(g.noise(g.vm('MULTIPLY', shift, (0.9, 60.0, 60.0)), 1.7, 3, 0.6), 0.66, 0.74)
    base = g.mix(grain, (0.036, 0.029, 0.027, 1), (0.118, 0.096, 0.086, 1))
    base = g.mix(g.m('MULTIPLY', att, 0.55), base, (0.054, 0.042, 0.040, 1))
    base = g.mix(g.m('MULTIPLY', crack, 0.8), base, (0.009, 0.007, 0.007, 1))
    # rain standing on the boards
    geo = g.n('ShaderNodeNewGeometry').outputs['Position']
    wetn = g.noise(g.vm('MULTIPLY', geo, (1.0, 0.8, 1.0)), 1.35, 6, 0.6, 0.6)
    wet = g.rng(wetn, 0.43, 0.60)
    pool = g.rng(wetn, 0.585, 0.635)
    base = g.mix(g.m('MULTIPLY', wet, 0.55), base, g.mix(1.0, base, (0.40, 0.38, 0.38, 1), 'MULTIPLY'))
    rough = g.mixf(wet, g.mixf(grain, 0.74, 0.55), 0.22)
    rough = g.mixf(pool, rough, 0.025)
    h = g.m('SUBTRACT', g.m('ADD', g.m('MULTIPLY', grain, 0.8), g.m('MULTIPLY', fine, 0.30)), g.m('MULTIPLY', crack, 0.8))
    h = g.m('MULTIPLY', h, g.mixf(pool, 1.0, 0.03))
    principled(g, out, Base_Color=base, Roughness=rough, Normal=bump(g, h, 0.0045, 0.9), IOR=1.40)
    return m


def plank(bm, tone, x0, x1, y0, y1, z0, z1, ry, rz, val):
    r = bmesh.ops.create_cube(bm, size=1)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    R = Euler((0, ry, rz)).to_matrix()
    for v in r['verts']:
        p = Vector((v.co.x * (x1 - x0), v.co.y * (y1 - y0), v.co.z * (z1 - z0)))
        v.co = R @ p + Vector((cx, cy, (z0 + z1) / 2))
    es = list({e for v in r['verts'] for e in v.link_edges})
    b = bmesh.ops.bevel(bm, geom=es, offset=0.006, segments=2, affect='EDGES')
    for f in {f for v in b['verts'] for f in v.link_faces} | {f for f in b['faces']}:
        for l in f.loops:
            l.vert[tone] = val


def pier():
    m = wood_material()
    bm = bmesh.new()
    tone = bm.verts.layers.float.new('tone')
    y = -3.0
    while y < 12.1:
        w = 0.150 + random.uniform(-0.008, 0.008)
        j = random.uniform(-0.018, 0.018)
        dz = random.gauss(0, 0.0022)
        plank(bm, tone, -1.12 + j, 1.12 + j + random.uniform(-0.015, 0.015), y, y + w, DECK - 0.045 + dz, DECK + dz,
              random.gauss(0, 0.0012), random.gauss(0, 0.0016), random.random())
        y += w + random.uniform(0.008, 0.015)
    for sx in (-1, 1):                              # stringers and kerb
        plank(bm, tone, sx * 0.86 - 0.07, sx * 0.86 + 0.07, -3, 12.0, DECK - 0.30, DECK - 0.05, 0, 0, random.random())
        for k in range(5):
            y0 = -3.0 + k * 3.04
            plank(bm, tone, sx * 1.05 - 0.055, sx * 1.05 + 0.055, y0, y0 + 2.98, DECK + 0.035, DECK + 0.125, 0, random.gauss(0, .002), random.random())
    obj('Deck', bm, m)
    # piles
    bm = bmesh.new()
    tone = bm.verts.layers.float.new('tone')
    for k in range(6):
        for sx in (-1, 1):
            yy = -1.3 + k * 2.62 + random.uniform(-.05, .05)
            top = DECK + (0.86 if k % 1 == 0 else 0.4) + random.uniform(-0.05, 0.05)
            seg, rows = 28, 26
            val = random.random()
            prev = None
            lean = (random.gauss(0, 0.010), random.gauss(0, 0.010))
            for i in range(rows + 1):
                z = mix(-2.0, top, i / rows)
                rr = 0.112 * (1.04 - 0.05 * i / rows) * (1 + 0.02 * mnoise.noise(Vector((k * 3.1, sx, z * 2.5))))
                if i == rows:
                    rr *= 0.86
                ring = []
                for j in range(seg):
                    a = 2 * math.pi * j / seg
                    q = Vector((math.cos(a), math.sin(a), 0))
                    n = mnoise.noise(Vector((q.x * 2.2 + k * 7, q.y * 2.2 + sx * 5, z * 0.8))) * 0.017 + mnoise.noise(Vector((q.x * 9, q.y * 9 + k, z * 1.6))) * 0.004
                    v = bm.verts.new((sx * 1.27 + q.x * (rr + n) + lean[0] * z, yy + q.y * (rr + n) + lean[1] * z, z))
                    v[tone] = val
                    ring.append(v)
                if prev:
                    for j in range(seg):
                        bm.faces.new((prev[j], prev[(j + 1) % seg], ring[(j + 1) % seg], ring[j])).smooth = True
                prev = ring
            bm.faces.new(prev)
    ob = obj('Piles', bm, m, True)
    # a slack rope from pile to pile
    rm, g, out = mat('Rope')
    oc = g.n('ShaderNodeNewGeometry').outputs['Position']
    wv = g.n('ShaderNodeTexWave', bands_direction='DIAGONAL')
    g.put(wv.inputs['Vector'], oc)
    wv.inputs['Scale'].default_value = 52
    principled(g, out, Base_Color=(0.050, 0.037, 0.030, 1), Roughness=0.95, Normal=bump(g, wv.outputs[0], 0.005, 0.8))
    for sx in (-1, 1):
        cu = bpy.data.curves.new('Rope', 'CURVE')
        cu.dimensions = '3D'
        cu.bevel_depth = 0.0115
        cu.bevel_resolution = 5
        sp = cu.splines.new('POLY')
        pts = []
        for k in range(5):
            y0, y1 = -1.3 + k * 2.62, -1.3 + (k + 1) * 2.62
            for i in range(24):
                u = i / 24
                pts.append((sx * 1.27, mix(y0, y1, u), DECK + 0.64 - 0.30 * (1 - (2 * u - 1) ** 2)))
        sp.points.add(len(pts) - 1)
        for p, c in zip(sp.points, pts):
            p.co = (*c, 1)
        ro = bpy.data.objects.new('Rope', cu)
        cu.materials.append(rm)
        scene.collection.objects.link(ro)


def mix(a, b, t):
    return a + (b - a) * t


# ------------------------------------------------------------------ the cinema camera on its tripod
def rig():
    blk, g, out = mat('CamBlack')
    oc = g.n('ShaderNodeTexCoord').outputs['Object']
    principled(g, out, Base_Color=(0.016, 0.016, 0.018, 1), Metallic=0.0, Roughness=g.mixf(g.noise(oc, 30, 4), 0.32, 0.52),
               Normal=bump(g, g.noise(oc, 900, 2), 0.0002, 0.5))
    al, g, out = mat('CamMetal')
    principled(g, out, Base_Color=(0.30, 0.30, 0.31, 1), Metallic=1.0, Roughness=0.33)
    gls, g, out = mat('CamGlass')
    principled(g, out, Base_Color=(0.01, 0.01, 0.02, 1), Roughness=0.03, Coat_Weight=1.0)
    tal, g, out = mat('Tally')
    e = g.n('ShaderNodeEmission')
    e.inputs[0].default_value = (1, 0.030, 0.015, 1)
    e.inputs[1].default_value = 26
    g.nt.links.new(e.outputs[0], out.inputs[0])
    mon, g, out = mat('Monitor')
    e = g.n('ShaderNodeEmission')
    if A.monitor and os.path.exists(A.monitor):
        uv = g.n('ShaderNodeTexCoord').outputs['Generated']
        mp = g.n('ShaderNodeMapping')
        g.put(mp.inputs['Vector'], uv)
        t = g.n('ShaderNodeTexImage')
        t.image = bpy.data.images.load(A.monitor)
        x, y, z = g.xyz(uv)
        g.put(t.inputs['Vector'], g.vec(x, z, 0.0))
        g.put(e.inputs[0], t.outputs[0])
    else:
        e.inputs[0].default_value = (0.8, 0.3, 0.2, 1)
    e.inputs[1].default_value = 0.55
    g.nt.links.new(e.outputs[0], out.inputs[0])

    head = bpy.data.objects.new('Head', None)
    scene.collection.objects.link(head)
    H = 1.36
    head.location = TRI + Vector((0, 0, H))
    head.rotation_euler = (0, 0, rad(-50))          # looking out to sea, towards the light

    def part(name, bm, m, parent=head, smooth=True):
        ob = obj(name, bm, m, smooth)
        if parent:
            ob.parent = parent
        if smooth:
            with bpy.context.temp_override(object=ob, active_object=ob, selected_editable_objects=[ob], selected_objects=[ob]):
                bpy.ops.object.shade_smooth_by_angle(angle=rad(32))
        return ob

    def box(cx, cy, cz, sx, sy, sz, bev=0.006):
        bm = bmesh.new()
        r = bmesh.ops.create_cube(bm, size=1)
        for v in r['verts']:
            v.co = Vector((cx + v.co.x * sx, cy + v.co.y * sy, cz + v.co.z * sz))
        bmesh.ops.bevel(bm, geom=bm.edges[:], offset=bev, segments=3, affect='EDGES')
        return bm

    def tube(a, b, r0, r1=None, seg=32, bev=0.002):
        a, b = Vector(a), Vector(b)
        bm = bmesh.new()
        bmesh.ops.create_cone(bm, cap_ends=True, segments=seg, radius1=r0, radius2=r1 if r1 is not None else r0, depth=(b - a).length)
        rim = [e for e in bm.edges if e.calc_face_angle(0) > 0.8]
        if bev:
            bmesh.ops.bevel(bm, geom=rim, offset=bev, segments=2, affect='EDGES')
        q = (b - a).to_track_quat('Z', 'Y').to_matrix().to_4x4()
        bmesh.ops.transform(bm, matrix=Matrix.Translation((a + b) / 2) @ q, verts=bm.verts)
        return bm

    # body (the lens looks along +y in its own space)
    z = 0.145
    part('Body', box(0, 0.00, z, 0.128, 0.235, 0.150, 0.010), blk)
    part('Cheek', box(0.067, 0.00, z + 0.004, 0.010, 0.190, 0.118, 0.004), al)
    part('Vent', box(-0.066, 0.02, z, 0.008, 0.150, 0.100, 0.003), blk)
    part('Battery', box(0, -0.165, z - 0.004, 0.092, 0.082, 0.142, 0.010), blk)
    part('Card', box(0, -0.120, z, 0.108, 0.012, 0.146, 0.003), al)
    part('Base', box(0, 0.02, 0.052, 0.098, 0.300, 0.022, 0.004), al)
    part('Riser', box(0, 0.01, 0.028, 0.076, 0.170, 0.030, 0.004), blk)
    # top handle and its posts
    part('Handle', tube((0, -0.085, z + 0.152), (0, 0.120, z + 0.152), 0.0155), blk)
    part('PostA', box(0, 0.095, z + 0.110, 0.020, 0.022, 0.076, 0.003), al)
    part('PostB', box(0, -0.055, z + 0.110, 0.020, 0.022, 0.076, 0.003), al)
    # rails, lens, follow focus, matte box with its flag up
    for sx in (-0.030, 0.030):
        part('Rod', tube((sx, -0.10, 0.072), (sx, 0.420, 0.072), 0.0075), al)
    part('Mount', tube((0, 0.115, z), (0, 0.135, z), 0.050), al)
    part('LensA', tube((0, 0.134, z), (0, 0.220, z), 0.044), blk)
    part('LensB', tube((0, 0.218, z), (0, 0.262, z), 0.050), blk)
    part('LensC', tube((0, 0.260, z), (0, 0.318, z), 0.046, 0.054), blk)
    part('Ring', tube((0, 0.232, z), (0, 0.238, z), 0.0515), al)
    part('Gear', tube((0.056, 0.170, z - 0.034), (0.074, 0.170, z - 0.034), 0.030), blk)
    part('Wheel', tube((0.076, 0.170, z - 0.034), (0.098, 0.170, z - 0.034), 0.037), al)
    bm = box(0, 0.366, z, 0.205, 0.086, 0.158, 0.004)
    for v in bm.verts:
        if v.co.y > 0.37:
            v.co.x *= 1.10
            v.co.z = z + (v.co.z - z) * 1.12
    part('Matte', bm, blk)
    fl = part('Flag', box(0, 0.070, 0, 0.215, 0.140, 0.0035, 0.001), blk)
    fl.location = (0, 0.405, z + 0.090)
    fl.rotation_euler.x = rad(17)
    for sx in (-1, 1):
        f2 = part('Wing', box(0, 0.052, 0, 0.003, 0.104, 0.150, 0.001), blk)
        f2.location = (sx * 0.113, 0.405, z)
        f2.rotation_euler.z = rad(-24) * sx
    # viewfinder and monitor
    part('Arm', tube((-0.050, 0.060, z + 0.085), (-0.150, 0.015, z + 0.085), 0.0085), al)
    part('Finder', tube((-0.150, 0.060, z + 0.085), (-0.150, -0.105, z + 0.085), 0.021, 0.026), blk)
    part('Cup', tube((-0.150, -0.104, z + 0.085), (-0.150, -0.140, z + 0.085), 0.026, 0.036), blk)
    mo = bpy.data.objects.new('MonPivot', None)
    scene.collection.objects.link(mo)
    mo.parent = head
    mo.location = (0.012, 0.105, z + 0.248)
    mo.rotation_euler = (rad(-10), 0, rad(50 - 12))
    part('MonBody', box(0, 0, 0, 0.212, 0.020, 0.134, 0.006), blk, mo)
    bm = bmesh.new()
    vs = [bm.verts.new(v) for v in ((-0.096, -0.0115, -0.0405), (0.096, -0.0115, -0.0405), (0.096, -0.0115, 0.0405), (-0.096, -0.0115, 0.0405))]
    bm.faces.new(vs)
    part('MonGlass', bm, mon, mo, False)
    part('MonArm', tube((0.004, 0.105, z + 0.160), (0.010, 0.105, z + 0.205), 0.008), al)
    part('Tally', tube((0.040, -0.1195, z + 0.082), (0.040, -0.126, z + 0.082), 0.0052, bev=0), tal)
    # fluid head, plate, pan bar
    part('HeadTop', box(0, 0.0, 0.006, 0.100, 0.210, 0.016, 0.004), blk)
    part('Tilt', tube((-0.070, 0, -0.045), (0.070, 0, -0.045), 0.050), blk)
    part('TiltCap', tube((0.070, 0, -0.045), (0.078, 0, -0.045), 0.036), al)
    part('Pan', tube((0, 0, -0.095), (0, 0, -0.150), 0.058), blk)
    part('Bowl', tube((0, 0, -0.150), (0, 0, -0.185), 0.062, 0.050), al)
    part('PanBar', tube((-0.074, -0.020, -0.045), (-0.205, -0.440, -0.235), 0.0085), al)
    part('Grip', tube((-0.175, -0.344, -0.1915), (-0.212, -0.462, -0.245), 0.0155), blk)
    # legs
    top = TRI + Vector((0, 0, H - 0.175))
    feet = []
    for k in range(3):
        a = rad(100 + 120 * k)
        d = Vector((math.cos(a), math.sin(a), 0))
        s = Vector((-d.y, d.x, 0))
        foot = TRI + d * 0.60 + Vector((0, 0, 0.015))
        kn = top.lerp(foot, 0.50)
        feet.append(foot)
        for q in (-1, 1):
            part('LegU', tube(top + d * 0.050 + s * q * 0.026, kn + s * q * 0.024, 0.0115), blk, None)
        part('Knuckle', tube(kn + s * 0.045, kn - s * 0.045, 0.021), al, None)
        part('LegL', tube(top.lerp(foot, 0.36), foot, 0.0115), al, None)
        part('Foot', tube(foot, foot - Vector((0, 0, 0.014)), 0.026, 0.030), blk, None)
        part('Collar', tube(top + d * 0.030 - Vector((0, 0, 0.005)), top + d * 0.075 - Vector((0, 0, 0.055)), 0.026), blk, None)
    hub = TRI + Vector((0, 0, 0.30))
    for f in feet:
        part('Spread', tube(hub, top.lerp(f, 0.70), 0.0065), al, None)
    part('Hub', tube(hub + Vector((0, 0, .02)), hub - Vector((0, 0, .02)), 0.026), blk, None)
    # an equipment case and a coil of cable by the feet
    part('Case', box(TRI.x - 0.62, TRI.y + 0.35, DECK + 0.135, 0.46, 0.30, 0.25, 0.018), blk, None)
    for dz in (0.02, 0.10, 0.18, 0.235):
        part('Rib', box(TRI.x - 0.62, TRI.y + 0.35, DECK + dz + 0.01, 0.472, 0.312, 0.010, 0.003), blk, None)
    part('CaseGrip', tube((TRI.x - 0.70, TRI.y + 0.35, DECK + 0.278), (TRI.x - 0.54, TRI.y + 0.35, DECK + 0.278), 0.011), blk, None)


# ------------------------------------------------------------------ light, lens, render
def sunlight():
    """the last direct light: catches the wave crests and the edges of things"""
    d = bpy.data.lights.new('Sun', 'SUN')
    d.energy = 2.4
    d.color = (1.0, 0.36, 0.10)
    d.angle = rad(1.4)
    ob = bpy.data.objects.new('Sun', d)
    scene.collection.objects.link(ob)
    v = Vector((math.sin(SUN_AZ), math.cos(SUN_AZ), math.tan(rad(2.6))))
    ob.rotation_euler = (-v).to_track_quat('-Z', 'Y').to_euler()


sunlight()
sky()
sea()
pier()
rig()

cd = bpy.data.cameras.new('Cam')
cam = bpy.data.objects.new('Cam', cd)
scene.collection.objects.link(cam)
scene.camera = cam
cd.sensor_width = 36
cd.lens = 40
cd.clip_end = 12000
cd.dof.use_dof = True
cd.dof.aperture_fstop = 2.0
cd.dof.aperture_blades = 0
cd.dof.aperture_ratio = 1.6                   # oval, like an anamorphic lens
for f in range(0, LAST + 1, 4):
    u = f / LAST
    y = mix(1.15, 3.05, u)
    # a slow push, breathing slightly
    cam.location = (0.02 + 0.010 * math.sin(u * 7.0), y, DECK + 1.20 + 0.006 * math.sin(u * 11.0))
    aim = Vector((0.02, TRI.y, DECK + 1.265))
    cam.rotation_euler = (aim - cam.location).to_track_quat('-Z', 'Y').to_euler()
    cd.dof.focus_distance = TRI.y - y
    cam.keyframe_insert('location', frame=f)
    cam.keyframe_insert('rotation_euler', frame=f)
    cd.dof.keyframe_insert('focus_distance', frame=f)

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
cy.adaptive_threshold = 0.015
cy.use_denoising = True
cy.denoiser = 'OPENIMAGEDENOISE'
cy.denoising_use_gpu = True
cy.denoising_input_passes = 'RGB_ALBEDO_NORMAL'
cy.denoising_prefilter = 'ACCURATE'
cy.max_bounces = 5
cy.diffuse_bounces = 2
cy.glossy_bounces = 4
cy.sample_clamp_indirect = 3
cy.sample_clamp_direct = 30
cy.caustics_reflective = False
cy.caustics_refractive = False
scene.render.use_motion_blur = True
scene.render.motion_blur_shutter = 0.5
scene.render.use_persistent_data = True
scene.render.fps = FPS
scene.render.resolution_x = int(1920 * A.res) // 2 * 2
scene.render.resolution_y = int(804 * A.res) // 2 * 2
scene.render.resolution_percentage = 100
scene.view_settings.view_transform = 'AgX'
scene.view_settings.look = 'AgX - Punchy'
scene.view_settings.exposure = 0.85
im = scene.render.image_settings
im.file_format = 'PNG'
im.color_mode = 'RGB'
im.color_depth = '8' if A.png else '16'
im.compression = 30
os.makedirs(A.out, exist_ok=True)
frames = [int(x) for x in A.frames.split(',') if x] if A.frames else range(A.range[0], A.range[1] + 1) if A.range else []
for f in frames:
    path = os.path.join(A.out, 'f%04d.png' % f)
    if not A.png and os.path.exists(path) and os.path.getsize(path) > 2000:
        continue
    t0 = time.time()
    scene.frame_set(f)
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    print('FRAME', f, '%.1fs' % (time.time() - t0), flush=True)
