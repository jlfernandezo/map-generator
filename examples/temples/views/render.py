"""Render the same physical band as the Panoramax projection."""

import json
import sys
from pathlib import Path
import bpy
from mathutils import Vector

folder = Path(sys.argv[sys.argv.index("--") + 1])
for path in folder.glob("*.camera"):
    x, y, length, east, north = json.loads(path.read_text())
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 64
    scene.cycles.max_bounces = 2
    scene.cycles.use_denoising = False
    scene.render.resolution_percentage = 100
    scene.render.resolution_x, scene.render.resolution_y = round(length * 0.8 * 18) * 2, 272
    scene.world = bpy.data.worlds.new("Day")
    scene.world.use_nodes = True
    scene.world.node_tree.nodes.get("Background").inputs[0].default_value = (0.64, 0.75, 0.93, 1)
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.object
    sun.data.energy = 4
    sun.data.use_shadow = False
    sun.rotation_euler = Vector((-east + north * 0.6, -north - east * 0.6, -1)).to_track_quat("-Z", "Y").to_euler()
    bpy.ops.object.camera_add()
    cam = scene.camera = bpy.context.object
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = max(7.5, length * 0.8)
    cam.location = Vector((x + east * 2, y + north * 2, 4.25))
    cam.rotation_euler = Vector((-east, -north, 0)).to_track_quat("-Z", "Y").to_euler()
    bpy.ops.import_scene.gltf(filepath=str(path.with_suffix(".glb")))
    scene.render.filepath = str(path.with_suffix(".png"))
    bpy.ops.render.render(write_still=True)
