"""Plyo athlete: a sleek, adult training mannequin, modelled in code.

The body is built from lofted anatomical forms (tapered limbs with calf,
quad and deltoid shape, an elliptical torso, glutes, chest and traps),
fused into one surface with a voxel remesh, smoothed, decimated for the web,
then skinned to the rig with automatic weights. Kit (fitted tee, shorts,
socks), cropped hair and trainers are painted on by body region so the
silhouette stays one continuous form.
"""
from math import pi, sin, cos, sqrt, radians
import bmesh
from mathutils import Vector, Matrix
from rig import J, A_REST

# ----------------------------------------------------------------------------
# Palette (linear-ish sRGB). Matches the site: near-black UI, lime accent.
# ----------------------------------------------------------------------------
PALETTE = {
    'skin':  (0.72, 0.52, 0.40),   # warm, neutral mid skin tone
    'top':   (0.09, 0.095, 0.10),
    'short': (0.15, 0.16, 0.17),
    'hair':  (0.11, 0.075, 0.05),
    'sock':  (0.92, 0.92, 0.90),
    'shoe':  (0.78, 1.00, 0.24),   # #c8ff3d
    'sole':  (0.95, 0.95, 0.93),
}


def _srgb_to_lin(c):
    return tuple(((x + 0.055) / 1.055) ** 2.4 if x > 0.04045 else x / 12.92 for x in c)


def make_material(bpy, name, rgb, rough, sheen=0.0, coat=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes.get('Principled BSDF')
    bsdf.inputs['Base Color'].default_value = (*_srgb_to_lin(rgb), 1)
    bsdf.inputs['Roughness'].default_value = rough
    if 'Sheen Weight' in bsdf.inputs:
        bsdf.inputs['Sheen Weight'].default_value = sheen
    if 'Coat Weight' in bsdf.inputs:
        bsdf.inputs['Coat Weight'].default_value = coat
    if name == 'skin' and 'Subsurface Weight' in bsdf.inputs:
        bsdf.inputs['Subsurface Weight'].default_value = 0.12
        bsdf.inputs['Subsurface Radius'].default_value = (0.9, 0.35, 0.2)
        bsdf.inputs['Subsurface Scale'].default_value = 0.01
    return m


# ----------------------------------------------------------------------------
# Lofting
# ----------------------------------------------------------------------------
def _interp(profile, s):
    """Catmull-Rom through [(s, a, b, ...)] rows: smooth, no flat spots or ridges."""
    n = len(profile)
    i = 0
    while i < n - 2 and s > profile[i + 1][0]:
        i += 1
    p0, p1, p2, p3 = profile[max(0, i - 1)], profile[i], profile[i + 1], profile[min(n - 1, i + 2)]
    k = min(1.0, max(0.0, (s - p1[0]) / (p2[0] - p1[0])))
    k2, k3 = k * k, k * k * k
    out = []
    for j in range(1, len(p1)):
        a, b, c, d = p0[j], p1[j], p2[j], p3[j]
        v = 0.5 * (2 * b + (-a + c) * k + (2 * a - 5 * b + 4 * c - d) * k2 + (-a + 3 * b - 3 * c + d) * k3)
        lo, hi = min(b, c), max(b, c)
        out.append(min(hi + 0.25 * (hi - lo), max(lo - 0.25 * (hi - lo), v)))
    return out


def loft(bm, a, b, profile, side=Vector((1, 0, 0)), rings=28, seg=28, caps=True):
    """Tube from a to b. profile rows: (s, r_side, r_front, off_side, off_front).
    r_side runs along `side`; r_front along the axis x side vector."""
    a, b = Vector(a), Vector(b)
    profile = [tuple(r) + (0.0,) * (5 - len(r)) for r in profile]
    axis = (b - a)
    L = axis.length
    ax = axis.normalized()
    u = (side - ax * side.dot(ax)).normalized()
    v = ax.cross(u)
    if v.dot(Vector((0, -1, 0))) < -0.1:          # positive off_front always means forward (-Y)
        v = -v
    rows = []

    def ring(center, ru, rv):
        return [bm.verts.new(center + u * (ru * cos(t)) + v * (rv * sin(t)))
                for t in [2 * pi * i / seg for i in range(seg)]]

    def sample(s):
        vals = _interp(profile, s) + [0.0] * 4
        return vals[0], vals[1], vals[2], vals[3]

    # dome at the start
    ru, rv, ou, ov = sample(0)
    if caps:
        for k in range(5, 0, -1):
            ang = (pi / 2) * k / 6
            c = a + u * ou + v * ov - ax * (min(ru, rv) * sin(ang))
            rows.append(ring(c, ru * cos(ang), rv * cos(ang)))
    for i in range(rings + 1):
        s = i / rings
        ru, rv, ou, ov = sample(s)
        rows.append(ring(a + ax * (s * L) + u * ou + v * ov, ru, rv))
    ru, rv, ou, ov = sample(1)
    if caps:
        for k in range(1, 6):
            ang = (pi / 2) * k / 6
            c = b + u * ou + v * ov + ax * (min(ru, rv) * sin(ang))
            rows.append(ring(c, ru * cos(ang), rv * cos(ang)))
    for r0, r1 in zip(rows, rows[1:]):
        for i in range(seg):
            bm.faces.new((r0[i], r0[(i + 1) % seg], r1[(i + 1) % seg], r1[i]))
    # close the poles
    for rr, flip in ((rows[0], True), (rows[-1], False)):
        c = sum((x.co for x in rr), Vector()) / len(rr)
        pv = bm.verts.new(c)
        for i in range(seg):
            f = (rr[i], rr[(i + 1) % seg], pv)
            bm.faces.new(f[::-1] if flip else f)


def ellipsoid(bm, center, radii, rot=Matrix.Identity(3), seg=24, rings=16):
    m = rot.to_4x4()
    m.translation = Vector(center)
    res = bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=rings, radius=1.0)
    for vert in res['verts']:
        vert.co = m @ Vector((vert.co.x * radii[0], vert.co.y * radii[1], vert.co.z * radii[2]))


# ----------------------------------------------------------------------------
# Body forms
# ----------------------------------------------------------------------------
def body_bmesh():
    bm = bmesh.new()
    X = Vector((1, 0, 0))

    # Torso: elliptical sections stacked up the spine. (z, half-width, half-depth, y-offset)
    torso = [
        (0.885, 0.040, 0.040, 0.004),
        (0.905, 0.128, 0.090, 0.006),
        (0.945, 0.144, 0.104, 0.008),   # hips
        (1.000, 0.142, 0.098, 0.002),
        (1.070, 0.140, 0.094, -0.004),  # waist (athletic, not pinched)
        (1.140, 0.148, 0.098, -0.008),
        (1.220, 0.162, 0.108, -0.014),
        (1.300, 0.178, 0.118, -0.020),  # chest
        (1.370, 0.186, 0.116, -0.016),
        (1.430, 0.176, 0.100, -0.004),  # top of chest / lats
        (1.475, 0.128, 0.080, 0.006),
        (1.505, 0.066, 0.060, 0.012),
    ]
    z0, z1 = torso[0][0], torso[-1][0]
    prof = [((z - z0) / (z1 - z0), w, d, 0.0, -yo) for z, w, d, yo in torso]
    loft(bm, (0, 0, z0), (0, 0, z1), prof, side=X, rings=40, seg=36)

    # Glutes, chest, traps, lats: soft ellipsoids that the remesh fuses in
    for s in (1, -1):
        ellipsoid(bm, (s * 0.064, 0.052, 0.910), (0.080, 0.066, 0.092))           # glute
        ellipsoid(bm, (s * 0.082, 0.020, 1.486), (0.084, 0.050, 0.040),
                  Matrix.Rotation(s * radians(-16), 3, 'Y'))                       # trapezius
        ellipsoid(bm, (s * 0.112, 0.040, 1.30), (0.060, 0.070, 0.120))            # lats
        ellipsoid(bm, (s * 0.196, 0.006, 1.418), (0.050, 0.054, 0.066),
                  Matrix.Rotation(s * radians(40), 3, 'Y'))                        # deltoid

    # Neck and head (adult proportions: small head, defined jaw)
    loft(bm, (0, 0.014, 1.46), (0, 0.006, 1.62), [(0, 0.066, 0.064), (0.5, 0.058, 0.058), (1, 0.054, 0.056)], side=X, seg=24)
    ellipsoid(bm, (0, 0.006, 1.688), (0.077, 0.097, 0.110))                        # cranium
    ellipsoid(bm, (0, -0.022, 1.622), (0.060, 0.064, 0.054))                       # jaw
    ellipsoid(bm, (0, -0.046, 1.590), (0.030, 0.026, 0.022))                       # chin
    ellipsoid(bm, (0, -0.090, 1.662), (0.010, 0.014, 0.022),
              Matrix.Rotation(radians(-14), 3, 'X'))                               # nose
    for s in (1, -1):
        ellipsoid(bm, (s * 0.075, 0.012, 1.666), (0.010, 0.018, 0.026))           # ears

    for side, s in (('L', 1), ('R', -1)):
        hj, kn, an = J[f'hipj.{side}'], J[f'knee.{side}'], J[f'ankle.{side}']
        sideX = Vector((s, 0, 0))
        # Thigh: quad sweep in front, hamstrings behind, tapering to the knee
        loft(bm, hj + Vector((s * 0.008, 0, 0.04)), kn, [
            (0.00, 0.084, 0.088, 0.000, 0.000),
            (0.25, 0.084, 0.086, 0.004, 0.004),
            (0.55, 0.076, 0.078, 0.002, 0.006),
            (0.82, 0.060, 0.062, -0.002, 0.006),    # vastus medialis teardrop
            (1.00, 0.050, 0.052, 0.000, 0.004),
        ], side=sideX, seg=28)
        # Shin: calf belly behind (+Y), tapering to a slim ankle
        loft(bm, kn, an + Vector((0, 0, -0.03)), [
            (0.00, 0.050, 0.052, 0.000, 0.000),
            (0.22, 0.054, 0.060, 0.004, -0.012),
            (0.45, 0.050, 0.054, 0.002, -0.010),
            (0.80, 0.034, 0.036, 0.000, -0.002),
            (1.00, 0.030, 0.034, 0.000, -0.004),
        ], side=sideX, seg=28)

        sh, el, wr, he = (J[f'{k}.{side}'] for k in ('shoulder', 'elbow', 'wrist', 'hand_end'))
        armside = Vector((0, -1, 0))                 # ellipse wide front-to-back
        loft(bm, sh + (sh - el).normalized() * 0.02, el, [
            (0.00, 0.060, 0.060), (0.30, 0.056, 0.058, 0.0, 0.004),   # biceps/triceps
            (0.75, 0.045, 0.046), (1.00, 0.039, 0.040)], side=armside, seg=24)
        loft(bm, el, wr, [
            (0.00, 0.040, 0.042), (0.22, 0.045, 0.043),
            (0.85, 0.028, 0.024), (1.00, 0.026, 0.022)], side=armside, seg=24)
        # Hand: a relaxed mitten with a thumb
        d = (he - wr).normalized()
        rot = Matrix((Vector((0, 1, 0)).cross(d).normalized(), Vector((0, 1, 0)), d)).transposed()
        ellipsoid(bm, wr + d * 0.072, (0.020, 0.046, 0.082), rot)
        ellipsoid(bm, wr + d * 0.045 + Vector((0, -0.03, 0)), (0.016, 0.016, 0.040),
                  rot @ Matrix.Rotation(radians(-25), 3, 'Y'))
    return bm


def shoe_bmesh(side):
    """A low-profile trainer around the foot bones, in rest pose."""
    s = 1 if side == 'L' else -1
    bm = bmesh.new()
    an, ball, toe = J[f'ankle.{side}'], J[f'ball.{side}'], J[f'toe.{side}']
    fwd = (toe - an)
    fwd.z = 0
    fwd.normalize()
    heel = Vector((an.x, an.y + 0.075, 0.0))
    tip = Vector((toe.x + s * 0.002, toe.y - 0.03, 0.0))
    up = Vector((0, 0, 1))
    lat = fwd.cross(up) * -s                          # outward
    rows = []
    N, seg = 30, 28
    # (t along heel->tip, half-width, top height, bottom, lateral offset)
    prof = [(0.00, 0.034, 0.085, 0.004, 0.0), (0.12, 0.040, 0.110, 0.0, 0.0), (0.35, 0.040, 0.100, 0.0, 0.002),
            (0.62, 0.046, 0.070, 0.0, 0.006), (0.80, 0.045, 0.052, 0.0, 0.004), (1.00, 0.020, 0.032, 0.006, 0.0)]
    L = (tip - heel).length
    axis = (tip - heel).normalized()
    for i in range(N + 1):
        t = i / N
        hw, top, bot, lo = _interp(prof, t)
        c = heel + axis * (t * L) + lat * lo
        ring = []
        for k in range(seg):
            ang = 2 * pi * k / seg
            x, y = cos(ang), sin(ang)
            # squarish lower half (sole), rounded upper
            zt = bot + (top - bot) * (0.5 + 0.5 * y) if y > 0 else bot + (top - bot) * 0.5 * (1 + y) ** 3 * 0.25
            ring.append(bm.verts.new(c + lat * (hw * x * (1.0 if y > -0.2 else 1.04)) + up * zt))
        rows.append(ring)
    for r0, r1 in zip(rows, rows[1:]):
        for k in range(seg):
            bm.faces.new((r0[k], r0[(k + 1) % seg], r1[(k + 1) % seg], r1[k]))
    for rr, flip in ((rows[0], True), (rows[-1], False)):
        c = sum((v.co for v in rr), Vector()) / len(rr)
        pv = bm.verts.new(c)
        for k in range(seg):
            f = (rr[k], rr[(k + 1) % seg], pv)
            bm.faces.new(f[::-1] if flip else f)
    return bm


# ----------------------------------------------------------------------------
# Assembly
# ----------------------------------------------------------------------------
def _bake(bpy, obj):
    """Apply all modifiers by evaluating the object."""
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(obj.evaluated_get(dg))
    old = obj.data
    obj.modifiers.clear()
    obj.data = me
    bpy.data.meshes.remove(old)


def _obj_from_bm(bpy, name, bm):
    me = bpy.data.meshes.new(name)
    bm.normal_update()
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def build(bpy, rig, voxel=0.0048, target_faces=26000):
    mats = {k: make_material(bpy, k, PALETTE[k],
                             rough={'skin': 0.62, 'top': 0.88, 'short': 0.84, 'hair': 0.95,
                                    'sock': 0.85, 'shoe': 0.42, 'sole': 0.8}[k],
                             sheen=0.0,
                             coat={'shoe': 0.3}.get(k, 0.0))
            for k in PALETTE}

    body = _obj_from_bm(bpy, 'PlyoAthlete', body_bmesh())
    r = body.modifiers.new('fuse', 'REMESH')
    r.mode, r.voxel_size, r.adaptivity = 'VOXEL', voxel, 0.0
    sm = body.modifiers.new('soften', 'SMOOTH')
    sm.factor, sm.iterations = 0.6, 10
    _bake(bpy, body)
    dec = body.modifiers.new('web', 'DECIMATE')
    dec.ratio = min(1.0, target_faces / max(1, 2 * len(body.data.polygons)))
    _bake(bpy, body)
    for p in body.data.polygons:
        p.use_smooth = True

    shoes = []
    for side in 'LR':
        sh = _obj_from_bm(bpy, f'Shoe.{side}', shoe_bmesh(side))
        sub = sh.modifiers.new('sub', 'SUBSURF')
        sub.levels = 1
        _bake(bpy, sh)
        for p in sh.data.polygons:
            p.use_smooth = True
        shoes.append(sh)

    _paint_kit(bpy, body, mats)

    # Skin to the rig with heat-map weights
    bpy.ops.object.select_all(action='DESELECT')
    body.select_set(True)
    rig.select_set(True)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.parent_set(type='ARMATURE_AUTO')
    _smooth_weights(body)

    # Shoes: rigid on foot/toe with a soft blend across the ball of the foot
    for sh, side in zip(shoes, 'LR'):
        ball_y = J[f'ball.{side}'].y
        gf, gt = sh.vertex_groups.new(name=f'foot.{side}'), sh.vertex_groups.new(name=f'toe.{side}')
        for v in sh.data.vertices:
            k = min(1.0, max(0.0, (ball_y + 0.015 - v.co.y) / 0.04))   # 0 behind the ball, 1 in front
            gf.add([v.index], 1.0 - k, 'REPLACE')
            gt.add([v.index], k, 'REPLACE')
        sh.parent = rig
        mod = sh.modifiers.new('rig', 'ARMATURE')
        mod.object = rig

    for sh in shoes:
        sh.data.materials.append(mats['shoe'])
        sh.data.materials.append(mats['sole'])
        for p in sh.data.polygons:
            p.material_index = 1 if p.center.z < 0.018 else 0
    return body, shoes, mats


def _smooth_weights(body, iters=6):
    """Laplacian-smooth skin weights around shoulders, hips and knees, then keep the
    4 strongest influences (what WebGL skinning uses) and renormalise."""
    me = body.data
    nb = [[] for _ in me.vertices]
    for e in me.edges:
        a, b = e.vertices
        nb[a].append(b)
        nb[b].append(a)

    def region(co):
        x, y, z = abs(co.x), co.y, co.z
        sh = (co - Vector((x if co.x >= 0 else -x, 0, 1.44))).length if False else \
            (Vector((x, y, z)) - Vector((0.19, 0.0, 1.43))).length
        if sh < 0.16:
            return 1.0
        if 0.80 < z < 1.02 and x < 0.20:
            return 0.6
        if 0.42 < z < 0.58:
            return 0.4
        return 0.0
    w = [{g.group: g.weight for g in v.groups} for v in me.vertices]
    amt = [region(v.co) for v in me.vertices]
    for _ in range(iters):
        nw = []
        for i, wi in enumerate(w):
            if amt[i] == 0 or not nb[i]:
                nw.append(wi)
                continue
            acc = {}
            for j in nb[i]:
                for g, val in w[j].items():
                    acc[g] = acc.get(g, 0.0) + val / len(nb[i])
            mix = {}
            for g in set(wi) | set(acc):
                mix[g] = wi.get(g, 0.0) * (1 - 0.5 * amt[i]) + acc.get(g, 0.0) * 0.5 * amt[i]
            nw.append(mix)
        w = nw
    for v, wi in zip(me.vertices, w):
        top = sorted(wi.items(), key=lambda kv: -kv[1])[:4]
        tot = sum(val for _, val in top) or 1.0
        for g in list(v.groups):
            body.vertex_groups[g.group].remove([v.index])
        for g, val in top:
            if val > 1e-4:
                body.vertex_groups[g].add([v.index], val / tot, 'REPLACE')


def _seams():
    """Seam planes in rest pose: (name, point, normal, region test on a face centre)."""
    out = []
    for side, sg in (('L', 1), ('R', -1)):
        hj, kn = J[f'hipj.{side}'], J[f'knee.{side}']
        td = (kn - hj).normalized()
        out.append((f'hem.{side}', hj + td * 0.17, td,
                    lambda c, sg=sg: c.x * sg > 0.01 and 0.45 < c.z < 0.85))
        sh, el = J[f'shoulder.{side}'], J[f'elbow.{side}']
        ad = (el - sh).normalized()
        out.append((f'sleeve.{side}', sh + ad * 0.105, ad,
                    lambda c, sh=sh, ad=ad: ((c - sh) - ad * (c - sh).dot(ad)).length < 0.085
                    and -0.05 < (c - sh).dot(ad) < 0.3))
    out.append(('sock', Vector((0, 0, 0.165)), Vector((0, 0, 1)), lambda c: c.z < 0.3))
    out.append(('waist', Vector((0, 0, 1.015)), Vector((0, 0, 1)),
                lambda c: 0.9 < c.z < 1.12 and abs(c.x) < 0.23))
    out.append(('neck', Vector((0, 0, 1.488)), Vector((0, -0.38, 1)).normalized(),
                lambda c: 1.40 < c.z < 1.58 and abs(c.x) < 0.11))
    out.append(('hair', Vector((0, 0, 1.700)), Vector((0, 0.70, 1)).normalized(),
                lambda c: c.z > 1.56 and (c - Vector((0, 0.006, 1.69))).length < 0.16))
    return out


def _paint_kit(bpy, body, mats):
    """Cut clean seams, then assign kit materials by which side of each seam a face is on."""
    names = ['skin', 'top', 'short', 'hair', 'sock']
    for n in names:
        body.data.materials.append(mats[n])
    idx = {n: i for i, n in enumerate(names)}
    seams = _seams()
    bm = bmesh.new()
    bm.from_mesh(body.data)
    for _, co, no, test in seams:
        faces = [f for f in bm.faces if test(f.calc_center_median())]
        verts = list({v for f in faces for v in f.verts})
        edges = list({e for f in faces for e in f.edges})
        bmesh.ops.bisect_plane(bm, geom=faces + verts + edges, plane_co=co, plane_no=no, dist=1e-5)
    bm.faces.ensure_lookup_table()

    def above(name, c):
        for n, co, no, test in seams:
            if n == name:
                return test(c), (c - co).dot(no)
        raise KeyError(name)

    for f in bm.faces:
        c = f.calc_center_median()
        side = 'L' if c.x >= 0 else 'R'
        m = 'skin'
        in_sl, d_sl = above(f'sleeve.{side}', c)
        in_hem, d_hem = above(f'hem.{side}', c)
        _, d_waist = above('waist', c)
        in_neck, d_neck = above('neck', c)
        in_hair, d_hair = above('hair', c)
        sh = J[f'shoulder.{side}']
        ad = (J[f'elbow.{side}'] - sh).normalized()
        on_arm = (c - sh).dot(ad) > -0.005 and ((c - sh) - ad * (c - sh).dot(ad)).length < 0.085 and c.z < 1.47
        if 0.6 < c.z < 1.56 and abs(c.x) < 0.30:
            if on_arm:
                m = 'top' if d_sl < 0 else 'skin'
            elif d_waist > 0 and (not in_neck or d_neck < 0) and c.z < 1.53:
                m = 'top'
            elif d_waist <= 0 and c.z > 0.5 and (not in_hem or d_hem < 0) and abs(c.x) < 0.25:
                m = 'short'
        if 0.06 < c.z < 0.3 and c.z < 0.165:
            m = 'sock'
        if in_hair and d_hair > 0:
            m = 'hair'
        f.material_index = idx[m]
        f.smooth = True
    # Give the cropped hair a little volume so it reads as hair, not a cap
    bm.normal_update()
    hair = idx['hair']
    hv = {v for f in bm.faces if f.material_index == hair for v in f.verts}
    for v in hv:
        edge = any(f.material_index != hair for f in v.link_faces)
        top = max(0.0, min(1.0, (v.co.z - 1.66) / 0.10))
        v.co += v.normal * ((0.002 if edge else 0.0045) + 0.003 * top)
    bm.to_mesh(body.data)
    bm.free()
