"""Techos equipados: pretil, paneles solares, termos, estanques por país y casetas (mapgen.rooftops)."""

import math

import numpy as np
import shapely
from shapely.geometry import box

from mapgen import layers, rooftops
from mapgen.gltf import MeshBuilder
from mapgen.rules import load_rules


def _kinds(placed):
    return [p[0] for p in placed]


def _many(poly, style, floors, height, n=200, climate="temperate", **kw):
    return [rooftops.plan(poly, i, height, floors, style, climate, **kw) for i in range(n)]


def test_tanks_by_country_and_rule():
    block = box(0, 0, 30, 16)
    # En un país donde cada edificio guarda su agua, el estanque es lo normal aunque el clima sea templado.
    br = sum("tank" in _kinds(p) for p in _many(block, "residential", 6, 18.0, country="BR"))
    plain = sum("tank" in _kinds(p) for p in _many(block, "residential", 6, 18.0))
    assert br > 150 and plain < 80
    assert rooftops.tank_chance("temperate", "br") == rooftops.TANK_COUNTRIES["BR"]
    # La regla manda sobre país y clima.
    assert rooftops.tank_chance("arid_hot", "BR", 0.0) == 0.0
    none = _many(block, "residential", 6, 18.0, country="BR", prefs={"tanks": 0.0})
    assert not any("tank" in _kinds(p) for p in none)
    assert load_rules()["buildings"]["rooftops"]["tanks"] == "auto"


def test_low_houses_only_where_common():
    house = box(0, 0, 12, 10)
    assert all(p == [] for p in _many(house, "residential", 2, 6.0, climate="arid_hot"))
    mx = [p for p in _many(house, "residential", 2, 6.0, country="MX")]
    assert sum(bool(p) for p in mx) > 120
    # Sobre una casa baja solo va el agua (estanque, termo o paneles): nada de baterías de aire ni antenas.
    assert set(_kinds([x for p in mx for x in p])) <= {"tank", "heater", "solar"}
    tanks = [x for p in mx for x in p if x[0] == "tank"]
    assert max(t[4] for t in tanks) < 1.0  # estanques más chicos que sobre un edificio


def test_solar_heaters_face_the_equator():
    block = box(0, 0, 24, 14)
    north = [x for p in _many(block, "residential", 4, 12.0, country="IL", lat=32.0) for x in p if x[0] == "heater"]
    south = [x for p in _many(block, "residential", 4, 12.0, country="IL", lat=-33.0) for x in p if x[0] == "heater"]
    assert len(north) > 100 and len(south) > 100
    # El colector mira (su +x) al sur en el hemisferio norte y al norte en el sur.
    assert all(math.sin(x[3]) < -0.8 for x in north) and all(math.sin(x[3]) > 0.8 for x in south)
    assert not any("heater" in _kinds(p) for p in _many(block, "residential", 4, 12.0, lat=32.0))


def test_equator_yaw_follows_building_when_close():
    assert abs(rooftops.equator_yaw(np.array([1.0, 0.0]), -33.0) - math.pi / 2) < 1e-9
    tilted = np.array([math.cos(math.radians(20)), math.sin(math.radians(20))])  # un lado mira a 20° del norte
    assert abs(math.degrees(rooftops.equator_yaw(tilted, -33.0)) - 110.0) < 1e-6
    skew = np.array([math.cos(math.radians(45)), math.sin(math.radians(45))])  # ningún lado cerca: derecho al ecuador
    assert abs(rooftops.equator_yaw(skew, 40.0) + math.pi / 2) < 1e-9


def test_solar_rows_inside_and_capped():
    hall = shapely.Polygon([(0, 0), (60, 0), (60, 20), (25, 20), (25, 40), (0, 40)])  # nave en L
    count = 0
    for i in range(60):
        placed = rooftops.plan(hall, i, 8.0, 1, "industrial", "arid_hot", lat=-30.0, prefs={"solar": 1.0})
        panels = [p for p in placed if p[0] == "solar"]
        assert 0 < len(panels) <= rooftops.SOLAR_MAX_MODULES
        count += len(panels)
        inner = hall.buffer(-1.3)
        feet = [rooftops.footprint(*p[:4]) for p in panels]
        for foot in feet:
            assert inner.contains(foot)  # dentro de la planta y sin salir del borde
        for a in range(len(feet)):
            for b in range(a + 1, len(feet)):
                assert feet[a].intersection(feet[b]).area < 1e-6
        # Las hileras miran al mismo lado.
        assert len({round(p[3], 6) for p in panels}) == 1
    assert count > 60 * 8
    # Sin sol (o con la regla en 0) no hay paneles.
    assert rooftops.solar_chance("home", "polar", 70.0) < 0.01
    assert not any(p[0] == "solar" for i in range(60) for p in rooftops.plan(hall, i, 8.0, 1, "industrial", "arid_hot", prefs={"solar": 0}))
    assert rooftops.solar_chance("works", "arid_hot") > rooftops.solar_chance("home", "temperate")


def test_plan_is_deterministic():
    block = box(0, 0, 40, 25)
    a = rooftops.plan(block, 4242, 30.0, 9, "office", "mediterranean", lat=-33.4, country="CL")
    b = rooftops.plan(block, 4242, 30.0, 9, "office", "mediterranean", lat=-33.4, country="CL")
    assert a == b and a


def test_parapet_by_use_and_height():
    assert rooftops.parapet_height("residential", 5.0, 120.0, 1) == 0.0  # casa baja: sin pretil
    assert 0.45 <= rooftops.parapet_height("residential", 15.0, 300.0, 1) <= 0.95
    assert 0.6 <= rooftops.parapet_height("retail", 4.0, 300.0, 1) <= 1.2  # local de un piso: pretil que esconde el techo
    assert rooftops.parapet_height("office", 20.0, 40.0, 1) == 0.0  # caseta chica
    works = [rooftops.parapet_height("industrial", 9.0, 2000.0, i) for i in range(200)]
    assert 20 < sum(w > 0 for w in works) < 120 and max(works) <= 0.55


def test_thick_parapet_has_coping():
    poly = box(0, 0, 20, 10)
    thin, thick = MeshBuilder(), MeshBuilder()
    layers.add_parapet(thin, poly, 12.0, 0.8, (0.7, 0.7, 0.7))
    layers.add_parapet(thick, poly, 12.0, 0.8, (0.7, 0.7, 0.7), thickness=0.2)
    pos, nrm = thick.arrays()[0], thick.arrays()[1]
    cap = pos[np.isclose(pos[:, 2], 12.8) & np.isclose(nrm[:, 2], 1.0)]
    assert len(cap) and poly.buffer(1e-6).contains(shapely.MultiPoint(cap[:, :2]))
    # La cara de adentro queda retirada 20 cm del borde.
    inside = pos[(nrm[:, 0] < -0.9)]
    assert np.isclose(inside[:, 0].max(), 19.8) or np.isclose(inside[:, 0].min(), 0.2)
    assert pos[:, 2].max() <= 12.8 + 1e-6 and len(thin.arrays()[0]) < len(pos)


def test_lift_room_on_tall_buildings_and_shed_skylights():
    block = box(0, 0, 30, 16)
    # Desde 6 pisos siempre hay caseta (con ascensor): algo sobresale más de 2,5 m del techo.
    for i in range(30):
        mesh = MeshBuilder()
        assert layers.add_roof_extras(mesh, block, i, 24.0, 24.0, "residential", (0.8, 0.8, 0.8), [], floors=8, instanced=True) >= 1
        assert mesh.arrays()[0][:, 2].max() > 24.0 + 2.5
    # Un galpón mediano (300 m²) lleva lucarnas en fila.
    shed = MeshBuilder()
    assert layers.add_roof_extras(shed, box(0, 0, 25, 12), 7, 7.0, 7.0, "industrial", (0.7, 0.7, 0.7), [], floors=1, instanced=True) >= 2


def test_new_models_are_light_and_counted():
    for kind in ("solar", "heater"):
        pos = rooftops.MODELS[kind]().arrays()[0]
        assert pos[:, 2].min() >= -1e-6 and pos[:, 2].max() < 2.0
        assert len(rooftops.MODELS[kind]().arrays()[4]) // 3 <= 120
    gear = rooftops.RoofGear(limit=4)
    assert gear.add(0, [("solar", 0.0, 0.0, 0.0, 1.0, 1.0)] * 5, 10.0) == 0  # pasa el tope de la tesela
    assert gear.add(0, [("solar", 0.0, 0.0, 0.0, 1.0, 1.0), ("heater", 3.0, 0.0, 0.0, 1.0, 1.0)], 10.0) == 2
    assert gear.counts() == {"roof_solar_panels": 1, "roof_solar_heaters": 1}
    assert {n.name for n in gear.nodes(0)} == {"RoofGear_solar", "RoofGear_heater"}
