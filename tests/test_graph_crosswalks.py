"""Crossing and plate data match the geometry used by the renderer."""
import math

import pytest
from shapely.geometry import Polygon, box

from mapgen import streets
from mapgen.osm import parse_osm
from mapgen.rules import load_rules
from .test_datos import Osm, PROJ, _flat, _graph


def _street(side, country, crossing):
    osm = Osm()
    osm.way(1, [(-150, 0), (0, 0), (150, 0)], highway="secondary", maxspeed="40")
    osm.node(0, (0, 0), on_way=True, highway="crossing", crossing=crossing)
    rules = load_rules()
    rules.update(country=country, driving_side=side)
    built = streets.build_streets(parse_osm(osm.data, PROJ), _flat(), box(-200, -200, 200, 200), rules, [], Polygon(), 8.0)
    return _graph(osm, country=country, built=built, rules=rules)


@pytest.mark.parametrize("side,country,style", [("right", "US", "lines"), ("left", "GB", "dashes")])
def test_controlled_crossing(side, country, style):
    graph = _street(side, country, "traffic_signals")
    walk, = graph["crosswalks"]
    assert walk["style"] == style and walk["signalised"]
    assert walk["signal"] >= 0 and walk["phase"] in (0, 1)
    assert graph["nodes"][walk["node"]]["crossing"]
    assert walk["yaw"] == 0 and walk["ends"][0][2] < 0 < walk["ends"][1][2]
    assert math.dist(*walk["ends"]) == pytest.approx(walk["width"], abs=0.02)
    bars = [c for e in graph["edges"] for c in e.get("controls", [])]
    assert len(bars) == 2
    assert all(c["signal"] == walk["signal"] and c["phase"] == walk["phase"] for c in bars)


@pytest.mark.parametrize("side,country", [("right", "CH"), ("left", "GB")])
def test_zebra_sign_placement(side, country):
    graph = _street(side, country, "zebra")
    walk, = graph["crosswalks"]
    assert walk["signal"] == walk["phase"] == -1
    assert walk["colour"] == ("yellow" if country == "CH" else "white")
    signs = [s for s in graph["signs"] if s["kind"] == "crossing"]
    assert len(signs) == 2
    for s in signs:
        assert s["shape"]
        assert (s["position"][2] * math.cos(s["yaw"]) > 0) == (side == "right")


def test_unmarked_has_no_painted_crossing():
    assert not _street("right", "US", "unmarked")["crosswalks"]
