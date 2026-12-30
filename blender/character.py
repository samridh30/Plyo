"""Plyo athlete: a sleek, adult training mannequin, modelled in code.

The body is built from lofted anatomical forms (tapered limbs with calf,
quad and deltoid shape, an elliptical torso, glutes, chest and traps),
fused into one surface with a voxel remesh, smoothed, decimated for the web,
then skinned to the rig with automatic weights. Kit (training tank, athletic
shorts with a lime hem, socks), cropped hair and trainers are painted on by body
region so the silhouette stays one continuous form; the fabric stands a few
millimetres off the skin so hems read as edges. A small lime Plyo mark sits on
the chest, projected onto the surface and skinned exactly like the cloth under it.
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
    'trim':  (0.78, 1.00, 0.24),   # lime hem on the shorts
    'logo':  (0.78, 1.00, 0.24),   # chest wordmark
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
        ellipsoid(bm, (s * 0.112, 0.030, 1.30), (0.056, 0.060, 0.115))            # lats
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
                             rough={'skin': 0.62, 'top': 0.88, 'short': 0.80, 'hair': 0.95,
                                    'sock': 0.85, 'shoe': 0.42, 'sole': 0.8, 'trim': 0.7, 'logo': 0.55}[k],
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
    _add_cuffs(bpy, body)
    _add_logo(bpy, body, mats['logo'])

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


HEM, TRIM = 0.135, 0.012        # shorts length down the thigh, lime hem band height
CUFF, FLARE = 0.032, 0.010      # height of the loose hem cuff, and how far it stands off at the hem


def _seams():
    """Seam planes in rest pose: (name, point, normal, region test on a face centre)."""
    out = []
    for side, sg in (('L', 1), ('R', -1)):
        hj, kn = J[f'hipj.{side}'], J[f'knee.{side}']
        td = (kn - hj).normalized()
        thigh = lambda c, sg=sg: c.x * sg > 0.01 and 0.45 < c.z < 0.85
        out.append((f'hem.{side}', hj + td * HEM, td, thigh))
        out.append((f'trim.{side}', hj + td * (HEM - TRIM), td, thigh))
        # tank armhole: near-vertical cut from the strap down to just below the armpit
        an = Vector((sg * 0.985, 0, 0.17)).normalized()
        out.append((f'armhole.{side}', Vector((sg * 0.145, 0, 1.50)), an,
                    lambda c, sg=sg: c.z > 1.18 and c.x * sg > 0.09))
        # V/scoop neckline, low in front and high at the back, rising toward the straps
        nn = Vector((-sg * 0.65, -0.55, 1)).normalized()
        out.append((f'neck.{side}', Vector((0, 0, 1.478)), nn,
                    lambda c, sg=sg: 1.36 < c.z < 1.58 and -0.002 <= c.x * sg < 0.105 and c.y < 0.01))
        # back neckline: a shallow scoop just below the base of the neck
        bn = Vector((-sg * 0.4, 0, 1)).normalized()
        out.append((f'backneck.{side}', Vector((0, 0, 1.50)), bn,
                    lambda c, sg=sg: 1.40 < c.z < 1.62 and -0.002 <= c.x * sg < 0.12 and c.y >= 0.01))
    out.append(('sock', Vector((0, 0, 0.165)), Vector((0, 0, 1)), lambda c: c.z < 0.3))
    out.append(('waist', Vector((0, 0, 1.015)), Vector((0, 0, 1)),
                lambda c: 0.9 < c.z < 1.12 and abs(c.x) < 0.23))
    out.append(('hair', Vector((0, 0, 1.700)), Vector((0, 0.70, 1)).normalized(),
                lambda c: c.z > 1.56 and (c - Vector((0, 0.006, 1.69))).length < 0.16))
    return out


def _paint_kit(bpy, body, mats):
    """Cut clean seams, then assign kit materials by which side of each seam a face is on."""
    names = ['skin', 'top', 'short', 'hair', 'sock', 'trim']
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
    # the cuts leave slivers where two seams run close together; they shade as dark pinches
    bmesh.ops.dissolve_degenerate(bm, edges=list(bm.edges), dist=0.0012)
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
        in_hem, d_hem = above(f'hem.{side}', c)
        _, d_trim = above(f'trim.{side}', c)
        _, d_waist = above('waist', c)
        in_neck, d_neck = above(f'neck.{side}' if c.y < 0.01 else f'backneck.{side}', c)
        in_arm, d_arm = above(f'armhole.{side}', c)
        in_hair, d_hair = above('hair', c)
        sh = J[f'shoulder.{side}']
        ad = (J[f'elbow.{side}'] - sh).normalized()
        along = (c - sh).dot(ad)
        on_arm = along > 0.02 and ((c - sh) - ad * along).length < 0.085 and c.z < 1.47
        if on_arm and along < 0.12 and in_arm and d_arm < 0:
            on_arm = False          # near the armpit the armhole seam decides, so the edge stays clean
        if 0.6 < c.z < 1.56 and abs(c.x) < 0.30 and not on_arm:
            if d_waist > 0 and (not in_neck or d_neck < 0) and (not in_arm or d_arm < 0) and c.z < 1.58:
                m = 'top'
            elif d_waist <= 0 and c.z > 0.5 and (not in_hem or d_hem < 0) and abs(c.x) < 0.25:
                m = 'trim' if in_hem and d_trim > 0 else 'short'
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
    # Fabric stands just off the skin (the shorts a little looser toward the hem),
    # so every hem and neckline reads as a real edge
    cloth = {idx['top']: .0025, idx['short']: .0035, idx['trim']: .0035}
    push = {}
    for f in bm.faces:
        if f.material_index in cloth:
            for v in f.verts:
                d = cloth[f.material_index]
                if f.material_index != idx['top']:
                    # the shorts' surface tapers back to the skin at the hem: the flared
                    # cuff (_add_cuffs) carries the edge, so no skin gets stretched
                    for n, co, no, test in seams:
                        if n == f"hem.{'L' if v.co.x >= 0 else 'R'}" and test(v.co):
                            d *= min(1.0, max(0.0, -(v.co - co).dot(no) / CUFF))
                push[v] = max(push.get(v, 0.0), d)
    # skin next to a hem ramps up to the fabric instead of being stretched into a crease
    field = {v: push.get(v, 0.0) for v in bm.verts}
    for _ in range(4):
        nxt = {}
        for v in bm.verts:
            nb = [e.other_vert(v) for e in v.link_edges]
            avg = sum(field[u] for u in nb) / len(nb) if nb else field[v]
            nxt[v] = max(push.get(v, 0.0), .5 * field[v] + .5 * avg)
        field = nxt
    for v, d in field.items():
        if d > 1e-5:
            v.co += v.normal * d
    bm.to_mesh(body.data)
    bm.free()


def _copy_weights(body, ob):
    """Give every vertex of `ob` the skin weights of the nearest body vertex."""
    from mathutils.kdtree import KDTree
    kd = KDTree(len(body.data.vertices))
    for v in body.data.vertices:
        kd.insert(v.co, v.index)
    kd.balance()
    names = {g.index: g.name for g in body.vertex_groups}
    for v in ob.data.vertices:
        _, j, _ = kd.find(v.co)
        for g in body.data.vertices[j].groups:
            vg = ob.vertex_groups.get(names[g.group]) or ob.vertex_groups.new(name=names[g.group])
            vg.add([v.index], g.weight, 'REPLACE')


def _join_into(bpy, body, ob):
    bpy.ops.object.select_all(action='DESELECT')
    ob.select_set(True)
    body.select_set(True)
    bpy.context.view_layer.objects.active = body
    bpy.ops.object.join()


def _add_cuffs(bpy, body, rings=7, seg=48):
    """Loose shorts: a thin fabric ring around the bottom of each leg of the shorts
    that flares out to stand ~1 cm off the thigh at the hem, with a real gap under
    it. Lofted by sampling the body surface around the thigh (so it is clean
    whatever the body's triangles are), it hugs the shorts at its top edge, flares
    less on the inner thigh so the legs never touch, and is skinned like the body."""
    from mathutils.bvhtree import BVHTree
    bvh = BVHTree.FromObject(body, bpy.context.evaluated_depsgraph_get(), deform=False)
    mats = [m.name for m in body.data.materials]
    bm = bmesh.new()
    for side, sg in (('L', 1), ('R', -1)):
        hj, kn = J[f'hipj.{side}'], J[f'knee.{side}']
        td = (kn - hj).normalized()
        u = (Vector((sg, 0, 0)) - td * td.x * sg).normalized()        # outward
        w = td.cross(u).normalized()
        grid = []
        for r in range(rings + 1):
            k = r / rings                                              # 0 at the hem, 1 at the top
            c = hj + td * (HEM - CUFF * k)
            row = []
            for i in range(seg):
                a = 2 * pi * i / seg
                d = u * cos(a) + w * sin(a)
                hit, nrm, _, _ = bvh.ray_cast(c, d, 0.2)
                if hit is None:
                    raise RuntimeError('cuff ray missed the thigh')
                flare = (1 - k) ** 2
                outer = 0.45 + 0.55 * max(0.0, cos(a))                 # cos(a) = 1 on the outside
                p = hit + nrm * (0.0015 + FLARE * outer * flare) + td * (0.004 * flare)
                row.append(bm.verts.new(p))
            grid.append(row)
        for r in range(rings):
            mat = mats.index('trim') if (r + 0.5) / rings * CUFF < TRIM else mats.index('short')
            for i in range(seg):
                f = bm.faces.new((grid[r][i], grid[r][(i + 1) % seg], grid[r + 1][(i + 1) % seg], grid[r + 1][i]))
                f.material_index = mat
                f.smooth = True
    bm.normal_update()
    for f in bm.faces:            # face outward
        c = f.calc_center_median()
        side = 'L' if c.x >= 0 else 'R'
        hj, kn = J[f'hipj.{side}'], J[f'knee.{side}']
        td = (kn - hj).normalized()
        radial = (c - hj) - td * (c - hj).dot(td)
        if f.normal.dot(radial) < 0:
            f.normal_flip()
    me = bpy.data.meshes.new('PlyoCuffs')
    bm.to_mesh(me)
    bm.free()
    cuffs = bpy.data.objects.new('PlyoCuffs', me)
    bpy.context.scene.collection.objects.link(cuffs)
    for m in body.data.materials:
        me.materials.append(m)
    _copy_weights(body, cuffs)
    _join_into(bpy, body, cuffs)


def _add_logo(bpy, body, mat, z=1.365, cap=0.017):
    """The site's zigzag mark and PLYO, small and centred on the chest. Built flat,
    projected onto the (rest-pose) body along the view direction, lifted 1.2 mm,
    and given the skin weights of the nearest body vertex so it moves as the cloth does."""
    from mathutils.bvhtree import BVHTree
    # wordmark from Blender's built-in font, slightly emboldened
    cu = bpy.data.curves.new('plyo_word', 'FONT')
    cu.body = 'PLYO'
    cu.size = cap / 0.72
    cu.space_character = 1.12
    cu.offset = 0.0006
    cu.align_x = 'LEFT'
    tob = bpy.data.objects.new('plyo_word', cu)
    bpy.context.scene.collection.objects.link(tob)
    dg = bpy.context.evaluated_depsgraph_get()
    tme = bpy.data.meshes.new_from_object(tob.evaluated_get(dg))
    bpy.data.objects.remove(tob)
    bpy.data.curves.remove(cu)
    bm = bmesh.new()
    bm.from_mesh(tme)
    bpy.data.meshes.remove(tme)
    xs = [v.co.x for v in bm.verts]
    word_w = max(xs) - min(xs)
    # the mark: the site's zigzag (M4 18 L10 6 L14 14 L20 4 on a 24 grid) as a ribbon
    mark_h = cap * 1.05
    sc = mark_h / 14.0
    pts = [Vector(((px - 4) * sc, (18 - py) * sc, 0)) for px, py in ((4, 18), (10, 6), (14, 14), (20, 4))]
    gap = cap * 0.45
    mark_w = 16 * sc
    for v in bm.verts:
        v.co.x += mark_w + gap
    w = cap * 0.16
    for a, b in zip(pts, pts[1:]):
        d = (b - a).normalized()
        n = Vector((-d.y, d.x, 0)) * (w / 2)
        a2, b2 = a - d * (w / 2), b + d * (w / 2)
        q = [bm.verts.new(p) for p in (a2 - n, b2 - n, b2 + n, a2 + n)]
        bm.faces.new(q)
    # centre it and stand it upright in front of the chest. Someone facing the
    # athlete looks along +Y, so their right is +X and the text keeps its x as is.
    xs = [v.co.x for v in bm.verts]
    ys = [v.co.y for v in bm.verts]
    cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    for v in bm.verts:
        v.co = Vector((v.co.x - cx, -0.5, z + (v.co.y - cy)))
    bmesh.ops.subdivide_edges(bm, edges=[e for e in bm.edges if e.calc_length() > 0.004], cuts=2, use_grid_fill=False)
    bvh = BVHTree.FromObject(body, bpy.context.evaluated_depsgraph_get(), deform=False)
    for v in bm.verts:
        hit, nrm, _, _ = bvh.ray_cast(v.co, Vector((0, 1, 0)))
        if hit is None:
            raise RuntimeError('logo missed the chest')
        v.co = hit - Vector((0, 0.0012, 0))
    bm.normal_update()
    for f in bm.faces:
        if f.normal.y > 0:
            f.normal_flip()
    me = bpy.data.meshes.new('PlyoLogo')
    bm.normal_update()
    bm.to_mesh(me)
    bm.free()
    logo = bpy.data.objects.new('PlyoLogo', me)
    bpy.context.scene.collection.objects.link(logo)
    me.materials.append(mat)
    for p in me.polygons:
        p.use_smooth = True
    _copy_weights(body, logo)
    _join_into(bpy, body, logo)     # one skinned mesh, like the rest of the kit
