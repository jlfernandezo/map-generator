"""blender -b -t 4 -P examples/public_facades/render_context.py -- /tmp/before /tmp/after"""

import sys
from math import cos, radians, sin
from pathlib import Path

import bpy
from mathutils import Vector

# Azimut desde el norte, elevación, ancho visible en m y altura de enfoque.
VIEWS = {
    "germain": (235, 47, 62, 6),
    "lyon": (119, 47, 55, 4),
    "lille": (6, 47, 81, 5),
    "helsinki": (205, 17, 58, 5),
    "london": (24, 16, 39, 3.5),
    "san-isidro": (231, 39, 90, 4),
    "santiago": (258, 26, 114, 8),
}

STREET = {
    "germain": ((-24.612, -26.591, 2.2), (-13.072, -18.220, 3.45), 23),
    "lyon": ((9.936, -8.797, 2.2), (4.949, -6.465, 3.45), 10),
    "lille": ((34.042, 22.097, 2.2), (32.905, 14.701, 3.45), 19),
    "helsinki": ((-31, -25, 1.72), (-8, -10, 8.3), 17),
    "london": ((17, 22, 1.72), (1, 9, 6.1), 18),
    "san-isidro": ((-26, -15, 1.72), (-19, 6, 4.6), 20),
    "santiago": ((-20, 10, 1.72), (6, 27, 9.2), 23),
}
for name, (bearing, elevation, size, z) in VIEWS.items():
    import os

    if os.getenv("CASE") and name != os.environ["CASE"]:
        continue
    for path in sys.argv[sys.argv.index("--") + 1 :]:
        folder = Path(path).resolve()
        if not (folder / (name + ".glb")).is_file():
            continue
        bpy.ops.wm.read_factory_settings(use_empty=True)
        scene = bpy.context.scene
        scene.render.engine = "CYCLES"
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
            if "occonly" in obj.name or "Collision" in obj.name:
                obj.hide_render = True
        scene.cycles.samples = 5
        scene.render.resolution_x = 960
        scene.render.resolution_y = 600
        bpy.ops.object.light_add(type="SUN")
        sun = bpy.context.object
        sun.data.energy = 2.4
        sun.data.angle = 0.08
        angle = radians(bearing + 32)
        sun.rotation_euler = Vector((-sin(angle), -cos(angle), -1.2)).to_track_quat("-Z", "Y").to_euler()
        bpy.ops.object.camera_add()
        cam = scene.camera = bpy.context.object
        cam.data.type = "ORTHO"
        cam.data.ortho_scale = size * 1.42
        angle, tilt = radians(bearing), radians(47)
        offset = Vector((sin(angle) * cos(tilt), cos(angle) * cos(tilt), sin(tilt)))
        cam.location = Vector((0, 0, z)) + 200 * offset
        cam.rotation_euler = (-offset).to_track_quat("-Z", "Y").to_euler()
        scene.render.filepath = str(folder / (name + "-air.png"))
        if not os.getenv("SIDEWALK_ONLY"):
            bpy.ops.render.render(write_still=True)

        eye, target, lens = STREET[name]
        cam.data.type = "PERSP"
        cam.data.lens = lens
        cam.location = Vector(eye)
        cam.rotation_euler = (Vector(target) - cam.location).to_track_quat("-Z", "Y").to_euler()
        scene.render.filepath = str(folder / (name + "-walk.png"))
        if not os.getenv("SIDEWALK_ONLY"):
            bpy.ops.render.render(write_still=True)
        if name == "germain":
            # Vista adicional entre dos árboles de la vereda. Se conserva el encuadre original.
            cam.location = Vector((-15.1, -22.3, 1.8))
            cam.rotation_euler = (Vector((-12.0, -18.9, 4.2)) - cam.location).to_track_quat("-Z", "Y").to_euler()
            cam.data.lens = 10
            # Luz de inspección pareja bajo la copa, sin suprimir árboles ni postes.
            bpy.ops.object.light_add(type="AREA", location=cam.location)
            fill = bpy.context.object
            fill.data.energy = 1100
            fill.data.size = 4
            fill.rotation_euler = cam.rotation_euler
            scene.cycles.samples = 12
            scene.render.filepath = str(folder / (name + "-sidewalk.png"))
            bpy.ops.render.render(write_still=True)
