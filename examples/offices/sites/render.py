"""blender -b -t 4 -P examples/offices/sites/render.py -- /tmp/prev /tmp/next"""
import os
import sys
from pathlib import Path

import bpy
from mathutils import Vector

# Metros ENU. El segundo encuadre se eleva para incluir el coronamiento.
CAMERAS = {
    "FR": [((-10, -26, 2.2), (-8, -8, 19), 24, (600, 720)), ((63, -77, 98), (0, 6, 51), 32)],
    "CA": [((10, -55, 1.9), (0, -16, 6), 24), ((94, -103, 355), (0, 0, 186), 22)],
    "US": [((6, -60, 1.8), (0, -23, 7), 21), ((105, -126, 385), (0, 0, 233), 22),
           ((950, 125, 332), (0, 0, 171), 86, (450, 800))],
    "GB": [((3, 51, 1.6), (6, 25, 6), 19), ((100, 98, 286), (0, 0, 160), 23),
           ((13.4, 37.4, 1.28), (11.5, 26.65, 5.1), 21, (800, 600))],
    "CL": [((43, -14, 4.15), (14, -1, 5.7), 20), ((125, -102, 276), (0, 0, 132), 25),
           ((150, -127, 9.4), (-1, -1, 88), 29, (540, 724))],
}

for folder in sys.argv[sys.argv.index("--") + 1:]:
    for path in sorted(Path(folder).resolve().glob("??.glb")):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        scene = bpy.context.scene
        scene.render.engine = "CYCLES"
        scene.cycles.samples = 8
        scene.cycles.max_bounces = 3
        scene.cycles.transparent_max_bounces = 10
        scene.cycles.use_denoising = False
        scene.render.resolution_percentage = 100
        scene.world = bpy.data.worlds.new("Sky")
        scene.world.use_nodes = True
        bg = scene.world.node_tree.nodes["Background"]
        sky = scene.world.node_tree.nodes.new("ShaderNodeTexSky")
        sky.sky_type = "NISHITA"
        sky.sun_elevation = .73
        sky.sun_disc = False
        sky.altitude = 600
        bg.inputs[1].default_value = .38
        mix = scene.world.node_tree.nodes.new("ShaderNodeMixRGB")
        mix.inputs[0].default_value = .40
        mix.inputs[2].default_value = (.88, 1.1, 1.43, 1)
        scene.world.node_tree.links.new(sky.outputs[0], mix.inputs[1])
        scene.world.node_tree.links.new(mix.outputs[0], bg.inputs[0])
        bpy.ops.import_scene.gltf(filepath=str(path))
        for obj in scene.objects:
            if "occonly" in obj.name:
                obj.hide_render = True
        bpy.ops.object.light_add(type="SUN")
        sun = bpy.context.object
        sun.data.energy = 3.6
        sun.data.angle = .055
        sun.rotation_euler = Vector({"FR": (-.55, 1, -1.2), "CA": (-.55, 1, -1.2), "GB": (-1, -.6, -1.1), "CL": (-1, .35, -1), "US": (-.55, 1, -1.2)}[path.stem]).to_track_quat("-Z", "Y").to_euler()
        bpy.ops.object.camera_add()
        camera = scene.camera = bpy.context.object
        camera.data.clip_end = 2500
        for i, (eye, target, lens, *size) in enumerate(CAMERAS[path.stem]):
            if str(i) not in os.getenv("OFFICE_VIEWS", "012"):
                continue
            scene.render.resolution_x, scene.render.resolution_y = size[0] if size else ((960, 600), (600, 880))[i]
            camera.location = eye
            camera.data.lens = lens
            camera.rotation_euler = (Vector(target) - Vector(eye)).to_track_quat("-Z", "Y").to_euler()
            scene.render.filepath = str(path.with_suffix(f".{i}.png"))
            bpy.ops.render.render(write_still=True)
