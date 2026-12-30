"""Render the athlete from a few angles in rest pose and a test pose.
blender -b --factory-startup -P preview_character.py -- OUTDIR"""
import sys, os
from math import radians
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy
import rig as R
import character, studio

out = sys.argv[sys.argv.index('--') + 1]
os.makedirs(out, exist_ok=True)
for ob in list(bpy.data.objects):
    bpy.data.objects.remove(ob)

arm = R.build_armature(bpy)
body, shoes, mats = character.build(bpy, arm)
print('FACES', len(body.data.polygons), [len(s.data.polygons) for s in shoes])
cam, floor = studio.setup(bpy, res=(700, 900), samples=24)

poses = {'rest': None}
squat = {
    'hip': (0, 0.13, 0.62), 'lean': 0.62,
    'feet': {'L': {'ball': (0.13, -0.11, R.BALL_Z)}, 'R': {'ball': (-0.13, -0.11, R.BALL_Z)}},
    'arms': {'L': {'swing': radians(-55), 'elbow': radians(20)}, 'R': {'swing': radians(-55), 'elbow': radians(20)}},
}
reach = {
    'hip': (0, 0.0, 0.97), 'lean': 0.05,
    'feet': {'L': {'ball': (0.12, -0.11, R.BALL_Z), 'pitch': 0.5}, 'R': {'ball': (-0.12, -0.11, R.BALL_Z), 'pitch': 0.5}},
    'arms': {'L': {'swing': radians(165), 'elbow': radians(10)}, 'R': {'swing': radians(165), 'elbow': radians(10)}},
}
poses['squat'] = squat
poses['reach'] = reach
which = sys.argv[sys.argv.index('--') + 2:] or ['rest', 'squat', 'reach']
for name in which:
    p = poses[name]
    if p:
        tr, _ = R.solve(p)
        R.apply(bpy, arm, tr)
    for yaw in (0, 35, 90):
        studio.aim(cam, yaw, center=(0, 0, 0.95), half_h=1.05)
        bpy.context.scene.render.filepath = os.path.join(out, f'{name}_{yaw:03d}.png')
        bpy.ops.render.render(write_still=True)
