"""blender -b -t 4 -P examples/residential_views.py -- /absolute/path label [city]"""

import sys
import json
from statistics import median
from pathlib import Path

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

root, label, *wanted = sys.argv[sys.argv.index("--") + 1 :]
folder = Path(root)
views = {
    "chile": [((119, -142, 125), (-12, 27, 34), 34), ((-22, 27, 1.64), (4, 61, 10), 19)],
    "berlin": [((-161, -95, 95), (0, 0, 20), 33), ((-63, 1.5, 1.64), (0, 1.5, 10), 30)],
    "marseille": [((196, 3, 77), (0, 0, 26), 39), ((-41, -49, 1.64), (-9, -10, 10), 20)],
}
for city in wanted or views:
    stem = city if label == "auto" else f"{city}-{label}"
    if label == "auto":
        metadata = json.loads((folder / (stem+".json")).read_bytes())
        rows = metadata["stats"].get("residential_evidence", [])
        height = median([row["height"] for row in rows] or [20])
        views[city] = [((91,-96,74+height),(0,0,height*.45),38)]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(folder / (stem + ".glb")))
    scene = bpy.context.scene
    ground = []
    for obj in scene.objects:
        if "occonly" in obj.name:
            obj.hide_render = True
        if obj.type == "MESH" and obj.name.lower().startswith(("terrain", "ground", "roads", "sidewalk")):
            ground.append((obj, BVHTree.FromObject(obj, bpy.context.evaluated_depsgraph_get())))
    print("GROUND", [o.name for o, t in ground])
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 5
    scene.cycles.max_bounces = 3
    scene.cycles.use_denoising = False
    scene.render.resolution_x, scene.render.resolution_y = 960, 620
    scene.render.resolution_percentage = 100
    scene.world = bpy.data.worlds.new("Day")
    scene.world.color = (0.62, 0.78, 1.05)
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    bpy.ops.object.light_add(type="SUN", location=(-70 if city != "chile" else -20, -60, 95))
    light = bpy.context.object
    light.data.energy = 4.5
    light.data.angle = 0.035
    light.rotation_euler = (-light.location).to_track_quat("-Z", "Y").to_euler()
    bpy.ops.object.camera_add()
    camera = scene.camera = bpy.context.object
    for mode, (position, aim, lens) in zip(("air", "walk"), views[city]):
        camera.location = position
        if city == "marseille" and mode == "air":
            light.location.x = 70
        elif city == "marseille":
            light.location.x = -70
        light.rotation_euler = (-light.location).to_track_quat("-Z", "Y").to_euler()
        if mode == "walk":
            heights = []
            for obj, tree in ground:
                point = obj.matrix_world.inverted() @ Vector((*position[:2], 15))
                hit = tree.ray_cast(point, Vector((0, 0, -1)))[0]
                if hit:
                    heights.append((obj.matrix_world @ hit).z)
            print("HEIGHT", heights)
            camera.location.z += max(heights, default=0)
        camera.rotation_euler = (Vector(aim) - camera.location).to_track_quat("-Z", "Y").to_euler()
        camera.data.lens = lens
        scene.render.filepath = str(folder / f"{stem}-{mode}.png")
        bpy.ops.render.render(write_still=True)
