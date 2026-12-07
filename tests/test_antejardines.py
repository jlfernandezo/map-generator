"""Antejardines, cierres frontales con portones y muros medianeros (``mapgen.frontyards``)."""

import json

import numpy as np
import pytest
from shapely.geometry import LineString, Point, box

from mapgen import frontyards as fy
from mapgen import scene
from mapgen.osm import Feature
from mapgen.rules import load_rules

from .test_mapgen import LAT, LON, FakeFetcher, _node, fake_osm, read_glb

RULES = load_rules()
AREA = box(-200, -200, 200, 200)


def _row(n=6, setback=5.0, kind="house", width=9.0, gap=3.0):
    """Casas en fila al norte de una calle que corre por y = 0 (calzada de 6,5 m y veredas de 1,8 m)."""
    records = []
    for k in range(n):
        x = -40 + k * (width + gap)
        poly = box(x, 5.05 + setback, x + width, 5.05 + setback + 11)
        records.append({"feat": Feature("building", poly, {"building": kind}, 100 + k), "poly": poly, "height": 6.0})
    street = Feature("road", LineString([(-100, 0), (100, 0)]), {"highway": "residential"}, 1)
    return records, [street]


def _plan(records, features, **kw):
    return fy.plan(records, features, RULES, AREA, lat=kw.pop("lat", -33.4), lon=kw.pop("lon", -70.6), **kw)


def test_region_and_climate_choose_the_closures():
    assert fy.region_of(-33.4, -70.6) == "latin_america"
    assert fy.region_of(40.7, -74.0) == "north_america"
    assert fy.region_of(48.8, 2.3) == "europe"
    assert fy.region_of(35.7, 139.7) == "east_asia"
    assert fy.region_of(-33.9, 151.2) == "oceania"
    assert fy.region_of(30.0, 31.2) == "africa_west_asia"
    front, side, car = fy.weights(-33.4, -70.6, "mediterranean")
    assert max(front, key=front.get) in ("bars", "wall_bars") and max(side, key=side.get) == "wall" and 0 < car < 1
    assert max(fy.weights(40.7, -74.0, "temperate")[0], key=lambda k: fy.weights(40.7, -74.0, "temperate")[0][k]) == "none"
    wet, dry = fy.weights(48.8, 2.3, "temperate")[0], fy.weights(48.8, 2.3, "arid_hot")[0]
    assert dry["hedge"] < wet["hedge"] and dry["wall"] > wet.get("wall", 0.0)  # sin riego, muro en vez de seto


def test_only_low_houses_get_a_lot():
    assert fy.is_house({"building": "house"}, 6.0, 120.0)
    assert fy.is_house({"building": "residential", "building:levels": "2"}, 6.5, 150.0)
    assert not fy.is_house({"building": "apartments"}, 15.0, 400.0)
    assert not fy.is_house({"building": "house", "building:levels": "4"}, 13.0, 200.0)
    assert not fy.is_house({"building": "yes", "shop": "bakery"}, 4.0, 100.0)
    assert not fy.is_house({"building": "yes"}, 6.0, 2000.0)
    assert not fy.is_house({"building": "garage"}, 3.0, 20.0)


def test_row_of_houses_gets_yards_fences_gates_and_party_walls():
    records, features = _row()
    lots, walls = _plan(records, features)
    assert len(lots) == 6
    edge = 3.25 + 1.8  # media calzada y vereda
    for lot in lots:
        assert lot.setback == pytest.approx(5.0, abs=0.05)
        assert lot.style in fy.STYLES and lot.ground in ("grass", "gravel", "paving")
        y0, y1 = lot.yard.bounds[1], lot.yard.bounds[3]
        assert y0 == pytest.approx(edge, abs=0.05) and y1 <= edge + 5.0 + 1.1  # entre la vereda y la fachada
        assert not lot.yard.intersects(lot.house)
        if lot.style != "none":
            assert lot.front and all(abs(y - (edge + 0.2)) < 0.05 for p in lot.front for _, y in p.coords)
            kinds = [k for _, k in lot.gates]
            assert kinds.count("walk") == 1 and kinds.count("car") <= 1
            for span, kind in lot.gates:
                assert span.length == pytest.approx(3.0 if kind == "car" else 1.0, abs=0.01)
                assert all(not span.buffer(-0.01).intersects(p) for p in lot.front)  # el portón es un hueco en el cierre
    # Un medianero entre cada par de casas vecinas, en la bisectriz, desde la vereda hacia el fondo.
    assert len(walls) == 5
    for line, style, _ in walls:
        xs = [x for x, _ in line.coords]
        assert max(xs) - min(xs) < 0.3 and min(y for _, y in line.coords) == pytest.approx(edge + 0.2, abs=0.3)
        assert max(y for _, y in line.coords) > edge + 5.0 + 11  # pasa la fachada trasera
        assert style in fy.SIDE_STYLES
    # Las de los extremos no siguen de largo hacia donde no hay vecino.
    assert all(lot.lot.bounds[2] - lot.lot.bounds[0] < 9 + 2 * 9 for lot in lots)


def test_plan_is_deterministic_and_depends_on_osm_id():
    records, features = _row(n=10)
    a, wa = _plan(records, features)
    b, wb = _plan(records, features)
    assert [(l.style, l.ground, len(l.gates), len(l.shrubs)) for l in a] == [(l.style, l.ground, len(l.gates), len(l.shrubs)) for l in b]
    assert [w[0].wkt for w in wa] == [w[0].wkt for w in wb]
    assert len({l.style for l in a}) > 1  # no todas iguales


def test_houses_on_the_sidewalk_line_get_nothing_and_apartments_are_skipped():
    records, features = _row(setback=0.3)
    assert _plan(records, features) == ([], [])
    records, features = _row(kind="apartments")
    assert _plan(records, features) == ([], [])


def test_osm_barriers_are_respected():
    records, features = _row()
    # OSM ya tiene la reja de las dos primeras casas y un muro entre la tercera y la cuarta.
    features.append(Feature("barrier", LineString([(-41, 5.3), (-17.5, 5.3)]), {"barrier": "fence"}, 50))
    features.append(Feature("barrier", LineString([(-5.5, 5.5), (-5.5, 35)]), {"barrier": "wall"}, 51))
    lots, walls = _plan(records, features)
    by_id = {l.osm_id: l for l in lots}
    assert by_id[100].style == by_id[101].style == "osm" and not by_id[100].front and not by_id[100].gates
    assert all(abs(x + 5.5) > 1.0 for line, _, _ in walls for x, _ in line.coords)  # no se dobla el muro de OSM
    assert len(walls) == 4


def test_driveway_and_garage_place_the_car_gate():
    records, features = _row(n=3)
    features.append(Feature("road", LineString([(-36.0, 0.0), (-36.0, 9.0)]), {"highway": "service", "service": "driveway"}, 60))
    garage = box(-27.0, 6.0, -24.0, 9.0)  # garaje de la segunda casa, dentro del antejardín
    records.append({"feat": Feature("building", garage, {"building": "garage"}, 61), "poly": garage, "height": 2.5})
    lots, _ = _plan(records, features, lat=-33.4, lon=-70.6)
    by_id = {l.osm_id: l for l in lots}
    for osm_id, x in ((100, -36.0), (101, -25.5)):
        lot = by_id[osm_id]
        if lot.style in ("none", "osm"):
            continue
        car = [span for span, kind in lot.gates if kind == "car"]
        assert car and abs(car[0].centroid.x - x) < 1.6
        assert lot.paving is not None and lot.paving.intersects(Point(car[0].centroid.x, 7.0).buffer(0.5))


def test_parcel_from_osm_is_used_as_the_lot():
    records, features = _row(n=2, gap=10.0)
    parcel = box(-42.0, 5.05, -30.0, 40.0)  # más angosta que la bisectriz por el lado de la vecina
    features.append(Feature("ground", parcel, {"landuse": "residential"}, 70))
    lots, _ = _plan(records, features)
    first = next(l for l in lots if l.osm_id == 100)
    assert first.cell.bounds[2] <= -30.0 + 1e-6 and first.cell.bounds[0] >= -42.0 - 1e-6


def test_build_makes_merged_meshes_per_tile():
    records, features = _row(n=8)
    lots, walls = _plan(records, features)
    tiles, stats = fy.build(lots, walls, lambda xy: np.zeros(len(xy)), lambda x, y: "a" if x < 0 else "b")
    assert set(tiles) == {"a", "b"}
    assert stats["front_yards"] == 8 and stats["party_walls_m"] > 100 and stats["gates"] >= 1
    made = {name for tile in tiles.values() for name, mesh in tile.items() if not mesh.empty}
    assert {"Walls"} <= made and made & {"Grass", "Gravel", "Paving"}
    # Algo liviano: unos cientos de triángulos por lote.
    total = sum(m.triangle_count for tile in tiles.values() for m in tile.values())
    assert total < 8 * 700


class Houses(FakeFetcher):
    def post_form(self, urls, data, **kwargs):
        osm = fake_osm()
        osm["elements"] = [e for e in osm["elements"] if e["id"] not in (1, 2, 6)]  # sin los edificios altos
        for k in range(5):
            # Casas al este de Calle Uno (LON - 0.0003), retiradas unos 6 m de la vereda
            lat = LAT - 0.0006 + k * 0.00012
            osm["elements"].append({"type": "way", "id": 300 + k, "tags": {"building": "house"},
                                    "geometry": [_node(lat, LON - 0.0001), _node(lat, LON + 0.0000), _node(lat + 0.00008, LON + 0.0000),
                                                 _node(lat + 0.00008, LON - 0.0001), _node(lat, LON - 0.0001)]})  # fmt: skip
        return json.dumps(osm).encode()


def test_generate_adds_front_yards(tmp_path, monkeypatch):
    monkeypatch.setattr(scene, "Fetcher", Houses)
    out = tmp_path / "casas.glb"
    meta = scene.generate(scene.Options(lat=LAT, lon=LON, radius=150, output=str(out), cache_dir=str(tmp_path), photos=False, landmarks=False))
    assert meta["stats"]["front_yards"] >= 3 and meta["stats"]["party_walls_m"] > 0
    names = [n["name"] for n in read_glb(out)["nodes"]]
    assert any(n.startswith("FrontYards_") for n in names)
    assert any(n.startswith("FrontFences_") and n.endswith("-col") for n in names) or meta["stats"]["front_fences_m"] == 0
    off = scene.generate(scene.Options(lat=LAT, lon=LON, radius=150, output=str(tmp_path / "sin.glb"), cache_dir=str(tmp_path), photos=False,
                                       landmarks=False, front_yards=False))  # fmt: skip
    assert "front_yards" not in off["stats"]
    assert not any(n["name"].startswith("Front") for n in read_glb(tmp_path / "sin.glb")["nodes"])
