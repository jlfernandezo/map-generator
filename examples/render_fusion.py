"""blender -b -P examples/render_fusion.py -- /absolute/path/to/output"""

import json
import sys
from math import cos, pi, sin
from pathlib import Path

import bpy
from mathutils import Vector

folder = Path(sys.argv[sys.argv.index("--") + 1]).resolve()
report = json.loads((folder / "fusion.json").read_text())
height = report["height"]
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.samples = 10
scene.cycles.max_bounces = 3
scene.cycles.use_denoising = False
scene.render.resolution_percentage = 100
scene.render.film_transparent = True
scene.render.image_settings.color_mode = "RGBA"
scene.world = bpy.data.worlds.new("Daylight")
scene.world.use_nodes = True
bg = scene.world.node_tree.nodes.get("Background")
bg.inputs[0].default_value = (0.77, 0.87, 1, 1)
bg.inputs[1].default_value = 0.83
bpy.ops.object.light_add(type="SUN")
sun = bpy.context.object
sun.data.energy = 2.65
sun.data.angle = 0.10
sun.data.color = (1, 0.926, 0.825)
bpy.ops.object.camera_add()
cam = scene.camera = bpy.context.object
cam.data.sensor_fit = "HORIZONTAL"
cam.data.clip_start = 0.001 * height
cam.data.clip_end = 100 * height
bpy.ops.import_scene.gltf(filepath=str(folder / "model.glb"))


def render(name, w, h, az):
    scene.render.resolution_x = w
    scene.render.resolution_y = h
    sun.rotation_euler = (
        Vector((-sin(az - 0.98), cos(az - 0.98), -1.35))
        .to_track_quat("-Z", "Y")
        .to_euler()
    )
    scene.render.filepath = str(folder / (name + ".png"))
    bpy.ops.render.render(write_still=True)


for photo, record in report.get("cameras", {}).items():
    az, el, d, f, cx, cy, eye = record["parameters"]
    cam.location = (sin(az) * d, -cos(az) * d, eye)
    cam.rotation_euler = (pi / 2 + el, 0, az)
    cam.data.lens = cam.data.sensor_width * f / 800
    cam.data.shift_x = (400 - cx) / 800
    cam.data.shift_y = (cy - 600) / 800
    render("match_" + Path(photo).stem, 600, 900, az)

cam.data.shift_x = cam.data.shift_y = 0


def orbit(name, angle, dist, eye, target, lens, w, h):
    az = angle * pi / 180
    cam.location = (sin(az) * dist * height, -cos(az) * dist * height, eye * height)
    cam.rotation_euler = (
        (Vector((0, 0, target * height)) - cam.location)
        .to_track_quat("-Z", "Y")
        .to_euler()
    )
    cam.data.lens = lens
    render(name, w, h, az)


for a in (0, 45, 145, 225):
    orbit(f"angle_{a}", a, 2.25, 0.84, 0.50, 82, 520, 800)
if report["mode"] == "regular_grid":
    orbit("supports", 30, 0.59, 0.034, 0.115, 34, 960, 620)
    orbit("detail", 65, 0.444, 0.42, 0.52, 48, 960, 620)
