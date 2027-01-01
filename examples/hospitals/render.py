"""blender -b -P examples/hospitals/render.py -- /tmp/before /tmp/after"""
import sys
from pathlib import Path

import bpy
from mathutils import Vector

for folder in sys.argv[sys.argv.index("--") + 1:]:
    for model in sorted(Path(folder).glob("*/model.glb")):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        scene = bpy.context.scene
        scene.render.engine = "CYCLES"
        scene.cycles.samples = 5
        scene.cycles.max_bounces = 2
        scene.cycles.use_denoising = False
        scene.render.resolution_percentage = 100
        scene.render.resolution_x = 900
        scene.render.resolution_y = 540
        scene.world = bpy.data.worlds.new("Sky")
        scene.world.color = (.73, .83, 1)
        bpy.ops.import_scene.gltf(filepath=str(model))
        for obj in scene.objects:
            if "occonly" in obj.name:
                obj.hide_render = True
        bpy.ops.object.light_add(type="SUN")
        sun = bpy.context.object
        sun.data.energy = 2.4
        sun.rotation_euler = Vector((.4, .65, -1)).to_track_quat("-Z", "Y").to_euler()
        bpy.ops.object.camera_add()
        cam = scene.camera = bpy.context.object
        cam.data.type = "ORTHO"
        scale, elevation, z = {"berlin": (172, .38, 37), "london": (120, .48, 11),
                               "santiago": (400, .98, 5)}[model.parent.name]
        cam.data.ortho_scale = scale
        offset = Vector((.42, -1, elevation)) * scale
        cam.location = Vector((0, 0, z)) + offset
        cam.rotation_euler = (-offset).to_track_quat("-Z", "Y").to_euler()
        scene.render.filepath = str(model.with_suffix(".png"))
        bpy.ops.render.render(write_still=True)
