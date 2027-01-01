import json

import numpy as np
import pytest
from shapely import STRtree
from shapely.geometry import Point, box

from mapgen import osm, public_facades as public
from mapgen.fetch import Fetcher
from mapgen.geo import Projection


def build(**kwargs):
    options = dict(kind="school", poly=box(0, 0, 32, 16), ref=0, top=7, levels=2, blind=None,
                   tree=STRtree([]), street=None, style="institutional", climate="temperate",
                   latitude=45, free=lambda *_: True, tags={})
    return public.build(**(options | kwargs))


@pytest.mark.parametrize("tags", [
    {"building": "school", "amenity": "hospital"},
    {"building": "church", "amenity": "school"},
    {"building": "mall", "amenity": "library"},
    {"building": "public"}, {"building": "library", "building:part": "yes"},
    {"building": "school", "shop": "mall"}, {"amenity": "school"},
])
def test_excludes_other_uses_and_campus_boundaries(tags):
    assert public.use(tags) is None


def test_public_types():
    for kind in ("library", "townhall", "school"):
        assert public.use({"building": "yes", "amenity": kind}) == kind
        assert public.use({"building": kind}) == kind


def test_mapped_main_entry_has_priority_over_street_and_no_side_data():
    data = {"elements": [
        {"type": "node", "lat": 0, "lon": 0.00006, "tags": {"entrance": "main"}},
        {"type": "node", "lat": 0, "lon": 0.00008, "tags": {"entrance": "main", "access": "private"}},
        {"type": "node", "lat": 0, "lon": 0.0001, "tags": {"entrance": "service"}},
    ]}
    tree = public.entrances(data, Projection(0, 0))
    assert len(tree) == 1
    p = build(tree=tree, street=(16, 40))
    assert p.counts["public_entry_mapped"] == 1
    xyz = p.glass.arrays()[0]
    assert xyz[xyz[:, 2] == 0, 0].mean() == pytest.approx(6.679, abs=0.01)
    assert "public_entry_estimated" not in build().counts
    assert build(street=(16, 40)).counts["public_entry_estimated"] == 1
    assert "school_entrance" not in build(tree=STRtree([Point(6, 0), Point(8, 0)]), street=(16, 40)).counts


def test_reference_requires_unique_width_and_orientation():
    tags = {"mapgen:front_width": "32", "mapgen:front_azimuth": "180", "mapgen:front_bays": "8",
            "mapgen:entry_bay": "2", "mapgen:pilasters": "yes"}
    p = build(kind="townhall", tags=tags)
    assert p.counts["public_entry_reference"] == 1 and p.counts["public_pilasters"] == 7
    for key, value in [("front_width", "12"), ("front_bays", "nan"), ("front_azimuth", "90"), ("entry_bay", "9")]:
        assert "public_reference_front" not in build(tags=tags | {"mapgen:" + key: value}).counts


def test_courtyard_normals_budget_and_climate():
    poly = box(0, 0, 32, 24) - box(6, 6, 26, 18)
    pieces = build(poly=poly)
    assert pieces.counts["public_courtyard_bays"] > 0
    xyz, normals, _, _, idx = pieces.glass.arrays()
    assert np.isfinite(xyz).all() and len(idx) <= public.MAX_BAYS * 6
    assert all(not poly.contains(Point(x, y)) for x, y, _ in xyz)
    assert all(poly.contains(Point(*(p - n * 0.1)[:2])) for p, n in zip(xyz, normals))
    assert not build(blind=lambda *_: True).counts
    assert not build(poly=box(0, 0, 600, 600)).counts
    assert not build(top=21, levels=7).counts
    for lat in (-30, 30):
        p = build(latitude=lat, climate="mediterranean")
        assert p.counts["public_sunshades"] == 10
        y = p.trim.arrays()[0][:, 1]
        assert (y.max() > 16.4) == (lat < 0)


def test_old_offline_cache(tmp_path):
    fetcher = Fetcher(tmp_path, offline=True)
    query = osm.QUERY.format(s="0.000000", w="0.000000", n="0.001000", e="0.001000",
                             lat="0.000500", lon="0.000500")
    old = query.replace('  node["entrance"="main"];\n', "")
    assert old != query
    fetcher._write_cache("overpass:" + old, json.dumps({"elements": []}).encode())
    assert osm.fetch_osm(fetcher, 0, 0, .001, .001)["elements"] == []


def test_export_preserves_water_state_and_reference_priority(tmp_path, monkeypatch):
    from mapgen import scene
    from .test_mapgen import LAT, LON, FakeFetcher, _square

    elements = [
        {"type": "way", "id": i, "geometry": _square(LAT, LON + (i - 1) * .0005, .0003),
         "tags": {"building": "school", "building:levels": "2", "height": "7", "roof:shape": "flat", **tags}}
        for i, tags in enumerate([{}, {"mapgen:facade": "wide"}, {"mapgen:floor_height": "3.5"}])
    ]
    monkeypatch.setattr(scene, "Fetcher", FakeFetcher)
    monkeypatch.setattr(scene, "fetch_osm", lambda *args: {"elements": elements})
    opts = scene.Options(LAT, LON, 110, output=str(tmp_path / "school.glb"), flat=True, photos=False,
                         ml_buildings=False, landmarks=False, trees=False, download_textures=False, texture_size=256)
    details = scene.generate(opts)["stats"]["building_details"]
    assert details["classroom_bays"] > 0 and details["reference_facades"] == 1
    opts.facade_details = False
    assert "classroom_bays" not in scene.generate(opts)["stats"]["building_details"]
