"""blender -b -t 4 -P examples/offices/render.py -- /tmp/before /tmp/after"""
import sys
from math import sin, cos, radians
from pathlib import Path

import bpy
from mathutils import Vector

for folder in sys.argv[sys.argv.index("--") + 1:]:
    for path in sorted(Path(folder).resolve().glob("*.glb")):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        scene = bpy.context.scene
        scene.render.engine = "CYCLES"
        scene.cycles.samples = 5
        scene.cycles.max_bounces = 2
        scene.cycles.use_denoising = False
        scene.render.resolution_percentage = 100
        scene.render.resolution_x, scene.render.resolution_y = 360, 660
        scene.world = bpy.data.worlds.new("Daylight")
        scene.world.use_nodes = True
        scene.world.node_tree.nodes["Background"].inputs[0].default_value = (0.55, 0.73, 0.93, 1)
        bpy.ops.import_scene.gltf(filepath=str(path))
        for obj in list(scene.objects):
            if obj.type == "MESH" and not obj.name.startswith(("Buildings", "Details", "RoofGear")):
                obj.hide_render = True
        bpy.ops.object.light_add(type="SUN")
        sun = bpy.context.object
        sun.data.energy = 3
        bpy.ops.object.camera_add()
        cam = scene.camera = bpy.context.object
        cam.data.clip_end = 3000
        cam.data.type = "ORTHO"
        h = {"1179710949": 300, "64388609": 340, "137880206": 199}[path.stem]
        for i, azimuth in enumerate([210, 322]):
            a = radians(azimuth)
            cam.data.ortho_scale = h * 1.16
            cam.location = (sin(a)*500, cos(a)*500, h/2 + (90 if i == 0 else 330))
            cam.rotation_euler = (Vector((0, 0, h/2))-cam.location).to_track_quat("-Z", "Y").to_euler()
            sun.rotation_euler = Vector((-sin(a+0.72), -cos(a+0.72), -1)).to_track_quat("-Z", "Y").to_euler()
            scene.render.filepath = str(path.with_suffix(f".{i}.png"))
            bpy.ops.render.render(write_still=True)
