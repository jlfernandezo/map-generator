"""blender -b -P examples/temples/render.py -- /tmp/before /tmp/after"""
import sys
from pathlib import Path

import bpy
from mathutils import Vector

shots = {"CL": ((38, -75, 40), 22, 92), "GB": ((-74, 19, 30), 5, 43), "NZ": ((67, -55, 33), 6, 46)}
for folder in sys.argv[sys.argv.index("--")+1:]:
    for name, (eye, height, width) in shots.items():
        bpy.ops.wm.read_factory_settings(use_empty=True)
        scene = bpy.context.scene
        scene.render.engine = "CYCLES"
        scene.cycles.samples = 12
        scene.cycles.max_bounces = 2
        scene.cycles.use_denoising = False
        scene.render.resolution_percentage = 100
        scene.render.resolution_x, scene.render.resolution_y = 600, 450
        scene.world = bpy.data.worlds.new("Sky")
        scene.world.use_nodes = True
        bg = scene.world.node_tree.nodes.get("Background")
        bg.inputs[0].default_value = (.8, .88, 1, 1)
        bg.inputs[1].default_value = .85
        bpy.ops.object.light_add(type="SUN")
        sun = bpy.context.object
        sun.data.energy = 3.2
        sun.rotation_euler = Vector((-eye[0]+eye[1]*.65, -eye[1]-eye[0]*.65, -95)).to_track_quat("-Z", "Y").to_euler()
        bpy.ops.object.camera_add(location=eye)
        cam = scene.camera = bpy.context.object
        cam.data.type = "ORTHO"
        cam.data.ortho_scale = width
        cam.rotation_euler = (Vector((0, 0, height))-cam.location).to_track_quat("-Z", "Y").to_euler()
        bpy.ops.import_scene.gltf(filepath=str(Path(folder)/(name+".glb")))
        scene.render.filepath = str(Path(folder)/(name+".png"))
        bpy.ops.render.render(write_still=True)
