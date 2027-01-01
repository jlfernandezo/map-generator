"""Pruebas sintéticas, sin acceso a los archivos de referencia."""
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image
from shapely import LineString, Point, STRtree, box

from mapgen import iconic, mall_district as district, mall_evidence
from mapgen.osm import Feature


class Hill:
    def sample(self, x, y):
        return np.asarray(y) * .05 + 12


def test_measure_observed_bays_and_palette():
    source = np.full((60, 120, 3), [202, 114, 80], dtype=np.uint8)
    for x in range(0, 120, 24):
        source[10:30, x:x + 16] = [19, 37, 56]
    row = dict(size=[120, 60], entrance=90, name="Gallery", url="ref", portal="glass",
               opening=[0, 0, 120, 60], wall=[0, 35, 20, 50], window=[0, 10, 12, 28],
               bay_scan=[0, 12, 120, 20])
    tags = mall_evidence.measure(Image.fromarray(source), row)
    assert tags["mapgen:mall_bays"] == 5
    assert tags["mapgen:portal_ratio"] == 2
    assert tags["mapgen:mall_glass"] == "#132538"
    assert tags["mapgen:mall_wall"] == "#ca7250"
    row["placement"] = "estimated"
    uncertain = mall_evidence.measure(Image.fromarray(source), row)
    assert uncertain["mapgen:mall_placement"] == "estimated"
    assert "mapgen:mall_node" not in uncertain and "mapgen:mall_sign" not in uncertain
    with pytest.raises(ValueError):
        mall_evidence.measure(Image.new("RGB", (1, 1)), row)


def test_attach_sign_only_to_correct_entry():
    f = Feature("building", box(0, 0, 80, 60), {"shop": "mall", "mapgen:mall_node": "11",
                "mapgen:mall_sign": "Galería", "mapgen:mall_source": "photo"})
    rec = dict(feat=f, poly=f.geom, height=12, min_height=0, iconic="mall")
    model = district.District([f], [rec], {})
    texts, seeds = [], []
    model.labels({0: [(12, Point(30, 0), {})]}, texts, seeds, 5)
    assert not texts
    model.labels({0: [(11, Point(30, 0), {})]}, texts, seeds, 5)
    assert texts == ["Galería"] and len(seeds) == 1


def test_no_planter_on_mapped_path_and_stop_before_street():
    p = iconic.Pieces()
    district.court(p, np.zeros(2), np.array([1., 0.]), np.array([0., -1.]), 12, Hill(),
                   lambda g: g.bounds[1] < -9, STRtree([LineString([(-7, 0), (-7, -15)])]),
                   np.random.default_rng(4))
    assert p.counts == {"mall_approaches_estimated": 1, "mall_planters_estimated": 1}
    pos = p.trim.arrays()[0]
    assert pos[:, 1].min() >= -9.1 and pos[:, 2].min() > 10


def test_skywalk_only_when_joining_two_malls(monkeypatch):
    a = Feature("building", box(-50, -40, 0, 40), {"shop": "mall"})
    b = Feature("building", box(35, -40, 100, 40), {"building": "mall"})
    way = Feature("road", LineString([(0, 0), (20, 4), (35, 0)]), {"bridge": "yes"})
    monkeypatch.setattr(district.streets, "classify_way", lambda f, r: SimpleNamespace(kind="path"))
    assert not district.District([a, way], [], {}).skywalks
    assert district.District([a, b, way], [], {}).skywalks == [way]
    p = iconic.Pieces()
    district.skywalk(p, way, Hill())
    assert p.solid.arrays()[0][:, 2].min() > 17
    assert p.counts["mall_skywalks_osm"] == 1


def test_recessed_entry_uses_exterior_roof_line():
    roof = Feature("building", box(10, -12, 22, 0), {"building": "roof"})
    p = iconic.Pieces()
    district.portal(p, Point(16, 0), box(0, 0, 30, 50).exterior, 0, 10,
                    {"mapgen:mall_portal": "arch", "mapgen:portal_ratio": "1"}, None, roof)
    pos = p.trim.arrays()[0]
    assert pos[:, 1].max() < -10 and pos[:, 2].max() > 12


def test_ramp_follows_height_and_stays_outside_driveway():
    p = iconic.Pieces()
    district.ramp_edges(p, LineString([(0, 0), (0, 20)]), 5, Hill())
    pts = p.trim.arrays()[0]
    assert np.abs(pts[:, 0]).min() > 2.5
    assert pts[:, 2].max() > 13.7 and p.counts["mall_ramp_edges_estimated"] == 2


def test_upper_access_needs_connected_corridor_and_matching_bridge_layer():
    door = Point(0, 0)
    corridor = Feature("road", LineString([(0, 0), (0, 20)]), {"layer": "1"})
    bridge = Feature("road", LineString([(0, -3), (0, -21)]), {"layer": "1"})
    assert district.raised_access(door, [corridor], [bridge]) is bridge
    assert district.raised_access(Point(0, 3), [corridor], [bridge]) is None
    bridge.tags["layer"] = "2"
    assert district.raised_access(door, [corridor], [bridge]) is None
