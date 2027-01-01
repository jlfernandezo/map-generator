"""python examples/casas_cabina.py /work/stem then blender -b -P examples/casas_cabina.py -- /work/stem"""
import json
import sys
from pathlib import Path


def choose(stem):
    import shapely
    from mapgen.geo import Projection
    from mapgen.osm import parse_osm
    data = json.loads(Path(stem + ".osm.json").read_text())
    audit = json.loads(Path(stem + "-register.json").read_text())
    ids = {v["osm_id"] for v in audit.values() if v["accepted"]}
    features = parse_osm(data, Projection(data["lat"], data["lon"]))
    blocks = {f.osm_id: f.geom for f in features if f.kind == "building"}
    candidates = []
    for f in features:
        if f.kind != "road" or f.tags.get("highway") not in {"residential", "tertiary", "unclassified", "living_street", "service"}:
            continue
        for dist in range(0, int(f.geom.length), 3):
            q = f.geom.interpolate(dist)
            if max(abs(q.x), abs(q.y)) > 70:
                continue
            for k, p in blocks.items():
                if ids and k not in ids or not ids and p.centroid.distance(shapely.Point(0, 0)) > 65:
                    continue
                if not 9 < p.distance(q) < 35:
                    continue
                sight = shapely.LineString([q, p.centroid])
                if any(i != k and sight.intersects(poly) for i, poly in blocks.items()):
                    continue
                score = abs(p.distance(q)-16) + .05*p.centroid.distance(shapely.Point(0, 0))
                candidates.append((score, k, [q.x, q.y, 1.7], [p.centroid.x, p.centroid.y, 5]))
    _, key, eye, target = min(candidates)
    Path(stem + "-view.json").write_text(json.dumps(dict(osm=key, eye=eye, target=target)))


def render(stem):
    import bpy
    from mathutils import Vector
    view = json.loads(Path(stem + "-view.json").read_text())
    for version in ("before", "selected"):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=stem+version+".glb")
        scene = bpy.context.scene
        for obj in scene.objects:
            if "-occonly" in obj.name or "-colonly" in obj.name:
                obj.hide_render = True
        scene.render.engine = "CYCLES"
        scene.cycles.samples = 8
        scene.cycles.use_denoising = False
        scene.cycles.max_bounces = 2
        scene.render.resolution_percentage = 100
        scene.render.resolution_x, scene.render.resolution_y = 800, 500
        scene.world = bpy.data.worlds.new("Sky")
        scene.world.color = (.65, .76, .96)
        bpy.ops.object.light_add(type="SUN", rotation=(.55, -.5, 0))
        bpy.context.object.data.energy = 3
        bpy.ops.object.camera_add(location=Vector(view["eye"]))
        scene.camera = bpy.context.object
        scene.camera.rotation_euler = (Vector(view["target"])-scene.camera.location).to_track_quat("-Z", "Y").to_euler()
        scene.camera.data.lens = 24
        scene.render.image_settings.file_format = "JPEG"
        scene.render.filepath = stem + version + ".jpg"
        bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    if "--" in sys.argv:
        render(sys.argv[-1])
    else:
        choose(sys.argv[1])
