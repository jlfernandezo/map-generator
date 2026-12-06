"""Tendido eléctrico: tensión, diseño de los apoyos, cables, postes de barrio e instalaciones."""

import json
import math

import numpy as np
import pytest
from shapely.geometry import LineString, box

from mapgen import colliders, power, scene, streetlife
from mapgen.gltf import MeshBuilder

from .test_mapgen import LAT, LON, FakeFetcher, _node, _square, fake_osm, read_glb


def test_voltage_and_class():
    assert power.voltage_kv({"voltage": "220000;110000"}) == 220
    assert power.voltage_kv({"voltage": "13.2"}) == pytest.approx(13.2)
    assert power.voltage_class("minor_line", {}) == "distribution"
    assert power.voltage_class("line", {}) == "high"
    assert power.voltage_class("line", {"voltage": "66000"}) == "subtransmission"
    assert power.voltage_class("line", {"voltage": "500000"}) == "extra"
    assert power.circuits({"cables": "6"}, "high") == 2 and power.circuits({"cables": "7"}, "high") == 2
    assert power.circuits({"circuits": "1"}, "high") == 1
    assert power.bundle({"wires": "quad"}, "high") == 4 and power.bundle({"voltage": "13200"}, "distribution") == 1


def test_design_follows_tags_then_voltage_and_country():
    def spec(kind, line, node=None, cc="cl", style="tower", **kw):
        return power.support_spec(kind, line, node or {}, cc, style=style, **kw)

    assert spec("minor_line", {}, style="pole").design == "pole"
    assert spec("minor_line", {}, style="pole", cc="us").material == "wood"
    assert spec("minor_line", {}, style="pole", cc="cl").material == "concrete"
    assert spec("line", {"voltage": "220000", "cables": "6"}, cc="de").design == "donau"
    assert spec("line", {"voltage": "220000", "cables": "6"}, cc="cl").design == "barrel"
    assert spec("line", {"voltage": "500000"}).design == "flat"
    assert spec("line", {"voltage": "110000"}, style="pole", cc="us").design == "monopole"
    assert spec("line", {"voltage": "220000"}, {"design": "guyed_v"}).design == "guyed_v"
    assert spec("line", {"voltage": "220000"}, {"structure": "tubular"}).design == "monopole"
    tall = spec("line", {"voltage": "220000"}, {"height": "62"})
    assert tall.height == 62.0 and power.top_of(tall) >= power.BEACON_HEIGHT
    # La altura crece con la tensión; las fases, con los circuitos; el haz, en extra alta.
    low, high = spec("line", {"voltage": "66000"}), spec("line", {"voltage": "400000", "cables": "6"})
    assert high.height > low.height and len(high.phases) == 6 and len(low.phases) == 3 and high.bundle >= 2
    assert high.ground and not spec("minor_line", {}, style="pole").ground  # cable de guarda solo en alta
    # Ángulo fuerte o fin de línea: torre de anclaje.
    assert spec("line", {"voltage": "220000"}, turn=30.0).strain and not spec("line", {"voltage": "220000"}, turn=3.0).strain


def test_span_counts_phases_bundles_and_ground_wires():
    sp = power.support_spec("line", {"voltage": "400000", "cables": "6"}, {}, "de", style="tower")
    mesh = MeshBuilder()
    drawn = power.add_span(mesh, (0, 0, 0), (300, 0, 0), (0, 1), (0, 1), sp, sp)
    assert drawn == len(sp.phases) * sp.bundle + len(sp.ground)
    pos = mesh.arrays()[0]
    middle = pos[np.abs(pos[:, 0] - 150) < 20]
    ends = pos[pos[:, 0] < 5]
    assert middle[:, 2].min() < ends[:, 2].min() - 5  # cuelga en el medio
    # Cables de una torre de suspensión: cuelgan bajo la cruceta, a lo largo de la cadena de aisladores.
    hooks = power.attach_points(sp, 0, 0, 0, (0, 1), (1, 0))
    assert min(h[2] for h in hooks) == pytest.approx(min(z for _, z in sp.phases) - sp.insulator)
    # Distinto número de fases en cada punta: se unen las que alcanzan.
    pole = power.support_spec("line", {"voltage": "110000"}, {}, "cl", style="tower")
    assert power.add_span(MeshBuilder(), (0, 0, 0), (200, 0, 0), (0, 1), (0, 1), sp, pole) >= 3


def test_layout_reports_turns_ends_and_tags():
    area = box(-500, -500, 500, 500)
    line = LineString([(-300, 0), (0, 0), (0, 300)])
    poles = [(line.interpolate(d), "tower", {"height": "40"}) for d in (0, 300, 600)]
    supports, spans = streetlife.power_layout([("line", line, {"voltage": "220000"})], poles, area, area)
    at = {(round(s[0]), round(s[1])): s[4] for s in supports}
    assert at[(0, 0)]["turn"] == pytest.approx(90.0) and at[(-300, 0)]["end"] and at[(0, 0)]["node"]["height"] == "40"
    assert at[(0, 0)]["line"]["voltage"] == "220000" and len(spans[0]) == 8


def test_poles_get_guys_transformers_and_drops():
    sp = power.support_spec("minor_line", {"voltage": "12000"}, {}, "cl", style="pole")
    assert power.needs_guy(sp, {"end": True, "pull": (1.0, 0.0)})
    assert power.needs_guy(sp, {"turn": 45.0, "pull": (0.7, 0.7)})
    assert not power.needs_guy(sp, {"turn": 5.0, "pull": (0.0, 0.05)})
    tower = power.support_spec("line", {"voltage": "220000"}, {}, "cl", style="tower")
    assert not power.needs_guy(tower, {"end": True, "pull": (1.0, 0.0)})
    assert power.wants_transformer(sp, {"node": {"transformer": "distribution"}}, 1, 0)
    assert not power.wants_transformer(sp, {"node": {}}, 1, 0)  # sin casas cerca, no se adivina
    hits = sum(power.wants_transformer(sp, {"node": {}}, k, 5) for k in range(1000))
    assert 60 < hits < 250
    mesh = MeshBuilder()
    power.add_guy(mesh, 0, 0, 0, sp, (1.0, 0.0))
    assert mesh.arrays()[0][:, 0].min() < -3  # el ancla va del lado contrario a la línea


def test_installations():
    ground = lambda x, y: 0.0  # noqa: E731
    big = power.substation(box(0, 0, 120, 80), ground, {"voltage": "220000"}, 3)
    assert big["gantries"] >= 2 and big["transformers"] >= 1 and not big["fence"].empty and big["gravel"] is not None
    assert not big["lights"].empty
    small = power.substation(box(0, 0, 10, 8), ground, {"substation": "minor_distribution"}, 3)
    assert small["transformers"] == 1 and small["gantries"] == 0
    turbine, hub = power.wind_turbine({"height:hub": "100", "rotor:diameter": "120"}, 1)
    pos = turbine.arrays()[0]
    assert hub == 100 and 100 + 60 * 0.85 <= pos[:, 2].max() <= 161  # la punta de un aspa, en cualquier giro
    _, hub = power.wind_turbine({"height": "150", "rotor:diameter": "100"}, 1)
    assert hub == pytest.approx(100)
    pipe = MeshBuilder()
    assert power.pipeline(pipe, LineString([(0, 0), (80, 0)]), ground, {"substance": "gas", "diameter": "800"}) >= 10
    assert pipe.arrays()[0][:, 2].max() > 1.0


def _power_osm():
    elements = []
    # Una línea de 220 kV con cinco torres dibujadas, que llega a una subestación y sigue bajo tierra.
    towers = [_node(LAT - 0.0012, LON - 0.0014 + k * 0.0006) for k in range(5)]
    for k, n in enumerate(towers):
        elements.append({"type": "node", "id": 700 + k, "tags": {"power": "tower"}, **n})
    elements.append({"type": "way", "id": 720, "tags": {"power": "line", "voltage": "220000", "cables": "6"}, "geometry": towers})
    elements.append({"type": "way", "id": 721, "tags": {"power": "cable", "location": "underground"},
                     "geometry": [towers[-1], _node(LAT - 0.0016, LON + 0.0016)]})  # fmt: skip
    elements.append({"type": "way", "id": 722, "tags": {"power": "substation", "voltage": "220000"},
                     "geometry": _square(LAT + 0.0008, LON + 0.0008, 0.0006)})  # fmt: skip
    elements.append({"type": "node", "id": 730, "tags": {"power": "generator", "generator:source": "wind", "height:hub": "80"},
                     "lat": LAT - 0.0004, "lon": LON - 0.0012})  # fmt: skip
    elements.append({"type": "way", "id": 740, "tags": {"man_made": "pipeline", "location": "overground", "substance": "gas"},
                     "geometry": [_node(LAT + 0.0002, LON - 0.0015), _node(LAT + 0.0002, LON - 0.0005)]})  # fmt: skip
    return {"elements": elements}


class PowerFetcher(FakeFetcher):
    def post_form(self, urls, data, **kwargs):
        return json.dumps(_power_osm() if '"power"' in data["data"] else fake_osm()).encode()


def test_scene_draws_towers_as_copies_with_installations(tmp_path, monkeypatch):
    monkeypatch.setattr(scene, "Fetcher", PowerFetcher)
    out = tmp_path / "map.glb"
    meta = scene.generate(scene.Options(lat=LAT, lon=LON, radius=200, output=str(out), resolution=2.0, chunk_size=200, night_lights=True))
    stats = meta["stats"]
    assert stats["power_supports"] == 5 and stats["power_spans"] == 4
    assert stats["power_designs"] == {"barrel": 5}
    assert stats["power_conductors"] >= 4 * 6
    assert stats["power_terminals"] == 1 and stats["power_substations"] == 1 and stats["power_wind_turbines"] == 1
    assert stats["power_pipelines"] == 1
    doc = read_glb(out)
    names = [n.get("name", "") for n in doc["nodes"]]
    assert any(n.startswith("PowerTowers_barrel") for n in names)  # las torres iguales van como copias
    assert {"Insulators", "Cables", "PowerPlant", "WindTurbines", "Gravel", "Fences", "Pipelines"} <= {m["name"] for m in doc["materials"]}


def test_tower_collider_is_its_footing():
    from mapgen.gltf import Node

    sp = power.support_spec("line", {"voltage": "220000", "cables": "6"}, {}, "cl", style="tower")
    model = MeshBuilder()
    power.add_support(model, 0, 0, 0, (1, 0), sp)
    node = Node("PowerTowers_barrel_0", [(model, 0)], instances=np.array([[0.0, 0.0, 0.0, 0.0, 1.0, 1.0]]))
    rows = colliders.boxes([node])
    w0, _ = power.body_width(sp)
    assert len(rows) == 1 and rows[0, 6] == colliders.FOOTING_HEIGHT
    assert rows[0, 4] == pytest.approx(w0, abs=0.3)  # la base de las patas, no el ancho de las crucetas
    assert math.isclose(rows[0, 3], 0.0)
