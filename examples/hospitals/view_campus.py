"""blender -b -P examples/hospitals/view_campus.py -- /tmp/campus/before"""
import sys
from pathlib import Path

import bpy
from mathutils import Vector

# Local east, north and height in metres. Reused unchanged in both versions.
VIEWS = {
    "santiago": [((-9, -46, 2.2), (-2, 6, 8), 37), ((-70, -219, 155), (-5, 0, 6), 36)],
    "london": [((53, -10, 2.2), (31, 2, 11), 18), ((138, -85, 110), (0, 0, 9), 47)],
    "berlin": [((23, -44, 1.8), (0, 0, 43), 17), ((76, -134, 146), (0, 0, 32), 45)],
}
args = sys.argv[sys.argv.index("--") + 1:]
for city in args[1:] or VIEWS:
    model = Path(args[0]) / city / "model.glb"
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 10
    scene.cycles.max_bounces = 2
    scene.cycles.use_denoising = False
    scene.render.resolution_percentage = 100
    scene.render.resolution_x = 900
    scene.render.resolution_y = 600
    scene.world = bpy.data.worlds.new("Sky")
    scene.world.use_nodes = True
    tree = scene.world.node_tree
    bg = tree.nodes.get("Background")
    sky = tree.nodes.new("ShaderNodeTexSky")
    sky.sky_type = "NISHITA"
    sky.sun_elevation = .69
    sky.sun_rotation = 2.65
    sky.sun_disc = False
    tree.links.new(sky.outputs[0], bg.inputs[0])
    bg.inputs[1].default_value = .35
    bpy.ops.import_scene.gltf(filepath=str(model))
    for obj in scene.objects:
        if "occonly" in obj.name:
            obj.hide_render = True
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.object
    sun.data.energy = 3.4
    sun.data.angle = .08
    sun.rotation_euler = Vector((-.42, .75, -1)).to_track_quat("-Z", "Y").to_euler()
    bpy.ops.object.camera_add()
    cam = scene.camera = bpy.context.object
    for name, (eye, target, lens) in zip(("street", "air"), VIEWS[city]):
        cam.data.lens = lens
        cam.location = Vector(eye)
        cam.rotation_euler = (Vector(target) - cam.location).to_track_quat("-Z", "Y").to_euler()
        scene.render.filepath = str(model.with_name(name + ".png"))
        bpy.ops.render.render(write_still=True)
