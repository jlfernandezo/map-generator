import numpy as np
import shapely
from shapely.geometry import LineString, box

from mapgen import container_yard as yard, dockside, harbour_art, maritime, tiles
from mapgen.gltf import MeshBuilder
from mapgen.osm import Feature
from mapgen.rules import load_rules


def flat(xy):
    return np.zeros(len(xy))


def test_only_explicit_container_sites():
    for tags in [{"industrial": "port"}, {"leisure": "marina"}, {"man_made": "pier"},
                 {"cargo": "oil"}, {"cargo": "fish"}, {"amenity": "ferry_terminal"},
                 {"cargo": "container", "man_made": "crane"}, {"harbour": "yes", "cargo": "oil;container"}]:
        assert not maritime.terminals([Feature("shelter", box(0, 0, 300, 400), tags)])[0]
    site = Feature("precinct", box(0, 0, 300, 400), {"industrial": "port", "cargo": "container"})
    other = Feature("shelter", box(0, 0, 100, 400), {"leisure": "marina"})
    terminals, _ = maritime.terminals([site, other])
    assert terminals[0].area == 80000


def test_blocks_avoid_tracks_water_and_holes():
    site = box(-150, -150, 150, 150).difference(box(-20, -30, 20, 30))
    clip = box(-136, -100, 130, 145)
    blocked = shapely.union_all([box(-150, -150, -45, 150), box(-10, -150, 0, 150), box(20, 20, 80, 30)])
    rule = load_rules(None)["harbour"]
    stacks, report = yard.plan([site], clip, blocked, flat, rule)
    assert report["source"] == "estimated" and report["inventory"] is False
    assert report["iso20"] and report["iso40"] and report["high_cube"]
    assert 0 < report["occupancy"] < .65 and {s.tiers for s in stacks} == {1, 2, 3, 4}
    shapes = [dockside.footprint(s.center, s.axis, yard.LENGTH, yard.WIDTH) for s in stacks]
    assert all(clip.covers(g) and site.covers(g) and blocked.disjoint(g) for g in shapes)
    assert np.isclose(shapely.union_all(shapes).area, sum(g.area for g in shapes))
    assert stacks == yard.plan([site], clip, blocked, flat, rule)[0]
    assert not yard.plan([site], clip, blocked, flat, dict(rule, yard_density=0))[0]
    assert not yard.plan([site], clip, blocked, lambda p: p[:, 0], rule)[0]


def test_iso_dimensions_budget_rail_detail_and_lod():
    site = box(-100, -100, 100, 100)
    stacks, report = yard.plan([site], site, shapely.Polygon(), flat,
                               dict(max_containers=200, yard_triangles=1200, yard_density=1))
    mesh = MeshBuilder()
    yard.draw(mesh, stacks, np.array([215]*3))
    assert mesh.triangle_count == 10 * (report["iso40"] + report["iso20"]) <= 1200
    for s in stacks:
        item = MeshBuilder()
        yard.draw(item, [s], np.array([215]*3))
        pts = item.arrays()[0][:20]
        assert np.isclose(np.ptp(pts[:, :2] @ s.axis), 6.058 if s.short else 12.192)
        assert np.isclose(np.ptp(pts[:, 2]), 2.896 if s.high else 2.591)
    y = stacks[0].center[1] + 12
    locks = yard.door_details(stacks, [LineString([(-100, y), (100, y)])], 1)
    assert locks and 0 < len(locks.instances) <= 48 and locks.extras["mapgen_range"] == 100
    assert not tiles.far_version([locks])
    assert harbour_art.WORN[3] < harbour_art.ATLAS


def test_blank_photo_is_not_a_fallback():
    area = box(-50, -50, 50, 50)
    photo = np.full((100, 100, 3), 90, np.uint8)
    stacks, report = yard.plan([area], area, shapely.Polygon(), flat,
                               load_rules(None)["harbour"], photo, area.bounds)
    assert not stacks and report["source"] == "image_candidates"


def test_lane_marks_stay_inside_terminal_and_clear_of_traffic():
    site = box(-120, -120, 120, 120)
    blocked = box(-12, -120, 12, 120)
    stacks, _ = yard.plan([site], site, blocked, flat, dict(max_containers=500, yard_density=1))
    mesh = MeshBuilder()
    assert yard.lane_marks(mesh, stacks, site, blocked, [site], flat, np.array([220]*3)) > 0
    pos, _, _, _, idx = mesh.arrays()
    for triangle in pos[idx.reshape(-1, 3), :2]:
        footprint = shapely.Polygon(triangle)
        assert footprint.disjoint(blocked) and site.covers(footprint)
        assert footprint.exterior.is_ccw
