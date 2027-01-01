"""blender -b -t 4 -P examples/casas_render.py -- /tmp/cases/base/*.glb"""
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
    scene.cycles.samples = 10
    scene.cycles.max_bounces = 2
    scene.cycles.use_denoising = False
    scene.render.resolution_x, scene.render.resolution_y = 768, 512
    scene.render.resolution_percentage = 100
    scene.world = bpy.data.worlds.new("Sky")
    scene.world.color = (0.60, 0.69, 0.80)
    bpy.ops.object.light_add(type="SUN", rotation=(math.radians(30), math.radians(-32), 0))
    bpy.context.object.data.energy = 3.5
    bpy.ops.object.camera_add()
    cam = scene.camera = bpy.context.object
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 64 if path.stem == "nunoa" else 48
    cam.location = (30, -62, 58)
    cam.rotation_euler = (Vector((0, 0, 4)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    if path.stem == "sydney":
        cam.location += Vector((-24, -14, 0))
    scene.render.image_settings.file_format = "JPEG"
    scene.render.filepath = str(path.with_suffix(".jpg"))
    bpy.ops.render.render(write_still=True)
