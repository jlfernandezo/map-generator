"""Blender 4.3 background script. All positions are in local metres (east, north, up)."""
import sys
from pathlib import Path
import bpy
from mathutils import Vector

VIEWS = {
    'ber': [((74,9,1.68),(0,0,10),34),((103,-78,86),(0,0,4),35)],
    'par': [((98,21,1.68),(0,0,21),32),((2,-8,365),(0,0,0),35)],
    'cl': [((-27,-218,1.68),(-15,-118,15),19),((-245,-207,215),(0,0,9),31)]
}
file=Path(sys.argv[sys.argv.index('--')+1])
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=str(file))
scene=bpy.context.scene
for ob in scene.objects:
    if 'occonly' in ob.name or 'colonly' in ob.name:
        ob.hide_render=True
scene.world=bpy.data.worlds.new('Daylight')
scene.world.use_nodes=True
bg=scene.world.node_tree.nodes['Background']
bg.inputs[0].default_value=(0.48,0.68,0.99,1)
bg.inputs[1].default_value=0.85
bpy.ops.object.light_add(type='SUN')
sun=bpy.context.object
sun.data.energy=3.4
sun.data.angle=.04
sun.data.color=(1,.9,.77)
sun.rotation_euler=Vector((-0.8,0.6,-1.05)).to_track_quat('-Z','Y').to_euler()
bpy.ops.object.camera_add()
camera=bpy.context.object
scene.camera=camera
camera.data.clip_end=1800
scene.render.engine='CYCLES'
scene.cycles.samples=8
scene.cycles.max_bounces=3
scene.cycles.use_denoising=False
scene.render.resolution_x=1100
scene.render.resolution_y=680
scene.render.resolution_percentage=100
scene.render.image_settings.file_format='JPEG'
scene.render.image_settings.quality=94
scene.view_settings.look='AgX - Medium High Contrast'
for label,(pos,target,lens) in zip(['street','aerial'],VIEWS[file.stem]):
    camera.location=pos
    if label=='street':
        terrain=next(ob for ob in scene.objects if ob.name.startswith('Terrain_'))
        hit,local,*_=terrain.ray_cast(terrain.matrix_world.inverted() @ Vector((*pos[:2],150)),terrain.matrix_world.inverted().to_3x3() @ Vector((0,0,-1)))
        if hit:camera.location.z+=(terrain.matrix_world @ local).z
    camera.rotation_euler=(Vector(target)-camera.location).to_track_quat('-Z','Y').to_euler()
    camera.data.lens=lens
    scene.render.filepath=str(file.with_name(file.stem+'-'+label+'.jpg'))
    bpy.ops.render.render(write_still=True)
