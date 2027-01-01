"""blender -b -P examples/hospitals/view_campus.py -- /tmp/campus/before"""

import sys
from pathlib import Path

import bpy
from mathutils import Vector

# Local east, north and height in metres. Reused unchanged in both versions.
VIEWS = {
    "santiago": [((-12, -48, 2.2), (-3, 6, 9), 29), ((-59, -207, 186), (-5, 0, 6), 40)],
    "london": [((56, -16, 2.2), (32, -3, 11), 17), ((138, -85, 110), (0, 0, 9), 47)],
    "berlin": [((15, -48, 1.8), (0, 0, 42), 15), ((63, -136, 187), (0, 0, 36), 45)],
}
if "--blind" in sys.argv[sys.argv.index("--") + 1 :]:
    VIEWS = {"strasbourg": [((48.98, -107.42, 2.2), (60, -80, 5), 31), ((87, -148, 70), (60, -65, 4), 43)]}
    VIEWS["nantes"] = [((10.05, -186.94, 2.2), (10.05, -177, 8), 15), ((60, -203, 105), (15, -125, 5), 30)]
    sys.argv.remove("--blind")
args = sys.argv[sys.argv.index("--") + 1 :]
for city in args[1:] or VIEWS:
    model = Path(args[0]) / city / ("auto.glb" if city in ("strasbourg", "nantes") else "model.glb")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 12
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
    sky.sun_elevation = 0.69
    sky.sun_rotation = 2.65
    sky.sun_disc = False
    tree.links.new(sky.outputs[0], bg.inputs[0])
    bg.inputs[1].default_value = 0.35
    bpy.ops.import_scene.gltf(filepath=str(model))
    for obj in scene.objects:
        if "occonly" in obj.name:
            obj.hide_render = True
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.object
    sun.data.energy = 3.4
    sun.data.angle = 0.08
    sun.rotation_euler = Vector((-0.42, 0.75, -1)).to_track_quat("-Z", "Y").to_euler()
    bpy.ops.object.camera_add()
    cam = scene.camera = bpy.context.object
    for name, (eye, target, lens) in zip(("street", "air"), VIEWS[city]):
        cam.data.lens = lens
        cam.location = Vector(eye)
        cam.rotation_euler = (Vector(target) - cam.location).to_track_quat("-Z", "Y").to_euler()
        scene.render.filepath = str(model.with_name(name + ".png"))
        bpy.ops.render.render(write_still=True)
