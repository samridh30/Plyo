"""Plyo athlete: rest skeleton, armature builder and pose solver.

Coordinates are Blender's: metres, +Z up, the athlete faces -Y, and +X is
the athlete's LEFT. glTF export turns this into three.js's +Y up / faces +Z.

A move never touches bones directly. It describes a *pose* (where the hips
are, how far the trunk leans, where each foot is, how the arms swing) and
`solve()` turns that into armature-space bone matrices, with two-bone IK for
the legs so planted feet never slide.
"""
from math import sin, cos, sqrt, radians
from mathutils import Vector, Matrix, Quaternion

# ----------------------------------------------------------------------------
# Rest skeleton (an adult of about 1.80 m, roughly 7.8 heads tall)
# ----------------------------------------------------------------------------
A_REST = radians(38)          # rest arm angle away from the body (A-pose)


def _arm_dir(sgn):
    return Vector((sgn * sin(A_REST), 0.0, -cos(A_REST)))


def joints():
    """Rest joint positions, keyed by name; .L is +X."""
    j = {
        'hip': Vector((0, 0, 0.93)),
        'spine': Vector((0, 0, 1.05)),
        'chest': Vector((0, 0.005, 1.25)),
        'chest_end': Vector((0, 0.01, 1.47)),
        'neck': Vector((0, 0.012, 1.485)),
        'head': Vector((0, 0.004, 1.585)),
        'head_end': Vector((0, 0.004, 1.80)),
    }
    for side, s in (('L', 1), ('R', -1)):
        j[f'hipj.{side}'] = Vector((s * 0.095, 0.0, 0.93))
        j[f'knee.{side}'] = Vector((s * 0.100, -0.008, 0.505))
        j[f'ankle.{side}'] = Vector((s * 0.102, 0.012, 0.088))
        j[f'ball.{side}'] = Vector((s * 0.112, -0.118, 0.025))
        j[f'toe.{side}'] = Vector((s * 0.116, -0.190, 0.022))
        j[f'clav.{side}'] = Vector((s * 0.025, -0.008, 1.45))
        sh = Vector((s * 0.185, 0.01, 1.445))
        d = _arm_dir(s)
        j[f'shoulder.{side}'] = sh
        j[f'elbow.{side}'] = sh + d * 0.295
        j[f'wrist.{side}'] = sh + d * (0.295 + 0.26)
        j[f'hand_end.{side}'] = sh + d * (0.295 + 0.26 + 0.17)
    return j


J = joints()
THIGH = (J['knee.L'] - J['hipj.L']).length
SHIN = (J['ankle.L'] - J['knee.L']).length
FOOT_VEC = {s: J[f'ball.{s}'] - J[f'ankle.{s}'] for s in 'LR'}
BALL_Z = J['ball.L'].z      # ball-joint height when the forefoot is on the floor

# name: (head joint, tail joint, parent, deform)
BONES = [
    ('hips', 'hip', 'spine', None),
    ('spine', 'spine', 'chest', 'hips'),
    ('chest', 'chest', 'chest_end', 'spine'),
    ('neck', 'neck', 'head', 'chest'),
    ('head', 'head', 'head_end', 'neck'),
]
for _s in 'LR':
    BONES += [
        (f'thigh.{_s}', f'hipj.{_s}', f'knee.{_s}', 'hips'),
        (f'shin.{_s}', f'knee.{_s}', f'ankle.{_s}', f'thigh.{_s}'),
        (f'foot.{_s}', f'ankle.{_s}', f'ball.{_s}', f'shin.{_s}'),
        (f'toe.{_s}', f'ball.{_s}', f'toe.{_s}', f'foot.{_s}'),
        (f'clavicle.{_s}', f'clav.{_s}', f'shoulder.{_s}', 'chest'),
        (f'upperarm.{_s}', f'shoulder.{_s}', f'elbow.{_s}', f'clavicle.{_s}'),
        (f'forearm.{_s}', f'elbow.{_s}', f'wrist.{_s}', f'upperarm.{_s}'),
        (f'hand.{_s}', f'wrist.{_s}', f'hand_end.{_s}', f'forearm.{_s}'),
    ]
ORDER = [b[0] for b in BONES]   # parents always come before children


def build_armature(bpy, name='PlyoRig'):
    arm = bpy.data.armatures.new(name)
    obj = bpy.data.objects.new(name, arm)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode='EDIT')
    eb = {}
    for name_, h, t, parent in BONES:
        b = arm.edit_bones.new(name_)
        b.head, b.tail = J[h], J[t]
        # Roll: keep each bone's local X on the body's left-right axis
        b.align_roll(Vector((1, 0, 0)).cross(b.tail - b.head).normalized())
        if parent:
            b.parent = eb[parent]
            b.use_connect = (eb[parent].tail - b.head).length < 1e-6
        eb[name_] = b
    bpy.ops.object.mode_set(mode='OBJECT')
    arm.display_type = 'STICK'
    return obj


# ----------------------------------------------------------------------------
# Rotation helpers
# ----------------------------------------------------------------------------
def Rx(a): return Matrix.Rotation(a, 3, 'X')
def Ry(a): return Matrix.Rotation(a, 3, 'Y')
def Rz(a): return Matrix.Rotation(a, 3, 'Z')


def frame(y_dir, x_ref):
    """Orthonormal frame whose Y follows y_dir, with X as close to x_ref as possible."""
    y = y_dir.normalized()
    z = x_ref.cross(y)
    if z.length < 1e-6:
        z = Vector((0, -1, 0)).cross(y)
    z.normalize()
    x = y.cross(z)
    return Matrix((x, y, z)).transposed()


def rigid(rot3, head_pose, head_rest):
    """World transform that rotates a part about its rest head and moves it to head_pose."""
    m = rot3.to_4x4()
    m.translation = head_pose - rot3 @ head_rest
    return m


# ----------------------------------------------------------------------------
# Pose solver
# ----------------------------------------------------------------------------
def _leg(side, G_hips, body, foot):
    """Two-bone IK. Returns (thigh, shin, foot, toe) world rigid transforms and contact info."""
    s = 1 if side == 'L' else -1
    hip = G_hips @ J[f'hipj.{side}']
    yaw = foot.get('yaw', 0.0)
    pitch = foot.get('pitch', 0.0)           # + lifts the heel (rotates about the ball)
    R_foot = Rz(body['yaw'] + yaw) @ Rx(pitch)
    ball = Vector(foot['ball'])
    ankle = ball - R_foot @ FOOT_VEC[side]

    reach = THIGH + SHIN - 1e-4
    d = ankle - hip
    if d.length > reach:                      # leg fully extended: the foot follows the leg
        shift = d.normalized() * reach - d
        ball += shift
        ankle += shift
        d = ankle - hip
    dl = d.length
    dn = d.normalized()
    a = (THIGH ** 2 + dl * dl - SHIN ** 2) / (2 * dl)
    h = sqrt(max(0.0, THIGH ** 2 - a * a))
    # Knees track over the toes: pole points forward and a touch outward
    pole = Rz(body['yaw'] + yaw) @ Vector((s * foot.get('knee_out', 0.18), -1, 0))
    if 'pole' in foot:
        pole = Vector(foot['pole'])
    perp = (pole - dn * pole.dot(dn)).normalized()
    knee = hip + dn * a + perp * h
    hinge = perp.cross(dn).normalized()

    def rest_hinge(side_):
        dn0 = (J[f'ankle.{side_}'] - J[f'hipj.{side_}']).normalized()
        p0 = Vector((s * 0.18, -1, 0))
        pp0 = (p0 - dn0 * p0.dot(dn0)).normalized()
        return pp0.cross(dn0).normalized()

    h0 = rest_hinge(side)
    R_thigh = frame(knee - hip, hinge) @ frame(J[f'knee.{side}'] - J[f'hipj.{side}'], h0).transposed()
    R_shin = frame(ankle - knee, hinge) @ frame(J[f'ankle.{side}'] - J[f'knee.{side}'], h0).transposed()

    # Toes stay flat while the forefoot is on the floor, otherwise relax with the foot
    grounded = ball.z <= BALL_Z + 0.004
    toe_pitch = 0.0 if grounded else pitch * foot.get('toe_follow', 0.75)
    R_toe = Rz(body['yaw'] + yaw) @ Rx(toe_pitch)

    return {
        f'thigh.{side}': rigid(R_thigh, hip, J[f'hipj.{side}']),
        f'shin.{side}': rigid(R_shin, knee, J[f'knee.{side}']),
        f'foot.{side}': rigid(R_foot, ankle, J[f'ankle.{side}']),
        f'toe.{side}': rigid(R_toe, ball, J[f'ball.{side}']),
    }, {'ball': ball, 'ankle': ankle, 'knee': knee, 'grounded': grounded}


def _arm(side, G_chest, R_chest, arm):
    """Forward kinematics. swing: 0 hangs, +90 deg forward, 180 overhead, negative behind.
    abd: angle away from the body. elbow: flexion. elev: shoulder shrug."""
    s = 1 if side == 'L' else -1
    swing, abd = arm.get('swing', 0.0), arm.get('abd', radians(10))
    elbow, elev = arm.get('elbow', radians(12)), arm.get('elev', 0.0)
    cross = arm.get('cross', 0.0)              # horizontal swing across the body (+ = toward midline)

    R_clav = R_chest @ Ry(-s * elev)
    clav_rest = J[f'clav.{side}']
    G_clav = rigid(R_clav, G_chest @ clav_rest, clav_rest)
    sh = G_clav @ J[f'shoulder.{side}']

    A_rest = Ry(-s * A_REST)
    A_up = R_chest @ Rz(-s * cross) @ Rx(-swing) @ Ry(-s * abd)
    R_up = A_up @ A_rest.transposed()
    el = sh + A_up @ Vector((0, 0, -1)) * (J[f'elbow.{side}'] - J[f'shoulder.{side}']).length
    A_fore = A_up @ Rx(-elbow)
    R_fore = A_fore @ A_rest.transposed()
    wr = el + A_fore @ Vector((0, 0, -1)) * (J[f'wrist.{side}'] - J[f'elbow.{side}']).length
    R_hand = A_fore @ Rx(-arm.get('wrist', 0.0)) @ A_rest.transposed()
    return {
        f'clavicle.{side}': G_clav,
        f'upperarm.{side}': rigid(R_up, sh, J[f'shoulder.{side}']),
        f'forearm.{side}': rigid(R_fore, el, J[f'elbow.{side}']),
        f'hand.{side}': rigid(R_hand, wr, J[f'wrist.{side}']),
    }


def solve(p):
    """pose dict -> ({bone: 4x4 world rigid transform}, contact info).

    p keys:
      hip            (x, y, z) centre between the hip joints
      lean           trunk pitch, radians (+ = chest forward)
      pelvis         optional pelvis pitch (default 0.7 * lean)
      roll, yaw      body roll (+ = top toward +X) and heading
      head           extra head pitch (default keeps the gaze level-ish)
      head_yaw/roll  head turn and tilt relative to the chest
      pelvis_yaw     pelvis turn about the vertical (the spine unwinds it toward the chest)
      twist          chest rotation about the spine; twist_roll: chest side-bend
      feet           {'L': {ball, pitch, yaw?, knee_out?}, 'R': {...}}
      arms           {'L': {swing, abd, elbow, elev, cross}, 'R': {...}}
    """
    body = {'yaw': p.get('yaw', 0.0)}
    lean, roll = p.get('lean', 0.0), p.get('roll', 0.0)
    pelvis = p.get('pelvis', lean * 0.7)
    Rb = Rz(body['yaw']) @ Ry(roll)
    out = {}

    hip = Vector(p['hip'])
    py = p.get('pelvis_yaw', 0.0)            # pelvis turn; the chest stays square unless twisted
    R_hips = Rb @ Rz(py) @ Rx(pelvis)
    out['hips'] = G_hips = rigid(R_hips, hip, J['hip'])

    R_spine = Rb @ Rz(py * 0.5) @ Rx(pelvis + (lean - pelvis) * 0.5) @ Ry(p.get('twist_roll', 0.0) * 0.5)
    out['spine'] = G_spine = rigid(R_spine, G_hips @ J['spine'], J['spine'])
    R_chest = Rb @ Rx(lean) @ Rz(p.get('twist', 0.0)) @ Ry(p.get('twist_roll', 0.0))
    out['chest'] = G_chest = rigid(R_chest, G_spine @ J['chest'], J['chest'])

    head_pitch = p.get('head', -lean * 0.55)
    hy, hr = p.get('head_yaw', 0.0), p.get('head_roll', 0.0)
    R_neck = R_chest @ Rz(hy * 0.5) @ Ry(hr * 0.5) @ Rx(head_pitch * 0.5)
    out['neck'] = G_neck = rigid(R_neck, G_chest @ J['neck'], J['neck'])
    R_head = R_chest @ Rz(hy) @ Ry(hr) @ Rx(head_pitch)
    out['head'] = rigid(R_head, G_neck @ J['head'], J['head'])

    contact = {}
    for side in 'LR':
        legs, info = _leg(side, G_hips, body, p['feet'][side])
        out.update(legs)
        contact[side] = info
        out.update(_arm(side, G_chest, R_chest, p['arms'][side]))
    return out, contact


def apply(bpy, rig, transforms, frame_no=None):
    """Write world rigid transforms onto the pose bones (and key them if frame_no is given)."""
    for name in ORDER:
        pb = rig.pose.bones[name]
        pb.matrix = transforms[name] @ pb.bone.matrix_local
        pb.rotation_mode = 'QUATERNION'
        bpy.context.view_layer.update()
    if frame_no is not None:
        for name in ORDER:
            pb = rig.pose.bones[name]
            pb.keyframe_insert('rotation_quaternion', frame=frame_no)
            if name == 'hips':
                pb.keyframe_insert('location', frame=frame_no)
