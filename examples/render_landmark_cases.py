"""Render the six isolated GLBs with the same light, camera and scale per pair."""

import numpy as np, trimesh, pyrender as pr, sys
from PIL import Image
from pathlib import Path


def view(direction, target):
    z = np.array(direction) / np.linalg.norm(direction)
    x = np.cross([0, 1, 0], z)
    x /= np.linalg.norm(x)
    m = np.eye(4)
    m[:3, :3] = np.stack([x, np.cross(z, x), z]).T
    m[:3, 3] = z * 450 + [0, target, 0]
    return m


renderer = pr.OffscreenRenderer(1440, 960)
params = {"par": ([1, 0.24, 0.05], 23, 34), "ber": ([1, 0.18, 0.35], 10, 17), "cl": ([1, 1.35, 0.54], 15, 122)}
for name, (eye, z, size) in params.items():
    for version in sys.argv[1:]:
        s = trimesh.load_scene(Path(version) / (name + ".glb"))
        world = pr.Scene(ambient_light=[0.42] * 3, bg_color=[0.76, 0.84, 0.91, 1])
        for node in s.graph.nodes_geometry:
            pose, g = s.graph[node]
            obj = s.geometry[g]
            if obj.visual.material.name == "Occluders":
                continue
            m = pr.Mesh.from_trimesh(obj)
            m.primitives[0].color_0 = obj.visual.vertex_attributes["color"].astype(np.float32) / 255
            world.add(m, pose=pose)
        world.add(pr.OrthographicCamera(xmag=size * 1.5, ymag=size, znear=0.1, zfar=1000), pose=view(eye, z))
        world.add(pr.DirectionalLight(color=np.ones(3), intensity=2.3), pose=view([1, 1.5, 1], 0))
        rgb, _ = renderer.render(world)
        Image.fromarray(rgb).resize((720, 480), Image.Resampling.LANCZOS).save(Path(version) / (name + ".png"))

renderer.delete()
