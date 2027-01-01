import numpy as np
import pytest
from PIL import Image
from shapely import STRtree
from shapely.geometry import box, LineString

from mapgen import residential_sites as sites
from mapgen.geo import Projection
from mapgen.gltf import MeshBuilder, Node
from mapgen.osm import Feature
from mapgen.residential_observations import observe
from mapgen.tiles import far_version


def test_verified_samples_only(tmp_path):
    photo = tmp_path / "local.png"
    image = Image.new("RGB", (60, 60), "#add0e0")
    image.paste("#bb3010", (0, 30, 30, 60))
    image.paste("#dadada", (30, 0, 60, 60))
    image.save(photo)
    way = {
        "type": "way",
        "id": 17,
        "geometry": [dict(lat=y, lon=x) for x, y in box(1, 1, 1.001, 1.001).exterior.coords],
    }
    spec = dict(
        osm="way/17",
        inside=[1.0005, 1.0005],
        quad=[[0, 0], [0, 1], [1, 1], [1, 0]],
        rows=2,
        columns=2,
        bearing=90,
        span=[0, 1, 0],
        source="local",
    )
    result = observe(way, spec, photo)
    assert result["mapgen:panel_grid"].startswith("R.")
    assert result["building:colour"] == "#dadada"
    with pytest.raises(ValueError):
        observe(way, dict(spec, osm="way/18"), photo)
    with pytest.raises(ValueError):
        observe(way, dict(spec, inside=[1.1, 1.1]), photo)


def test_wings_are_not_towers():
    body, wing = box(0, 0, 20, 100), box(-7, 60, 0, 80)

    def record(poly, kind, height, tags):
        return dict(poly=poly, feat=Feature(kind, poly, tags), height=height, min_height=0, skip=False)

    first = record(body.union(wing), "building", 50, {"building": "apartments", "mapgen:pilotis": "5"})
    second = record(wing, "building_part", 6, {})
    sites.separate_wings([first, second])
    assert first["poly"].equals(body) and second["poly"].equals(wing)


def test_open_ground_preserves_clearance_and_lod():
    body = box(-10, -65, 10, 65)
    main, detail = MeshBuilder(), MeshBuilder()
    tags = {"mapgen:pier_spacing": "8", "mapgen:roof_stacks": "2", "mapgen:vertical_core": "90,.42,11,12"}
    assert sites.undercroft(main, body, tags, 0, 5, lambda x, y: 0.03 * x, np.ones(3)) == 32
    assert sites.roof(detail, body, tags, 52, np.ones(3))
    assert sites.frontage(detail, body, tags, lambda x, y: 0, 5, 52, np.ones(3), lambda strip: True) == 1
    assert sites.frontage(detail, body, tags, lambda x, y: 0, 5, 52, np.ones(3), lambda strip: False) == 0
    for mesh in (main, detail):
        pts, normals, _, _, idx = mesh.arrays()
        a, b, c = pts[idx.ravel()].reshape(-1, 3, 3).transpose(1, 0, 2)
        assert np.all((np.cross(b - a, c - a) * normals[idx.ravel()[::3]]).sum(axis=1) > 0)
    nodes = far_version([Node("Buildings-col", [(main, 0)]), Node("Details", [(detail, 0)])])
    assert [n.name for n in nodes] == ["Buildings"]
    assert nodes[0].primitives[0][0].triangle_count < 600


def test_access_uses_path_and_respects_blockers():
    poly = box(-20, -20, 20, 0)
    proj = Projection(0, 0)
    lat, lon = proj.to_geo(8, 0)
    osm = {"elements": [dict(type="node", tags={"entrance": "main"}, lat=lat, lon=lon)]}
    features = [Feature("road", LineString([(-8, 5), (8, 5)]), {"highway": "footway"})]

    def run(data, others):
        stats = {}
        sites.Sites(features, data, proj, STRtree([poly] + others)).build(
            0, poly, MeshBuilder(), lambda x, y: 0, 3, False, stats
        )
        return stats

    assert run(osm, [])["residential_mapped_access"] == 1
    assert not run({}, [])
    features[0].geom = LineString([(-8, 8), (-8, 4)])
    assert run({}, [])["residential_walks"] == 1
    assert not run({}, [box(-20, 0.05, 20, 4)])
    assert not run(osm, [box(4, 0.05, 20, 4)])


def test_terrace_only_on_documented_clear_side():
    body = box(0, 0, 40, 15)
    mesh = MeshBuilder()
    assert sites.terrace(mesh, body, "180,4,9", lambda x, y: 0, lambda zone: False) == 0
    assert sites.terrace(mesh, body, "90,4,9", lambda x, y: 0, lambda zone: True) == 0
    assert sites.terrace(mesh, body, "180,4,9", lambda x, y: 0, lambda zone: True) == 4
    assert mesh.arrays()[0][:, 1].max() < -6


def test_photo_span_does_not_repeat_across_facade_segments():
    from mapgen.residential import Galleries

    tags = {
        "mapgen:facade": "loggias",
        "mapgen:gallery_faces": "180",
        "mapgen:balustrade": "panel",
        "mapgen:observed_face": "180",
        "mapgen:panel_span": "0,.5,0",
        "mapgen:panel_grid": "RR",
        "mapgen:partition_colours": "#aa3322,#eebb22,#33aacc,#44aa11",
    }
    stats = {}
    trim = MeshBuilder()
    gallery = Galleries(
        tags, box(0, 0, 40, 12), MeshBuilder(), lambda: trim, 3, 21, 3, 3.5, np.ones(3), lambda p: True, stats
    )
    assert gallery(np.array([[20, 0], [40, 0]]), False)
    assert not stats.get("sampled_panels")
    assert gallery(np.array([[0, 0], [20, 0]]), False)
    assert stats["sampled_panels"] == 5


def test_reject_invalid_or_too_small_service_components():
    body = box(0, 0, 20, 10)
    mesh = MeshBuilder()
    assert not sites.roof(mesh, body, {"mapgen:roof_stacks": "2"}, 18, np.ones(3))
    assert not sites.frontage(
        mesh, body, {"mapgen:vertical_core": "0,0,18,4"}, lambda x, y: 0, 3, 22, np.ones(3), lambda strip: True
    )
    assert mesh.empty


def test_secondary_hall_on_documented_side_clear_of_traffic():
    poly = box(-10, -60, 10, 60)
    mesh = MeshBuilder()
    assert not sites.glazed_hall(mesh, poly, "270,.5,16", 5, lambda x, y: 0, STRtree([box(-10, -1, 10, 1)]))
    assert sites.glazed_hall(mesh, poly, "270,.5,16", 5, lambda x, y: 0, STRtree([]))
    assert mesh.arrays()[0][:, 0].max() < 0


def test_annex_entries_and_covered_walk():
    from shapely.geometry import Point

    poly = box(-8, -5, 8, 5)
    doors = STRtree([Point(0, -5)])
    for kind in ("lobby", "portico"):
        mesh = MeshBuilder()
        sites.annex(
            mesh,
            poly,
            {"mapgen:residential_annex": kind},
            lambda x, y: 0,
            3.9 if kind == "portico" else -0.4,
            4,
            doors,
            np.ones(3),
        )
        pts, normals, _, _, idx = mesh.arrays()
        a, b, c = pts[idx.ravel()].reshape(-1, 3, 3).transpose(1, 0, 2)
        assert np.all((np.cross(b - a, c - a) * normals[idx.ravel()[::3]]).sum(axis=1) > 0)
        assert pts[:, 2].max() <= 4
