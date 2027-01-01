"""blender -b -t 4 -P render_sites.py -- /tmp/oldsites /tmp/newsites"""
import sys,json,os
from pathlib import Path
from mathutils import Vector
import bpy

# Coordinates relative to the same geodetic origin in both runs, Z up.
views={
 "kreuz":(43945102,(-15,-36),(-7,-15,3.2),(-54,-104,93),156,27),
 "nunoa":(1078932563,(-15,7),(-10,3,3.2),(-76,72,74),132,19),
 "clapham":(23081461,(-3,61),(-1,38,4.4),(-67,112,110),198,21)}
for root in sys.argv[sys.argv.index("--")+1:]:
 for city,(way,camera,focus,air,scale,lens) in views.items():
    path=Path(root)/city
    if not path.with_suffix(".glb").exists():continue
    meta=json.loads(path.with_suffix(".json").read_text())
    z=next(b for b in meta['buildings'] if b["id"]==way)["position"][1]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(path.with_suffix(".glb")))
    scene=bpy.context.scene
    for obj in scene.objects:
        if "occonly" in obj.name or obj.name.startswith(("Cloud","Sky","Atmosphere","Haze")):obj.hide_render=True
    scene.world=bpy.data.worlds.new("sky")
    scene.world.use_nodes=True
    nodes=scene.world.node_tree.nodes
    sky=nodes.new("ShaderNodeTexSky")
    sky.sky_type='NISHITA'
    sky.sun_disc=False
    sky.sun_elevation=.6
    sky.altitude=.3
    sky.air_density=1.2
    bg=nodes.get("Background")
    bg.inputs["Strength"].default_value=.29
    scene.world.node_tree.links.new(sky.outputs[0],bg.inputs[0])
    bpy.ops.object.light_add(type="SUN")
    sun=bpy.context.object
    sun.rotation_euler=Vector((.78, .6 if city=="kreuz" else -.85,-1.1)).to_track_quat("-Z","Y").to_euler()
    sun.data.energy=3.1
    sun.data.angle=.075
    bpy.ops.object.camera_add()
    cam=scene.camera=bpy.context.object
    cam.data.clip_end=700
    scene.render.engine='CYCLES'
    scene.cycles.samples=int(os.environ.get('SAMPLES','5'))
    scene.cycles.max_bounces=3
    scene.cycles.use_denoising=False
    scene.render.resolution_x=920
    scene.render.resolution_y=570
    for name,point,target in [('ground',(*camera,z+1.8),(*focus[:2],z+focus[2])),('air',air,(0,0,1))]:
        cam.location=Vector(point)
        cam.rotation_euler=(Vector(target)-Vector(point)).to_track_quat('-Z','Y').to_euler()
        cam.data.type='ORTHO' if name=='air' else 'PERSP'
        cam.data.ortho_scale=scale
        cam.data.lens=lens
        scene.render.filepath=str(path)+'-'+name+'.png'
        bpy.ops.render.render(write_still=True)
