"""blender -b -t 4 -P render_sites.py -- /tmp/oldsites /tmp/newsites"""

import json
import os
import sys
from pathlib import Path

import bpy
from mathutils import Vector

# Coordinates relative to the same geodetic origin in both runs, Z up.
views = {
    "caluire": (106631409, (-32.34, -24.71), (-16.7, -11.2, 3.6), (-92, -60, 79), 122, 26),
    "kreuz": (43945102, (-6, -27), (-8, -14, 4.1), (-54, -104, 93), 156, 20),
    "nunoa": (1078932563, (-13, 7.7), (-12, 2, 3.05), (-76, 72, 74), 132, 16),
    "clapham": (23081461, (-3, 61), (-1, 38, 6.8), (-67, 112, 110), 198, 19),
    "brixton": (300815350, (-6.3, 38.7), (-6.85, 18.6, 4.4), (-20, 104, 90), 132, 31),
}
for root in sys.argv[sys.argv.index("--") + 1 :]:
    for city, (way, camera, focus, air, scale, lens) in views.items():
        if os.getenv("ONLY") and city != os.getenv("ONLY"):
            continue
        path = Path(root) / city
        if not path.with_suffix(".glb").exists():
            continue
        meta = json.loads(path.with_suffix(".json").read_text())
        z = {"caluire": 0, "brixton": 0, "kreuz": 1.48, "clapham": -0.55, "nunoa": 0.0}[city]
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=str(path.with_suffix(".glb")))
        scene = bpy.context.scene
        for obj in scene.objects:
            if "occonly" in obj.name or obj.name.startswith(("Cloud", "Sky", "Atmosphere", "Haze")):
                obj.hide_render = True
        scene.world = bpy.data.worlds.new("sky")
        scene.world.use_nodes = True
        nodes = scene.world.node_tree.nodes
        sky = nodes.new("ShaderNodeTexSky")
        sky.sky_type = "NISHITA"
        sky.sun_disc = False
        sky.sun_elevation = 0.6
        sky.altitude = 0.3
        sky.air_density = 1.2
        bg = nodes.get("Background")
        bg.inputs["Strength"].default_value = 0.29
        scene.world.node_tree.links.new(sky.outputs[0], bg.inputs[0])
        bpy.ops.object.light_add(type="SUN")
        sun = bpy.context.object
        sun.rotation_euler = Vector((0.78, 0.6 if city == "kreuz" else -0.85, -1.1)).to_track_quat("-Z", "Y").to_euler()
        sun.data.energy = 3.1
        sun.data.angle = 0.075
        bpy.ops.object.camera_add()
        cam = scene.camera = bpy.context.object
        cam.data.clip_end = 700
        scene.render.engine = "CYCLES"
        scene.cycles.samples = int(os.environ.get("SAMPLES", "5"))
        scene.cycles.max_bounces = 3
        scene.cycles.sample_clamp_indirect = 1.5
        scene.cycles.blur_glossy = 1.0
        scene.cycles.use_denoising = False
        scene.render.resolution_x = 920
        scene.render.resolution_y = 570
        for name, point, target in [
            ("ground", (*camera, z + 1.8), (*focus[:2], z + focus[2])),
            ("air", air, (0, 0, 1)),
        ]:
            if os.getenv("VIEW") and name != os.getenv("VIEW"):
                continue
            cam.location = Vector(point)
            cam.rotation_euler = (Vector(target) - Vector(point)).to_track_quat("-Z", "Y").to_euler()
            cam.data.type = "ORTHO" if name == "air" else "PERSP"
            cam.data.ortho_scale = scale
            cam.data.lens = lens
            scene.render.filepath = str(path) + "-" + name + ".png"
            bpy.ops.render.render(write_still=True)
