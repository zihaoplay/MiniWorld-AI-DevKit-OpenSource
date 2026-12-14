from pathlib import Path

import bpy
from mathutils import Matrix, Vector


def studio(samples=4):
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 2
    scene.cycles.diffuse_bounces = 1
    scene.cycles.glossy_bounces = 1
    scene.render.film_transparent = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "8"
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.view_settings.exposure = 0.1
    scene.world = bpy.data.worlds.new("Pearly")
    scene.world.use_nodes = True
    nt = scene.world.node_tree
    bg = nt.nodes.get("Background")
    env = nt.nodes.new("ShaderNodeTexEnvironment")
    env.image = bpy.data.images.load(
        str(Path(bpy.utils.system_resource("DATAFILES")) / "studiolights" / "world" / "studio.exr")
    )
    nt.links.new(env.outputs[0], bg.inputs[0])
    bg.inputs[1].default_value = 0.65
    for u, v, w, power, size, h, col in [
        (1.2, -0.75, 1.55, 45, 1.6, 0.72, (1, 0.94, 0.85)),
        (-1.4, 0.22, 1.35, 65, 1.7, 0.65, (0.8, 0.9, 1)),
        (0.1, 1.26, 0.3, 29, 0.8, 0.28, (1, 0.76, 0.53)),
        (0.1, -1.55, -0.8, 24, 1.3, 0.35, (0.65, 0.79, 1)),
        (0.96, 0.05, -1.6, 18, 1.8, 0.55, (0.65, 0.8, 1)),
    ]:
        light = bpy.data.lights.new("Softbox", "AREA")
        light.energy = power
        light.shape = "RECTANGLE"
        light.size = size
        light.size_y = h
        light.color = col
        ob = bpy.data.objects.new("Softbox", light)
        scene.collection.objects.link(ob)
        ob.location = (u, v, w)
        ob.rotation_euler = (-ob.location).to_track_quat("-Z", "Y").to_euler()
    camera = bpy.data.cameras.new("Camera")
    camera.type = "ORTHO"
    camera.sensor_fit = "HORIZONTAL"
    cam = bpy.data.objects.new("Camera", camera)
    scene.collection.objects.link(cam)
    scene.camera = cam
    bpy.context.view_layer.update()
    pts = [o.matrix_world @ v.co for o in scene.objects if o.type == "MESH" for v in o.data.vertices]
    return scene, cam, pts


def snap(sc, cam, pts, path, direction, W, H, margin=1.06, zoom=None, turn=0):
    d = Vector(direction).normalized()
    R = (-d).to_track_quat("-Z", "Y").to_matrix() @ Matrix.Rotation(turn, 3, "Z")
    cam.rotation_euler = R.to_euler()
    V = [R.transposed() @ p for p in pts]
    x, y, z = zip(*V)
    center = R @ Vector([(max(a) + min(a)) / 2 for a in [x, y, z]])
    width = margin * max(max(x) - min(x), (max(y) - min(y)) * W / H)
    if zoom:
        center, width = zoom
    cam.location = Vector(center) + d * max(2, max(z) - min(z) + 1)
    cam.data.ortho_scale = width
    sc.render.resolution_x = W
    sc.render.resolution_y = H
    sc.render.resolution_percentage = 100
    sc.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
