"""Primer piso: qué lleva la planta baja y en qué muro (mapgen.groundfloor)."""

import io

import numpy as np
from PIL import Image
from shapely.geometry import LineString, box

from mapgen import facades
from mapgen import groundfloor as gf
from mapgen.gltf import MeshBuilder
from mapgen.rules import load_rules


def _labels(walls):
    """Lado de cada muro según su normal hacia afuera: n, s, e, o."""
    out = {}
    for a, b, kind in walls:
        d = b - a
        n = np.array([d[1], -d[0]])
        side = "e" if n[0] > 0.5 * abs(n[1]) else "o" if n[0] < -0.5 * abs(n[1]) else "n" if n[1] > 0 else "s"
        out[side] = kind
    return out


def test_street_trade_reads_shops_food_and_street_offices():
    assert gf.street_trade({"shop": "bakery"})
    assert gf.street_trade({"amenity": "restaurant"})
    assert gf.street_trade({"office": "estate_agent"})
    assert gf.street_trade({"office": "company", "level": "0"})
    assert not gf.street_trade({"office": "company"})  # una oficina cualquiera suele estar arriba
    assert not gf.street_trade({"shop": "clothes", "level": "2"})
    assert not gf.street_trade({"shop": "vacant"})
    assert gf.street_trade({"amenity": "dentist"}) and not gf.street_trade({"amenity": "school"})


def test_mixed_use_tags():
    assert gf.mixed_use({"building": "apartments", "building:use": "residential;retail"})
    assert gf.mixed_use({"building:use": "mixed"})
    assert gf.mixed_use({"building": "mixed_use"})
    assert not gf.mixed_use({"building": "apartments"})


def test_wall_fronts_tells_street_major_and_back():
    house = box(0, 0, 10, 10)
    avenue = LineString([(-50, -4), (60, -4)]).buffer(4.0)  # al sur, ancha
    lane = LineString([(14, -50), (14, 60)]).buffer(1.5)  # al este, angosta
    public = avenue.union(lane)
    neighbour = box(-12, 0, -1, 10)  # al oeste, pegado: tapa
    walls = gf.wall_fronts(house, public, avenue, [neighbour])
    sides = _labels(walls)
    assert sides["s"] == "major" and sides["e"] == "street"
    assert sides["n"] == "back" and sides["o"] == "back"


def test_courtyard_walls_never_face_the_street():
    block = box(0, 0, 30, 30).difference(box(10, 10, 20, 20))  # manzana con patio interior
    public = LineString([(-50, -3), (80, -3)]).buffer(3.0)
    walls = gf.wall_fronts(block, public, None, [])
    assert len(walls) == 4  # solo el contorno de afuera
    assert _labels(walls)["s"] == "street"
    awnings = gf.awning_spots(walls, 7, 1.0)
    assert awnings and all(np.allclose(out, [0, -1]) for _, _, out, _ in awnings)  # solo hacia la calle


def test_ground_use_rules():
    tags = {"building": "apartments"}
    assert gf.ground_use({"shop": "bakery"}, "residential", 1, 1) == "shop"
    assert gf.ground_use(tags, "residential", 5, 1, trade_inside=True) == "shop"
    mixed = {"building": "apartments", "building:use": "mixed"}
    assert gf.ground_use(mixed, "residential", 5, 1, fronts_major=True, rules={"mixed_use_share": 1.0}) == "shop"
    assert gf.ground_use(mixed, "residential", 5, 1, fronts_major=False, rules={"mixed_use_share": 1.0}) is None
    zone = dict(fronts_major=True, commercial_zone=True, rules={"commercial_zone_share": 1.0})
    assert gf.ground_use(tags, "residential", 5, 1, **zone) == "shop"
    assert gf.ground_use({"building": "house"}, "residential", 1, 1, **zone) is None  # una casa no se vuelve local
    assert gf.ground_use(tags, "industrial", 5, 1, **zone) is None
    # Determinista: la misma decisión siempre, y la proporción se respeta más o menos.
    picks = [gf.ground_use(mixed, "residential", 5, i, fronts_major=True, rules={"mixed_use_share": 0.5}) for i in range(400)]
    assert picks == [gf.ground_use(mixed, "residential", 5, i, fronts_major=True, rules={"mixed_use_share": 0.5}) for i in range(400)]
    assert 0.35 < picks.count("shop") / 400 < 0.65


def test_bars_by_country_and_rules():
    rules = load_rules()
    rules["country"] = "CL"
    high = gf.bars_share(rules)
    rules["country"] = "NL"
    low = gf.bars_share(rules)
    rules["country"] = "XX"
    assert high > 0.5 > low and gf.bars_share(rules) == gf.DEFAULT_BARS
    rules = load_rules(overrides={"country_styles": {"CL": {"window_bars": 0.0}}})
    rules["country"] = "CL"
    assert gf.bars_share(rules) == 0.0
    share = [gf.dress_house("house_shutters", i, 0.3) for i in range(500)]
    assert all(kind == "house" for kind, bars in share if not bars)  # cortinas de casa solo con rejas
    assert 0.2 < sum(b for _, b in share) / 500 < 0.4


def test_garage_goes_where_the_driveway_meets_the_house():
    house = box(0, 0, 12, 9)
    public = LineString([(-50, -4), (60, -4)]).buffer(3.0)
    walls = gf.wall_fronts(house, public, None, [])
    drive = LineString([(9.5, -4), (9.5, -0.5)])  # llega al muro sur, cerca de la esquina este
    spots = gf.garage_spots(house, walls, [drive], 1)
    assert len(spots) == 1
    centre, along, out, wide = spots[0]
    assert abs(centre[1]) < 1e-6 and 8.0 < centre[0] < 10.7 and np.allclose(out, [0, -1]) and wide == gf.GARAGE_WIDTH
    # Sin acceso dibujado: solo con la probabilidad de las reglas, y siempre en un muro a la calle.
    assert gf.garage_spots(house, walls, [], 1, fallback=0.0) == []
    some = [gf.garage_spots(house, walls, [], i, fallback=1.0) for i in range(5)]
    assert all(len(s) == 1 and np.allclose(s[0][2], [0, -1]) for s in some)
    # Un muro medianero no lleva portón.
    assert gf.garage_spots(house, walls, [drive], 1, closed=lambda a, b: True) == []
    # Garajes en fila: un portón por box.
    row = gf.garage_spots(box(0, 0, 15, 6), gf.wall_fronts(box(0, 0, 15, 6), public, None, []), [], 3, row=True, fallback=1.0)
    assert len(row) == 5


def test_garage_door_is_one_quad_on_the_shared_sheet():
    mesh = MeshBuilder()
    gf.add_garage_door(mesh, np.array([5.0, 0.0]), np.array([1.0, 0.0]), np.array([0.0, -1.0]), 2.7, 0.0, 2.25, 2, (1, 1, 1))
    pos, nrm, uv, col, idx = mesh.arrays()
    assert len(idx) == 6 and np.isclose(pos[:, 2].max(), 2.25) and pos[:, 1].max() < 0
    assert 0.5 < uv[:, 0].min() < uv[:, 0].max() < 0.75  # tercera celda


def test_sheets_variants_differ_and_closed_shopfront_is_dark_at_night():
    open_, lit = facades.shopfront()
    closed, lit_closed = facades.shopfront(True)
    glow = [np.asarray(Image.open(io.BytesIO(b)), dtype=float).mean() for b in (lit, lit_closed)]
    assert glow[1] < glow[0] * 0.8  # las cortinas bajadas no dejan ver luz
    assert closed.color != open_.color
    plain = facades.ground_floor("house", bars=False, gate=False).color
    assert len({plain, facades.ground_floor("house").color, facades.ground_floor("house", gate=False).color}) == 3
    doors = np.asarray(Image.open(io.BytesIO(facades.garage_doors().color)))
    assert doors.shape[:2] == (facades.GARAGE_SIZE[1], facades.GARAGE_SIZE[0])


def test_garage_snaps_to_a_ground_floor_module():
    house = box(0, 0, 12, 9)
    walls = gf.wall_fronts(house, LineString([(-50, -4), (60, -4)]).buffer(3.0), None, [])
    drive = LineString([(7.2, -4), (7.2, -0.5)])
    centre = gf.garage_spots(house, walls, [drive], 1, bay=3.0)[0][0]
    assert np.isclose(centre[0], 7.5)  # el centro del tercer módulo de 3 m
