"""blender -b -t 4 -P examples/casas_barrio_render.py -- /tmp/cases/base/*.glb"""
import math
from pathlib import Path
import sys

import bpy
from mathutils import Vector

for arg in sys.argv[sys.argv.index("--") + 1:]:
    path = Path(arg).resolve()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(path))
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 14
    scene.cycles.max_bounces = 2
    scene.cycles.use_denoising = False
    scene.render.resolution_x, scene.render.resolution_y = 960, 600
    scene.render.resolution_percentage = 100
    scene.world = bpy.data.worlds.new("Sky")
    scene.world.color = (0.68, 0.81, 1.0)
    bpy.ops.object.light_add(type="SUN", rotation=(math.radians(-36 if path.stem != "sydney" else 36), math.radians(-28), 0))
    bpy.context.object.data.energy = 3.5
    bpy.ops.object.camera_add()
    cam = scene.camera = bpy.context.object
    eye, target = {
        "nunoa": ((-12, 9, 1.75), (1, 20, 2.7)),
        "anfield": ((-10, -19, 1.75), (-7, -9, 2.7)),
        "sydney": ((-32, 15, 1.75), (-23, 2, 3)),
    }[path.stem]
    for view in ("calle", "aerea"):
        cam.data.type = "ORTHO" if view == "aerea" else "PERSP"
        cam.data.lens = 23
        cam.data.ortho_scale = 61
        focus = Vector(target)
        cam.location = focus + Vector((26, 55 if path.stem == "sydney" else -55, 48)) if view == "aerea" else eye
        cam.rotation_euler = (focus - cam.location).to_track_quat("-Z", "Y").to_euler()
        scene.render.image_settings.file_format = "JPEG"
        scene.render.filepath = str(path.with_name(path.stem + "-" + view + ".jpg"))
        bpy.ops.render.render(write_still=True)
