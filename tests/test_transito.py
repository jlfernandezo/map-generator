"""Tránsito: vehículos en las pistas del grafo de calles."""

import math

import shapely

from mapgen import traffic
from mapgen.rules import load_rules


def _edge(eid, a, b, points, highway="primary", lanes=2, forward=1, backward=1, oneway=False, width=7.0, **extra):
    edge = {"id": eid, "from": a, "to": b, "highway": highway, "kind": "road", "osm_id": 100 + eid, "width": width, "lanes": lanes,
            "lanes_forward": forward, "lanes_backward": backward, "oneway": oneway, "maxspeed": 50, "bridge": False, "tunnel": False,
            "in_model": True, "car": True, "points": [[x, 0.0, -y] for x, y in points]}  # fmt: skip
    edge.update(extra)
    return edge


def _graph(edges, nodes=None, side="right"):
    count = 1 + max(max(e["from"], e["to"]) for e in edges)
    nodes = nodes or [{"id": i, "junction": False, "boundary": True, "signal": -1, "crossing": False} for i in range(count)]
    return {"driving_side": side, "nodes": nodes, "edges": edges}


def _rules(**traffic_rule):
    rules = load_rules()
    rules["traffic"].update(traffic_rule)
    return rules


def test_lado_de_conduccion_y_sentido():
    graph = _graph([_edge(0, 0, 1, [(0, 0), (600, 0)])])
    right = traffic.plan(graph, _rules())
    assert right and {v["forward"] for v in right} == {True, False}
    for v in right:
        # Hacia el este (sentido del tramo) por el sur; de vuelta, por el norte.
        assert (v["y"] < 0) == v["forward"]
        assert abs(math.cos(v["yaw"]) - (1.0 if v["forward"] else -1.0)) < 1e-6
    left = traffic.plan(_graph([_edge(0, 0, 1, [(0, 0), (600, 0)])], side="left"), _rules())
    assert left and all((v["y"] > 0) == v["forward"] for v in left)
    # Una etiqueta driving_side del tramo manda sobre la del país.
    tagged = traffic.plan(_graph([_edge(0, 0, 1, [(0, 0), (600, 0)], driving_side="left")]), _rules())
    assert all((v["y"] > 0) == v["forward"] for v in tagged)


def test_sentido_unico_y_pistas():
    graph = _graph([_edge(0, 0, 1, [(0, 0), (0, 800)], lanes=3, forward=3, backward=0, oneway=True, width=10.5)])
    out = traffic.plan(graph, _rules())
    assert out and all(v["forward"] for v in out)
    assert {v["lane"] for v in out} == {0, 1, 2}
    assert all(abs(v["x"]) <= 3.6 + 1e-6 for v in out)  # dentro de la calzada
    # Las pistas de un mismo sentido no se pisan: el vehículo de atrás empieza donde termina el de adelante.
    for lane in range(3):
        row = sorted((v for v in out if v["lane"] == lane), key=lambda v: v["s"])
        for a, b in zip(row, row[1:]):
            assert b["s"] - a["s"] >= (traffic.SIZES[a["kind"]][0] + traffic.SIZES[b["kind"]][0]) / 2


def test_densidad_segun_jerarquia():
    line = [(0, 0), (2000, 0)]
    big = traffic.plan(_graph([_edge(0, 0, 1, line, highway="primary")]), _rules(per_tile=10_000, max=10_000))
    small = traffic.plan(_graph([_edge(0, 0, 1, line, highway="residential")]), _rules(per_tile=10_000, max=10_000))
    assert len(big) > 2.5 * len(small) > 0


def test_tramos_sin_vehiculos():
    line = [(0, 0), (500, 0)]
    for extra in ({"tunnel": True}, {"roundabout": True}, {"in_model": False}, {"covered": True}, {"layer": -1}, {"car": False},
                  {"highway": "service", "subtype": "parking_aisle"}):  # fmt: skip
        assert traffic.plan(_graph([_edge(0, 0, 1, line, **extra)]), _rules()) == [], extra
    # Vía exclusiva de buses: solo buses.
    busway = traffic.plan(_graph([_edge(0, 0, 1, line, highway="busway", car=False)]), _rules())
    assert busway and {v["kind"] for v in busway} == {"bus"}


def test_cola_ante_semaforo_y_cruces_libres():
    nodes = [{"id": 0, "junction": False, "boundary": True, "signal": -1, "crossing": False},
             {"id": 1, "junction": True, "boundary": False, "signal": 7, "crossing": False}]  # fmt: skip
    for n in range(2, 5):
        nodes.append({"id": n, "junction": False, "boundary": True, "signal": -1, "crossing": False})
    edges = [_edge(0, 0, 1, [(-300, 0), (0, 0)], signal_phase=[-1, 0]), _edge(1, 1, 2, [(0, 0), (300, 0)], signal_phase=[0, -1]),
             _edge(2, 1, 3, [(0, 0), (0, 300)], signal_phase=[1, -1]), _edge(3, 4, 1, [(0, -300), (0, 0)], signal_phase=[-1, 1])]  # fmt: skip
    out = traffic.plan(_graph(edges, nodes), _rules())
    stopped = [v for v in out if v["stopped"]]
    assert stopped
    # Todos los detenidos van hacia el cruce, en la misma fase, y en cola desde la línea de detención.
    red = {v["edge"] for v in stopped}
    assert red in ({0, 1}, {2, 3})
    assert all(v["forward"] == (v["edge"] in (0, 3)) for v in stopped)  # los tramos 1 y 2 salen del cruce: su cola va en contra
    for v in out:
        assert math.hypot(v["x"], v["y"]) > 3.5 + traffic.SIZES[v["kind"]][0] / 2 - 1e-6  # nadie dentro del cruce
    first = min(math.hypot(v["x"], v["y"]) for v in stopped)
    assert first < 3.5 + 13.0


def test_paso_peatonal_libre():
    nodes = [{"id": 0, "junction": False, "boundary": True, "signal": -1, "crossing": False},
             {"id": 1, "junction": False, "boundary": False, "signal": -1, "crossing": True},
             {"id": 2, "junction": False, "boundary": True, "signal": -1, "crossing": False}]  # fmt: skip
    edges = [_edge(0, 0, 1, [(-200, 0), (0, 0)], highway="trunk"), _edge(1, 1, 2, [(0, 0), (200, 0)], highway="trunk")]
    out = traffic.plan(_graph(edges, nodes), _rules(scale=5.0, per_tile=10_000, max=10_000))
    assert out
    for v in out:
        assert abs(v["x"]) - traffic.SIZES[v["kind"]][0] / 2 >= traffic.CROSSWALK / 2 - 1e-6


def test_buses_por_recorrido_y_camiones():
    line = [(0, 0), (3000, 0)]
    rules = _rules(per_tile=10_000, max=10_000)
    on_route = traffic.plan(_graph([_edge(0, 0, 1, line, highway="secondary")]), rules, routes={100: 3})
    off_route = traffic.plan(_graph([_edge(0, 0, 1, line, highway="secondary")]), rules, routes={999: 1})
    buses = lambda vs: sum(v["kind"] == "bus" for v in vs)  # noqa: E731
    assert buses(on_route) > 0 and buses(off_route) == 0
    no_trucks = traffic.plan(_graph([_edge(0, 0, 1, line, highway="trunk")]), rules, way_tags={100: {"hgv": "no"}})
    trucks = traffic.plan(_graph([_edge(0, 0, 1, line, highway="trunk")]), rules)
    assert not any(v["kind"] == "truck" for v in no_trucks) and any(v["kind"] == "truck" for v in trucks)
    assert traffic.bus_ways({"elements": [{"type": "relation", "tags": {"route": "bus"}, "members": [{"type": "way", "ref": 5}, {"type": "node", "ref": 6}]},
                                          {"type": "relation", "tags": {"route": "hiking"}, "members": [{"type": "way", "ref": 5}]}]}) == {5: 1}  # fmt: skip


def test_tope_por_tesela_y_calzada():
    edges = [_edge(k, 2 * k, 2 * k + 1, [(0, 20.0 * k), (1000, 20.0 * k)], highway="motorway", lanes=4, forward=2, backward=2, width=14.0) for k in range(5)]
    out = traffic.plan(_graph(edges), _rules(per_tile=40, tile=250.0, max=10_000))
    cells = {}
    for v in out:
        cells[(math.floor(v["x"] / 250), math.floor(v["y"] / 250))] = cells.get((math.floor(v["x"] / 250), math.floor(v["y"] / 250)), 0) + 1
    assert out and max(cells.values()) <= 40
    assert len(traffic.plan(_graph(edges), _rules(max=30))) <= 30
    # Fuera de la calzada dibujada no queda nada.
    carriage = shapely.box(-10, -4, 1010, 0)  # solo la mitad sur de la primera vía
    kept = traffic.plan(_graph(edges[:1]), _rules(), carriage=carriage)
    assert kept and all(v["forward"] for v in kept)


def test_modelos():
    for kind in ("bus", "truck", "sedan", "van"):
        mesh = traffic.model(kind, 1)["paint"]
        pts = mesh.arrays()[0]
        length, width = traffic.SIZES[kind]
        assert abs((pts[:, 0].max() - pts[:, 0].min()) - length) < 0.2
        assert pts[:, 1].max() - pts[:, 1].min() <= width + 0.1
        assert pts[:, 2].min() >= -1e-6
    assert traffic.model_key("bus", 0) == "bus_1" and traffic.model_key("sedan", 2) == "car_sedan_3"


def test_esquiva_autos_estacionados():
    graph = _graph([_edge(0, 0, 1, [(0, 0), (600, 0)], highway="secondary", lanes=2, forward=2, backward=0, oneway=True, width=9.0)])
    free = traffic.plan(graph, _rules())
    outer = [v for v in free if v["lane"] == 1]
    assert outer
    # Una fila de autos estacionados junto a la solera derecha (sur), pegada a la pista de afuera.
    parked = [(x + 0.5, -3.6, 0.0) for x in range(0, 600, 6)]
    out = traffic.plan(graph, _rules(), parked=parked)
    boxes = [shapely.Polygon(traffic._footprint(x, y, 1.0, 0.0, *traffic.PARKED_SIZE)) for x, y, _ in parked]
    for v in out:
        mine = shapely.Polygon(traffic._footprint(v["x"], v["y"], v["dx"], v["dy"], *traffic.SIZES[v["kind"]]))
        assert not any(mine.intersects(b) for b in boxes)
    assert any(v["lane"] == 1 and v["offset"] != o["offset"] for v in out for o in outer[:1])
