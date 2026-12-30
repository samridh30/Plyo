"""Humanizer: turns authored key poses into motion that reads as a real person.

moves.py choreographs each move as clean key poses: right for coaching, but a
body that hits every key on the same beat and freezes in every hold looks like
a puppet. This pass runs over the whole move and adds what motion capture
gets for free. The feet are never touched: they stay planted exactly where the
move put them and the leg IK absorbs the small hip sway, shift and turn, so floor
contact, foot slide and the physics checks hold:

  follow-through   chest, head and arms track their keys through damped
                   springs, so they lag a touch when a movement starts and
                   overshoot then settle when it stops
  inertia          the upper body reacts to the hips' real acceleration:
                   it jolts on landings and take-offs, floats slightly in
                   free fall, and lags behind lateral and forward pushes
  gaze             the head steadies itself against trunk wobble
  counter-rotation the pelvis turns with the forward leg, the chest twists toward
                   the forward arm
  weight shift     the hips drift over the standing foot before the other lifts
  asymmetry        left and right arms differ slightly in timing and stiffness
  toes             toes only curl once the forefoot has left the surface
  life             breathing, postural sway and small head and arm
                   corrections whenever the body is still, larger on one leg

Every periodic term repeats a whole number of times per move, so looping
moves stay seamless.
"""
from math import pi
import numpy as np
from rig import BALL_Z

HZ = 240
ARM_KEYS = ('swing', 'abd', 'elbow', 'elev', 'cross')
# channel: (spring frequency rad/s, damping ratio)
CH = ['lean', 'roll', 'head', 'twist'] + [f'{s}.{k}' for s in 'LR' for k in ARM_KEYS]
SPRING = {'lean': (16, .55), 'roll': (15, .55), 'head': (19, .50), 'twist': (13, .60),
          'swing': (24, .50), 'abd': (20, .50), 'elbow': (22, .45), 'elev': (18, .50), 'cross': (20, .50)}
# how far (radians) each channel may stray from its key; deviations are soft-clipped
LIMIT = {'lean': .10, 'roll': .08, 'head': .10, 'twist': .25, 'swing': .22, 'abd': .12, 'elbow': .25,
         'elev': .06, 'cross': .12}
STIFF = {'L': 1.0, 'R': .92}           # right arm a touch looser than the left
DELAY = {'L': -.010, 'R': .012}        # and they don't fire on exactly the same frame


def _noise(ts, D, seed, fmin=.18, n=3):
    """Smooth zero-mean noise in [-1, 1] that repeats exactly every D seconds."""
    rng = np.random.default_rng(seed)
    k0 = max(1, int(round(fmin * D)))
    out = np.zeros_like(ts)
    tot = 0.0
    for j in range(n):
        k = k0 + j + (j * j) // 2
        a = 1.0 / (1 + j)
        out += a * np.sin(2 * pi * k * ts / D + rng.uniform(0, 2 * pi))
        tot += a
    return out / tot


def _lowpass(a, dt, tau):
    """Zero-phase exponential smoothing (forward then backward)."""
    k = dt / (tau + dt)
    y = np.asarray(a, float).copy()
    for i in range(1, len(y)):
        y[i] = y[i - 1] + k * (y[i] - y[i - 1])
    for i in range(len(y) - 2, -1, -1):
        y[i] = y[i + 1] + k * (y[i] - y[i + 1])
    return y


def _follow(x, F, w, z, dt, passes, loop):
    """Lead-compensated spring: tracks ramps exactly, so it never just delays the
    move. It lags only when the key motion accelerates and overshoots when it
    brakes. F is an extra acceleration (inertial forcing)."""
    xd = np.gradient(x, dt, axis=0)
    y, v = x[0].copy(), xd[0].copy()
    out = np.empty_like(x)
    n = len(x)
    for p in range(passes):
        last = p == passes - 1
        for i in range(n if last or not loop else n - 1):
            acc = w * w * (x[i] - y) + 2 * z * w * (xd[i] - v) + F[i]
            v += acc * dt
            y += v * dt
            out[i] = y
    if loop:
        out[-1] = out[0]
    return out


def humanize(mv):
    base, D = mv['at'], mv['duration']
    loop = not mv.get('fade')
    n = max(2, int(round(D * HZ)))
    ts = np.linspace(0, D, n + 1)
    dt = D / n
    poses = [base(t) for t in ts]

    hip = np.array([p['hip'] for p in poses], float)
    lean0 = np.array([p.get('lean', 0.0) for p in poses])
    pelvis = np.array([p.get('pelvis', p.get('lean', 0.0) * .7) for p in poses])
    head0 = np.array([p.get('head', -p.get('lean', 0.0) * .55) for p in poses])
    roll0 = np.array([p.get('roll', 0.0) for p in poses])
    twist0 = np.array([p.get('twist', 0.0) for p in poses])

    def arm_series(side):
        a = np.array([[p['arms'][side].get(k, 0.0) for k in ARM_KEYS] for p in poses])
        tq = ts + DELAY[side]
        tq = np.mod(tq, D) if loop else np.clip(tq, 0, D)
        return np.stack([np.interp(tq, ts, a[:, j]) for j in range(len(ARM_KEYS))], 1)
    arms = {s: arm_series(s) for s in 'LR'}

    # counter-rotation: chest turns toward the forward arm
    twist_t = twist0 + np.clip(.12 * (arms['R'][:, 0] - arms['L'][:, 0]), -.25, .25)

    X = np.column_stack([lean0, roll0, head0, twist_t, arms['L'], arms['R']])
    W = np.array([SPRING[c.split('.')[-1]][0] * (STIFF[c[0]] if '.' in c else 1) for c in CH])
    Z = np.array([SPRING[c.split('.')[-1]][1] for c in CH])

    # hip acceleration (m/s^2): up, forward, toward +x (the athlete's left)
    acc = np.gradient(np.gradient(hip, dt, axis=0), dt, axis=0)
    # impacts are near-instant in the keys; real tissue spreads them over ~30 ms
    acc = np.column_stack([np.clip(_lowpass(acc[:, k], dt, .03), -45, 45) for k in range(3)])
    a_up, a_fwd, a_x = acc[:, 2], -acc[:, 1], acc[:, 0]

    F = np.zeros_like(X)
    i = {c: k for k, c in enumerate(CH)}
    F[:, i['lean']] = .45 * a_up * (np.sin(lean0) + .15) - .30 * a_fwd
    F[:, i['roll']] = -.40 * a_x
    F[:, i['head']] = .22 * a_up
    for s, sg in (('L', 1), ('R', -1)):
        sw_world = arms[s][:, 0] + lean0
        F[:, i[f'{s}.swing']] = -.90 * a_up * np.sin(sw_world) - .45 * a_fwd * np.cos(sw_world)
        F[:, i[f'{s}.abd']] = -sg * .45 * a_x + .12 * np.maximum(0, -a_up)
        F[:, i[f'{s}.elev']] = -.15 * a_up
        # the forearm lags the upper arm: elbow opens as the shoulder swings forward
        F[:, i[f'{s}.elbow']] = -.30 * np.gradient(np.gradient(arms[s][:, 0], dt), dt)
    Y = _follow(X, F, W, Z, dt, 3 if loop else 1, loop)
    lim = np.array([LIMIT[c.split('.')[-1]] for c in CH])
    Y = X + lim * np.tanh((Y - X) / lim)

    # ---- life: breathing, sway, small corrections while still ----
    speed = np.linalg.norm(np.gradient(hip, dt, axis=0), axis=1)
    still = np.exp(-(speed / .25) ** 2)
    levels = [BALL_Z] + [BALL_Z + p['height'] for p in mv.get('props', []) if p['kind'] == 'box']

    def grounded(side):
        z = np.array([p['feet'][side]['ball'][2] for p in poses])
        return np.min([np.abs(z - l) for l in levels], axis=0) < .01
    gL, gR = grounded('L'), grounded('R')
    single = (gL ^ gR).astype(float)
    double = (gL & gR).astype(float)
    env = _lowpass(still * (double + 1.9 * single), dt, .22)
    env1 = _lowpass(still * single, dt, .22)

    seed = sum(map(ord, mv['slug']))
    nb = max(1, int(round(D / 3.4)))
    breath = np.sin(2 * pi * nb * ts / D)
    sway_x = .0055 * env * _noise(ts, D, seed + 1)
    sway_f = .0040 * env * _noise(ts, D, seed + 2)

    lean = Y[:, i['lean']] - .006 * breath
    dlean = lean - lean0
    droll = Y[:, i['roll']] - roll0
    head = Y[:, i['head']] - .6 * dlean + .014 * env * _noise(ts, D, seed + 3)
    head_roll = -.6 * droll - .25 * roll0 + .010 * env * _noise(ts, D, seed + 4)
    head_yaw = .035 * env * _noise(ts, D, seed + 5, fmin=.12)
    twist = np.clip(Y[:, i['twist']], -.3, .3)

    out_arms = {}
    for s, sg in (('L', 1), ('R', -1)):
        a = Y[:, [i[f'{s}.{k}'] for k in ARM_KEYS]].copy()
        a0 = arms[s]
        a[:, 0] += .025 * env * _noise(ts, D, seed + 6 + sg)
        a[:, 1] += .045 * env1 * _noise(ts, D, seed + 8 + sg) + .02 * env * _noise(ts, D, seed + 10 + sg)
        a[:, 1] = np.clip(a[:, 1], np.minimum(a0[:, 1], .02) - .02, None)   # never into the torso
        a[:, 2] = np.clip(a[:, 2], .05, 2.4)
        a[:, 3] = np.clip(a[:, 3] + .012 * breath, -.05, .4)
        out_arms[s] = a

    # pelvis follows the forward foot (a long lunge turns it ~5 deg)
    fy = {s_: np.array([p['feet'][s_]['ball'][1] for p in poses]) for s_ in 'LR'}
    fx = {s_: np.array([p['feet'][s_]['ball'][0] for p in poses]) for s_ in 'LR'}
    pelvis_yaw = _lowpass(np.clip(.10 * (fy['L'] - fy['R']), -.12, .12), dt, .06)
    # weight shift toward the support foot during unhurried single-leg support; the
    # zero-phase smoothing makes it start just before the free foot lifts
    unhurried = np.exp(-(speed / .6) ** 2)
    sup_x = np.where(gR & ~gL, fx['R'], np.where(gL & ~gR, fx['L'], hip[:, 0]))
    shift = np.clip(.35 * (sup_x - hip[:, 0]), -.04, .04) * unhurried
    shift = _lowpass(shift, dt, .12)

    hx = hip[:, 0] + sway_x + shift
    hy = hip[:, 1] - sway_f
    twist = twist - .5 * pelvis_yaw    # chest counter-rotates against the pelvis
    tracks = np.column_stack([hx, hy, lean, droll, head, head_roll, head_yaw, twist, pelvis,
                              out_arms['L'], out_arms['R'], pelvis_yaw])
    if loop:   # ease the last 0.3 s into the first frame so the loop has no seam
        u = np.clip((ts - (D - .3)) / .3, 0, 1)
        tracks += np.outer(u * u * (3 - 2 * u), tracks[0] - tracks[-1])

    def at(t):
        p = base(t)
        v = [float(np.interp(t, ts, tracks[:, j])) for j in range(tracks.shape[1])]
        p['hip'] = (v[0], v[1], p['hip'][2])
        p['lean'], p['twist_roll'], p['head'], p['head_roll'], p['head_yaw'], p['twist'], p['pelvis'] = v[2:9]
        p['pelvis_yaw'] = v[19]
        for k, s in enumerate('LR'):
            vals = v[9 + 5 * k: 14 + 5 * k]
            p['arms'][s] = dict(p['arms'][s], **dict(zip(ARM_KEYS, vals)))
            # toes stay flat until the forefoot clears whatever it stands on, so they never dip into it
            f = p['feet'][s]
            z = f['ball'][2]
            surf = max([l for l in levels if l <= z + .004] or [BALL_Z])
            u = min(1.0, max(0.0, (z - surf - .004) / .066))
            f['toe_follow'] = f.get('toe_follow', .75) * u * u * (3 - 2 * u)
        return p

    out = dict(mv)
    out['at'] = at
    return out
