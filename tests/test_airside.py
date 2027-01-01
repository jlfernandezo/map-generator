"""Aeropuertos sin red, con ejes parciales y cruces de superficies."""
import numpy as np
from shapely.geometry import LineString, Point, box

from mapgen import airfield, airside, layers, tiles
from mapgen.gltf import MeshBuilder, Node
from mapgen.osm import Feature
from mapgen.terrain import HeightField


def test_split_and_displaced():
    first, second = [Feature("runway", LineString([(x, 0), (x + 1000, 0)]),
                             {"width": "100 ft", "ref": "09/27"}) for x in (-1000, 0)]
    displaced = Feature("runway", LineString([(1000, 0), (1300, 0)]),
                        {"runway": "displaced_threshold", "ref": "09/27"})
    items = airside.axes([first, second, displaced])
    assert len(items) == 2
    area = box(-1500, -80, 1500, 80)
    _, surface = airside.surfaces(items, area)
    assert np.isclose(surface.area, 2300 * 30.48)
    marks = airfield.marks(items, area)
    assert marks["counts"]["runways"] == 1
    assert marks["white"].bounds[2] <= 1000


def test_unpaved_no_paint_and_connected():
    grass = Feature("runway", LineString([(-250, 0), (250, 0)]), {"surface": "grass"})
    taxi = Feature("taxiway", LineString([(50, -90), (50, 90)]), {"width": "10", "surface": "asphalt"})
    apron = Feature("apron", box(25, 80, 100, 150))
    area = box(-200, -200, 200, 200)
    patches, all_ground = airside.surfaces([grass, taxi, apron], area)
    assert all_ground.geom_type == "Polygon"
    assert patches["asphalt"].covers(Point(50, 0))
    assert np.isclose(sum(g.area for g in patches.values()), all_ground.area)
    assert airfield.marks([grass], area)["white"].is_empty
    assert airfield.width_of(grass) == 18


def test_jet_bridge_respects_runway_and_lod():
    runway = Feature("runway", LineString([(-200, 0), (200, 0)]))
    reserved = airside.clearance([runway])
    bridge = Feature("road", LineString([(0, 10), (0, 50)]), {"highway": "corridor", "aeroway": "jet_bridge"})
    items = airside.axes([bridge])
    assert bridge.kind == "road"
    hf = HeightField(-100, -100, 200, 200, np.array([[0., 0.], [5., 10.]]))
    mesh = MeshBuilder()
    area = box(-100, -100, 100, 100)
    assert airside.bridges(mesh, MeshBuilder(), items, hf, area, reserved, True)[0] == 0
    assert mesh.empty
    assert airside.bridges(mesh, MeshBuilder(), items, hf, area, box(80, 80, 90, 90), True)[0] == 1
    assert 0 < mesh.triangle_count < 250
    nodes = [Node(name, [(mesh, 0)]) for name in ("AirfieldSurface-col", "AirfieldMarkings", "JetBridges")]
    assert [n.name for n in tiles.far_version(nodes)] == ["AirfieldSurface"]


def test_sloping_surface():
    hf = HeightField(-100, -100, 100, 100, np.array([[0., 0., 0.], [0., 7., 0.], [2., 3., 1.]]))
    mesh = MeshBuilder()
    patch = box(-90, -50, 90, 50)
    layers.drape(mesh, patch, hf, patch.bounds, 100, .04, 6., conform=np.ones_like(hf.heights))
    vertices, _, _, _, indices = mesh.arrays()
    x, y, z = vertices[indices.reshape(-1, 3)].mean(axis=1).T
    assert np.allclose(z, hf.sample(x, y) + .04, atol=.001)


def test_mapped_airports():
    import gzip
    import json
    from pathlib import Path
    from mapgen.geo import Projection
    from mapgen.osm import parse_osm

    sites = Path(__file__).parents[1] / "examples" / "airports"
    for site, lat, lon, radius, runways, jetways in (
        ("SCEL", -33.391, -70.794, 2150, 2, 65),
        ("EGKA", 50.8355, -.296, 800, 4, 0),
    ):
        with gzip.open(sites / (site + ".json.gz")) as file:
            features = parse_osm(json.load(file), Projection(lat, lon))
        items = airside.axes(features)
        strip = airside.clearance(items)
        area = box(-radius, -radius, radius, radius)
        paths = [f for f in items if f.kind == "runway" and f.tags.get("runway") != "displaced_threshold"]
        assert len(paths) == runways
        assert all(strip.covers(f.geom) for f in paths)
        assert not any(strip.intersects(f.geom) for f in features if f.kind == "building")
        hf = HeightField(-radius, -radius, radius * 2, radius * 2, np.zeros((2, 2)))
        mesh = MeshBuilder()
        signs = MeshBuilder()
        count, _ = airside.bridges(mesh, signs, items, hf, area, strip, True)
        assert count == jetways
        assert mesh.triangle_count + signs.triangle_count <= 250 * jetways
