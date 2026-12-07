"""Tránsito sin choques: separación por largo, cruces libres, curvas, uniones, obstáculos, tableros y la
revisión final con cajas orientadas (``mapgen.vehicle_boxes``), en calles sintéticas."""

import math

import numpy as np
import shapely

from mapgen import curbside, traffic, vehicle_boxes as vb
from tests.test_transito import _edge, _graph, _rules

BIG = dict(per_tile=100_000, max=100_000)


def _boxes(out, margin_free=True):
    return [vb.box(v["x"], v["y"], v["yaw"], *traffic.SIZES[v["kind"]], v["kind"], v["z"], v["bridge"]) for v in out]


def _no_clash(out):
    assert vb.clashes(_boxes(out), 0.0) == []


def _node(i, **extra):
    node = {"id": i, "junction": False, "boundary": True, "signal": -1, "crossing": False}
    node.update(extra)
    return node


# ------------------------------------------------------------------ cajas orientadas


def test_cajas_orientadas():
    a = vb.box(0, 0, 0.0, 4.4, 1.8)
    assert vb.touches(a, vb.box(4.0, 0, 0.0, 4.4, 1.8))
    assert not vb.touches(a, vb.box(4.6, 0, 0.0, 4.4, 1.8))
    assert vb.touches(a, vb.box(4.6, 0, 0.0, 4.4, 1.8), margin=0.3)  # holgura
    # Girada 45°: sus esquinas no alcanzan aunque los círculos que las encierran se crucen.
    assert not vb.touches(a, vb.box(4.3, 2.3, math.pi / 4, 2.0, 1.0))
    assert vb.touches(a, vb.box(2.6, 0.9, math.pi / 4, 2.0, 1.0))
    # En altura: uno sobre un puente no choca con el de abajo; sin altura conocida, solo si ninguno va en puente.
    assert not vb.touches(vb.box(0, 0, 0, 4.4, 1.8, "sedan", 0.0), vb.box(0, 0, 0, 4.4, 1.8, "sedan", 6.0, True))
    assert vb.touches(vb.box(0, 0, 0, 12, 2.5, "bus", 0.0), vb.box(0, 0, 0, 4.4, 1.8, "sedan", 3.0))
    assert not vb.touches(vb.box(0, 0, 0, 4.4, 1.8, "parked"), vb.box(0, 0, 0, 4.4, 1.8, "sedan", 7.0, True))


def test_resolver_quita_y_cuenta():
    movers = [vb.box(0, 0, 0, 4.4, 1.8), vb.box(3, 0, 0, 4.4, 1.8), vb.box(20, 0, 0, 4.4, 1.8), vb.box(40, 0, 0, 4.4, 1.8)]
    fixed = [vb.box(41, 0, 0, 4.2, 1.6, "shelter")]
    keep, removed = vb.resolve(movers, fixed)
    assert keep == [True, False, True, False]  # el primero tiene prioridad; el obstáculo fijo nunca se quita
    assert removed == {"vehicles": 1, "obstacles": 1, "decks": 0}


def test_tablero_bajo_y_vehiculo_encima():
    # Rampa de un paso sobre nivel: sube de 0 a 7 m en 70 m, de 8 m de ancho, a lo largo del eje x.
    deck = vb.Deck([(0, 0), (70, 0)], [0.0, 7.0], 4.0)
    assert np.isnan(deck.height_at([(-1, 0), (35, 5)])).all()
    assert abs(deck.height_at([(35, 1)])[0] - 3.5) < 1e-6
    under = lambda x: vb.box(x, 0, math.pi / 2, 4.4, 1.8, "sedan", 0.0)  # noqa: E731 - auto de una calle que cruza abajo
    assert deck.hits(under(20))  # losa a 2 m (su cara de abajo a 0,6 m): no cabe
    assert not deck.hits(under(65))  # losa a 6,5 m: pasa por debajo
    assert not deck.hits(vb.box(20, 0, 0.0, 4.4, 1.8, "sedan", 2.0, True))  # va sobre la rampa
    own = vb.Deck([(0, 0), (70, 0)], [0.0, 7.0], 4.0, edge=5)
    assert not own.hits(vb.box(30, 0, 0.0, 4.4, 1.8, "sedan", 0.0, edge=5))


# ------------------------------------------------------------------ calles sintéticas


def test_carril_recto_separacion_por_largo():
    edge = _edge(0, 0, 1, [(0, 0), (3000, 0)], highway="trunk", lanes=1, forward=1, backward=0, oneway=True, width=3.5)
    out = traffic.plan(_graph([edge]), _rules(scale=4.0, **BIG))
    assert len(out) > 60
    assert {"bus", "truck"} & {v["kind"] for v in out}
    _no_clash(out)
    row = sorted(out, key=lambda v: v["s"])
    for back, front in zip(row, row[1:]):
        lb, lf = traffic.SIZES[back["kind"]][0], traffic.SIZES[front["kind"]][0]
        gap = front["s"] - back["s"] - (lb + lf) / 2
        need = traffic.min_gap(max(lb, lf), back["stopped"] and front["stopped"])
        assert gap >= need - 0.05, (back["kind"], front["kind"], gap, need)
    assert traffic.min_gap(12.0, False) > traffic.min_gap(4.4, False) > traffic.min_gap(4.4, True)


def test_curva_cerrada_sin_choques_entre_pistas():
    # Media vuelta de 18 m de radio, dos pistas por sentido, con muchos buses: en la curva un bus asoma a la vecina.
    arc = [(18 * math.cos(t), 18 * math.sin(t)) for t in np.linspace(-math.pi / 2, math.pi / 2, 40)]
    line = [(-200, -18)] + [(x + 0.0, y) for x, y in arc] + [(-200, 18)]
    edge = _edge(0, 0, 1, line, highway="primary", lanes=4, forward=2, backward=2, width=11.0)
    rules = _rules(scale=5.0, bus_share={"primary": 0.5}, **BIG)
    out = traffic.plan(_graph([edge]), rules)
    assert len(out) > 20 and any(v["kind"] == "bus" for v in out)
    _no_clash(out)
    stats = {}
    traffic.plan(_graph([edge]), rules, stats=stats)
    assert set(stats) >= {"vehicles", "obstacles", "decks", "junction", "border", "carriage"}


def test_interseccion_en_cruz():
    nodes = [_node(0), _node(1, junction=True, boundary=False, signal=3), _node(2), _node(3), _node(4)]
    edges = [_edge(0, 0, 1, [(-300, 0), (0, 0)], width=10.0, signal_phase=[-1, 0]), _edge(1, 1, 2, [(0, 0), (300, 0)], width=10.0, signal_phase=[0, -1]),
             _edge(2, 1, 3, [(0, 0), (0, 300)], width=10.0, signal_phase=[1, -1]), _edge(3, 4, 1, [(0, -300), (0, 0)], width=10.0, signal_phase=[-1, 1])]  # fmt: skip
    out = traffic.plan(_graph(edges, nodes), _rules(scale=3.0, **BIG))
    _no_clash(out)
    # La caja del cruce (las dos calzadas que se cortan) queda libre.
    core = shapely.box(-5, -5, 5, 5)
    for v in out:
        assert not shapely.Polygon(traffic._footprint(v["x"], v["y"], v["dx"], v["dy"], *traffic.SIZES[v["kind"]])).intersects(core)
    # Y hay colas creíbles ante el rojo: varios detenidos en fila en cada pista que llega.
    stopped = [v for v in out if v["stopped"]]
    assert len(stopped) >= 4
    zones = traffic.junction_zones(_graph(edges, nodes))
    assert len(zones) == 1 and zones[0][2] >= 7.0


def test_union_en_angulo_cerrado():
    # Una calle que se une a otra en 20°: sus calzadas se pisan varios metros pasado el nodo.
    a = 20 * math.pi / 180
    nodes = [_node(0), _node(1, boundary=False), _node(2), _node(3)]
    edges = [_edge(0, 0, 1, [(-300, 0), (0, 0)], highway="primary", width=8.0), _edge(1, 1, 2, [(0, 0), (300, 0)], highway="primary", width=8.0),
             _edge(2, 3, 1, [(-300 * math.cos(a), -300 * math.sin(a)), (0, 0)], highway="primary", width=8.0)]  # fmt: skip
    graph = _graph(edges, nodes)
    out = traffic.plan(graph, _rules(scale=4.0, **BIG))
    _no_clash(out)
    zone = traffic.junction_zones(graph)
    assert zone and zone[0][2] > 15.0  # la zona del cruce se alarga con el ángulo cerrado
    strips = dict(zone[0][3])
    for v in out:
        foot = shapely.Polygon(traffic._footprint(v["x"], v["y"], v["dx"], v["dy"], traffic.SIZES[v["kind"]][0] - 0.4, traffic.SIZES[v["kind"]][1] - 0.4))
        assert not any(eid != v["edge"] and strip.intersects(foot) for eid, strip in strips.items())


def test_dos_carriles_paralelos_pegados():
    # La misma calle dibujada dos veces (dos vías de un sentido a 2 m): nunca dos vehículos superpuestos.
    edges = [_edge(0, 0, 1, [(0, 0), (1500, 0)], lanes=1, forward=1, backward=0, oneway=True, width=3.5),
             _edge(1, 2, 3, [(0, 2.0), (1500, 2.0)], lanes=1, forward=1, backward=0, oneway=True, width=3.5)]  # fmt: skip
    stats = {}
    out = traffic.plan(_graph(edges), _rules(scale=4.0, **BIG), stats=stats)
    assert out and stats["vehicles"] > 0
    _no_clash(out)
    # Separadas como dos pistas de verdad (3,5 m), conviven sin que se quite ninguna por choque.
    apart = [_edge(0, 0, 1, [(0, 0), (1500, 0)], lanes=1, forward=1, backward=0, oneway=True, width=3.5),
             _edge(1, 2, 3, [(0, 3.5), (1500, 3.5)], lanes=1, forward=1, backward=0, oneway=True, width=3.5)]  # fmt: skip
    stats = {}
    both = traffic.plan(_graph(apart), _rules(scale=4.0, **BIG), stats=stats)
    assert stats["vehicles"] == 0 and {v["edge"] for v in both} == {0, 1}


def test_obstaculos_tableros_y_borde():
    edge = _edge(0, 0, 1, [(0, 0), (800, 0)], highway="secondary", lanes=1, forward=1, backward=0, oneway=True, width=3.5)
    parked = [vb.box(x, 0.0, 0.0, 4.4, 1.76, "parked", 0.0) for x in range(100, 200, 6)]
    shelter = [vb.box(300.0, 0.5, 0.0, 4.2, 1.6, "shelter")]
    stats = {}
    out = traffic.plan(_graph([edge]), _rules(scale=4.0, **BIG), obstacles=parked + shelter, stats=stats)
    assert out and stats["obstacles"] > 0
    for v in out:
        mine = _boxes([v])[0]
        assert not any(vb.touches(mine, b) for b in parked + shelter)
    # Un viaducto ferroviario que baja hasta 2 m sobre la calle entre x = 500 y 540.
    deck = vb.Deck([(520, -20), (520, 20)], [2.0, 2.0], 20.0)
    stats = {}
    out = traffic.plan(_graph([edge]), _rules(scale=4.0, **BIG), decks=[deck], stats=stats)
    assert stats["decks"] > 0
    assert not any(abs(v["x"] - 520) < 20 + traffic.SIZES[v["kind"]][0] / 2 for v in out)
    # Un puente del propio grafo que pasa bajo (rampa) sobre la calle.
    bridge = _edge(1, 2, 3, [(600, -40), (600, 40)], highway="residential", lanes=1, forward=1, backward=0, oneway=True, width=6.0, bridge=True)
    bridge["points"] = [[600.0, 2.5, 40.0], [600.0, 2.5, -40.0]]
    out = traffic.plan(_graph([edge, bridge]), _rules(scale=4.0, **BIG))
    assert not any(v["edge"] == 0 and abs(v["x"] - 600) < 3.5 + traffic.SIZES[v["kind"]][0] / 2 for v in out)
    assert any(v["edge"] == 0 and abs(v["x"] - 600) < 40 for v in out)  # junto al puente sí hay
    # Con área (una parte del mapa), solo quedan los que caben enteros: los de la parte vecina no los pisan.
    area = shapely.box(-10, -10, 400, 10)
    for v in traffic.plan(_graph([edge]), _rules(scale=4.0, **BIG), area=area):
        assert shapely.contains_xy(area, *traffic._footprint(v["x"], v["y"], v["dx"], v["dy"], *traffic.SIZES[v["kind"]]).T).all()


def test_estacionados_sin_superponerse():
    spots = [(0.0, 0.0, 0.0), (3.0, 0.0, 0.0), (10.0, 0.0, 0.0), (10.0, 1.0, math.pi / 2), (30.0, 0.0, 0.0)]
    sizes = [(4.4, 1.76)] * len(spots)
    keep, removed = curbside.untangle(spots, sizes, [vb.box(30.0, 0.5, 0.0, 4.2, 1.6, "shelter")])
    assert keep == [0, 2] and removed == 3
