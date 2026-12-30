"""The nine Plyo moves, choreographed for beginners.

Every move is a function of time that returns a pose for rig.solve().
Conventions (all metres / seconds / radians):
  fwd   distance forward (Blender -Y). Hip fwd 0 = start position.
  ball  the ball of the foot. Standing, it sits 0.11 m in front of the hip.
  swing arm angle in the WORLD sagittal plane: 0 hanging, +pi/2 forward,
        pi overhead, negative behind (converted to chest-relative here).
Flight phases are true ballistics (g = 9.81), so airtime always matches
jump height and nothing floats.
"""
from math import sqrt, pi, sin, radians, exp
from rig import BALL_Z

G = 9.81
BZ = BALL_Z
BALL_AHEAD = 0.11
STAND_Z = 0.915


# ----------------------------------------------------------------------------
# Curves
# ----------------------------------------------------------------------------
def track(keys):
    """Monotone cubic through [(t, v) or (t, v, slope)] keys: smooth, never overshoots."""
    merged = {}
    for k in keys:                       # same time twice: prefer the key with a slope
        t = round(k[0], 6)
        if t not in merged or len(k) > 2:
            merged[t] = k
    keys = sorted(merged.values(), key=lambda k: k[0])
    n = len(keys)
    m = [0.0] * n
    for i in range(n):
        if len(keys[i]) > 2:
            m[i] = keys[i][2]
            continue
        if i == 0 or i == n - 1:
            continue
        t0, a = keys[i - 1][:2]
        t1, b = keys[i][:2]
        t2, c = keys[i + 1][:2]
        d0, d1 = (b - a) / (t1 - t0), (c - b) / (t2 - t1)
        if d0 * d1 <= 0:
            continue
        mm = (c - a) / (t2 - t0)
        m[i] = (1 if mm > 0 else -1) * min(abs(mm), 3 * abs(d0), 3 * abs(d1))

    def f(t):
        if t <= keys[0][0]:
            return keys[0][1]
        if t >= keys[-1][0]:
            return keys[-1][1]
        i = 0
        while t > keys[i + 1][0]:
            i += 1
        t0, p0 = keys[i][:2]
        t1, p1 = keys[i + 1][:2]
        h = t1 - t0
        s = (t - t0) / h
        s2, s3 = s * s, s * s * s
        return ((2 * s3 - 3 * s2 + 1) * p0 + (s3 - 2 * s2 + s) * h * m[i] +
                (-2 * s3 + 3 * s2) * p1 + (s3 - s2) * h * m[i + 1])
    return f


class Flights:
    """Ballistic airborne intervals for the hips: [(t_off, t_land, z_off, z_land, fwd_off, fwd_land)]."""

    def __init__(self, spans):
        self.spans = []
        for t0, t1, z0, z1, f0, f1 in spans:
            T = t1 - t0
            v0 = (z1 - z0 + 0.5 * G * T * T) / T
            self.spans.append(dict(t0=t0, t1=t1, z0=z0, z1=z1, f0=f0, f1=f1, T=T, v0=v0,
                                   v1=v0 - G * T, vf=(f1 - f0) / T))

    def span(self, t):
        for s in self.spans:
            if s['t0'] < t < s['t1']:
                return s
        return None

    def airborne(self, t):
        return self.span(t) is not None

    def z_track(self, keys, absorb=0.9):
        """Ground keys plus take-off/landing keys with matching vertical speed."""
        k = list(keys)
        for s in self.spans:
            k += [(s['t0'], s['z0'], s['v0']), (s['t1'], s['z1'], s['v1'] * absorb)]
        base = track(k)

        def f(t):
            s = self.span(t)
            if s:
                dt = t - s['t0']
                return s['z0'] + s['v0'] * dt - 0.5 * G * dt * dt
            return base(t)
        return f

    def fwd_track(self, keys):
        k = list(keys)
        for s in self.spans:
            k += [(s['t0'], s['f0'], s['vf']), (s['t1'], s['f1'], s['vf'] * 0.6)]
        base = track(k)

        def f(t):
            s = self.span(t)
            if s:
                return s['f0'] + s['vf'] * (t - s['t0'])
            return base(t)
        return f

    def peak(self, i):
        s = self.spans[i]
        tp = s['t0'] + s['v0'] / G
        return tp, s['z0'] + s['v0'] ** 2 / (2 * G)


def smooth(a, b, t):
    if t <= a:
        return 0.0
    if t >= b:
        return 1.0
    s = (t - a) / (b - a)
    return s * s * (3 - 2 * s)


def T3(keys):
    """Track of 3-vectors: [(t, (x, y, z))]."""
    tr = [track([(k[0], k[1][i]) for k in keys]) for i in range(3)]
    return lambda t: (tr[0](t), tr[1](t), tr[2](t))


# ----------------------------------------------------------------------------
# Pose assembly
# ----------------------------------------------------------------------------
def arm(swing, elbow, lean, abd=radians(9), elev=0.0, cross=0.0):
    rel = swing - lean
    # Shoulders only extend ~60 deg behind the trunk: ease into that limit
    lim, soft = -1.05, .30
    if rel < lim + soft:
        over = (lim + soft) - rel
        rel = (lim + soft) - soft * (1 - exp(-over / soft))
    return {'swing': rel, 'elbow': elbow, 'abd': abd, 'elev': elev, 'cross': cross}


def overhead_elev(swing):
    """Shoulders shrug naturally as the arms go overhead."""
    return 0.22 * smooth(1.6, 2.9, swing)


def pose(hip_x, hip_fwd, hip_z, lean, feet, arms, roll=0.0, head=None, pelvis=None):
    p = {'hip': (hip_x, -hip_fwd, hip_z), 'lean': lean, 'roll': roll, 'feet': {}, 'arms': arms}
    for side, f in feet.items():
        x, fwd, z = f['ball']
        q = dict(f)
        q['ball'] = (x, -(fwd + BALL_AHEAD), z)
        p['feet'][side] = q
    if head is not None:
        p['head'] = head
    if pelvis is not None:
        p['pelvis'] = pelvis
    return p


def sym_arms(swing, elbow, lean, abd=radians(9)):
    e = overhead_elev(swing)
    return {'L': arm(swing, elbow, lean, abd, e), 'R': arm(swing, elbow, lean, abd, e)}


def both_feet(x, fwd, z, pitch, **kw):
    return {'L': dict(ball=(x, fwd, z), pitch=pitch, **kw), 'R': dict(ball=(-x, fwd, z), pitch=pitch, **kw)}


# ----------------------------------------------------------------------------
# 1. Snap-down
# ----------------------------------------------------------------------------
def snap_down():
    D = 3.2
    hz = track([(0, STAND_Z), (.30, STAND_Z), (.85, .985), (1.0, .99), (1.10, .80, -2.2),
                (1.30, .70), (1.60, .705), (2.10, .70), (2.80, STAND_Z), (D, STAND_Z)])
    hf = track([(0, 0), (1.0, 0), (1.10, -.04), (1.30, -.12), (2.10, -.12), (2.80, 0), (D, 0)])
    lean = track([(0, .04), (.30, .04), (.85, -.02), (1.0, -.02), (1.10, .25), (1.30, .58),
                  (2.10, .56), (2.80, .04), (D, .04)])
    pitch = track([(0, 0), (.30, 0), (.85, .55), (1.0, .56), (1.04, .40), (1.10, 0), (D, 0)])
    lift = track([(0, 0), (1.0, 0), (1.05, .035), (1.10, 0), (D, 0)])
    sw = track([(0, .10), (.30, .10), (.85, 2.95), (1.0, 2.95), (1.12, .6), (1.30, -.70),
                (2.10, -.66), (2.80, .10), (D, .10)])
    el = track([(0, .15), (.85, .12), (1.0, .12), (1.30, .35), (2.10, .35), (2.80, .15), (D, .15)])

    def at(t):
        l = lean(t)
        return pose(0, hf(t), hz(t), l, both_feet(.125, 0, BZ + lift(t), pitch(t)),
                    sym_arms(sw(t), el(t), l))
    return dict(slug='snap-down', duration=D, view='side', at=at, phases=[
        dict(phase='ready', at=0.0, cue='Stand tall, feet hip-width apart'),
        dict(phase='rise', at=.30, cue='Rise onto your toes and reach high'),
        dict(phase='snap', at=1.0, cue='Snap your feet down to the floor, fast'),
        dict(phase='land', at=1.10, cue='Land flat: hips back, chest over knees'),
        dict(phase='hold', at=1.40, cue='Freeze in the athletic stance. Quiet feet'),
        dict(phase='reset', at=2.10, cue='Stand tall and reset'),
    ])


# ----------------------------------------------------------------------------
# 2. Pogo hops
# ----------------------------------------------------------------------------
def pogo_hops():
    first, contact, flight, n = .60, .17, .30, 5
    cyc = contact + flight
    z_up, z_mid = .985, .95
    spans = []
    for k in range(n):
        t0 = first + k * cyc
        spans.append((t0, t0 + flight, z_up, z_up, 0, 0))
    F = Flights(spans)
    last = spans[-1][1]
    D = last + .75
    gk = [(0, STAND_Z), (.25, STAND_Z), (.45, .89), (first, z_up)]
    for s in F.spans[:-1]:
        gk.append((s['t1'] + contact / 2, z_mid))
    gk += [(last + .14, .86), (last + .45, STAND_Z), (D, STAND_Z)]
    hz = F.z_track(gk, absorb=.8)

    pk = [(0, 0), (.25, 0), (.45, .1), (first, .5)]
    for s in F.spans:
        pk += [(s['t0'] + .06, .62), (s['t1'] - .05, .55), (s['t1'], .42), (s['t1'] + contact / 2, .20)]
    pk = [k for k in pk if k[0] < last + .01] + [(last + .12, 0), (D, 0)]
    pitch = track(pk)

    sk = [(0, .12), (.25, .12), (.45, -.05)]
    for s in F.spans:
        sk += [(s['t0'] + s['T'] / 2, .38), (s['t1'] + contact / 2, -.02)]
    sk = [k for k in sk if k[0] < last] + [(last + .2, .02), (D - .2, .12), (D, .12)]
    sw = track(sk)
    el = track([(0, .2), (.45, 1.35), (last, 1.35), (D - .2, .2), (D, .2)])

    def at(t):
        z = hz(t)
        s = F.span(t)
        lift = (z - z_up) if s else 0.0
        return pose(0, 0, z, .05, both_feet(.12, 0, BZ + max(0, lift), pitch(t)),
                    sym_arms(sw(t), el(t), .05))
    return dict(slug='pogo-hops', duration=D, view='three-quarter', at=at, phases=[
        dict(phase='ready', at=0.0, cue='Stand tall, elbows bent at 90 degrees'),
        dict(phase='hop', at=.45, cue='Bounce off the balls of your feet'),
        dict(phase='stiff', at=first + cyc, cue='Stiff ankles: bounce like a spring'),
        dict(phase='heels', at=first + 3 * cyc, cue='Heels never touch the floor'),
        dict(phase='land', at=last, cue='Settle softly, heels down'),
    ])


# ----------------------------------------------------------------------------
# 3. Squat jump
# ----------------------------------------------------------------------------
def squat_jump():
    D, tT, jump_h = 3.0, .92, .35
    v0 = sqrt(2 * G * jump_h)
    fl = 2 * v0 / G
    tL = tT + fl
    zT, zL = 1.03, 1.0
    F = Flights([(tT, tL, zT, zL, 0, 0)])
    hz = F.z_track([(0, STAND_Z), (.15, STAND_Z), (.62, .62), (.80, .78),
                    (tL + .21, .68), (tL + .70, STAND_Z), (D, STAND_Z)])
    hf = track([(0, 0), (.15, 0), (.62, -.13), (.80, -.07), (tT, 0), (tL, 0), (tL + .21, -.10), (tL + .7, 0), (D, 0)])
    lean = track([(0, .04), (.15, .04), (.62, .64), (.80, .42), (tT, .08), (tT + fl / 2, .02), (tL, .12),
                  (tL + .21, .52), (tL + .70, .05), (D, .04)])
    pitch = track([(0, 0), (.80, 0), (tT, .80), (tT + .12, .9), (tL - .06, .6), (tL, .45), (tL + .11, 0), (D, 0)])
    sw = track([(0, .08), (.15, .08), (.62, -1.10), (.80, .95), (tT, 2.4), (tT + fl / 2, 2.85), (tL, 1.35),
                (tL + .21, .75), (tL + .70, .10), (D, .08)])
    el = track([(0, .15), (.62, .28), (.80, .55), (tT, .25), (tT + fl / 2, .15), (tL, .40), (tL + .21, .95),
                (tL + .70, .20), (D, .15)])

    def at(t):
        z = hz(t)
        tuck = sin(pi * (t - tT) / fl) if F.airborne(t) else 0
        lift = max(0, z - zT + .16 * tuck) if F.airborne(t) else 0
        l = lean(t)
        return pose(0, hf(t), z, l, both_feet(.13, 0, BZ + lift, pitch(t)), sym_arms(sw(t), el(t), l))
    return dict(slug='squat-jump', duration=D, view='three-quarter', at=at, phases=[
        dict(phase='ready', at=0.0, cue='Feet hip-width, chest tall'),
        dict(phase='load', at=.15, cue='Hips back, arms swing back'),
        dict(phase='drive', at=.62, cue='Arms drive up'),
        dict(phase='flight', at=tT, cue='Full extension, toes pointed'),
        dict(phase='land', at=tL, cue='Soft knees on landing'),
        dict(phase='reset', at=tL + .3, cue='Stand tall, reset'),
    ])


# ----------------------------------------------------------------------------
# 4. Lateral bounds (right foot -> left foot -> right foot)
# ----------------------------------------------------------------------------
def lateral_bounds():
    H = 1.7                  # one bound + stick; the second half is the mirror image
    tT, tL = .55, .95
    F = Flights([(tT, tL, .93, .88, -.28, .30)])
    hx = F.fwd_track([(0, -.42), (.15, -.42), (.40, -.38), (1.12, .40), (1.35, .42), (H, .42)])
    hz = F.z_track([(0, .90), (.15, .90), (.40, .79), (1.12, .78), (1.35, .80), (H, .90)])
    lean = track([(0, .12), (.15, .12), (.40, .42), (tT, .28), (.75, .14), (tL, .24), (1.12, .44), (1.35, .40), (H, .12)])
    roll = track([(0, 0), (.15, 0), (.40, -.06), (tT, .20), (.75, .06), (tL, -.12), (1.12, -.06), (1.40, 0), (H, 0)])

    # Push leg (R): planted, then trails and tucks behind the new stance leg
    R = T3([(0, (-.50, 0, BZ)), (tT, (-.50, 0, BZ)), (.62, (-.42, -.06, .10)), (.80, (-.08, -.10, .22)),
            (tL, (.16, -.12, .22)), (1.12, (.30, -.12, .20)), (H, (.34, -.12, .20))])
    Rp = track([(0, 0), (.40, .15), (tT, .75), (.62, .6), (tL, .45), (H, .45)])
    # Landing leg (L): tucked behind, then reaches out to land on the forefoot
    L = T3([(0, (-.34, -.12, .20)), (.40, (-.34, -.12, .18)), (tT, (-.22, -.06, .19)), (.75, (.18, .02, .14)),
            (.90, (.46, 0, BZ + .035)), (tL, (.50, 0, BZ)), (H, (.50, 0, BZ))])
    Lp = track([(0, .45), (tT, .4), (.75, .3), (tL, .22), (1.05, 0), (H, 0)])
    # Arms swing toward the direction of travel
    Labd = track([(0, .15), (.15, .15), (.40, -.30), (tT, .95), (.80, .80), (1.12, .35), (H, .15)])
    Rabd = track([(0, .15), (.15, .15), (.40, .55), (tT, -.15), (.80, -.05), (1.12, .20), (H, .15)])
    sw = track([(0, .25), (.40, .35), (tT, .75), (1.12, .65), (H, .25)])
    el = track([(0, .5), (.40, .45), (tT, .35), (1.12, .55), (H, .5)])

    def half(t):
        l = lean(t)
        r, lp = R(t), L(t)
        return dict(hx=hx(t), hz=hz(t), lean=l, roll=roll(t),
                    R=dict(ball=r, pitch=Rp(t)),
                    L=dict(ball=lp, pitch=Lp(t)),
                    La=arm(sw(t), el(t), l, Labd(t)), Ra=arm(sw(t), el(t), l, Rabd(t)))

    def at(t):
        mirror = t >= H
        h = half(t - H if mirror else t)
        if mirror:   # swap sides and flip x
            fl, fr = h['R'], h['L']
            fl = dict(fl, ball=(-fl['ball'][0], fl['ball'][1], fl['ball'][2]))
            fr = dict(fr, ball=(-fr['ball'][0], fr['ball'][1], fr['ball'][2]))
            feet, arms = {'L': fl, 'R': fr}, {'L': h['Ra'], 'R': h['La']}
            return pose(-h['hx'], 0, h['hz'], h['lean'], feet, arms, roll=-h['roll'])
        return pose(h['hx'], 0, h['hz'], h['lean'], {'L': h['L'], 'R': h['R']},
                    {'L': h['La'], 'R': h['Ra']}, roll=h['roll'])
    ph = [
        ('ready', 0.0, 'Balance on your outside leg'),
        ('load', .15, 'Sink into the hip, chest up'),
        ('push', .40, 'Push sideways off the outside of your foot'),
        ('flight', tT, 'Reach out with the other leg'),
        ('land', tL, 'Land on one foot: knee over toes'),
        ('stick', 1.12, 'Stick it for a beat'),
    ]
    phases = [dict(phase=p, at=a, cue=c) for p, a, c in ph] + [dict(phase=p, at=a + H, cue=c) for p, a, c in ph[1:]]
    return dict(slug='lateral-bounds', duration=2 * H, view='front', at=at, phases=phases)


# ----------------------------------------------------------------------------
# 5. Hurdle hops (three mini hurdles)
# ----------------------------------------------------------------------------
HURDLE_GAP = .80


def hurdle_hops():
    fl, ct = .46, .22
    t1 = .80
    tos = [t1, t1 + fl + ct, t1 + 2 * (fl + ct)]
    lands = [t + fl for t in tos]
    balls = [0, HURDLE_GAP, 2 * HURDLE_GAP, 3 * HURDLE_GAP]
    spans = [(tos[k], lands[k], .96, .915, balls[k] + .10, balls[k + 1] - .10) for k in range(3)]
    F = Flights(spans)
    tl = lands[-1]
    D = tl + 1.30
    zk = [(0, STAND_Z), (.25, STAND_Z), (.62, .72), (lands[0] + .09, .80), (lands[1] + .09, .80),
          (tl + .24, .68), (tl + .70, .69), (tl + 1.10, STAND_Z), (D, STAND_Z)]
    hz = F.z_track(zk, absorb=.85)
    fk = [(0, 0), (.25, 0), (.62, -.08), (tl + .24, balls[3] - .12), (tl + .70, balls[3] - .12),
          (tl + 1.10, balls[3]), (D, balls[3])]
    hf = F.fwd_track(fk)
    lk = [(0, .04), (.25, .04), (.62, .50), (t1, .22)]
    for k in range(3):
        lk += [(tos[k] + fl / 2, .16), (lands[k], .28)]
        if k < 2:
            lk += [(lands[k] + .10, .40), (tos[k + 1], .22)]
    lk += [(tl + .24, .60), (tl + .70, .58), (tl + 1.10, .04), (D, .04)]
    lean = track(lk)

    # Feet: planted between hops, tucked high over each hurdle
    fkeys, pkeys = [(0, 0, BZ)], [(0, 0), (.62, 0), (t1, .75)]
    for k in range(3):
        a, b, t0 = balls[k], balls[k + 1], tos[k]
        fkeys += [(t0, a, BZ), (t0 + fl * .18, a + .10, .24), (t0 + fl * .42, a + .36, .50),
                  (t0 + fl * .64, a + .58, .47), (t0 + fl * .86, a + .74, .15), (t0 + fl, b, BZ)]
        pkeys += [(t0 + fl * .18, .45), (t0 + fl * .42, .05), (t0 + fl * .64, -.05), (t0 + fl * .86, .1),
                  (t0 + fl, .2), (t0 + fl + .08, .05)]
        if k < 2:
            pkeys += [(tos[k + 1], .75)]
    fkeys += [(D, balls[3], BZ)]
    pkeys += [(tl + .12, 0), (D, 0)]
    ff = track([(t, f) for t, f, _ in fkeys])
    fz = track([(t, z) for t, _, z in fkeys])
    pitch = track(pkeys)

    sk = [(0, .1), (.25, .1), (.62, -.85), (t1, 1.25)]
    for k in range(3):
        sk += [(tos[k] + fl * .55, 1.05), (lands[k], .45)]
        if k < 2:
            sk += [(lands[k] + .12, -.35), (tos[k + 1], 1.2)]
    sk += [(tl + .24, .9), (tl + .70, .85), (tl + 1.10, .1), (D, .1)]
    sw = track(sk)
    el = track([(0, .15), (.62, .4), (t1, .45), (tl, .5), (tl + .7, .6), (tl + 1.1, .15), (D, .15)])

    def at(t):
        l = lean(t)
        return pose(0, hf(t), hz(t), l, both_feet(.12, ff(t), fz(t), pitch(t)), sym_arms(sw(t), el(t), l))
    return dict(slug='hurdle-hops', duration=D, view='side', at=at, fade=True,
                props=[dict(kind='hurdle', fwd=b + HURDLE_GAP / 2 - .02, height=.30) for b in balls[:3]],
                phases=[
                    dict(phase='ready', at=0.0, cue='Stand tall behind the first hurdle'),
                    dict(phase='load', at=.25, cue='Dip and swing your arms back'),
                    dict(phase='hop', at=.62, cue='Explode up: knees toward your chest'),
                    dict(phase='contact', at=lands[0], cue='Short, springy contacts'),
                    dict(phase='rhythm', at=tos[1] + .1, cue="Pop off the floor. Don't sink"),
                    dict(phase='land', at=tl, cue='Stick the last landing'),
                    dict(phase='reset', at=tl + .70, cue='Stand tall, walk back'),
                ])


# ----------------------------------------------------------------------------
# 6. Box jump (20 in box) with a safe step-down
# ----------------------------------------------------------------------------
BOX_H, BOX_FRONT, BOX_DEPTH = .50, .30, .61


def box_jump():
    tT, tL = 1.05, 1.53
    top = BOX_H + BZ
    F = Flights([(tT, tL, 1.02, BOX_H + .68, .05, .48)])
    zk = [(0, STAND_Z), (.30, STAND_Z), (.85, .64), (1.80, BOX_H + .60), (2.50, BOX_H + STAND_Z),
          (2.70, BOX_H + STAND_Z), (2.88, BOX_H + .86), (3.15, .80), (3.45, .82), (3.60, .86),
          (3.95, STAND_Z), (4.4, STAND_Z)]
    hz = F.z_track(zk, absorb=.8)
    hf = F.fwd_track([(0, 0), (.30, 0), (.85, -.13), (1.80, .46), (2.50, .60), (2.70, .60), (2.88, .52),
                      (3.15, .14), (3.45, .08), (3.60, .02), (3.95, 0), (4.4, 0)])
    hx = track([(0, 0), (2.70, 0), (2.88, .05), (3.15, .02), (3.45, -.04), (3.60, -.01), (3.95, 0), (4.4, 0)])
    lean = track([(0, .04), (.30, .04), (.85, .70), (tT, .25), (tT + .24, .30), (tL, .45), (1.80, .62),
                  (2.50, .04), (2.70, .04), (3.0, .20), (3.15, .34), (3.45, .22), (3.95, .04), (4.4, .04)])
    D = 4.4

    def flightfoot(t0, a, b, za, zb):
        # take-off ball a -> landing ball b, clearing the box edge
        return [(t0, a, za), (t0 + .12, a + .10, .24), (t0 + .24, BOX_FRONT, top + .10),
                (t0 + .36, b - .08, top + .10), (t0 + .48, b, zb)]

    common = flightfoot(tT, 0, .60, BZ, top)
    Rk = [(0, 0, BZ)] + common + [(2.70, .60, top), (2.82, .46, top + .11), (2.92, .21, top + .08), (3.04, .07, .20), (3.15, 0, BZ), (D, 0, BZ)]
    Lk = [(0, 0, BZ)] + common + [(3.18, .60, top), (3.29, .46, top + .11), (3.39, .21, top + .08), (3.50, .07, .20), (3.60, 0, BZ), (D, 0, BZ)]
    feet_tr = {}
    for side, ks in (('R', Rk), ('L', Lk)):
        feet_tr[side] = (track([(t, f) for t, f, _ in ks]), track([(t, z) for t, _, z in ks]))
    pk = [(0, 0), (.85, 0), (tT, .80), (tT + .16, .55), (tL - .1, .1), (tL, 0)]
    Rpk = track(pk + [(2.70, 0), (2.80, .3), (3.0, .35), (3.15, .25), (3.30, 0), (D, 0)])
    Lpk = track(pk + [(3.15, 0), (3.25, .35), (3.47, .35), (3.60, .2), (3.72, 0), (D, 0)])
    sw = track([(0, .08), (.30, .08), (.85, -1.05), (tT, 2.2), (tT + .24, 2.3), (tL, 1.2), (1.80, .95),
                (2.50, .10), (2.70, .10), (3.0, .45), (3.6, .35), (3.95, .08), (D, .08)])
    el = track([(0, .15), (.85, .3), (tT, .25), (tL, .5), (1.8, .7), (2.5, .15), (3.0, .5), (3.6, .45), (3.95, .15), (D, .15)])

    def at(t):
        l = lean(t)
        feet = {}
        for side, s in (('L', 1), ('R', -1)):
            ff, fz = feet_tr[side]
            feet[side] = dict(ball=(s * .12, ff(t), fz(t)), pitch=(Lpk if side == 'L' else Rpk)(t))
        return pose(hx(t), hf(t), hz(t), l, feet, sym_arms(sw(t), el(t), l))
    return dict(slug='box-jump', duration=D, view='side', at=at,
                props=[dict(kind='box', fwd=BOX_FRONT + BOX_DEPTH / 2, height=BOX_H, depth=BOX_DEPTH)],
                phases=[
                    dict(phase='ready', at=0.0, cue='Stand a short step from the box'),
                    dict(phase='load', at=.30, cue='Hips back, arms swing back'),
                    dict(phase='drive', at=.85, cue='Swing your arms up and jump'),
                    dict(phase='flight', at=tT, cue='Pull your knees up'),
                    dict(phase='land', at=tL, cue='Land soft and quiet, like a squat'),
                    dict(phase='stand', at=1.80, cue='Stand tall on the box'),
                    dict(phase='step', at=2.70, cue="Step down one foot at a time. Never jump down"),
                    dict(phase='reset', at=3.60, cue='Reset and breathe'),
                ])


# ----------------------------------------------------------------------------
# 7. Broad jump
# ----------------------------------------------------------------------------
def broad_jump():
    tT, tL, dist = 1.05, 1.53, 1.55
    F = Flights([(tT, tL, .95, .74, .32, dist - .30)])
    hz = F.z_track([(0, STAND_Z), (.30, STAND_Z), (.85, .64), (tL + .25, .62), (tL + .85, .63),
                    (tL + 1.45, STAND_Z), (3.5, STAND_Z)], absorb=.75)
    hf = F.fwd_track([(0, 0), (.30, 0), (.85, -.10), (tL + .25, dist - .12), (tL + .85, dist - .12),
                      (tL + 1.45, dist), (3.5, dist)])
    lean = track([(0, .04), (.30, .04), (.85, .80), (tT, .72), (tT + .25, .40), (tL, .50), (tL + .25, .78),
                  (tL + .85, .74), (tL + 1.45, .04), (3.5, .04)])
    ff = track([(0, 0), (tT, 0), (tT + .10, .22), (tT + .24, .74), (tT + .38, 1.30), (tL, dist), (3.5, dist)])
    fz = track([(0, BZ), (tT, BZ), (tT + .10, .16), (tT + .24, .38), (tT + .38, .16), (tL, BZ), (3.5, BZ)])
    pitch = track([(0, 0), (.85, 0), (tT, .90), (tT + .10, .70), (tT + .24, .15), (tT + .38, -.20),
                   (tL - .03, -.05), (tL, 0), (3.5, 0)])
    sw = track([(0, .08), (.30, .08), (.85, -1.25), (tT, 2.0), (tT + .25, 2.1), (tL - .1, 1.0), (tL + .25, 1.25),
                (tL + .85, 1.2), (tL + 1.45, .08), (3.5, .08)])
    el = track([(0, .15), (.85, .2), (tT, .25), (tL, .35), (tL + .85, .45), (tL + 1.45, .15), (3.5, .15)])

    def at(t):
        l = lean(t)
        return pose(0, hf(t), hz(t), l, both_feet(.12, ff(t), fz(t), pitch(t)), sym_arms(sw(t), el(t), l))
    return dict(slug='broad-jump', duration=3.5, view='side', at=at, fade=True, phases=[
        dict(phase='ready', at=0.0, cue='Feet hip-width, toes at the line'),
        dict(phase='load', at=.30, cue='Hinge: hips back, arms way back'),
        dict(phase='drive', at=.85, cue='Swing forward and push the floor away'),
        dict(phase='flight', at=tT, cue='Pull your knees forward, reach with your heels'),
        dict(phase='land', at=tL, cue='Land with soft knees, hips back'),
        dict(phase='stick', at=tL + .25, cue='Stick it. No extra steps'),
        dict(phase='reset', at=tL + .85, cue='Stand tall, walk back'),
    ])


# ----------------------------------------------------------------------------
# 8. Depth jump (12 in box)
# ----------------------------------------------------------------------------
DEPTH_BOX_H = .30


def depth_jump():
    bh = DEPTH_BOX_H
    top = bh + BZ
    t_drop, t_hit, t_off, t_land = .75, .99, 1.21, 1.78
    F = Flights([(t_off, t_land, 1.00, .98, .30, .32)])

    z_drop = bh + .90
    hit_z = z_drop - .5 * G * (t_hit - t_drop) ** 2
    v_hit = -G * (t_hit - t_drop)
    base_z = F.z_track([(0, bh + STAND_Z), (.45, bh + STAND_Z), (t_drop - .08, bh + STAND_Z - .01), (t_drop, z_drop, 0),
                        (t_hit, hit_z, v_hit * .55), (1.08, .76), (t_land + .24, .66), (t_land + .77, .67), (t_land + 1.30, STAND_Z), (3.4, STAND_Z)], absorb=.8)

    def hz(t):
        if t_drop <= t <= t_hit:             # free fall off the box
            dt = t - t_drop
            return z_drop - .5 * G * dt * dt
        return base_z(t)
    hf = F.fwd_track([(0, 0), (.45, 0), (.65, .06), (t_drop, .14), (t_hit, .30), (1.08, .27),
                      (t_land + .24, .24), (t_land + .77, .24), (t_land + 1.3, .32), (3.4, .32)])
    lean = track([(0, .04), (.45, .04), (.65, .14), (t_drop, .10), (t_hit, .22), (1.08, .48), (t_off, .14),
                  (t_off + .28, .04), (t_land, .14), (t_land + .24, .58), (t_land + .77, .56), (t_land + 1.3, .04), (3.4, .04)])
    land = .42

    def foot(lead):
        k = [(0, 0, top), (.45, 0, top)]
        if lead:
            k += [(.58, .14, top + .06), (.68, .26, top + .02), (t_drop, .32, top - .02)]
        else:
            k += [(t_drop - .02, 0, top), (t_drop + .07, .14, top + .03)]
        k += [(t_hit, land, BZ), (t_off, land, BZ), (t_off + .18, land - .01, .20), (t_land - .1, land, .06),
              (t_land, land, BZ), (3.4, land, BZ)]
        return track([(t, f) for t, f, _ in k]), track([(t, z) for t, _, z in k])
    feet_tr = {'R': foot(True), 'L': foot(False)}
    pR = track([(0, 0), (.45, 0), (.58, .2), (t_drop, .15), (t_hit - .03, .35), (t_hit, .32), (1.08, .12),
                (t_off, .85), (t_off + .2, .7), (t_land - .05, .35), (t_land, .3), (t_land + .1, 0), (3.4, 0)])
    pL = track([(0, 0), (t_drop - .1, 0), (t_drop, .35), (t_drop + .1, .3), (t_hit - .03, .35), (t_hit, .32), (1.08, .12),
                (t_off, .85), (t_off + .2, .7), (t_land - .05, .35), (t_land, .3), (t_land + .1, 0), (3.4, 0)])
    sw = track([(0, .08), (.45, .08), (t_drop, -.30), (t_hit, -.95), (1.08, -.35), (t_off, 2.5), (t_off + .28, 2.8),
                (t_land, 1.4), (t_land + .24, .85), (t_land + .77, .8), (t_land + 1.3, .08), (3.4, .08)])
    el = track([(0, .15), (t_drop, .3), (t_hit, .3), (t_off, .2), (t_land, .4), (t_land + .24, .9), (t_land + .77, .85),
                (t_land + 1.3, .15), (3.4, .15)])

    def at(t):
        l = lean(t)
        feet = {}
        for side, s in (('L', 1), ('R', -1)):
            ff, fz = feet_tr[side]
            z = fz(t)
            sp = F.span(t)
            if sp:
                tau = (t - sp['t0']) / sp['T']
                z = max(BZ, hz(t) - (1.00 - BZ) + .12 * sin(pi * tau))
            feet[side] = dict(ball=(s * .12, ff(t), z), pitch=(pL if side == 'L' else pR)(t))
        return pose(0, hf(t), hz(t), l, feet, sym_arms(sw(t), el(t), l))
    return dict(slug='depth-jump', duration=3.4, view='side', at=at, fade=True,
                props=[dict(kind='box', fwd=-.25 + .02, height=bh, depth=.55)],
                phases=[
                    dict(phase='ready', at=0.0, cue='Stand tall at the edge of the box'),
                    dict(phase='step', at=.45, cue="Step off. Don't jump off"),
                    dict(phase='drop', at=t_drop, cue='Drop with your legs ready, arms back'),
                    dict(phase='contact', at=t_hit, cue='Hit and go: as little floor time as possible'),
                    dict(phase='flight', at=t_off, cue='Jump as high as you can'),
                    dict(phase='land', at=t_land, cue='Land soft and stick it'),
                    dict(phase='reset', at=t_land + .77, cue='Stand tall, step back up'),
                ])


# ----------------------------------------------------------------------------
# 9. Single-leg bounds (right leg)
# ----------------------------------------------------------------------------
def single_leg_bounds():
    fl, ct, gap = .42, .22, .95
    t1 = .70
    tos = [t1, t1 + fl + ct, t1 + 2 * (fl + ct)]
    lands = [t + fl for t in tos]
    balls = [0, gap, 2 * gap, 3 * gap]
    F = Flights([(tos[k], lands[k], .96, .92, balls[k] + .15, balls[k + 1] - .15) for k in range(3)])
    tl = lands[-1]
    D = tl + 1.15
    zk = [(0, .905), (.40, .905), (.68, .78), (lands[0] + .10, .80), (lands[1] + .10, .80),
          (tl + .22, .74), (tl + .55, .76), (tl + .80, .84), (tl + 1.0, STAND_Z), (D, STAND_Z)]
    hz = F.z_track(zk, absorb=.85)
    hf = F.fwd_track([(0, 0), (.40, 0), (.68, -.06), (tl + .22, balls[3] - .10), (tl + .55, balls[3] - .10),
                      (tl + 1.0, balls[3]), (D, balls[3])])
    hx = track([(0, -.05), (tl + .6, -.05), (tl + 1.0, 0), (D, 0)])
    lk = [(0, .10), (.40, .10), (.68, .45), (t1, .30)]
    for k in range(3):
        lk += [(tos[k] + fl / 2, .20), (lands[k], .28)]
        if k < 2:
            lk += [(lands[k] + .10, .38), (tos[k + 1], .30)]
    lk += [(tl + .22, .50), (tl + .55, .48), (tl + 1.0, .04), (D, .04)]
    lean = track(lk)

    # Hop leg (R): absolute keys on the ground, a heel-up recovery in the air
    rk, rp = [(0, 0, BZ)], [(0, 0), (.55, 0), (t1, .80)]
    for k in range(3):
        a, b, t0 = balls[k], balls[k + 1], tos[k]
        rk += [(t0, a, BZ), (t0 + fl * .30, a + .22, .24), (t0 + fl * .62, a + .62, .26),
               (t0 + fl * .86, b - .12, .08), (t0 + fl, b, BZ)]
        rp += [(t0 + fl * .3, .9), (t0 + fl * .7, .3), (t0 + fl, .15), (t0 + fl + .09, .05)]
        if k < 2:
            rp += [(tos[k + 1], .80)]
    rk += [(D, balls[3], BZ)]
    rp += [(tl + .12, 0), (D, 0)]
    rf, rz, rpitch = track([(t, f) for t, f, _ in rk]), track([(t, z) for t, _, z in rk]), track(rp)

    # Free leg (L): knee drives forward in the air, sweeps back on contact; placed relative to the hip
    ofk = [(0, -.14), (.40, -.14), (.68, -.24), (t1, -.10)]
    ozk = [(0, .70), (.40, .70), (.68, .62), (t1, .58)]
    for k in range(3):
        ofk += [(tos[k] + fl * .55, .30), (lands[k], .14)]
        ozk += [(tos[k] + fl * .55, .45), (lands[k], .52)]
        if k < 2:
            ofk += [(lands[k] + .12, -.18), (tos[k + 1], -.05)]
            ozk += [(lands[k] + .12, .62), (tos[k + 1], .56)]
    ofk += [(tl + .22, .14), (tl + .55, .12), (tl + .80, .10), (D, .10)]
    ozk += [(tl + .22, .50), (tl + .55, .52)]
    of, oz = track(ofk), track(ozk)
    lz_down = track([(0, 0), (tl + .55, 0), (tl + .80, 1), (D, 1)])
    lp = track([(0, .5), (tl + .55, .5), (tl + .80, 0), (D, 0)])

    sk = [(0, .15), (.40, .15), (.68, -.80), (t1, 1.15)]
    for k in range(3):
        sk += [(tos[k] + fl * .55, 1.1), (lands[k], .5)]
        if k < 2:
            sk += [(lands[k] + .12, -.5), (tos[k + 1], 1.1)]
    sk += [(tl + .22, .80), (tl + .55, .75), (tl + 1.0, .1), (D, .1)]
    sw = track(sk)
    el = track([(0, .3), (.68, .35), (tl, .45), (tl + .55, .6), (tl + 1.0, .15), (D, .15)])

    def at(t):
        l = lean(t)
        x, f, z = hx(t), hf(t), hz(t)
        k = lz_down(t)
        free_f = f + of(t)
        free_z = max(BZ, z - oz(t))
        lb = ((x + .17) * (1 - k) + .12 * k, free_f * (1 - k) + (balls[3]) * k, free_z * (1 - k) + BZ * k)
        feet = {'R': dict(ball=(-.12, rf(t), rz(t)), pitch=rpitch(t)),
                'L': dict(ball=lb, pitch=lp(t), toe_follow=.4)}
        return pose(x, f, z, l, feet, sym_arms(sw(t), el(t), l))
    return dict(slug='single-leg-bounds', duration=D, view='side', at=at, fade=True, phases=[
        dict(phase='ready', at=0.0, cue='Balance on one leg, soft knee'),
        dict(phase='load', at=.40, cue='Sink and swing your arms back'),
        dict(phase='bound', at=t1, cue='Drive the free knee up and forward'),
        dict(phase='contact', at=lands[0], cue='Land on the same foot, under your hip'),
        dict(phase='rhythm', at=tos[1] + .1, cue='Push off again. Stay tall'),
        dict(phase='land', at=tl, cue='Stick the final landing'),
        dict(phase='reset', at=tl + .55, cue='Both feet down, reset'),
    ])


ALL = [snap_down, pogo_hops, squat_jump, lateral_bounds, hurdle_hops, box_jump, broad_jump, depth_jump, single_leg_bounds]
