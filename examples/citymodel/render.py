"""Blender background render for an identically framed pair, centred on the nearest match."""
import json
import sys
from pathlib import Path

import bpy
from mathutils import Vector


def draw(glb, focus, extent):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(glb.resolve()))
    for obj in bpy.context.scene.objects:
        if "-occonly" in obj.name or "-colonly" in obj.name:
            obj.hide_render = True
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 8
    scene.cycles.use_denoising = False
    scene.cycles.max_bounces = 2
    scene.render.resolution_percentage = 100
    scene.render.resolution_x = 800
    scene.render.resolution_y = 600
    scene.world = bpy.data.worlds.new("Sky")
    scene.world.color = (.65, .73, .85)
    bpy.ops.object.light_add(type="SUN", rotation=(.55, -.5, 0))
    bpy.context.object.data.energy = 3
    bpy.ops.object.camera_add(location=focus + Vector((50, -70, 62)))
    scene.camera = bpy.context.object
    scene.camera.rotation_euler = (focus - scene.camera.location).to_track_quat("-Z", "Y").to_euler()
    scene.camera.data.type = "ORTHO"
    scene.camera.data.ortho_scale = extent
    scene.render.filepath = str(glb.resolve().with_suffix(".png"))
    bpy.ops.render.render(write_still=True)


before, after = map(Path, sys.argv[sys.argv.index("--") + 1:])
meta = json.loads(after.with_suffix(".json").read_text())
matches = [r for r in meta["city_model"]["objects"] if r["status"] == "matched"]
target = min(matches, key=lambda r: sum(v*v for v in r["centre_m"]))
point = Vector((*target["centre_m"], target["height_m"] * .6))
for model in (before, after):
    draw(model, point, max(55, target["height_m"] * 2.8))
