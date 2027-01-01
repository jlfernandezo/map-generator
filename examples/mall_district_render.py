"""Blender Cycles. Cámaras en metros locales, sin editar la geometría importada."""
from pathlib import Path
import sys

import bpy
from mathutils import Vector

VIEWS = {
    "marina": [((70, 61, 4.5), (20, 31, 12)), ((140, 148, 125), (-20, 3, 8))],
    "america": [((-5, 124, 2.4), (-3, 70, 11)), ((-145, 176, 128), (0, 43, 9))],
    "alexa": [((33, -33, 3), (-5, -77, 9)), ((-88, 54, 120), (1, -96, 7))],
}
folder = Path(sys.argv[-1])
for name, views in VIEWS.items():
    if not (folder / (name + ".glb")).exists():
        continue
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(folder / (name + ".glb")))
    scene = bpy.context.scene
    for obj in scene.objects:
        if "occonly" in obj.name or "colonly" in obj.name:
            obj.hide_render = True
    scene.world = bpy.data.worlds.new("Day")
    world = scene.world
    world.use_nodes = True
    sky = world.node_tree.nodes.new('ShaderNodeTexSky')
    sky.sky_type = 'NISHITA'
    sky.sun_elevation = .72
    sky.sun_rotation = 2.6
    sky.sun_disc = False
    world.node_tree.links.new(sky.outputs[0], world.node_tree.nodes['Background'].inputs[0])
    world.node_tree.nodes['Background'].inputs[1].default_value = .23
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.object
    sun.data.energy = 3.2
    sun.data.angle = .12
    sun.rotation_euler = Vector((-26, -30, -42)).to_track_quat('-Z', 'Y').to_euler()
    bpy.ops.object.camera_add()
    scene.camera = bpy.context.object
    scene.camera.data.lens = 30
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = 5
    scene.cycles.max_bounces = 3
    scene.cycles.use_denoising = False
    scene.render.resolution_x, scene.render.resolution_y = 960, 540
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "JPEG"
    scene.render.image_settings.quality = 92
    for angle, (eye, target) in zip(("street", "air"), views):
        scene.camera.location = Vector(eye)
        scene.camera.rotation_euler = (Vector(target) - Vector(eye)).to_track_quat('-Z', 'Y').to_euler()
        scene.render.filepath = str(folder / f"{name}-{angle}.jpg")
        bpy.ops.render.render(write_still=True)
