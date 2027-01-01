"""Render actual GLBs in Cycles. Camera positions are local east, north, up in metres."""

import json
import sys
from pathlib import Path

import bpy
from mathutils import Vector

shots = {
    "CL": [((10, -56, 1.68), (0, -21, 16), 19), ((49, -94, 63), (-5, -7, 11), 36)],
    "GB": [((-6.2, 25.25, 1.7), (-5.1, 15.8, 5.4), 15), ((-17, 13, 67), (-7, 7, 4), 42)],
    "NZ": [((32, 5.8, 1.65), (12, 1, 6.35), 23), ((64, -34, 44), (5, 0, 2), 37)],
}
for directory in sys.argv[sys.argv.index("--") + 1 :]:
    folder = Path(directory).resolve()
    for code, views in shots.items():
        if not (folder / (code + ".glb")).exists():
            continue
        bpy.ops.wm.read_factory_settings(use_empty=True)
        scene = bpy.context.scene
        scene.render.engine = "CYCLES"
        scene.cycles.samples = 20 if code == "GB" else 12
        scene.cycles.max_bounces = 3
        scene.cycles.use_denoising = False
        scene.render.resolution_percentage = 100
        scene.render.resolution_x, scene.render.resolution_y = 840, 630
        scene.world = bpy.data.worlds.new("Day")
        scene.world.use_nodes = True
        bg = scene.world.node_tree.nodes.get("Background")
        bg.inputs[0].default_value = (0.55, 0.76, 1, 1)
        bg.inputs[1].default_value = 2.2 if code == "GB" else 1
        bpy.ops.object.light_add(type="SUN")
        sun = bpy.context.object
        sun.data.energy = 4
        sun.data.angle = 0.1
        sun.data.color = (1, 0.9, 0.76)
        sun.rotation_euler = (
            Vector(dict(CL=(-0.55, 0.7, -1), GB=(0.07, -0.29, -1), NZ=(-0.8, 0.1, -1))[code])
            .to_track_quat("-Z", "Y")
            .to_euler()
        )
        bpy.ops.object.camera_add()
        cam = scene.camera = bpy.context.object
        cam.data.clip_start = 0.04
        bpy.ops.import_scene.gltf(filepath=str(folder / (code + ".glb")))
        site = json.loads((folder / (code + ".json")).read_text())
        h = site["stats"]["iconic_buildings"][0]["ground"]
        for name, (eye, target, lens) in zip(("street", "air"), views):
            cam.location = Vector(eye) + Vector((0, 0, h))
            cam.data.lens = lens
            cam.rotation_euler = (Vector(target) - Vector(eye)).to_track_quat("-Z", "Y").to_euler()
            scene.render.filepath = str(folder / (code + "-" + name + ".png"))
            bpy.ops.render.render(write_still=True)
