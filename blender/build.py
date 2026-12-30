"""Build the Plyo athlete, its props and all move animations.

  blender -b --factory-startup -P blender/build.py -- [options]

Options:
  --out DIR          where plyo-athlete.glb and moves-anim.json go (default: assets/)
  --only a,b         animate only these slugs
  --sheet DIR        render a contact sheet of key frames per move (QA)
  --mp4 DIR          render each move to an MP4 with the soft studio lighting
  --blend FILE       also save the .blend for hand-tweaking in Blender
  --posters DIR      render a transparent WebP still of each move's key moment (card art)
"""
import sys, os, json
from math import radians
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bpy
import bmesh
from mathutils import Vector, Matrix
import rig as R
import character, studio, moves as M

FPS = 60


def args():
    a = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
    o = {'out': os.path.join(HERE, '..', 'assets'), 'only': None, 'sheet': None, 'mp4': None, 'blend': None, 'posters': None}
    i = 0
    while i < len(a):
        k = a[i].lstrip('-')
        o[k] = a[i + 1]
        i += 2
    if o['only']:
        o['only'] = o['only'].split(',')
    return o


# ----------------------------------------------------------------------------
# Props
# ----------------------------------------------------------------------------
def prop_material(name, rgb, rough):
    return character.make_material(bpy, name, rgb, rough)


def make_box(name, center_y, h, depth, width=.76, mats=None):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co = Vector((v.co.x * width, v.co.y * depth, (v.co.z + .5) * h))
    bmesh.ops.bevel(bm, geom=list(bm.edges), offset=.018, segments=3, affect='EDGES')
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    ob.location = (0, center_y, 0)
    me.materials.append(mats['box'])
    me.materials.append(mats['box_top'])
    for p in me.polygons:
        p.use_smooth = False
        p.material_index = 1 if p.normal.z > .9 else 0
    return ob


def make_hurdle(name, y, h, mats):
    bm = bmesh.new()

    def bar(a, b, r):
        a, b = Vector(a), Vector(b)
        d = b - a
        res = bmesh.ops.create_cone(bm, cap_ends=True, segments=16, radius1=r, radius2=r, depth=d.length)
        rot = d.to_track_quat('Z', 'Y').to_matrix().to_4x4()
        rot.translation = (a + b) / 2
        bmesh.ops.transform(bm, matrix=rot, verts=res['verts'])
    w = .40
    for s in (1, -1):
        bar((s * w, 0, 0), (s * w, 0, h), .012)                # uprights
        bar((s * w, -.14, .01), (s * w, .14, .01), .012)        # feet
    bar((-w, 0, h - .012), (w, 0, h - .012), .016)              # crossbar
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    ob.location = (0, y, 0)
    me.materials.append(mats['hurdle'])
    me.materials.append(mats['hurdle_bar'])
    for p in me.polygons:
        p.use_smooth = True
        p.material_index = 1 if p.center.z > h - .04 else 0
    return ob


def prop_y(fwd):
    """Props are placed in 'ball' coordinates, like the feet."""
    return -(fwd + M.BALL_AHEAD)


# ----------------------------------------------------------------------------
# Animation
# ----------------------------------------------------------------------------
def basis_from_world(rig, transforms):
    """Analytic pose: armature-space pose matrices -> local matrix_basis, no depsgraph needed."""
    out, pose = {}, {}
    for name in R.ORDER:
        b = rig.data.bones[name]
        P = transforms[name] @ b.matrix_local
        pose[name] = P
        if b.parent:
            rest_rel = b.parent.matrix_local.inverted() @ b.matrix_local
            out[name] = rest_rel.inverted() @ pose[b.parent.name].inverted() @ P
        else:
            out[name] = b.matrix_local.inverted() @ P
    return out


def key_move(rig, mv):
    act = bpy.data.actions.new(mv['slug'])
    rig.animation_data_create()
    rig.animation_data.action = act
    n = int(round(mv['duration'] * FPS))
    lo, hi = Vector((1e9,) * 3), Vector((-1e9,) * 3)
    contacts = []
    for f in range(n + 1):
        t = min(mv['duration'], f / FPS)
        tr, contact = R.solve(mv['at'](t))
        mb = basis_from_world(rig, tr)
        for name in R.ORDER:
            pb = rig.pose.bones[name]
            pb.rotation_mode = 'QUATERNION'
            loc, rot, _ = mb[name].decompose()
            pb.rotation_quaternion = rot
            pb.keyframe_insert('rotation_quaternion', frame=f)
            if name == 'hips':
                pb.location = loc
                pb.keyframe_insert('location', frame=f)
        # bounds of the whole figure (head top, hands, feet)
        pts = [tr['head'] @ R.J['head_end']] + [tr[f'hand.{s}'] @ R.J[f'hand_end.{s}'] for s in 'LR'] + \
              [tr[f'toe.{s}'] @ R.J[f'toe.{s}'] for s in 'LR'] + [tr['hips'] @ R.J['hip']]
        for p in pts:
            lo = Vector(map(min, lo, p))
            hi = Vector(map(max, hi, p))
        contacts.append({s: bool(contact[s]['grounded']) for s in 'LR'})
    # quaternion continuity + linear interpolation (samples are dense)
    for fc in _fcurves(act):
        for kp in fc.keyframe_points:
            kp.interpolation = 'LINEAR'
    rig.animation_data.action = None
    track = rig.animation_data.nla_tracks.new()
    track.name = mv['slug']
    strip = track.strips.new(mv['slug'], 0, act)
    strip.name = mv['slug']
    track.mute = True
    return act, (lo, hi), n


def _fcurves(act):
    if hasattr(act, 'fcurves') and len(getattr(act, 'fcurves', [])):
        return list(act.fcurves)
    out = []
    for layer in getattr(act, 'layers', []):
        for strip in layer.strips:
            for bag in strip.channelbags:
                out += list(bag.fcurves)
    return out


def to_three(v):
    """Blender (x, y, z) -> three.js/glTF (x, z, -y)."""
    return [round(v.x, 3), round(v.z, 3), round(-v.y, 3)]


# ----------------------------------------------------------------------------
def main():
    o = args()
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob)
    sc = bpy.context.scene
    sc.render.fps = FPS

    rig = R.build_armature(bpy)
    body, shoes, mats = character.build(bpy, rig)
    pm = {
        'box': prop_material('box', (0.34, 0.33, 0.31), .75),
        'box_top': prop_material('box_top', (0.50, 0.48, 0.44), .9),
        'hurdle': prop_material('hurdle', (0.92, 0.92, 0.90), .5),
        'hurdle_bar': prop_material('hurdle_bar', character.PALETTE['shoe'], .45),
    }

    selected = [f() for f in M.ALL]
    if o['only']:
        selected = [m for m in selected if m['slug'] in o['only']]

    meta = {'fps': FPS, 'moves': {}}
    props = []
    for mv in selected:
        print('ANIMATE', mv['slug'])
        act, (lo, hi), n = key_move(rig, mv)
        prop_names = []
        for i, p in enumerate(mv.get('props', [])):
            name = f"prop__{mv['slug']}__{i}"
            if p['kind'] == 'box':
                ob = make_box(name, prop_y(p['fwd']), p['height'], p['depth'], mats=pm)
            else:
                ob = make_hurdle(name, prop_y(p['fwd']), p['height'], pm)
            props.append((mv['slug'], ob))
            prop_names.append(name)
            # include props in the framing
            hi.z = max(hi.z, p['height'])
            y0 = prop_y(p['fwd'])
            lo.y, hi.y = min(lo.y, y0 - .35), max(hi.y, y0 + .35)
        lo3, hi3 = to_three(lo), to_three(hi)
        meta['moves'][mv['slug']] = {
            'duration': mv['duration'],
            'frames': n,
            'view': mv['view'],
            'fade': bool(mv.get('fade')),
            'props': prop_names,
            'phases': [{'phase': p['phase'], 'at': round(p['at'], 3), 'cue': p['cue']} for p in mv['phases']],
            'bounds': {'min': [min(a, b) for a, b in zip(lo3, hi3)], 'max': [max(a, b) for a, b in zip(lo3, hi3)]},
        }

    os.makedirs(o['out'], exist_ok=True)
    if not o['only'] or o.get('export') == 'yes':
        # rest pose for export
        for pb in rig.pose.bones:
            pb.matrix_basis = Matrix.Identity(4)
        for tr in rig.animation_data.nla_tracks:
            tr.mute = False
        sc.frame_set(0)
        bpy.ops.object.select_all(action='DESELECT')
        for ob in [rig, body, *shoes] + [p for _, p in props]:
            ob.select_set(True)
        glb = os.path.join(o['out'], 'plyo-athlete.glb')
        bpy.ops.export_scene.gltf(
            filepath=glb, export_format='GLB', use_selection=True,
            export_animations=True, export_animation_mode='NLA_TRACKS', export_force_sampling=True,
            export_frame_step=1, export_def_bones=True, export_optimize_animation_size=True,
            export_anim_slide_to_zero=True, export_skins=True, export_influence_nb=4,
            export_morph=False, export_lights=False, export_cameras=False, export_yup=True,
            export_apply=False, export_materials='EXPORT', export_extras=False,
            export_reset_pose_bones=True)
        with open(os.path.join(o['out'], 'moves-anim.json'), 'w') as fh:
            json.dump(meta, fh, indent=1)
        print('EXPORTED', glb, os.path.getsize(glb))
        for tr in rig.animation_data.nla_tracks:
            tr.mute = True

    if o['blend']:
        bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(o['blend']))

    if o['sheet'] or o['mp4']:
        render(o, rig, selected, props, meta)
    if o['posters']:
        posters(o, rig, selected, props, meta)


POSTER = {'snap-down': (1.55, 60), 'pogo-hops': (.75, 35), 'squat-jump': (1.19, 35), 'lateral-bounds': (.72, 20),
          'hurdle-hops': (1.02, 70), 'box-jump': (1.32, 62), 'broad-jump': (1.27, 75), 'depth-jump': (1.49, 55),
          'single-leg-bounds': (.93, 70), 'lunge-knee-drive': (2.30, 65),
          'deficit-lunge-knee-drive': (1.47, 65), 'speed-skaters': (1.45, 30)}


def posters(o, rig, selected, props, meta):
    sc = bpy.context.scene
    if not sc.camera:
        studio.setup(bpy, res=(640, 640), samples=48, transparent=True)
    cam = sc.camera
    sc.render.film_transparent = True
    sc.render.resolution_x = sc.render.resolution_y = 640
    floor = bpy.data.objects.get('StudioFloor')
    if floor:
        floor.hide_render = True
    sc.render.image_settings.file_format = 'WEBP'
    sc.render.image_settings.color_mode = 'RGBA'
    sc.render.image_settings.quality = 82
    os.makedirs(o['posters'], exist_ok=True)
    for mv in selected:
        t, yaw = POSTER[mv['slug']]
        show_props(props, mv['slug'])
        for tr in rig.animation_data.nla_tracks:
            tr.mute = tr.name != mv['slug']
        sc.frame_set(int(round(t * FPS)))
        bpy.context.view_layer.update()
        # frame the athlete (plus nearby props) at this instant
        hips = rig.matrix_world @ rig.pose.bones['hips'].head
        c = Vector((hips.x, hips.y, max(1.0, hips.z + .12)))
        if mv.get('props'):
            ys = [prop_y(p['fwd']) for p in mv['props']]
            c.y = (c.y + sum(ys) / len(ys)) / 2
        studio.aim(cam, yaw, center=c, half_h=1.24, half_w=1.0, height=.15)
        sc.render.filepath = os.path.join(o['posters'], f"{mv['slug']}.webp")
        bpy.ops.render.render(write_still=True)


def show_props(props, slug):
    for s, ob in props:
        ob.hide_render = s != slug
        ob.hide_viewport = s != slug


VIEW_YAW = {'side': 90, 'front': 0, 'three-quarter': 35}


def render(o, rig, selected, props, meta):
    sc = bpy.context.scene
    cam, floor = studio.setup(bpy, res=(960, 600) if o['sheet'] else (1280, 1080), samples=16 if o['sheet'] else 48)
    for mv in selected:
        m = meta['moves'][mv['slug']]
        show_props(props, mv['slug'])
        for tr in rig.animation_data.nla_tracks:
            tr.mute = tr.name != mv['slug']
        b0 = Vector(m['bounds']['min'])
        b1 = Vector(m['bounds']['max'])
        yaw = VIEW_YAW[mv['view']]
        # three (x, y, z) -> blender (x, -z, y)
        lo = Vector((b0.x, -b1.z, 0.0))
        hi = Vector((b1.x, -b0.z, b1.y))
        center = Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, hi.z / 2))
        from math import sin, cos
        ry = radians(yaw)
        # horizontal extent as seen from this yaw
        ext = abs((hi.x - lo.x) / 2 * cos(ry)) + abs((hi.y - lo.y) / 2 * sin(ry)) + .35
        half_h = hi.z / 2 + .18
        if o['sheet']:
            os.makedirs(o['sheet'], exist_ok=True)
            n = 10
            # extra frames around each phase start
            ts = sorted(set([p['at'] for p in m['phases']] + [m['duration'] * k / n for k in range(n)]))
            for i, t in enumerate(ts):
                sc.frame_set(int(round(t * FPS)))
                studio.aim(cam, yaw, center=center, half_h=half_h, half_w=ext)
                sc.render.filepath = os.path.join(o['sheet'], f"{mv['slug']}_{i:02d}.png")
                bpy.ops.render.render(write_still=True)
        if o['mp4']:
            os.makedirs(o['mp4'], exist_ok=True)
            studio.aim(cam, yaw, center=center, half_h=half_h, half_w=ext)
            sc.frame_start, sc.frame_end = 0, m['frames']
            sc.render.fps = 30
            sc.frame_step = 2
            sc.render.image_settings.media_type = 'VIDEO' if hasattr(sc.render.image_settings, 'media_type') else None
            sc.render.image_settings.file_format = 'FFMPEG'
            sc.render.ffmpeg.format = 'MPEG4'
            sc.render.ffmpeg.codec = 'H264'
            sc.render.ffmpeg.constant_rate_factor = 'HIGH'
            sc.render.filepath = os.path.join(o['mp4'], f"{mv['slug']}.mp4")
            bpy.ops.render.render(animation=True)


main()
