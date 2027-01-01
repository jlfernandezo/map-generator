"""Blender background script. Render GLBs with one audited level camera, pointing north."""
import json
import math
import sys
from pathlib import Path

import bpy


def render(frame, glb):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(glb.resolve()))
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 12
    scene.cycles.use_denoising = False
    scene.cycles.max_bounces = 1
    scene.render.resolution_percentage = 100
    scene.render.resolution_x = 640
    scene.render.resolution_y = 360
    scene.world = bpy.data.worlds.new("Light")
    scene.world.color = (.8, .85, .95)
    bpy.ops.object.light_add(type="SUN", rotation=(.6, .4, 0))
    bpy.context.object.data.energy = 2.
    bpy.ops.object.camera_add(location=(*frame["xy_m"], frame["height_m"]))
    scene.camera = bpy.context.object
    scene.camera.rotation_euler = (math.pi / 2, 0, 0)
    scene.camera.data.angle = math.radians(90)
    scene.render.filepath = str(glb.resolve().with_suffix(".png"))
    bpy.ops.render.render(write_still=True)


metadata, photo_id, *models = sys.argv[sys.argv.index("--") + 1:]
data = json.loads(Path(metadata).read_text())
if data["terrain"]["min_y"] != 0 or data["terrain"]["max_y"] != 0:
    raise ValueError("Replay with --flat for a shared ground datum")
camera = next(r for r in data["photo_evidence"]["frames"] if r["id"] == photo_id)
for model in models:
    render(camera, Path(model))
