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
    if path.stem in ("nantes", "east", "north", "control", "leuven"):
        bpy.context.object.rotation_euler = (math.radians(-31), math.radians(-36), 0)
        scene.view_settings.exposure = 1.15
    bpy.ops.object.camera_add()
    cam = scene.camera = bpy.context.object
    eye, target = {
        "nantes": ((31.1707, 30.7156, 2.2), (19.78, 35.95, 2.8)),
        "east": ((-4.167, 45.342, 2.27), (-9.68, 60.01, 3.2)),
        "north": ((-40.541, 17.81, 2.2), (-50.05, 31.48, 3.2)),
        "control": ((2.613, -58.6755, 2.2), (-6.35, -55.44, 2.7)),
        "leuven": ((46.8743, 41.1103, 2.2), (41.42, 32.95, 3.2)),
        "nunoa": ((-22, 6, 1.75), (-7, 22, 2.5)),
        "anfield": ((-8, -21, 1.75), (-5, -9, 2.6)),
        "sydney": ((-31, 17, 1.75), (-23, 4, 3.6)),
    }[path.stem]
    for view in (("calle",) if path.stem in ("control", "leuven") else ("calle", "aerea", "planta")):
        cam.data.type = "ORTHO" if view == "aerea" else "PERSP"
        cam.data.lens = 23
        cam.data.ortho_scale = 61
        focus = Vector(target)
        cam.location = focus + Vector((26, 55 if path.stem == "sydney" else -55, 48)) if view == "aerea" else eye
        if path.stem in ("nantes", "east", "north", "control", "leuven") and view == "aerea":
            cam.location = focus + Vector((28, -17, 58))
            cam.data.ortho_scale = 48
        cam.rotation_euler = (focus - cam.location).to_track_quat("-Z", "Y").to_euler()
        if view == "planta":
            cam.data.type = "ORTHO"
            cam.data.ortho_scale = 140 if path.stem in ("nantes", "east", "north", "control", "leuven") else 110
            cam.location = (0, 0, 110)
            cam.rotation_euler = (0, 0, 0)
            scene.render.resolution_x = scene.render.resolution_y = 800
        scene.render.image_settings.file_format = "JPEG"
        scene.render.filepath = str(path.with_name(path.stem + "-" + view + ".jpg"))
        bpy.ops.render.render(write_still=True)
