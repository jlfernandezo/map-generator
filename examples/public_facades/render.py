"""blender -b -t 4 -P examples/public_facades/render.py -- /tmp/before /tmp/after"""
import sys
from math import cos, radians, sin
from pathlib import Path

import bpy
from mathutils import Vector

# Azimut desde el norte, elevación, ancho visible en m y altura de enfoque.
VIEWS = {"helsinki": (205, 17, 58, 5), "london": (24, 16, 39, 3.5),
         "san-isidro": (215, 39, 108, 4), "santiago": (300, 26, 130, 8)}

for name, (bearing, elevation, size, z) in VIEWS.items():
    for path in sys.argv[sys.argv.index("--") + 1:]:
        folder = Path(path).resolve()
        bpy.ops.wm.read_factory_settings(use_empty=True)
        scene = bpy.context.scene
        scene.render.engine = "CYCLES"
        scene.cycles.samples = 5
        scene.cycles.max_bounces = 2
        scene.cycles.use_denoising = False
        scene.render.resolution_x = 780
        scene.render.resolution_y = 490
        scene.render.resolution_percentage = 100
        scene.world = bpy.data.worlds.new("Sky")
        scene.world.use_nodes = True
        bg = scene.world.node_tree.nodes.get("Background")
        bg.inputs[0].default_value = (0.74, 0.86, 1, 1)
        bg.inputs[1].default_value = 0.88
        bpy.ops.import_scene.gltf(filepath=str(folder / (name + ".glb")))
        for obj in list(scene.objects):
            if not obj.name.startswith(("Buildings_", "Details_", "Grime_", "ContactShadows_")):
                obj.hide_render = True
        bpy.ops.mesh.primitive_plane_add(size=500)
        bpy.ops.object.light_add(type="SUN")
        sun = bpy.context.object
        sun.data.energy = 2.4
        sun.data.angle = 0.08
        angle = radians(bearing + 52)
        sun.rotation_euler = Vector((-sin(angle), -cos(angle), -1.2)).to_track_quat("-Z", "Y").to_euler()
        bpy.ops.object.camera_add()
        cam = scene.camera = bpy.context.object
        cam.data.type = "ORTHO"
        cam.data.ortho_scale = size
        angle, tilt = radians(bearing), radians(elevation)
        offset = Vector((sin(angle) * cos(tilt), cos(angle) * cos(tilt), sin(tilt)))
        cam.location = Vector((0, 0, z)) + 200 * offset
        cam.rotation_euler = (-offset).to_track_quat("-Z", "Y").to_euler()
        scene.render.filepath = str(folder / (name + ".png"))
        bpy.ops.render.render(write_still=True)
