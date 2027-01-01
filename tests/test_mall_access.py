"""Casos sintéticos de accesos sobre huellas, sin descargas."""

import json

import numpy as np
import pytest
from shapely.geometry import Point, box
from shapely import reverse

from mapgen import iconic, mall_access, scene
from mapgen.fetch import FetchError
from mapgen.geo import Projection
from mapgen.osm import Feature


class Offline:
    def post_form(self, *args, **kwargs):
        raise FetchError("offline")


def node(key, x, y, **tags):
    lat, lon = Projection(0, 0).to_geo(x, y)
    return dict(type="node", id=key, lat=lat, lon=lon, tags={"entrance": "yes", **tags})


def test_collect_excludes_vehicle_service_and_upper_floors():
    nodes = [node(1, 0, 0), node(2, 1, 0, amenity="parking_entrance"), node(3, 2, 0, entrance="service"),
             node(4, 3, 0, level="1"), node(5, 4, 0, foot="no"), node(6, 5, 0, access="private")]
    hits = mall_access.collect(Offline(), {"elements": nodes}, (0, 0, 1, 1), Projection(0, 0))
    assert list(hits) == [1]


def test_shopping_centre_only():
    for shop in ("supermarket", "department_store", "convenience"):
        assert not mall_access.eligible({"building": "retail", "shop": shop})
    assert not mall_access.eligible({"building": "supermarket", "shop": "mall"})
    assert mall_access.eligible({"building": "mall"})


def test_multiple_parts_exclude_party_wall_and_upper_part():
    parent = Feature("building", box(0, 0, 100, 80), {"shop": "mall"})

    def part(x, low):
        poly = box(x, 0, x + 50, 80)
        return dict(feat=Feature("building_part", poly, {"building:part": "yes"}), poly=poly,
                    min_height=low, height=25)

    osm = {"elements": [node(1, 10, 0), node(2, 50, 40), node(3, 80, 80), node(4, 10, 0, entrance="main")]}
    hits = mall_access.plan([part(0, 9), part(0, 0), part(50, 0)], [parent], Offline(), osm,
                            (0, 0, 1, 1), Projection(0, 0))
    assert {i: [k for k, _, _ in entries] for i, entries in hits.items()} == {1: [4], 2: [3]}


@pytest.mark.parametrize("poly", [box(0, 0, 120, 80), reverse(box(0, 0, 120, 80))])
def test_position_normal_budget_and_blocked_canopy(poly):
    entries = [(1, Point(30, 0), {"entrance": "main", "width": "3"})]
    for detail, clear in [(True, True), (False, False)]:
        p = iconic.Pieces()
        mall_access.draw(p, poly, 12, 21, entries, detail, lambda _: clear)
        glass, normals, *_ = p.glass.arrays()
        assert np.allclose(normals[:, 1], -1)
        assert glass[:, 0].mean() == pytest.approx(30)
        assert glass[:, 2].min() == 12 and glass[:, 2].max() < 21
        assert p.solid.empty != clear
        assert sum(m.arrays()[-1].size // 3 for m in [p.glass, p.solid, p.trim] if not m.empty) <= 60


def test_generate_uses_secondary_query_and_preserves_roof_parking(tmp_path, monkeypatch):
    from .test_mapgen import FakeFetcher, LAT, LON, _node, _square

    class Data(FakeFetcher):
        def post_form(self, urls, data, **kwargs):
            if 'node["entrance"' in data["data"]:
                door = dict(type="node", id=34, tags={"entrance": "main"}, **_node(LAT, LON + .0003))
                return json.dumps({"elements": [door]}).encode()
            return super().post_form(urls, data, **kwargs)

    way = dict(type="way", id=21, geometry=_square(LAT, LON, .001),
               tags=dict(building="retail", shop="mall", height="12", parking="rooftop"))
    monkeypatch.setattr(scene, "Fetcher", Data)
    monkeypatch.setattr(scene, "fetch_osm", lambda *args: {"elements": [way]})
    opts = scene.Options(LAT, LON, 130, output=str(tmp_path / "map.glb"), flat=True, photos=False,
                         download_textures=False, ml_buildings=False, texture_size=256)
    stats = scene.generate(opts)["stats"]
    assert stats["iconic_buildings"][0]["entrance_nodes"] == [34]
    details = stats["building_details"]
    assert details["entrances"] == details["mall_entrances_osm"] == 1
    assert details["roof_parking"] and not details.get("skylights")


def test_other_uses_are_excluded_by_body_not_parent():
    parent = box(0, 0, 100, 80)
    osm = {"elements": [node(1, 10, 10, tourism="hotel"), node(2, 65, 20, office="company")]}
    bodies = [Feature("building", parent, {"shop": "mall"}, 1),
              Feature("building_part", box(0, 0, 20, 30), {}, 2),
              Feature("building_part", box(60, 0, 80, 30), {}, 3),
              Feature("building_part", box(80, 0, 100, 30), {"building:part": "office"}, 4),
              Feature("building_part", box(20, 0, 60, 30), {}, 5)]
    blocked = mall_access.conflicts([dict(feat=f) for f in bodies], [parent], osm, Projection(0, 0))
    assert set(blocked) == {1, 2, 3}
    assert blocked[1]["nodes"] == [1] and blocked[2]["nodes"] == [2]
