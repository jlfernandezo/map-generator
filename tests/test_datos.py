"""Datos para el juego: grafo de calles, lugares y direcciones. Sin red, con OSM sintético."""

import json
import math

import numpy as np
import pytest
from shapely.geometry import Polygon, box

from mapgen import bridges, places, roadgraph, scene, streets
from mapgen.cli import main, options_from_args
from mapgen.geo import Projection
from mapgen.osm import QUERY, Feature, parse_osm
from mapgen.rules import load_rules
from mapgen.terrain import HeightField
from tests.test_mapgen import LAT, LON, FakeFetcher, fake_osm

PROJ = Projection(LAT, LON)


def _geo(x, y):
    lat, lon = PROJ.to_geo(x, y)
    return {"lat": float(lat), "lon": float(lon)}


class Osm:
    """Arma una respuesta de Overpass a partir de puntos en metros; los nodos repetidos comparten identificador."""

    def __init__(self):
        self.elements = []
        self.ids = {}

    def node_id(self, point):
        return self.ids.setdefault((round(point[0], 3), round(point[1], 3)), 1000 + len(self.ids))

    def way(self, way_id, points, share=True, **tags):
        tags = {key.replace("__", ":"): value for key, value in tags.items()}
        nodes = [self.node_id(p) if share else 900000 + way_id * 100 + i for i, p in enumerate(points)]
        self.elements.append({"type": "way", "id": way_id, "tags": tags, "nodes": nodes, "geometry": [_geo(*p) for p in points]})
        return self

    def node(self, node_id, point, on_way=False, **tags):
        tags = {key.replace("__", ":"): value for key, value in tags.items()}
        self.elements.append({"type": "node", "id": self.node_id(point) if on_way else node_id, **_geo(*point), "tags": tags})
        return self

    @property
    def data(self):
        return {"elements": self.elements}


def _flat(size=300.0, height=0.0):
    return HeightField(-size, -size, 4.0, 4.0, np.full((int(size / 2) + 1, int(size / 2) + 1), height))


def _graph(osm, radius=200.0, hf=None, country="CL", urban=True, built=None, rules=None):
    rules = rules or load_rules()
    rules.setdefault("driving_side", "right")
    if rules["driving_side"] == "auto":
        rules["driving_side"] = "right"
    bounds = (-radius, -radius, radius, radius)
    graph = roadgraph.build(osm.data, PROJ, bounds, hf or _flat(), rules, country, urban, built)
    assert roadgraph.check(graph) == []
    return graph


def _edges(graph, osm_id):
    return [e for e in graph["edges"] if e["osm_id"] == osm_id]


def _reachable(graph, start, mode="car"):
    """Nodos alcanzables respetando el sentido único (como hace el ayudante de Godot)."""
    out = {}
    for e in graph["edges"]:
        if not e[mode]:
            continue
        out.setdefault(e["from"], []).append(e["to"])
        if mode == "foot" or not e["oneway"]:
            out.setdefault(e["to"], []).append(e["from"])
    seen, queue = {start}, [start]
    while queue:
        for other in out.get(queue.pop(), []):
            if other not in seen:
                seen.add(other)
                queue.append(other)
    return seen


def _node_at(graph, x, y, tolerance=0.05):
    for node in graph["nodes"]:
        if math.hypot(node["position"][0] - x, node["position"][2] + y) <= tolerance:
            return node
    raise AssertionError(f"no hay nodo en ({x}, {y})")


def test_ways_are_split_at_shared_nodes_only():
    osm = Osm()
    osm.way(1, [(-100, 0), (0, 0), (100, 0)], highway="residential", name="Calle Larga")
    osm.way(2, [(0, -100), (0, 0), (0, 100)], highway="residential", name="Calle Cruzada")
    # Pasa por encima de la calle 1 sin compartir nodo: no se conecta con ella.
    osm.way(3, [(50, -100), (50, 0), (50, 100)], share=False, highway="primary", bridge="yes", layer="1")
    graph = _graph(osm)
    assert len(_edges(graph, 1)) == 2 and len(_edges(graph, 2)) == 2 and len(_edges(graph, 3)) == 1
    centre = _node_at(graph, 0, 0)
    assert centre["junction"] and not centre["boundary"]
    assert sum(1 for e in graph["edges"] if centre["id"] in (e["from"], e["to"])) == 4
    assert graph["stats"]["components"] == 2 and graph["stats"]["nodes"] == 7
    assert all(not n["junction"] for n in graph["nodes"] if n["id"] != centre["id"])
    assert {e["name"] for e in _edges(graph, 1)} == {"Calle Larga"}
    assert sum(e["length"] for e in _edges(graph, 1)) == pytest.approx(200.0, abs=0.1)


def test_without_node_ids_ways_join_where_coordinates_match():
    osm = Osm()
    osm.way(1, [(-100, 0), (0, 0), (100, 0)], highway="residential")
    osm.way(2, [(0, -100), (0, 0), (0, 100)], highway="residential")
    for el in osm.elements:
        del el["nodes"]
    graph = _graph(osm)
    assert graph["stats"]["components"] == 1 and graph["stats"]["edges"] == 4 and _node_at(graph, 0, 0)["junction"]


def test_graph_is_clipped_at_the_map_edge_and_marks_entry_points():
    osm = Osm()
    osm.way(1, [(-500, 20), (0, 20), (500, 20)], highway="secondary")
    osm.way(2, [(0, 20), (0, 150), (300, 150), (300, -50), (120, -50)], highway="residential")  # sale y vuelve a entrar
    osm.way(3, [(900, 900), (950, 900)], highway="residential")  # fuera del mapa
    graph = _graph(osm)
    edge_nodes = [n for n in graph["nodes"] if n["boundary"]]
    assert sorted((n["position"][0], -n["position"][2]) for n in edge_nodes) == [(-200.0, 20.0), (200.0, -50.0), (200.0, 20.0), (200.0, 150.0)]
    assert not _edges(graph, 3)
    assert sum(e["length"] for e in _edges(graph, 1)) == pytest.approx(400.0, abs=0.1)
    assert sorted(round(e["length"]) for e in _edges(graph, 2)) == [80, 330]
    assert graph["stats"]["boundary_nodes"] == 4 and graph["stats"]["components"] == 2
    assert graph["stats"]["largest_component_share"] == pytest.approx(730 / 810, abs=0.01)


def test_one_way_pairs_roundabouts_and_reversed_ways():
    osm = Osm()
    # Avenida de dos calzadas de sentido único, unidas por dos retornos.
    osm.way(1, [(-150, 5), (-50, 5), (50, 5), (150, 5)], highway="primary", oneway="yes", lanes="3", name="Avenida")
    osm.way(2, [(-150, -5), (-50, -5), (50, -5), (150, -5)], highway="primary", oneway="-1", name="Avenida")
    osm.way(3, [(-50, 5), (-50, -5)], highway="primary_link", oneway="yes")
    osm.way(4, [(50, -5), (50, 5)], highway="primary_link", oneway="yes")
    # Rotonda cerrada con dos accesos; la etiqueta oneway no hace falta.
    ring = [(100 + 20 * math.cos(a), 100 + 20 * math.sin(a)) for a in np.linspace(0, 2 * math.pi, 9)[:-1]]
    osm.way(5, ring + [ring[0]], highway="tertiary", junction="roundabout")
    osm.way(6, [ring[0], (150, 100)], highway="tertiary")
    osm.way(7, [ring[4], (50, 100)], highway="tertiary")
    graph = _graph(osm)
    east, west = _edges(graph, 1), _edges(graph, 2)
    assert all(e["oneway"] and e["lanes_forward"] == 3 and e["lanes_backward"] == 0 for e in east)
    # La vía dibujada al revés (oneway=-1) queda en el sentido en que se circula: hacia el oeste.
    for e in west:
        assert e["oneway"] and e["points"][0][0] > e["points"][-1][0]
        assert graph["nodes"][e["from"]]["position"][0] > graph["nodes"][e["to"]]["position"][0]
    start = _node_at(graph, -150, 5)["id"]
    seen = _reachable(graph, start)
    assert _node_at(graph, 150, 5)["id"] in seen and _node_at(graph, -150, -5)["id"] in seen
    assert _node_at(graph, 150, -5)["id"] not in seen  # por ahí solo se entra
    assert _reachable(graph, _node_at(graph, -150, -5)["id"]) == {_node_at(graph, -150, -5)["id"]}
    ring_edges = _edges(graph, 5)
    assert len(ring_edges) == 2 and all(e["oneway"] and e["roundabout"] for e in ring_edges)
    # Desde un acceso se llega al otro dando la vuelta, y la rotonda no se recorre al revés.
    a, b = _node_at(graph, 150, 100)["id"], _node_at(graph, 50, 100)["id"]
    assert b in _reachable(graph, a) and a in _reachable(graph, b)
    entry = _node_at(graph, *ring[0])["id"]
    assert [e["from"] for e in ring_edges if e["to"] == entry] and [e["to"] for e in ring_edges if e["from"] == entry]


def test_tunnels_stay_in_the_graph_with_their_own_heights():
    # Un cerro en el centro: el túnel lo atraviesa por debajo, entre sus dos bocas a nivel.
    size = 300.0
    xs = -size + np.arange(int(size / 2) + 1) * 4.0
    hill = 40.0 * np.exp(-(xs[None, :] ** 2 + xs[:, None] ** 2) / (2 * 40.0**2))
    hf = HeightField(-size, -size, 4.0, 4.0, hill)
    osm = Osm()
    osm.way(1, [(-180, 0), (-120, 0)], highway="primary")
    osm.way(2, [(-120, 0), (-40, 0), (0, 0)], highway="primary", tunnel="yes", layer="-1")
    osm.way(3, [(0, 0), (40, 0), (120, 0)], highway="primary", tunnel="yes", layer="-1", name="Túnel")
    osm.way(4, [(120, 0), (180, 0)], highway="primary")
    osm.way(5, [(-180, 60), (180, 60)], highway="footway", tunnel="building_passage")
    graph = _graph(osm, hf=hf)
    assert graph["stats"]["tunnel_edges"] == 2 and graph["stats"]["components"] == 2
    for way_id in (2, 3):
        (edge,) = _edges(graph, way_id)
        assert edge["tunnel"] and not edge["in_model"] and edge["car"] and edge["layer"] == -1
        assert max(p[1] for p in edge["points"]) < 2.0  # no sube al cerro de 40 m
    middle = _node_at(graph, 0, 0)
    assert middle["position"][1] == pytest.approx(float(hf.sample(-120.0, 0.0)) + roadgraph.ROAD_LIFT, abs=0.3)
    (open_air,) = _edges(graph, 1)
    assert open_air["in_model"] and not open_air["tunnel"]
    (passage,) = _edges(graph, 5)
    assert passage["covered"] and not passage["tunnel"] and not passage["in_model"] and passage["foot"] and not passage["car"]
    # Fuera del túnel el tramo sigue el relieve, con puntos intermedios donde hace falta.
    osm.way(6, [(-180, -30), (180, -30)], highway="residential")
    over = _edges(_graph(osm, hf=hf), 6)[0]
    assert len(over["points"]) > 6 and max(p[1] for p in over["points"]) == pytest.approx(40.0 * math.exp(-900 / 3200) + 0.05, abs=1.0)
    assert over["length"] > 360.5


def test_indoor_corridors_connect_on_foot_but_are_not_in_the_model():
    osm = Osm()
    osm.way(1, [(-150, 0), (-40, 0)], highway="footway")
    osm.way(2, [(-40, 0), (40, 0)], highway="corridor", name="Pasillo de la estación")
    osm.way(3, [(40, 0), (150, 0)], highway="steps", indoor="yes")
    osm.way(4, [(150, 0), (150, 80)], highway="residential")
    graph = _graph(osm)
    assert graph["stats"]["components"] == 1 and graph["stats"]["indoor_edges"] == 2
    (corridor,) = _edges(graph, 2)
    assert corridor["indoor"] and not corridor["in_model"] and corridor["foot"] and not corridor["car"] and not corridor["bicycle"]
    assert _edges(graph, 3)[0]["indoor"] and "indoor" not in _edges(graph, 1)[0] and _edges(graph, 1)[0]["in_model"]


def test_edge_heights_follow_the_bridge_deck():
    osm = Osm()
    osm.way(1, [(-250, 0), (-20, 0)], highway="secondary")
    osm.way(2, [(-20, 0), (20, 0)], highway="secondary", bridge="yes", layer="1")
    osm.way(3, [(20, 0), (250, 0)], highway="secondary")
    osm.way(4, [(0, -200), (0, 200)], share=False, highway="primary")  # pasa por debajo
    area = box(-280, -280, 280, 280)
    rules = load_rules()
    rules["driving_side"] = "right"
    hf = _flat()
    built = streets.build_streets(parse_osm(osm.data, PROJ), hf, area, rules, [], Polygon(), 8.0)
    assert len(built.spans) == 1
    graph = _graph(osm, radius=280.0, built=built, rules=rules)
    (deck,) = _edges(graph, 2)
    assert deck["bridge"] and deck["in_model"]
    assert min(p[1] for p in deck["points"]) > bridges.CLEARANCE - 0.6
    # Los nodos de los extremos del puente quedan arriba, y las calles de acceso suben por la rampa hasta ellos.
    assert _node_at(graph, -20, 0)["position"][1] == pytest.approx(bridges.CLEARANCE, abs=0.6)
    (ramp,) = _edges(graph, 1)
    heights = [p[1] for p in ramp["points"]]
    assert heights[0] < 0.2 and heights[-1] == pytest.approx(bridges.CLEARANCE, abs=0.6) and heights == sorted(heights)
    (below,) = _edges(graph, 4)
    assert max(p[1] for p in below["points"]) < 0.2 and not below["bridge"]
    assert graph["stats"]["components"] == 2  # el puente no se conecta con la calle que cruza por debajo


def test_who_may_use_each_way():
    def who(highway, **tags):
        tags = {key.replace("__", ":"): value for key, value in tags.items()}
        return roadgraph.access({"highway": highway, **tags}, highway, highway in load_rules()["roads"])

    assert who("residential") == (True, True, True)
    assert who("motorway") == (True, False, False)
    assert who("trunk") == (True, True, False) and who("trunk", sidewalk="both") == (True, True, True)
    assert who("trunk", motorroad="yes") == (True, False, False)
    assert who("footway") == (False, False, True) and who("footway", bicycle="yes") == (False, True, True)
    assert who("cycleway") == (False, True, True) and who("cycleway", foot="no") == (False, True, False)
    assert who("steps") == (False, False, True) and who("pedestrian") == (False, False, True)
    assert who("path") == (False, True, True)
    assert who("service", access="private") == (False, False, False)
    assert who("service", access="private", foot="yes") == (False, False, True)
    assert who("residential", motor_vehicle="no") == (False, True, True)
    assert who("residential", vehicle="destination") == (True, True, True)
    assert who("secondary", sidewalk="separate") == (True, True, False)
    assert who("secondary", bicycle="use_sidepath") == (True, False, True)
    assert who("busway") == (False, False, False)


def test_max_speed_from_tags_and_country_defaults():
    def speed(highway, country="CL", urban=True, rules=None, **tags):
        tags = {key.replace("__", ":"): value for key, value in tags.items()}
        return roadgraph.max_speed(tags, highway, country, urban, rules)

    assert speed("residential", maxspeed="30") == (30, "osm")
    assert speed("primary", maxspeed="30 mph") == (48, "osm")
    assert speed("living_street", maxspeed="walk") == (7, "osm")
    assert speed("secondary", maxspeed="DE:urban") == (50, "osm") and speed("secondary", maxspeed="FR:rural") == (80, "osm")
    assert speed("residential", maxspeed="DE:zone30") == (30, "osm")
    assert speed("tertiary", source__maxspeed="IT:urban") == (50, "osm")
    assert speed("primary") == (50, "default") and speed("primary", urban=False) == (100, "default")
    assert speed("motorway") == (120, "default") and speed("motorway", "DE", maxspeed="none") == (130, "default")
    assert speed("motorway", "US") == (105, "default") and speed("residential", "US") == (40, "default")
    assert speed("primary", "GB", urban=False) == (97, "default")
    assert speed("motorway_link", "FR") == (60, "default") and speed("secondary_link", "FR") == (50, "default")
    assert speed("living_street") == (20, "default") and speed("service") == (20, "default") and speed("track", urban=False) == (30, "default")
    assert speed("residential", "ZZ", urban=False) == (50, "default") and speed("unclassified", "", urban=False) == (90, "default")
    assert speed("primary", maxspeed="signals") == (50, "default")
    # Las reglas del usuario mandan sobre las generales del país.
    custom = load_rules(overrides={"speeds": {"urban": 30, "service": 10}})
    assert speed("primary", rules=custom) == (30, "default") and speed("service", rules=custom) == (10, "default")
    with pytest.raises(ValueError):
        load_rules(overrides={"velocidades": {}})


def test_lanes_forward_and_backward():
    rules = load_rules()
    assert roadgraph.lanes_of({}, "residential", False, rules) == (2, 1, 1)
    assert roadgraph.lanes_of({"lanes": "3"}, "primary", False, rules) == (3, 2, 1)
    assert roadgraph.lanes_of({"lanes": "3", "lanes:backward": "2"}, "primary", False, rules) == (3, 1, 2)
    assert roadgraph.lanes_of({"lanes": "5", "lanes:forward": "2", "lanes:backward": "3"}, "primary", False, rules) == (5, 2, 3)
    assert roadgraph.lanes_of({"lanes": "4"}, "primary", True, rules) == (4, 4, 0)
    assert roadgraph.lanes_of({}, "primary", True, rules) == (2, 2, 0)  # media avenida
    assert roadgraph.lanes_of({}, "service", False, rules) == (1, 1, 1)  # una pista compartida
    assert roadgraph.lanes_of({}, "footway", False, rules) == (0, 0, 0)


def test_clip_keeps_only_what_is_inside():
    bounds = (-10.0, -10.0, 10.0, 10.0)
    whole = roadgraph._clip(np.array([[-5.0, 0.0], [5.0, 0.0]]), bounds)
    assert len(whole) == 1 and whole[0][1:] == (False, False)
    (piece,) = roadgraph._clip(np.array([[-30.0, 0.0], [30.0, 0.0]]), bounds)
    assert piece[0].tolist() == [[-10.0, 0.0], [10.0, 0.0]] and piece[1:] == (True, True)
    zigzag = roadgraph._clip(np.array([[0.0, 0.0], [20.0, 0.0], [20.0, 5.0], [0.0, 5.0]]), bounds)
    assert [(p[1], p[2]) for p in zigzag] == [(False, True), (True, False)]
    assert roadgraph._clip(np.array([[20.0, 0.0], [30.0, 5.0]]), bounds) == []
    assert roadgraph._clip(np.array([[-20.0, 15.0], [20.0, 15.0]]), bounds) == []


def test_nearly_coincident_nodes_are_merged_and_no_edge_has_zero_length():
    osm = Osm()
    osm.way(1, [(-50, 0), (0, 0)], highway="residential")
    osm.way(2, [(0, 0), (0.01, 0)], highway="residential")  # un tramo de un centímetro
    osm.way(3, [(0.01, 0), (50, 0)], highway="residential")
    graph = _graph(osm)
    assert graph["stats"]["edges"] == 2 and graph["stats"]["nodes"] == 3 and graph["stats"]["components"] == 1
    assert min(e["length"] for e in graph["edges"]) > 49


def test_signals_and_crossings_become_nodes_with_phases():
    osm = Osm()
    osm.way(1, [(-150, 0), (-60, 0), (0, 0), (150, 0)], highway="secondary", name="Principal")
    osm.way(2, [(0, -150), (0, 0), (0, 150)], highway="secondary", name="Transversal")
    osm.node(0, (0, 0), on_way=True, highway="traffic_signals")
    osm.node(0, (-60, 0), on_way=True, highway="crossing", crossing="zebra")
    rules = load_rules()
    rules["driving_side"] = "right"
    built = streets.build_streets(parse_osm(osm.data, PROJ), _flat(), box(-200, -200, 200, 200), rules, [], Polygon(), 8.0)
    rows = built.props["traffic_lights"]
    assert rows
    graph = _graph(osm, built=built, rules=rules)
    centre = _node_at(graph, 0, 0)
    junction = streets.signal_phases(rows)[0][0]
    assert centre["signal"] == junction and graph["stats"]["signal_nodes"] == 1
    zebra = _node_at(graph, -60, 0)
    assert zebra["crossing"] and not zebra["junction"] and zebra["signal"] == -1
    # Las dos calles del cruce tienen fases contrarias, y coinciden con las de los postes del modelo.
    by_axis = {round(abs(math.cos(row[5]))): phase for row, (_, phase) in zip(rows, streets.signal_phases(rows))}
    for edge in graph["edges"]:
        if centre["id"] not in (edge["from"], edge["to"]):
            assert "signal_phase" not in edge or edge["signal_phase"] == [-1, -1]
            continue
        end = 0 if edge["from"] == centre["id"] else 1
        assert edge["signal_phase"][end] == by_axis[1 if edge["name"] == "Principal" else 0]
        assert edge["signal_phase"][1 - end] == -1
    assert by_axis[0] != by_axis[1]


def test_graph_file_is_written_next_to_the_model(tmp_path, monkeypatch):
    class SignalOnTheWay(FakeFetcher):
        def post_form(self, urls, data, **kwargs):
            osm = fake_osm()
            street = next(el for el in osm["elements"] if el["id"] == 3)
            signal = next(el for el in osm["elements"] if el["id"] == 12)
            # Como en OSM real: el semáforo es uno de los nodos de la calle.
            street["geometry"].insert(1, {"lat": signal["lat"], "lon": signal["lon"]})
            return json.dumps(osm).encode()

    monkeypatch.setattr(scene, "Fetcher", SignalOnTheWay)
    out = tmp_path / "map.glb"
    summary = scene.generate(scene.Options(lat=LAT, lon=LON, radius=200, output=str(out), resolution=2.0, chunk_size=200, rules={"context": "urban"}))
    meta = json.loads(out.with_suffix(".json").read_text(encoding="utf-8"))
    assert meta["graph"]["file"] == "map_grafo.json" and summary["graph"] == meta["graph"]
    graph = json.loads((tmp_path / "map_grafo.json").read_text(encoding="utf-8"))
    assert roadgraph.check(graph) == []
    assert graph["driving_side"] == meta["driving_side"] and graph["stats"]["edges"] == meta["graph"]["edges"] == len(graph["edges"])
    # Las tres vías del OSM de prueba están, también el túnel que el modelo no dibuja.
    by_way = {e["osm_id"]: e for e in graph["edges"]}
    assert set(by_way) == {3, 4, 5}
    assert by_way[5]["tunnel"] and not by_way[5]["in_model"] and by_way[3]["in_model"] and by_way[3]["name"] == "Calle Uno"
    assert by_way[4]["kind"] == "path" and by_way[4]["foot"] and not by_way[4]["car"]
    # La altura de los tramos es la del modelo: la misma que trae la lista de calles dibujadas.
    road = next(r for r in meta["roads"] if r["id"] == 3)
    drawn = {(p[0], p[2]): p[1] for p in road["points"]}
    for x, y, z in by_way[3]["points"]:
        if (x, z) in drawn:
            assert y == pytest.approx(drawn[(x, z)], abs=0.02)
    assert sum((x, z) in drawn for x, _, z in by_way[3]["points"]) >= 2
    # El semáforo del OSM de prueba quedó como nodo, con el mismo cruce que los postes del modelo.
    signalled = [n for n in graph["nodes"] if n["signal"] >= 0]
    assert len(signalled) == 1 and signalled[0]["signal"] == meta["traffic_signals"][0]["junction"]
    assert sum(1 for n in graph["nodes"] if n["boundary"]) == 2  # la calle sale del mapa por el norte y por el sur

    off = tmp_path / "sin.glb"
    summary = scene.generate(scene.Options(lat=LAT, lon=LON, radius=200, output=str(off), resolution=2.0, chunk_size=200, graph=False, places=False))
    meta = json.loads(off.with_suffix(".json").read_text(encoding="utf-8"))
    assert not (tmp_path / "sin_grafo.json").exists() and "graph" not in meta and "pois" not in meta and "graph" not in summary


def test_cli_flags_turn_the_game_data_off():
    import argparse

    from mapgen import cli

    parser = argparse.ArgumentParser()
    cli._add_generate(parser.add_subparsers(dest="command"))
    on = options_from_args(parser.parse_args(["generate", "--", "-33.4", "-70.6"]))
    off = options_from_args(parser.parse_args(["generate", "--no-graph", "--no-places", "--", "-33.4", "-70.6"]))
    assert on.graph and on.places and not off.graph and not off.places
    assert main is not None


# ---- lugares y direcciones


def test_query_asks_for_places_without_touching_the_model_data():
    assert 'node["name"]["amenity"]' in QUERY and 'node["addr:housenumber"]' in QUERY
    # Las áreas con nombre se piden aparte y solo con su centro: no agregan geometría al modelo.
    assert QUERY.rstrip().endswith("out tags center;") and QUERY.count("out geom;") == 1
    extra = QUERY.split("out geom;")[1]
    assert "way[" in extra and all('[!"building"]' in line for line in extra.splitlines() if line.strip().startswith(("way", "relation")))
    centre_only = {"elements": [{"type": "way", "id": 1, "tags": {"name": "Feria", "amenity": "marketplace", "leisure": "park"}, "center": _geo(0, 0)}]}
    assert parse_osm(centre_only, PROJ) == []


def test_classify_places():
    assert places.classify({"amenity": "restaurant", "name": "El Hoyo"}) == ("food", "amenity", "restaurant")
    assert places.classify({"amenity": "restaurant"}) is None  # sin nombre no es un lugar
    assert places.classify({"shop": "bakery", "name": "Pan"}) == ("shop", "shop", "bakery")
    assert places.classify({"tourism": "hotel", "name": "H"}) == ("lodging", "tourism", "hotel")
    assert places.classify({"tourism": "museum", "name": "M"}) == ("culture", "tourism", "museum")
    assert places.classify({"amenity": "place_of_worship", "name": "Catedral"})[0] == "worship"
    assert places.classify({"office": "government", "name": "Seremi"}) == ("office", "office", "government")
    assert places.classify({"highway": "bus_stop"}) == ("transport", "highway", "bus_stop")
    assert places.classify({"railway": "station", "name": "Central", "amenity": "cafe"}) == ("transport", "railway", "station")
    assert places.classify({"amenity": "fountain", "name": "Pila"})[0] == "other"
    assert places.classify({"building": "yes", "name": "Torre"}) is None
    assert places.address({"addr:street": "Merced", "addr:housenumber": "860", "addr:postcode": "8320000"}) == {
        "street": "Merced", "housenumber": "860", "postcode": "8320000", "city": ""}  # fmt: skip
    assert places.address({"addr:city": "Santiago"}) == {} and places.address({"addr:housename": "Villa Luz"})["housename"] == "Villa Luz"


def _square(x, y, size):
    return [(x, y), (x + size, y), (x + size, y + size), (x, y + size), (x, y)]


def test_places_know_their_building_and_address():
    osm = Osm()
    osm.way(10, _square(0, 0, 40), share=False, building="retail", name="Galería Central", addr__street="Merced", addr__housenumber="860", addr__postcode="8320000")
    osm.way(11, _square(60, 0, 20), share=False, building="yes", amenity="theatre", name="Teatro Viejo")
    osm.way(12, _square(-80, 0, 20), share=False, building="house")  # sin nombre ni dirección: no tiene ficha
    osm.way(13, _square(-80, 40, 20), share=False, building="apartments")
    osm.way(14, [(-150, -30), (150, -30)], highway="residential", name="Merced")
    osm.way(15, [(-150, -30), (-150, 100)], highway="footway", name="Pasaje Uno")
    osm.node(20, (10, 10), amenity="cafe", name="Café Uno", cuisine="coffee_shop", phone="+56 2 0000 0000", addr__street="Merced", addr__housenumber="860", addr__unit="12")
    osm.node(21, (30, 30), shop="books", name="Libros", website="https://example.org")
    osm.node(22, (0, -50), highway="bus_stop", name="Merced / Estado")
    osm.node(23, (4, -46), public_transport="platform", name="Merced / Estado")
    osm.node(24, (2, -32), public_transport="stop_position", name="Merced / Estado")
    osm.node(25, (100, 100), tourism="artwork", name="Estatua")
    osm.node(26, (-70, 50), addr__street="Estado", addr__housenumber="15")
    osm.node(27, (-72, 55), addr__street="Estado", addr__housenumber="17")
    osm.node(28, (120, 60), addr__street="Estado", addr__housenumber="99")  # dirección suelta, sin edificio
    osm.node(29, (900, 900), amenity="bank", name="Lejos")  # fuera del mapa
    osm.node(30, (-20, -20), amenity="bench")
    # Un área con nombre que no es edificio llega solo con su centro.
    osm.elements.append({"type": "way", "id": 31, "tags": {"leisure": "stadium", "name": "Estadio"}, "center": _geo(-120, 120)})
    hf = _flat(height=7.0)
    area = box(-200, -200, 200, 200)
    found = places.collect(osm.data, parse_osm(osm.data, PROJ), PROJ, area, hf, {10: 12.5})
    pois = {p["name"]: p for p in found["pois"]}
    assert set(pois) == {"Café Uno", "Libros", "Merced / Estado", "Estatua", "Teatro Viejo", "Estadio"}
    assert [p["id"] for p in found["pois"]] == list(range(len(found["pois"])))
    cafe = pois["Café Uno"]
    assert cafe["category"] == "food" and cafe["type"] == "cafe" and cafe["building"] == 10 and cafe["osm_type"] == "node"
    assert cafe["position"] == pytest.approx([10.0, 7.0, -10.0], abs=0.02)
    assert cafe["address"]["unit"] == "12" and cafe["tags"] == {"cuisine": "coffee_shop"}
    assert "phone" not in json.dumps(found) and "example.org" not in json.dumps(found)  # sin datos de contacto
    assert pois["Libros"]["building"] == 10 and pois["Estatua"]["building"] == 0
    assert pois["Teatro Viejo"]["building"] == 11 and pois["Teatro Viejo"]["category"] == "culture" and pois["Teatro Viejo"]["osm_type"] == "way"
    assert pois["Estadio"]["position"] == pytest.approx([-120.0, 7.0, -120.0], abs=0.02) and pois["Estadio"]["category"] == "leisure"
    # El paradero dibujado tres veces queda una vez: el poste.
    stops = [p for p in found["pois"] if p["category"] == "transport"]
    assert len(stops) == 1 and stops[0]["type"] == "bus_stop"

    buildings = {b["id"]: b for b in found["buildings"]}
    assert set(buildings) == {10, 11, 13}
    gallery = buildings[10]
    assert (gallery["name"], gallery["type"], gallery["street"], gallery["housenumber"], gallery["postcode"]) == ("Galería Central", "retail", "Merced", "860", "8320000")
    assert gallery["height"] == 12.5 and len(gallery["addresses"]) == 2 and gallery["addresses"][1]["unit"] == "12"
    assert area.contains(box(gallery["position"][0], -gallery["position"][2], gallery["position"][0] + 0.1, -gallery["position"][2] + 0.1))
    assert buildings[11]["name"] == "Teatro Viejo" and buildings[11]["street"] == "" and "addresses" not in buildings[11]
    # Las direcciones dibujadas como puntos dentro de un edificio pasan a su ficha.
    assert buildings[13]["street"] == "Estado" and buildings[13]["housenumber"] == "15" and [a["housenumber"] for a in buildings[13]["addresses"]] == ["15", "17"]
    assert found["addresses"] == [{"street": "Estado", "housenumber": "99", "postcode": "", "city": "", "position": [120.0, 7.0, -60.0]}]
    assert [(s["name"], s["highway"], s["length"]) for s in found["streets"]] == [("Merced", "residential", 300.0), ("Pasaje Uno", "footway", 130.0)]
    assert found["streets"][0]["position"] == pytest.approx([0.0, 7.0, 30.0], abs=0.05)
    assert places.counts(found) == {"pois": 6, "by_category": {"culture": 1, "food": 1, "leisure": 1, "shop": 1, "tourism": 1, "transport": 1},
                                    "buildings": 3, "addresses": 1, "streets": 2}  # fmt: skip


def test_places_end_up_in_the_json(tmp_path, monkeypatch):
    class WithPlaces(FakeFetcher):
        def post_form(self, urls, data, **kwargs):
            osm = fake_osm()
            osm["elements"][0]["tags"].update({"name": "Edificio Uno", "addr:street": "Calle Uno", "addr:housenumber": "10"})
            osm["elements"] += [
                {"type": "node", "id": 70, "lat": LAT + 0.0001, "lon": LON + 0.0001, "tags": {"amenity": "pharmacy", "name": "Farmacia"}},
                {"type": "node", "id": 71, "lat": LAT - 0.0012, "lon": LON - 0.0010, "tags": {"highway": "bus_stop", "name": "Paradero 1"}},
            ]
            return json.dumps(osm).encode()

    monkeypatch.setattr(scene, "Fetcher", WithPlaces)
    out = tmp_path / "map.glb"
    summary = scene.generate(scene.Options(lat=LAT, lon=LON, radius=200, output=str(out), resolution=2.0, chunk_size=200, rules={"context": "urban"}))
    meta = json.loads(out.with_suffix(".json").read_text(encoding="utf-8"))
    assert summary["places"] == meta["places"] and meta["places"]["pois"] == 2 and "pois" not in summary
    pharmacy = next(p for p in meta["pois"] if p["name"] == "Farmacia")
    assert pharmacy["category"] == "health" and pharmacy["building"] == 1
    assert abs(pharmacy["position"][1]) < 3.0  # sobre el terreno, cerca del origen
    (building,) = meta["buildings"]
    assert building["id"] == 1 and building["name"] == "Edificio Uno" and building["housenumber"] == "10" and building["height"] > 10
    assert [s["name"] for s in meta["streets"]] == ["Calle Uno"]
    assert any("OpenStreetMap" in line for line in meta["attribution"])


# ---- el ayudante de Godot, si hay un Godot 4 a mano: MAPGEN_GODOT=/ruta/al/ejecutable

GODOT_CHECK = '''extends Node

const MapgenData := preload("res://addons/mapgen/mapgen_data.gd")


func _ready() -> void:
	var args := OS.get_cmdline_user_args()
	var data := MapgenData.new()
	if not data.load_file(args[0]):
		print("RESULT ", JSON.stringify({"error": data.error}))
		get_tree().quit(1)
		return
	var routes := []
	for i in range(1, args.size()):
		var parts := args[i].split(":")
		var route := data.find_path_nodes(int(parts[1]), int(parts[2]), parts[0])
		var gap := 0.0
		var pts: PackedVector3Array = route["points"]
		var along := 0.0
		for k in range(1, pts.size()):
			along += pts[k - 1].distance_to(pts[k])
		if route["found"]:
			gap = maxf(pts[0].distance_to(data.node_position(int(parts[1]))), pts[pts.size() - 1].distance_to(data.node_position(int(parts[2]))))
		routes.append({"query": args[i], "found": route["found"], "length": route["length"], "along": along, "gap": gap, "edges": Array(route["edges"]), "nodes": Array(route["nodes"])})
	var near := data.nearest_node(Vector3.ZERO, "car")
	print("RESULT ", JSON.stringify({
		"nodes": data.nodes.size(), "edges": data.edges.size(), "side": data.driving_side(), "routes": routes,
		"nearest_car": near, "categories": data.poi_categories(), "health": data.pois("health").size(), "pharmacy": data.pois("pharmacy").size(),
		"streets": Array(data.street_names()), "boundary": Array(data.boundary_nodes("car")),
		"entries": Array(data.entry_nodes("car")), "exits": Array(data.exit_nodes("car")), "walk_in": Array(data.entry_nodes("foot")),
	}))
	get_tree().quit()
'''


def shortest(graph, start, goal, mode):
    """Largo de la ruta más corta (Dijkstra), con las mismas reglas de sentido que el ayudante de Godot."""
    import heapq

    out = {}
    for e in graph["edges"]:
        if not e[mode]:
            continue
        out.setdefault(e["from"], []).append((e["to"], e["length"]))
        back = mode == "foot" or not (e.get("oneway_bicycle", e["oneway"]) if mode == "bicycle" else e["oneway"])
        if back:
            out.setdefault(e["to"], []).append((e["from"], e["length"]))
    best = {start: 0.0}
    queue = [(0.0, start)]
    while queue:
        cost, node = heapq.heappop(queue)
        if node == goal:
            return cost
        if cost > best.get(node, math.inf):
            continue
        for other, length in out.get(node, []):
            if cost + length < best.get(other, math.inf):
                best[other] = cost + length
                heapq.heappush(queue, (cost + length, other))
    return None


def run_godot_check(godot, project, json_path, queries):
    """Corre el ayudante en Godot sin ventana sobre un mapa y devuelve lo que respondió."""
    import shutil
    import subprocess
    from pathlib import Path

    project = Path(project)
    addon = Path(__file__).parent.parent / "docs" / "godot" / "addons" / "mapgen"
    shutil.copytree(addon, project / "addons" / "mapgen", dirs_exist_ok=True)
    (project / "project.godot").write_text('config_version=5\n\n[application]\n\nconfig/name="mapgen-datos"\nconfig/features=PackedStringArray("4.5")\n')
    (project / "check.gd").write_text(GODOT_CHECK, encoding="utf-8")
    (project / "check.tscn").write_text('[gd_scene load_steps=2 format=3]\n\n[ext_resource type="Script" path="res://check.gd" id="1"]\n\n[node name="Check" type="Node"]\nscript = ExtResource("1")\n')
    run = subprocess.run([godot, "--headless", "--path", str(project), "check.tscn", "--", str(json_path), *queries], capture_output=True, text=True, timeout=300)
    lines = [line for line in run.stdout.splitlines() if line.startswith("RESULT ")]
    assert lines, run.stdout[-2000:] + run.stderr[-2000:]
    assert "SCRIPT ERROR" not in run.stdout + run.stderr, (run.stdout + run.stderr)[-2000:]
    return json.loads(lines[0][7:])


@pytest.mark.skipif(not __import__("os").environ.get("MAPGEN_GODOT"), reason="necesita Godot 4: MAPGEN_GODOT=/ruta/al/ejecutable")
def test_godot_helper_finds_the_same_routes(tmp_path, monkeypatch):
    import os

    osm = Osm()
    osm.way(1, [(-300, 5), (-50, 5), (50, 5), (300, 5)], highway="primary", oneway="yes", name="Avenida")
    osm.way(2, [(-300, -5), (-50, -5), (50, -5), (300, -5)], highway="primary", oneway="-1", name="Avenida")
    osm.way(3, [(-50, 5), (-50, -5)], highway="primary_link", oneway="yes")
    osm.way(4, [(50, -5), (50, 5)], highway="primary_link", oneway="yes")
    osm.way(5, [(-50, 5), (-50, 100), (50, 100), (50, 5)], highway="residential", name="Vuelta")
    osm.way(6, [(-50, 100), (0, 140), (50, 100)], highway="footway")
    osm.node(60, (0, 120), amenity="pharmacy", name="Farmacia")
    osm.node(61, (20, 120), amenity="cafe", name="Café")

    class Synthetic(FakeFetcher):
        def post_form(self, urls, data, **kwargs):
            return json.dumps(osm.data).encode()

    monkeypatch.setattr(scene, "Fetcher", Synthetic)
    project = tmp_path / "proyecto"
    (project / "maps").mkdir(parents=True)
    out = project / "maps" / "mapa.glb"
    scene.generate(scene.Options(lat=LAT, lon=LON, radius=200, output=str(out), resolution=2.0, chunk_size=200, flat=True, buildings=False, trees=False))
    out.unlink()  # el ayudante solo necesita los .json
    graph = json.loads((project / "maps" / "mapa_grafo.json").read_text(encoding="utf-8"))
    ids = [n["id"] for n in graph["nodes"]]
    queries = [f"{mode}:{a}:{b}" for mode in ("car", "bicycle", "foot") for a in ids for b in ids if a != b]
    got = run_godot_check(os.environ["MAPGEN_GODOT"], project, out.with_suffix(".json"), queries)
    assert got["nodes"] == len(graph["nodes"]) and got["edges"] == len(graph["edges"]) and got["side"] == "right"
    assert got["health"] == 1 and got["pharmacy"] == 1 and got["categories"] == {"food": 1, "health": 1}
    assert got["streets"] == ["Avenida", "Vuelta"] and len(got["boundary"]) == 4
    # Por cada calzada de sentido único se entra por un extremo y se sale por el otro; a pie, por cualquiera.
    assert len(got["entries"]) == 2 and len(got["exits"]) == 2 and not set(got["entries"]) & set(got["exits"]) and len(got["walk_in"]) == 4
    found = 0
    for route in got["routes"]:
        mode, a, b = route["query"].split(":")
        want = shortest(graph, int(a), int(b), mode)
        assert route["found"] == (want is not None), route["query"]
        if want is None:
            continue
        found += 1
        assert route["length"] == pytest.approx(want, abs=0.05) and route["along"] == pytest.approx(want, abs=0.5) and route["gap"] < 0.01
        assert route["nodes"][0] == int(a) and route["nodes"][-1] == int(b) and len(route["nodes"]) == len(route["edges"]) + 1
        if mode == "car":
            for edge_id, node in zip(route["edges"], route["nodes"]):
                edge = graph["edges"][int(edge_id)]
                assert edge["car"] and (edge["from"] == node or not edge["oneway"])
    assert 0 < found < len(got["routes"])  # con sentidos únicos, no toda ruta en auto existe


@pytest.mark.parametrize("side", ["left", "right"])
@pytest.mark.parametrize("kind", ["stop", "give_way", "traffic_signals"])
def test_painted_controls_follow_approach(side, kind):
    osm = Osm()
    osm.way(1, [(-150, 0), (0, 0), (150, 0)], highway="primary")
    osm.way(2, [(0, -150), (0, 0), (0, 150)], highway="residential")
    osm.node(0, (0, 0), on_way=True, highway=kind)
    rules = load_rules()
    rules["driving_side"] = side
    built = streets.build_streets(parse_osm(osm.data, PROJ), _flat(), box(-200, -200, 200, 200), rules, [], Polygon(), 8.0)
    graph = _graph(osm, built=built, rules=rules)
    bars = [(e, c) for e in graph["edges"] for c in e.get("controls", [])]
    assert len(bars) == len(built.stop_lines) == (4 if kind == "traffic_signals" else 2)
    for edge, bar in bars:
        end = 1 if bar["forward"] else 0
        assert bar["kind"] == kind
        assert 0 < (edge["length"] - bar["s"] if end else bar["s"]) < 20
        if kind == "traffic_signals":
            assert bar["signal"] == 0 and bar["phase"] == edge["signal_phase"][end]
        else:
            assert edge["osm_id"] == 2


def test_directional_limits_follow_graph_orientation():
    osm = Osm()
    tags = {"highway": "primary", "maxspeed": "50", "maxspeed:forward": "20 mph", "maxspeed:backward": "40"}
    osm.way(1, [(-100, 0), (100, 0)], **tags)
    osm.way(2, [(-100, 50), (100, 50)], oneway="-1", **tags)
    graph = _graph(osm)
    road, reverse = _edges(graph, 1)[0], _edges(graph, 2)[0]
    assert (road["maxspeed"], road["maxspeed_forward"], road["maxspeed_backward"]) == (50, 32, 40)
    assert reverse["maxspeed_forward"] == 40 and "maxspeed_backward" not in reverse
