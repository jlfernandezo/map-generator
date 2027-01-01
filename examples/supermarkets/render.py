"""blender -b -t 4 -P examples/supermarkets/render.py -- /tmp/before /tmp/after"""

import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

for directory in sys.argv[sys.argv.index("--") + 1 :]:
    for city, bearing, size in [("berlin", 133, 65), ("chile", 10, 40), ("london", 218, 78)]:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        scene = bpy.context.scene
        bpy.ops.import_scene.gltf(filepath=str(Path(directory) / (city + ".glb")))
        for obj in list(scene.objects):
            if not obj.name.startswith(("Buildings_", "Details_")):
                obj.hide_render = True
        bpy.ops.mesh.primitive_plane_add(size=300, location=(0, 0, -0.03))
        scene.world = bpy.data.worlds.new("sky")
        scene.world.color = (0.62, 0.7, 0.82)
        angle = math.radians(bearing)
        direction = Vector((math.sin(angle), math.cos(angle), 0.44))
        bpy.ops.object.camera_add(location=direction * 120 + Vector((0, 0, 3)))
        scene.camera = bpy.context.object
        scene.camera.rotation_euler = (-direction).to_track_quat("-Z", "Y").to_euler()
        scene.camera.data.type = "ORTHO"
        scene.camera.data.ortho_scale = size
        scene.camera.data.clip_end = 500
        bpy.ops.object.light_add(type="SUN")
        sun = bpy.context.object
        sun.rotation_euler = (
            Vector((-math.sin(angle + 0.7), -math.cos(angle + 0.7), -1)).to_track_quat("-Z", "Y").to_euler()
        )
        sun.data.energy = 3
        sun.data.angle = 0.15
        scene.render.engine = "CYCLES"
        scene.cycles.samples = 8
        scene.cycles.use_denoising = False
        scene.render.resolution_x = 840
        scene.render.resolution_y = 440
        scene.render.filepath = str(Path(directory) / (city + ".png"))
        bpy.ops.render.render(write_still=True)
