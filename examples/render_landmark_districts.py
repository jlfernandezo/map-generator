"""Blender 4.3 background script. All positions are in local metres (east, north, up)."""

import sys
import json
import math
from pathlib import Path
import bpy
from mathutils import Vector

VIEWS = {
    "ber": [((84, 10, 1.68), (0, 0, 10), 34), ((-44, 149, 56), (0, 0, 7), 49)],
    "par": [((82, -45, 1.68), (0, 0, 22), 30), ((0, -0.2, 415), (0, 0, 0), 35)],
    "cl": [((-13, -242, 1.68), (-17, -118, 17), 18), ((344, -40, 155), (0, 0, 9), 31)],
}
file = Path(sys.argv[sys.argv.index("--") + 1])
# For automatic surveys derive a common camera from the selected face and export origin.
report = file.parent.parent / (file.stem + "-report.json")
if report.exists():
    info = next(v for v in json.loads(report.read_text()).values() if "normal" in v)
    meta = json.loads(file.with_suffix(".json").read_text())
    lat, lon = info["anchor"]
    nx, ny = info["normal"]
    cx = (lon - meta["origin"]["lon"]) * 111320 * math.cos(math.radians(lat))
    cy = (lat - meta["origin"]["lat"]) * 111320
    h = info["height"]
    dist = max(h, info["size"][0]) * 1.53
    VIEWS[file.stem] = [
        ((cx + nx * dist, cy + ny * dist, 1.68), (cx, cy, h * 0.47), 27),
        ((cx + nx * dist - ny * dist, cy + ny * dist + nx * dist, h * 2), (cx, cy, h * 0.32), 30),
    ]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=str(file))
scene = bpy.context.scene
for ob in scene.objects:
    if "occonly" in ob.name or "colonly" in ob.name:
        ob.hide_render = True
scene.world = bpy.data.worlds.new("Daylight")
scene.world.use_nodes = True
bg = scene.world.node_tree.nodes["Background"]
bg.inputs[0].default_value = (0.57, 0.76, 1, 1)
bg.inputs[1].default_value = 0.85
bpy.ops.object.light_add(type="SUN")
sun = bpy.context.object
sun.data.energy = 3.7
sun.data.angle = 0.04
sun.data.color = (1, 0.9, 0.77)
sun.rotation_euler = Vector((-0.8, 0.6, -1.05)).to_track_quat("-Z", "Y").to_euler()
bpy.ops.object.camera_add()
camera = bpy.context.object
scene.camera = camera
camera.data.clip_end = 1800
scene.render.engine = "CYCLES"
scene.cycles.samples = 6
scene.cycles.max_bounces = 3
scene.cycles.use_denoising = False
scene.render.resolution_x = 1100
scene.render.resolution_y = 680
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "JPEG"
scene.render.image_settings.quality = 94
scene.view_settings.look = "AgX - Medium High Contrast"
labels = ["street", "aerial"]
if "relief-only" in sys.argv and report.exists():
    # Same inspection camera for both exports, defined in the local coordinates of the measured facade.
    labels = ["relief"]
    width, depth = info["size"]
    tx = cx + nx * depth / 2 + ny * width * 0.26
    ty = cy + ny * depth / 2 - nx * width * 0.26
    tz = h * 0.55
    VIEWS[file.stem] = [
        ((tx + h * (0.45 * nx - 0.32 * ny), ty + h * (0.45 * ny + 0.32 * nx), tz - h * 0.08), (tx, ty, tz), 29)
    ]
for label, (pos, target, lens) in zip(labels, VIEWS[file.stem]):
    if "street-only" in sys.argv and label != "street":
        continue
    camera.location = pos
    if label == "street":
        terrain = next(ob for ob in scene.objects if ob.name.startswith("Terrain_"))
        hit, local, *_ = terrain.ray_cast(
            terrain.matrix_world.inverted() @ Vector((*pos[:2], 150)),
            terrain.matrix_world.inverted().to_3x3() @ Vector((0, 0, -1)),
        )
        if hit:
            camera.location.z += (terrain.matrix_world @ local).z
    camera.rotation_euler = (Vector(target) - camera.location).to_track_quat("-Z", "Y").to_euler()
    camera.data.lens = lens
    scene.render.filepath = str(file.with_name(file.stem + "-" + label + ".jpg"))
    bpy.ops.render.render(write_still=True)
