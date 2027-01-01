"""blender -b -t 3 -P examples/residential_render.py -- /absolute/path/to/output"""
import sys
from pathlib import Path

import bpy
from mathutils import Vector

folder = Path(sys.argv[-1])
for city, scale, centre in (("chile", 63, 22), ("berlin", 102, 26), ("marseille", 100, 27)):
    for label in ("before", "after"):
        stem = f"{city}-{label}"
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=str(folder / (stem + ".glb")))
        scene = bpy.context.scene
        for obj in scene.objects:
            if "occonly" in obj.name:
                obj.hide_render = True
        scene.render.engine = "CYCLES"
        scene.cycles.samples = 10
        scene.cycles.use_denoising = False
        scene.render.resolution_x, scene.render.resolution_y = 900, 540
        scene.render.resolution_percentage = 100
        scene.world = bpy.data.worlds.new("Day")
        scene.world.color = (.65, .74, .87)
        bpy.ops.object.light_add(type="SUN", location=(90, -80, 120))
        light = bpy.context.object
        light.data.energy = 3.5
        light.rotation_euler = (-light.location).to_track_quat("-Z", "Y").to_euler()
        bpy.ops.object.camera_add(location=(160, -80, centre + 36))
        camera = scene.camera = bpy.context.object
        camera.rotation_euler = (Vector((0, 0, centre)) - camera.location).to_track_quat("-Z", "Y").to_euler()
        camera.data.type = "ORTHO"
        camera.data.ortho_scale = scale * 900 / 540
        scene.render.filepath = str(folder / (stem + ".png"))
        bpy.ops.render.render(write_still=True)
