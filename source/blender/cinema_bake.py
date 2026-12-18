"""Lights the picture house in Cycles and bakes that light for the website.

blender -b --factory-startup -P cinema_bake.py -- --out DIR
    --views hero,wall,...            reference stills from the site's own cameras
    --bake S,H,T,PX,F                light maps, one per group of lamps
"""
import bpy, math, sys, os, argparse, time
import numpy as np
from mathutils import Vector, Matrix

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cinema_geo as G

ap = argparse.ArgumentParser()
ap.add_argument('--out')
ap.add_argument('--tex', default='')
ap.add_argument('--views', default='')
ap.add_argument('--bake', default='')
ap.add_argument('--what', default='room,seats')
ap.add_argument('--size', type=int, default=2048)
ap.add_argument('--seats', type=int, default=2048)
ap.add_argument('--pano', default='')
ap.add_argument('--spp', type=int, default=64)
ap.add_argument('--res', type=float, default=0.5)
ap.add_argument('--mix', default='H=0.8,T=0.8,S=1.2,X=1,P=0.8,F=0.06')
ap.add_argument('--film', default='')
ap.add_argument('--sides', action='store_true', help='paint surfaces that face the wrong way magenta')
A = ap.parse_args(sys.argv[sys.argv.index('--') + 1:])
rad = math.radians
os.makedirs(A.out, exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
B = lambda p: Vector((p[0], -p[2], p[1]))              # site -> blender

WARM = (1.0, 0.62, 0.30)
# reflectance used for the bounces; what the visitor sees is textured on the site
ALBEDO = dict(
    velvet=(0.180, 0.0165, 0.0225), pleat=(0.150, 0.021, 0.025), wood=(0.125, 0.055, 0.028), plaster=(0.44, 0.335, 0.235),
    gold=(0.60, 0.40, 0.175), brass=(0.56, 0.38, 0.17), ceiling=(0.185, 0.098, 0.088), carpet=(0.105, 0.024, 0.028),
    stage=(0.15, 0.068, 0.032), black=(0.006, 0.005, 0.006), shell=(0.75, 0.68, 0.56), fringe=(0.45, 0.28, 0.10), iron=(0.020, 0.018, 0.018),
)
ROUGH = dict(velvet=0.85, pleat=0.8, wood=0.34, plaster=0.6, gold=0.36, brass=0.26, ceiling=0.8, carpet=1.0, stage=0.22, black=0.9, shell=0.5, fringe=0.5, iron=0.5)
METAL = {'gold', 'brass', 'fringe'}
# group, colour, radiance
GLOW = dict(
    e_glass=('H', (1.0, 0.56, 0.23), 5.0), e_foot=('T', (1.0, 0.60, 0.26), 60.0), e_cove=('F', (1.0, 0.66, 0.36), 34.0),
    e_down=('F', (1.0, 0.74, 0.46), 18.0), e_lamp=('P', (1.0, 0.76, 0.50), 10.0), e_step=('X', (1.0, 0.55, 0.22), 9.0),
    e_aisle=('X', (1.0, 0.58, 0.25), 30.0), e_exit=('X', (0.10, 1.0, 0.42), 2.2), e_port=('X', (1.0, 0.50, 0.20), 0.22), e_booth=('X', (0.75, 0.86, 1.0), 2.0),
)
mixw = {k: float(v) for k, v in (q.split('=') for q in A.mix.split(','))}
baking = bool(A.bake)
strengths = []                                          # (group, node socket, base value)


def material(name):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new('ShaderNodeOutputMaterial')
    if name in GLOW:
        g, c, k = GLOW[name]
        e = nt.nodes.new('ShaderNodeEmission')
        e.inputs[0].default_value = (*c, 1)
        strengths.append((g, e.inputs[1], k))
        nt.links.new(e.outputs[0], out.inputs[0])
        return m
    base = 'poster' if name.startswith('poster') else 'brass' if name.startswith('plate') else name
    col = dict(poster=(0.22, 0.14, 0.12)).get(base) or ALBEDO[base]
    if baking:                                          # plain diffuse receivers: the map stores pure light
        d = nt.nodes.new('ShaderNodeBsdfDiffuse')
        d.inputs[0].default_value = (*col, 1)
        nt.links.new(d.outputs[0], out.inputs[0])
    else:
        p = nt.nodes.new('ShaderNodeBsdfPrincipled')
        p.inputs['Base Color'].default_value = (*col, 1)
        p.inputs['Roughness'].default_value = ROUGH.get(base, 0.5)
        p.inputs['Metallic'].default_value = 1.0 if base in METAL else 0.0
        if base in ('velvet', 'pleat'):
            p.inputs['Sheen Weight'].default_value = 0.8
            p.inputs['Sheen Roughness'].default_value = 0.35
            p.inputs['Sheen Tint'].default_value = (1.0, 0.35, 0.38, 1)
        nt.links.new(p.outputs[0], out.inputs[0])
    return m


mats = {}


def mesh_object(name, parts):
    """parts: {material: arrays}; one object with a slot per material"""
    P, N, U, K, T, S = [], [], [], [], [], []
    n = 0
    names = sorted(parts)
    for i, m in enumerate(names):
        v = parts[m]
        P.append(v['P']); N.append(v['N']); U.append(v['uv']); K.append(v['lm']); T.append(v['tri'] + n); S.append(np.full(len(v['tri']), i))
        n += len(v['P'])
    P, N, U, K, T, S = (np.concatenate(q) for q in (P, N, U, K, T, S))
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(P))
    me.vertices.foreach_set('co', np.stack([P[:, 0], -P[:, 2], P[:, 1]], 1).astype('f4').ravel())
    me.loops.add(len(T) * 3)
    me.loops.foreach_set('vertex_index', T.astype('i4').ravel())
    me.polygons.add(len(T))
    me.polygons.foreach_set('loop_start', np.arange(len(T), dtype='i4') * 3)
    me.polygons.foreach_set('material_index', S.astype('i4'))
    me.polygons.foreach_set('use_smooth', np.ones(len(T), bool))
    for nm, uv in (('uv', U), ('lm', K)):
        l = me.uv_layers.new(name=nm)
        l.data.foreach_set('uv', uv[T.ravel()].astype('f4').ravel())
    me.update()
    me.validate()
    if len(me.loops) == len(T) * 3:
        me.normals_split_custom_set(np.stack([N[:, 0], -N[:, 2], N[:, 1]], 1)[T.ravel()].astype('f4').tolist())
    for m in names:
        if m not in mats:
            mats[m] = material(m)
        me.materials.append(mats[m])
    ob = bpy.data.objects.new(name, me)
    scene.collection.objects.link(ob)
    return ob


t0 = time.time()
TILE = 16
rp = G.room()
G.pack(rp, A.size)
roomparts = G.merge(rp)
room = mesh_object('Room', roomparts)
sp, sl = G.seat(False), G.seat(True)
_, places = G.pack(sp, A.seats // TILE, pad=2)
G.place(sl, places, A.seats // TILE, pad=2)             # the simple chair reuses the detailed chair's light
one, simple = G.merge(sp), G.merge(sl)
spots = G.seat_spots()
flat = lambda q, parts: {'%s/%s/%s' % (q, m, k): a for m, v in parts.items() for k, a in v.items()}
np.savez(os.path.join(A.out, 'geometry.npz'), **flat('room', roomparts), **flat('seat', one), **flat('seatlo', simple), spots=np.array(spots), tile=TILE)
allseats = {}
for m, v in one.items():
    Ps, Ns, Us, Ks, Ts = [], [], [], [], []
    for i, (x, y, z, a) in enumerate(spots):
        R = G.rotY(a)
        Ps.append(v['P'] @ R.T + (x, y, z)); Ns.append(v['N'] @ R.T); Us.append(v['uv'])
        Ks.append((v['lm'] + (i % TILE, i // TILE)) / TILE)
        Ts.append(v['tri'] + i * len(v['P']))
    allseats[m] = dict(P=np.concatenate(Ps), N=np.concatenate(Ns), uv=np.concatenate(Us), lm=np.concatenate(Ks), tri=np.concatenate(Ts))
seats = mesh_object('Seats', allseats)
print('BUILT %.1fs' % (time.time() - t0), flush=True)


# ------------------------------------------------------------------ lamps
def lamp(group, kind, pos, aim, power, color, **kw):
    d = bpy.data.lights.new(group, kind)
    d.color = color
    for k, v in kw.items():
        setattr(d, k, v)
    o = bpy.data.objects.new(group, d)
    scene.collection.objects.link(o)
    p, q = B(pos), B(aim)
    o.location = p
    o.rotation_euler = (q - p).to_track_quat('-Z', 'Y').to_euler()
    o.visible_camera = False
    strengths.append((group, d, power))


for side in (1, -1):
    for z in G.SCONCE_Z:
        y, x = G.sconceY(z), side * (G.HALF - 0.162 - 0.11)
        lamp('H', 'AREA', (x, y + 0.262, z), (x, y + 2, z), 17.0, (1.0, 0.60, 0.28), shape='DISK', size=0.20, spread=rad(150))
        lamp('H', 'AREA', (x, y - 0.235, z), (x, y - 2, z), 4.2, (1.0, 0.58, 0.26), shape='DISK', size=0.12, spread=rad(140))
    # feet of the reeded turns beside the stage
    lamp('H', 'AREA', (side * 8.18, 0.96, -9.43), (side * 8.22, 6.0, -9.86), 13.0, (1.0, 0.58, 0.26), shape='RECTANGLE', size=0.9, size_y=0.06, spread=rad(64))
    # up the folds of the two curtains, from the wings
    lamp('T', 'AREA', (side * 6.25, 1.0, -10.45), (side * 6.45, 5.2, -11.15), 46.0, (1.0, 0.56, 0.27), shape='RECTANGLE', size=0.9, size_y=0.10, spread=rad(92))
# the footlights: each one throws its own pool up the velvet
for x in G.FOOT_X:
    lamp('T', 'AREA', (x, 0.985, -9.60), (x * 0.985, 1.62, -11.46), 2.1, (1.0, 0.58, 0.28), shape='DISK', size=0.06, spread=rad(38))
    lamp('T', 'AREA', (x, 0.985, -9.60), (x, 4.4, -11.6), 1.2, (1.0, 0.58, 0.28), shape='DISK', size=0.07, spread=rad(150))
# a line of light under the lip of the stage, down its walnut front
lamp('T', 'AREA', (0, 0.835, -9.335), (0, 0.0, -9.40), 15.0, (1.0, 0.55, 0.25), shape='RECTANGLE', size=17.4, size_y=0.02, spread=rad(120))
# and a soft wash on the swags
lamp('T', 'AREA', (0, 8.15, -10.42), (0, 8.2, -11.4), 34.0, (1.0, 0.60, 0.32), shape='RECTANGLE', size=11.5, size_y=0.06, spread=rad(120))
for z in G.POSTERS_Z:
    y = G.posterY(z) + 2.25 / 2 + 0.262
    lamp('P', 'AREA', (G.HALF - 0.275, y, z), (G.HALF - 0.02, y - 1.15, z), 15.0, (1.0, 0.74, 0.47), shape='RECTANGLE', size=0.84, size_y=0.03, spread=rad(130))
for k in range(len(G.PILASTERS) - 1):
    z = (G.PILASTERS[k] + G.PILASTERS[k + 1]) / 2
    for x in (-6.55, -2.6, 2.6, 6.55):
        y = 9.78 if abs(x) > 5 else 10.10
        lamp('F', 'SPOT', (x, y, z), (x, 0, z), 520.0, (1.0, 0.76, 0.50), spot_size=rad(96), spot_blend=1.0, shadow_soft_size=0.08)

# the screen
m = bpy.data.materials.new('Screen')
m.use_nodes = True
nt = m.node_tree
nt.nodes.clear()
out = nt.nodes.new('ShaderNodeOutputMaterial')
e = nt.nodes.new('ShaderNodeEmission')
if A.film and not baking:
    tc = nt.nodes.new('ShaderNodeUVMap')
    im = nt.nodes.new('ShaderNodeTexImage')
    im.image = bpy.data.images.load(A.film)
    nt.links.new(tc.outputs[0], im.inputs[0])
    nt.links.new(im.outputs[0], e.inputs[0])
strengths.append(('S', e.inputs[1], 2.6))
nt.links.new(e.outputs[0], out.inputs[0])
me = bpy.data.meshes.new('Screen')
w, h = G.SCR_W / 2, G.SCR_H / 2
me.from_pydata([B((sx * w, G.SCR_Y + sy * h, G.SCR_Z)) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))], [], [(0, 1, 2, 3)])
l = me.uv_layers.new(name='UVMap')
l.data.foreach_set('uv', [0, 0, 1, 0, 1, 1, 0, 1])
me.materials.append(m)
scene.collection.objects.link(bpy.data.objects.new('Screen', me))


def set_mix(w):
    for g, s, k in strengths:
        v = k * w.get(g, 0.0)
        if isinstance(s, bpy.types.Light):
            s.energy = v
        else:
            s.default_value = v


# ------------------------------------------------------------------ render settings
wd = bpy.data.worlds.new('Void')
scene.world = wd
wd.use_nodes = True
wd.node_tree.nodes['Background'].inputs[1].default_value = 0.0
prefs = bpy.context.preferences.addons['cycles'].preferences
prefs.compute_device_type = 'HIP'
prefs.get_devices()
for d in prefs.devices:
    d.use = d.type == 'HIP'
scene.render.engine = 'CYCLES'
cy = scene.cycles
cy.device = 'GPU'
cy.samples = A.spp
cy.max_bounces = 8
cy.diffuse_bounces = 6
cy.glossy_bounces = 3
cy.caustics_reflective = cy.caustics_refractive = False
cy.sample_clamp_indirect = 8
cy.use_light_tree = True

VIEWS = dict(
    hero=((0, 3.15, 3.2), (0, 4.3, -11.82)), reveal=((0, 4.6, -3.0), (0, 4.9, -11.82)), wall=((3.6, 3.5, -0.9), (8.9, 3.55, -5.5)),
    poster=((4.3, 3.62, -2.34), (8.9, 3.62, -3.4)), about=((0.1, 7.1, 12.1), (-6.3, 4.4, -11.82)), craft=((2.75, 2.68, -9.4), (-1.3, 2.45, 6.0)),
    credits=((0, 3.03, 1.2), (0, 4.85, -11.82)), contact=((0.4, 3.45, 6.6), (-0.9, 4.25, -11.82)),
    seat=((-0.2, 2.35, 1.2), (-2.6, 1.55, -2.4)), curtain=((2.4, 2.9, -5.4), (6.6, 3.4, -10.8)), sconce=((6.6, 4.9, 1.0), (8.9, 4.4, -0.8)),
    front=((2.6, 2.2, -9.0), (4.6, 0.9, -5.2)),
    valance=((1.6, 6.0, -5.6), (0.7, 7.75, -10.8)),
)

if A.sides:
    for m in mats.values():
        nt = m.node_tree
        nt.nodes.clear()
        o, e, g, x = (nt.nodes.new(k) for k in ('ShaderNodeOutputMaterial', 'ShaderNodeEmission', 'ShaderNodeNewGeometry', 'ShaderNodeMix'))
        x.data_type = 'RGBA'
        dot = nt.nodes.new('ShaderNodeVectorMath')
        dot.operation = 'DOT_PRODUCT'
        nt.links.new(g.outputs['Normal'], dot.inputs[0])
        nt.links.new(g.outputs['Incoming'], dot.inputs[1])
        nt.links.new(g.outputs['Backfacing'], x.inputs[0])
        nt.links.new(dot.outputs['Value'], x.inputs[6])
        x.inputs[7].default_value = (1, 0, 1, 1)
        nt.links.new(x.outputs[2], e.inputs[0])
        nt.links.new(e.outputs[0], o.inputs[0])
if A.views:
    cy.use_denoising = True
    cy.denoiser = 'OPENIMAGEDENOISE'
    cy.denoising_use_gpu = True
    cy.use_adaptive_sampling = True
    cy.adaptive_threshold = 0.02
    set_mix(mixw)
    cd = bpy.data.cameras.new('Cam')
    cam = bpy.data.objects.new('Cam', cd)
    scene.collection.objects.link(cam)
    scene.camera = cam
    cd.sensor_fit = 'VERTICAL'
    cd.angle = rad(42)
    cd.clip_start = 0.02
    scene.render.resolution_x, scene.render.resolution_y = int(1920 * A.res), int(1080 * A.res)
    scene.render.resolution_percentage = 100
    scene.view_settings.view_transform = 'AgX'
    scene.view_settings.look = 'AgX - Medium High Contrast'
    scene.view_settings.exposure = 0.9
    for v in A.views.split(','):
        p, q = (B(c) for c in VIEWS[v])
        cam.location = p
        cam.rotation_euler = (q - p).to_track_quat('-Z', 'Y').to_euler()
        scene.render.filepath = os.path.join(A.out, 'view_%s.png' % v)
        t = time.time()
        bpy.ops.render.render(write_still=True)
        print('VIEW', v, '%.1fs' % (time.time() - t), flush=True)

if A.bake:
    cy.use_adaptive_sampling = False
    cy.use_denoising = False
    scene.render.bake.margin = 8
    scene.render.bake.margin_type = 'EXTEND'
    for what, ob in (('room', room), ('seats', seats)):
        if what not in A.what.split(','):
            continue
        size = A.size if what == 'room' else A.seats
        img = bpy.data.images.new('bake_' + what, size, size, float_buffer=True, alpha=False)
        img.colorspace_settings.name = 'Non-Color'
        for s in ob.material_slots:
            nt = s.material.node_tree
            n = nt.nodes.get('BakeTarget') or nt.nodes.new('ShaderNodeTexImage')
            n.name = 'BakeTarget'
            n.image = img
            nt.nodes.active = n
        ob.data.uv_layers.active = ob.data.uv_layers['lm']
        for o in scene.objects:
            o.select_set(o is ob)
        bpy.context.view_layer.objects.active = ob
        for g in A.bake.split(','):
            if what == 'seats' and g == 'T':
                continue
            set_mix({k: 1.0 for k in (g + ('T' if what == 'seats' and g == 'H' else ''))})
            t = time.time()
            bpy.ops.object.bake(type='DIFFUSE', pass_filter={'DIRECT', 'INDIRECT'}, margin=8, use_clear=True, uv_layer='lm')
            px = np.empty(size * size * 4, 'f4')
            img.pixels.foreach_get(px)
            np.save(os.path.join(A.out, 'lm_%s_%s.npy' % (what, g)), px.reshape(size, size, 4)[..., :3].astype('f2'))
            print('BAKED', what, g, '%.1fs max %.2f mean %.4f' % (time.time() - t, px.max(), px.reshape(-1, 4)[:, :3].mean()), flush=True)

# ------------------------------------------------------------------ what polished things reflect
if A.pano:
    cy.use_denoising = True
    cy.denoiser = 'OPENIMAGEDENOISE'
    cy.denoising_use_gpu = True
    cd = bpy.data.cameras.new('Pano')
    cam = bpy.data.objects.new('Pano', cd)
    scene.collection.objects.link(cam)
    scene.camera = cam
    cd.type = 'PANO'
    cd.panorama_type = 'EQUIRECTANGULAR'
    cam.location = B((0, 4.4, 0.0))
    cam.rotation_euler = (rad(90), 0, 0)                 # centre of the picture looks at the screen
    scene.render.resolution_x, scene.render.resolution_y = 1024, 512
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'OPEN_EXR'
    scene.render.image_settings.color_depth = '16'
    for g in A.pano.split(','):
        set_mix({k: 1.0 for k in g})
        p = os.path.join(A.out, 'pano_%s.exr' % g)
        scene.render.filepath = p
        bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(p)
        px = np.empty(1024 * 512 * 4, 'f4')
        im.pixels.foreach_get(px)
        np.save(os.path.join(A.out, 'pano_%s.npy' % g), px.reshape(512, 1024, 4)[..., :3].astype('f2'))
        print('PANO', g, 'max %.1f mean %.4f' % (px.max(), px.reshape(-1, 4)[:, :3].mean()), flush=True)
