from types import SimpleNamespace

import numpy as np
import shapely
from shapely.geometry import Point, LineString, box

from mapgen import dockside, maritime, tiles
from mapgen.gltf import MeshBuilder, Node
from mapgen.layers import FlatField
from mapgen.osm import Feature


def test_assignments_and_non_container_cargo():
    sites = [Feature("precinct", box(0, 0, 100, 100), {"industrial": "port"}, 1),
             Feature("landuse", box(0, 0, 50, 80), {"man_made": "container_terminal"}, 2),
             Feature("shelter", box(40, 10, 70, 70), {"cargo": "oil"}, 3),
             Feature("building", box(5, 5, 10, 10), {"building": "warehouse"}, 4),
             Feature("road", LineString([(0, 0), (15, 15)]), {}, 5),
             Feature("precinct", box(150, 0, 200, 100), {"industrial": "port"}, 6)]
    explicit, other = maritime.terminals(sites)
    assert sum(p.area for p in explicit) == 3400
    assert other == [sites[-1].geom]
    rows = maritime.inventory(sites, box(-1, -1, 101, 101))
    assert next(r for r in rows if r["osm_id"] == 2) == dict(
        osm_id=2, uses=["container"], area_m2=4000, warehouses=[4], accesses=[5])
    assert maritime.uses({"seamark:harbour:category": "fishing;marina;ferry"}) == {"fishing", "marina", "ferry"}
    assert maritime.uses({"cargo": "grain;petroleum"}) == {"bulk", "oil"}


def test_crane_feet_and_road():
    water = box(-100, 0, 100, 100)
    terminal = [box(-80, -75, 80, 0)]
    area = box(-100, -100, 100, 100)
    features = [Feature("shelter", Point(0, -18), {"man_made": "crane"})]
    cranes = maritime.mapped_cranes(features, terminal, water)
    assert cranes == [((0, 0), (0, 1))]
    assert maritime.safe_cranes(cranes * 2, terminal, area, water, shapely.Polygon(), 2) == cranes
    assert not maritime.safe_cranes(cranes, terminal, area, water, box(8, -34, 10, -32), 2)


def test_static_water_datum_and_lod():
    area = box(-100, -100, 100, 100)
    levels = SimpleNamespace(bodies=[dict(geom=area, level=-4)])
    line = LineString([(-15, 0), (15, 0)])
    wall = box(-30, -40, 30, -20).difference(box(-5, -35, 5, -25))
    path = box(10, -50, 12, -20)
    features = [Feature("shelter", area, {"leisure": "marina"}),
                Feature("pier", line, {"width": "3"}),
                Feature("shelter", wall, {"man_made": "breakwater", "ele": "7"})]
    mesh = MeshBuilder()
    piers, fixed, rows = maritime.structures(features, area, levels, path, FlatField(-4), 9, mesh, True)
    assert fixed.equals(wall.difference(path).union(piers[0]))
    assert piers[0].area == 90
    assert rows[-1]["visible_clearance_m"] == .53
    assert rows[0]["source"] == "ele" and rows[0]["water_m"] == 5
    assert np.isclose(mesh.arrays()[0][:, 2].max(), -2)
    assert mesh.triangle_count < 200
    nodes = [Node(name, [(mesh, 0)]) for name in ("Piers-col", "PortEquipment-col")]
    assert [n.name for n in tiles.far_version(nodes)] == ["Piers"]


def test_shelter_includes_multipolygon_and_crane():
    import json

    from mapgen.geo import Projection
    from mapgen.osm import fetch_shelter

    class Response:
        def post_form(self, urls, form, **kwargs):
            assert '"^(pier|breakwater)$"' in form["data"]
            assert 'nwr["man_made"="crane"]' in form["data"]
            ring = [{"lat": y * .001, "lon": x * .001} for x, y in box(0, 0, 1, 1).exterior.coords]
            return json.dumps({"elements": [
                dict(type="node", id=9, lat=.0005, lon=.0005, tags={"man_made": "crane"}),
                dict(type="relation", id=10, tags={"man_made": "pier"},
                     members=[dict(type="way", role="outer", geometry=ring[:3]),
                              dict(type="way", role="outer", geometry=ring[2:])]),
            ]})

    point, pier = fetch_shelter(Response(), (0, 0, .001, .001), Projection(0, 0))
    assert pier.kind == "pier" and pier.geom.contains(point.geom)


def test_sloping_river_does_not_become_a_flat_sea():
    area = box(-50, -50, 50, 50)
    levels = SimpleNamespace(bodies=[dict(kind="flowing", geom=area, min=1, max=5)])

    class Slope:
        def sample(self, x, y):
            return 3 + x * .04

    mesh = MeshBuilder()
    pier = Feature("pier", box(0, 0, 10, 2), {"ele": "5"})
    _, _, rows = maritime.structures([pier], area, levels, shapely.Polygon(), Slope(), 0, mesh, True)
    assert rows[0]["elevation_m"] == 5
    assert levels.bodies == [dict(kind="flowing", geom=area, min=1, max=5)]
    assert np.isclose(mesh.arrays()[0][:, 2].max(), 5)


def test_rail_mounted_quay_gantry_keeps_mapped_center():
    water = box(-100, 0, 100, 100)
    terminal = [box(-80, -150, 80, 0)]
    tags = {"man_made": "crane", "crane:type": "gantry_crane", "crane:mobile": "rail"}
    features = [Feature("shelter", Point(0, y), tags) for y in (-28, -114)]
    cranes = maritime.mapped_cranes(features, terminal, water)
    assert cranes == [((0, -10), (0, 1))]
    at, axis = cranes[0]
    feet = shapely.union_all(dockside.crane_supports(at, axis))
    assert feet.centroid.equals_exact(Point(0, -28), 1e-6)
    assert feet.disjoint(water) and feet.distance(water) == 12


def test_crane_lod_preserves_height_and_excludes_detail():
    mesh = MeshBuilder()
    dockside.distant_crane(mesh, (0, 0), (0, 1), 3, (.8, .3, .1))
    pos = mesh.arrays()[0]
    assert mesh.triangle_count <= 110
    assert 66 < pos[:, 2].max() < 68
    assert np.isclose(pos[:, 1].max(), 47)
    high = Node("PortEquipment-col", [(mesh, 0)])
    low = Node("PortDistant", [(mesh, 0)])
    assert [n.name for n in tiles.far_version([high, low])] == ["PortDistant"]


def test_fixed_pier_keeps_navigation_mask_but_yields_to_ground_access():
    site = box(-20, -20, 20, 20)
    pier = box(-10, -10, 10, 10)
    streets = SimpleNamespace(carriage=box(-3, -15, 3, 0), sidewalks=box(3, -15, 5, 0))
    access = streets.carriage.union(streets.sidewalks)
    mesh = MeshBuilder()
    piers, reserved, rows = maritime.structures(
        [Feature("pier", pier, {}, 12)], site, None, access, FlatField(0), 0, mesh, True, streets)
    assert reserved.equals(pier) and piers[0].equals(pier)
    assert rows[0]["access_m2"] == 80
    pos, _, _, _, indices = mesh.arrays()
    triangles = pos[indices.reshape(-1, 3)]
    deck = shapely.union_all(shapely.polygons(triangles[np.ptp(triangles[:, :, 2], axis=1) == 0, :, :2]))
    assert deck.equals(pier.difference(access))
