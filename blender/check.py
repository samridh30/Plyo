"""Physical sanity checks for every move (runs in plain Blender Python, no rendering).

  blender -b --factory-startup -P blender/check.py

Reports per move: deepest floor penetration, planted-foot slide, clearance over
props, and over-reach (IK had to straighten a leg) frame counts.
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mathutils import Vector
import rig as R, moves as M

HEEL = {s: R.J[f'ankle.{s}'] + Vector((0, .075, -.075)) for s in 'LR'}
FPS = 60
for f in M.ALL:
    mv = f()
    n = int(mv['duration'] * FPS)
    worst_pen, slide, reach = 0.0, 0.0, 0
    clear = {}
    prev = None
    for i in range(n + 1):
        t = i / FPS
        p = mv['at'](t)
        tr, c = R.solve(p)
        pts = {}
        for s in 'LR':
            pts[s] = [tr[f'toe.{s}'] @ R.J[f'toe.{s}'], tr[f'foot.{s}'] @ HEEL[s], tr[f'foot.{s}'] @ R.J[f'ball.{s}']]
            want = Vector(p['feet'][s]['ball'])
            if (c[s]['ball'] - want).length > .01:
                reach += 1
                if '-v' in sys.argv:
                    print('   reach', mv['slug'], s, round(t, 2), round((c[s]['ball'] - want).length, 3))
            for q in pts[s]:
                worst_pen = min(worst_pen, q.z - 0.005)
            if prev and c[s]['grounded'] and prev[s][1]:
                slide = max(slide, (c[s]['ball'].xy - prev[s][0].xy).length * FPS)
        for k, pr in enumerate(mv.get('props', [])):
            y0 = -(pr['fwd'] + M.BALL_AHEAD)
            half = (pr.get('depth', .04)) / 2
            for s in 'LR':
                for q in pts[s]:
                    if y0 - half - .02 < q.y < y0 + half + .02:
                        v = q.z - pr['height']
                        if v < clear.get(k, (9, 0))[0]:
                            clear[k] = (v, round(t, 2))
        prev = {s: (c[s]['ball'].copy(), c[s]['grounded']) for s in 'LR'}
    print(f"{mv['slug']:18s} pen {worst_pen*100:6.1f}cm  slide {slide:5.2f}m/s  overreach {reach:4d}f  "
          f"clear {' '.join(f'{v[0]*100:.0f}cm@{v[1]}' for v in clear.values())}")
