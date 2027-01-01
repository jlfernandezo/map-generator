"""blender -b -t 3 -P examples/residential_render.py -- /absolute/path/to/output"""

import sys, json
from pathlib import Path

import bpy
from mathutils import Vector

folder = Path(sys.argv[-1])
for path in folder.glob("*.camera"):
    city = path.stem
    spec = json.loads(path.read_bytes())
    width, height = spec["width"], spec["height"] - 2.75
    normal = Vector((*spec["wall_normal"], 0))
    centre = Vector((0, 0, 2.75 + height * 0.5))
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
        scene.render.resolution_x, scene.render.resolution_y = round(width * 24), round(
            height * 24
        )
        scene.render.resolution_percentage = 100
        scene.view_settings.view_transform = "Standard"
        scene.world = bpy.data.worlds.new("Day")
        scene.world.color = (0.65, 0.74, 0.87)
        bpy.ops.object.light_add(type="SUN", location=normal * 80 + Vector((0, 0, 55)))
        light = bpy.context.object
        light.data.energy = 1.55
        light.rotation_euler = (-light.location).to_track_quat("-Z", "Y").to_euler()
        bpy.ops.object.camera_add(location=centre + normal * 95)
        camera = scene.camera = bpy.context.object
        camera.rotation_euler = (
            (centre - camera.location).to_track_quat("-Z", "Y").to_euler()
        )
        camera.data.type = "ORTHO"
        camera.data.ortho_scale = max(width, height)
        scene.render.filepath = str(folder / (stem + ".png"))
        bpy.ops.render.render(write_still=True)
