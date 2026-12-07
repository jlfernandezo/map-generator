"""Cableado aéreo de barrio: dónde la red es aérea, dónde van los postes y cómo se dibujan los cables."""

import json
import math

import numpy as np
from shapely.geometry import LineString, Point, box

from mapgen import overhead, power, scene, streets
from mapgen.gltf import MeshBuilder
from mapgen.osm import Feature
from mapgen.rules import load_rules

from .test_mapgen import LAT, LON, FakeFetcher, _node, _square, read_glb

RULES = load_rules()
RULE = RULES["overhead_lines"]
BOUNDS = (-200.0, -200.0, 200.0, 200.0)


def _houses(n=8, height=6.0, x0=-80.0, y0=10.0):
    return [(box(x0 + k * 18, y0, x0 + k * 18 + 10, y0 + 10), height) for k in range(n)]


def test_zones_follow_osm_then_underground_then_country_then_buildings():
    def zones(**kw):
        args = dict(rule=RULE, country="cl", urban=True, buildings=_houses(), overhead_evidence=[], underground_evidence=[], bounds=BOUNDS)
        return overhead.Zones(**{**args, **kw})

    assert zones().at(0, 20)  # barrio de casas bajas
    assert not zones(buildings=_houses(height=30.0)).at(0, 20)  # torres
    assert not zones(buildings=[]).at(0, 20)  # nada construido
    assert not zones(country="nl").at(0, 20)  # país de red enterrada
    assert not zones(urban=False).at(0, 20)
    # Zona peatonal o cable enterrado en la celda: red subterránea, aunque haya postes cerca.
    pedestrian = LineString([(-50, 30), (50, 30)])
    assert not zones(underground_evidence=[pedestrian], overhead_evidence=[Point(-150, 30)]).at(0, 20)
    # Postes dibujados: aérea, también en un país de red enterrada, y en la celda vecina.
    assert zones(country="de", overhead_evidence=[Point(10, 20)]).at(0, 20)
    assert zones(country="de", buildings=[], overhead_evidence=[Point(-10, 210)]).at(0, 190)
    # La regla manda.
    assert not zones(rule={**RULE, "enabled": False}).at(0, 20)
    assert zones(rule={**RULE, "enabled": True}, country="nl", buildings=[]).at(0, 20)
    assert overhead.is_distribution_cable({"power": "cable", "voltage": "12000"})
    assert not overhead.is_distribution_cable({"power": "cable", "voltage": "220000"})


def _way(coords, highway="residential", osm_id=5):
    w = streets.classify_way(Feature("road", LineString(coords), {"highway": highway}, osm_id), RULES)
    streets.apply_context(w, True)
    return w


def _plan(ways, **kw):
    zone = overhead.Zones(RULE, "cl", True, _houses(20, x0=-190), [], [], BOUNDS)
    carriage = [w.line.buffer(w.width / 2) for w in ways]
    return overhead.plan(ways, zone, RULE, lambda x, y: not any(c.contains(Point(x, y)) for c in carriage), **kw)


def test_poles_line_one_sidewalk_every_thirty_odd_metres():
    w = _way([(-150, 0), (150, 0)])
    out = _plan([w], houses=[b for b, _ in _houses(10, x0=-140, y0=8)])
    pts = np.array([[p.x, p.y] for p, _, _ in out["poles"]])
    assert len(pts) >= 7
    assert np.all(pts[:, 1] > 0)  # una sola vereda: la de las casas (norte)
    assert np.allclose(pts[:, 1], w.edge(1.0) + RULE["offset"], atol=0.01)
    gaps = np.diff(np.sort(pts[:, 0]))
    assert gaps.min() >= 28 and gaps.max() <= 42
    assert all(tags["generated"] == "yes" and kind == "pole" for _, kind, tags in out["poles"])
    assert len(out["lines"]) == 1 and out["lines"][0][0] == "minor_line"


def test_poles_avoid_corners_trees_accesses_stops_and_existing_lines():
    main = _way([(-150, 0), (0, 0), (150, 0)], osm_id=1)
    side = _way([(0, 0), (0, 150)], osm_id=2)
    junctions = streets.junction_points([main, side])
    trunk = np.array([[-60.0, main.edge(1) + RULE["offset"]]])
    drive = LineString([(40, 0), (40, 30)])
    out = _plan([main, side], junctions=junctions, trunks=trunk, accesses=[drive], stops=[(-100.0, 6.0)])
    pts = [(p.x, p.y) for p, _, _ in out["poles"]]
    assert all(math.hypot(x, y) >= RULE["corner"] for x, y in pts)
    assert all(math.hypot(x - trunk[0, 0], y - trunk[0, 1]) > 0.5 for x, y in pts)
    assert all(abs(x - 40) > 2.0 or y > 10 for x, y in pts)
    assert all(math.hypot(x + 100, y - 6) >= 6.0 for x, y in pts)
    # En el cruce, la fila de una calle se une con la de la otra.
    assert any(len(line.coords) == 2 for _, line, _ in out["lines"])
    # Si OSM ya trae la línea por esa calle, no se duplica.
    again = _plan([main], existing=[LineString([(-160, 5), (160, 5)])])
    assert not again["poles"]


def test_lamp_on_the_same_sidewalk_is_mounted_on_the_pole():
    w = _way([(-150, 0), (150, 0)])
    reach = w.edge(1) + RULE["offset"]
    lamps = [(-3.0, reach + 0.15, 0.0), (10.0, -reach, 0.0)]  # uno en la vereda de los postes, otro en la de enfrente
    out = _plan([w], lamps=lamps, houses=[b for b, _ in _houses(10, x0=-140, y0=8)])
    pts = [(p.x, p.y) for p, _, _ in out["poles"]]
    assert (-3.0, reach + 0.15) in pts and out["lamps"] == 1
    assert all(math.hypot(x - 10.0, y + reach) > 1.5 for x, y in pts)
    tall = float(out["poles"][0][2]["height"])
    assert power.support_spec("minor_line", {}, {"height": str(tall)}, "cl", style="pole").height == tall


def test_telecom_cables_hang_below_the_power_ones():
    mesh = MeshBuilder()
    drawn = overhead.add_telecom_span(mesh, (0, 0, 0), (35, 0, 0), (0, 1), (0, -1), 3)
    assert drawn >= 1
    z = mesh.arrays()[0][:, 2]
    assert z.max() < 7.0 and z.min() > 4.5
    middle = mesh.arrays()[0][np.abs(mesh.arrays()[0][:, 0] - 17.5) < 3]
    assert middle[:, 2].min() < overhead.TELECOM_HEIGHTS[0] - 0.2  # cuelga


def _barrio_osm():
    """Una calle residencial con casas a un lado y un farol en la vereda."""
    els = [{"type": "way", "id": 10, "tags": {"highway": "residential", "name": "Pasaje"},
            "geometry": [_node(LAT, LON - 0.0016), _node(LAT, LON + 0.0016)]}]  # fmt: skip
    for k in range(10):
        els.append({"type": "way", "id": 100 + k, "tags": {"building": "house"}, "geometry": _square(LAT + 0.0001, LON - 0.0014 + k * 0.0003, 0.0001)})
    return {"elements": els}


class BarrioFetcher(FakeFetcher):
    def post_form(self, urls, data, **kwargs):
        return json.dumps({"elements": []} if '"power"' in data["data"] else _barrio_osm()).encode()


def test_scene_lays_street_poles_with_telecom_and_tiled_cables(tmp_path, monkeypatch):
    monkeypatch.setattr(scene, "Fetcher", BarrioFetcher)
    out = tmp_path / "map.glb"
    base = dict(lat=LAT, lon=LON, radius=200, output=str(out), resolution=2.0, chunk_size=200)
    meta = scene.generate(scene.Options(**base, rules={"context": "urban"}))
    stats = meta["stats"]
    assert stats["street_poles"] >= 5 and stats["power_telecom_spans"] >= 4 and stats.get("power_supports", 0) == 0
    doc = read_glb(out)
    names = [n.get("name", "") for n in doc["nodes"]]
    assert any(n.startswith("PowerLines_Cables_") for n in names) and any(n.startswith("PowerPoles_pole") for n in names)
    off = scene.generate(scene.Options(**base, rules={"context": "urban", "overhead_lines": {"enabled": False}}))
    assert "street_poles" not in off["stats"]
