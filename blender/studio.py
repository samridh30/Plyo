"""Soft studio for previews and MP4 renders: big soft key, cool fill,
lime rim (the site's accent), shadow-catching floor on a near-black set."""
from math import radians, tan, atan
from mathutils import Vector


def setup(bpy, res=(900, 1100), samples=48, transparent=False):
    sc = bpy.context.scene
    sc.render.engine = 'BLENDER_EEVEE'
    sc.render.resolution_x, sc.render.resolution_y = res
    sc.render.resolution_percentage = 100
    sc.render.film_transparent = transparent
    ee = sc.eevee
    for attr, val in (('taa_render_samples', samples), ('use_shadows', True),
                      ('use_raytracing', True), ('fast_gi_method', 'GLOBAL_ILLUMINATION')):
        if hasattr(ee, attr):
            try:
                setattr(ee, attr, val)
            except Exception:
                pass
    sc.view_settings.view_transform = 'AgX'
    for look in ('AgX - Medium High Contrast', 'Medium High Contrast'):
        try:
            sc.view_settings.look = look
            break
        except TypeError:
            pass
    sc.view_settings.exposure = -0.35

    world = bpy.data.worlds.new('PlyoWorld')
    sc.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes['Background']
    bg.inputs['Color'].default_value = (0.006, 0.007, 0.008, 1)
    bg.inputs['Strength'].default_value = 1.0

    def area(name, loc, size, energy, color, target=(0, 0, 1.0)):
        L = bpy.data.lights.new(name, 'AREA')
        L.shape, L.size, L.energy, L.color = 'DISK', size, energy, color
        if hasattr(L, 'spread') and name.startswith('Rim'):
            L.spread = radians(22)
        if hasattr(L, 'shadow_soft_size'):
            L.shadow_soft_size = size / 2
        ob = bpy.data.objects.new(name, L)
        sc.collection.objects.link(ob)
        ob.location = loc
        d = Vector(target) - Vector(loc)
        ob.rotation_euler = d.to_track_quat('-Z', 'Y').to_euler()
        return ob

    area('Key', (2.6, -3.0, 3.6), 3.2, 900, (1.0, 0.96, 0.9))
    area('Fill', (-3.2, -2.4, 1.8), 4.0, 220, (0.85, 0.9, 1.0))
    area('Rim', (-1.6, 2.8, 1.45), 0.8, 300, (0.78, 1.0, 0.24), target=(0, 0, 1.35))
    area('Rim2', (2.4, 2.8, 2.0), 1.6, 260, (0.9, 0.95, 1.0))
    area('Top', (0, 0, 5.0), 3.0, 50, (1, 1, 1), target=(0, 0, 1.0))

    # Floor: dark matte that fades into the backdrop, catches soft contact shadows
    bpy.ops.mesh.primitive_plane_add(size=40, location=(0, 0, 0))
    floor = bpy.context.active_object
    floor.name = 'StudioFloor'
    m = bpy.data.materials.new('floor')
    m.use_nodes = True
    b = m.node_tree.nodes['Principled BSDF']
    b.inputs['Base Color'].default_value = (0.006, 0.0065, 0.007, 1)
    b.inputs['Roughness'].default_value = 0.6
    floor.data.materials.append(m)

    cam_data = bpy.data.cameras.new('Cam')
    cam_data.lens = 70
    cam_data.sensor_height = 24
    cam = bpy.data.objects.new('Cam', cam_data)
    sc.collection.objects.link(cam)
    sc.camera = cam
    return cam, floor


def aim(cam, yaw_deg, center=(0, 0, 1.0), half_h=1.15, half_w=0.6, height=0.25):
    """Orbit camera. yaw 0 = front, 90 = athlete's left side. Fits half_h x half_w (metres)."""
    import bpy
    from math import sin, cos
    sc = bpy.context.scene
    aspect = sc.render.resolution_x / sc.render.resolution_y
    cam.data.sensor_fit = 'VERTICAL'
    fov_v = 2 * atan(cam.data.sensor_height / (2 * cam.data.lens))
    fov_h = 2 * atan(tan(fov_v / 2) * aspect)
    dist = max(half_h / tan(fov_v / 2), half_w / tan(fov_h / 2)) + 0.4
    y = radians(yaw_deg)
    c = Vector(center)
    cam.location = c + Vector((sin(y) * dist, -cos(y) * dist, height))
    cam.rotation_euler = (c - cam.location).to_track_quat('-Z', 'Y').to_euler()
