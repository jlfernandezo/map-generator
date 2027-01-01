"""blender -b -t 4 -P examples/mall_render.py -- /tmp/antes"""
from pathlib import Path
import sys

import bpy
from mathutils import Vector

folder = Path(sys.argv[-1])
# Este, norte, cota. Mismo encuadre para las dos revisiones.
for name, target, offset in [
    ("marina", (80.4, 30, 5), (13, 29, 3)),
    ("costanera", (-2, -78, 5), (-15, -28, 3)),
    ("america", (10, 223, 5), (9, 29, 3)),
]:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(folder / (name + ".glb")))
    scene = bpy.context.scene
    for obj in scene.objects:
        if "occonly" in obj.name:
            obj.hide_render = True
    scene.world = bpy.data.worlds.new("Day")
    scene.world.color = (.65, .72, .85)
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.object
    sun.data.energy = 2
    sun.rotation_euler = Vector((-12, -offset[1], -36)).to_track_quat('-Z', 'Y').to_euler()
    bpy.ops.object.camera_add(location=Vector(target) + Vector(offset))
    scene.camera = bpy.context.object
    scene.camera.rotation_euler = (-Vector(offset)).to_track_quat('-Z', 'Y').to_euler()
    scene.camera.data.lens = 39
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = 4
    scene.cycles.use_denoising = False
    scene.render.resolution_x, scene.render.resolution_y = 720, 405
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "JPEG"
    scene.render.image_settings.quality = 90
    scene.render.filepath = str(folder / (name + ".jpg"))
    bpy.ops.render.render(write_still=True)
