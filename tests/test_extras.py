"""Detalles de la ciudad: playas pintadas, canchas, juegos, tumbas, fuentes y monumentos."""

import numpy as np
import pytest
from shapely.geometry import Point, box

from mapgen import extras
from mapgen.osm import Feature
from mapgen.streetlife import lot_spots
from mapgen.terrain import HeightField


def flat(z: float = 10.0) -> HeightField:
    return HeightField(-200, -200, 4, 4, np.full((101, 101), z))


AREA = box(-200, -200, 200, 200)


def test_parking_lines_frame_every_spot_where_cars_park():
    lot = box(0, 0, 60, 30)
    lines = extras.parking_lines(lot)
    spots = lot_spots(lot)
    assert len(lines) == 3 * len(spots) > 0
    for x, y, _ in spots:  # cada auto queda dentro de su puesto, sin pisar una línea
        assert not any(line.contains(Point(x, y)) for line in lines)


def test_pitches_get_lines_and_equipment_by_sport():
    soccer = extras.pitch_layout(box(0, 0, 100, 60), {"sport": "soccer"})
    tennis = extras.pitch_layout(box(0, 0, 34, 16), {"sport": "tennis"})
    basket = extras.pitch_layout(box(0, 0, 28, 15), {"sport": "basketball", "surface": "asphalt"})
    assert [t[0] for t in soccer[1]] == ["goal", "goal"] and soccer[2] is None  # pasto: sin carpeta
    assert [t[0] for t in tennis[1]] == ["net"] and tennis[2] is not None
    assert [t[0] for t in basket[1]] == ["hoop", "hoop"] and basket[2] == extras.COURTS["asphalt"]
    # los arcos quedan en los extremos del lado largo
    xs = sorted(t[1] for t in soccer[1])
    assert xs[0] < 5 and xs[1] > 95
    assert all(len(layout[0]) > 4 for layout in (soccer, tennis, basket))


def test_cemetery_rows_stay_inside_and_off_buildings():
    yard = box(0, 0, 60, 40)
    chapel = box(25, 15, 35, 25)
    spots = extras.headstone_spots(yard, chapel, 5000)
    assert len(spots) > 200
    assert all(yard.buffer(-1.9).contains(Point(x, y)) and not chapel.contains(Point(x, y)) for x, y, _ in spots)
    assert len(extras.headstone_spots(yard, None, 10)) == 10


def test_playground_equipment_fits_in_the_playground():
    yard = box(0, 0, 30, 18)
    spots = extras.playground_spots(yard, None)
    assert 1 <= len(spots) <= 4
    assert {k for k, *_ in spots} <= {"swing", "slide", "seesaw"}
    pts = np.array([[x, y] for _, x, y, _ in spots])
    assert all(yard.contains(Point(*p).buffer(1.6)) for p in pts)
    assert len(pts) < 2 or min(np.hypot(*(a - b)) for i, a in enumerate(pts) for b in pts[i + 1 :]) >= 4.0
    assert extras.playground_spots(box(0, 0, 6, 6), None) == []  # muy chica para un juego


def test_detail_tags_are_classified_the_same_everywhere():
    assert extras.detail_kind({"traffic_calming": "bump"}) == "calming"
    assert extras.detail_kind({"traffic_calming": "island"}) is None
    assert extras.detail_kind({"railway": "level_crossing"}) == "level_crossing"
    assert extras.detail_kind({"emergency": "fire_hydrant"}) == "hydrant"
    assert extras.detail_kind({"amenity": "fountain"}) == "fountain"
    assert extras.detail_kind({"tourism": "artwork"}) == "monument"
    assert extras.detail_kind({"man_made": "water_tower"}) == "tower"
    assert extras.detail_kind({"generator:source": "solar"}) == "solar"


def test_build_places_everything_on_the_ground_and_reports_it():
    features = [
        Feature("ground", box(0, 0, 60, 30), {"amenity": "parking"}, 1),
        Feature("ground", box(-100, 0, 0, 60), {"leisure": "pitch", "sport": "soccer"}, 2),
        Feature("ground", box(60, -60, 90, -40), {"leisure": "playground"}, 5),
        Feature("ground", box(100, 50, 160, 100), {"landuse": "cemetery"}, 6),
    ]
    details = [
        Feature("fountain", Point(120, -100), {"amenity": "fountain"}, 7),
        Feature("fountain", box(140, -120, 150, -110), {"amenity": "fountain"}, 8),
        Feature("monument", Point(-120, -100), {"historic": "memorial", "memorial": "statue"}, 9),
        Feature("monument", Point(-140, -100), {"historic": "monument"}, 10),
        Feature("monument", Point(-60, -100), {"historic": "memorial", "memorial": "plaque"}, 11),  # va en un muro
        Feature("fountain", Point(10, 100), {"amenity": "fountain"}, 12),  # dentro de un edificio
    ]
    inside = box(0, 90, 20, 110)
    out = extras.build(features, details, flat(10.0), AREA, inside)
    counts = out["counts"]
    assert counts["parking_lines"] == counts["pitches"] == counts["playgrounds"] == 1
    assert counts["fountains"] == 2 and counts["monuments"] == 2 and counts["headstones"] > 100
    z = out["objects"].arrays()[0][:, 2]
    assert z.min() > 9.5 and z.max() < 30  # apoyado en el suelo (10 m), el obelisco es lo más alto
    paint = out["paint"].arrays()[0][:, 2]
    assert np.allclose(paint, 10.0 + extras.PAINT_LIFT, atol=0.01)
    water = out["water"].arrays()[0]
    assert len(water) and water[:, 2].min() > 10.0
    assert out["keep_out"].contains(Point(120, -100)) and not out["keep_out"].contains(Point(10, 100))


def _road(coords, name, highway="residential", osm_id=1):
    from shapely.geometry import LineString

    return Feature("road", LineString(coords), {"highway": highway, "name": name}, osm_id)


def test_speed_bumps_span_the_road_and_crossings_get_two_crossbucks():
    from mapgen.rules import load_rules

    rules = load_rules()
    roads = [_road([(-100, 0), (100, 0)], "Main"), _road([(30, -100), (30, 100)], "Rail Rd", osm_id=2)]
    rail = Feature("rail", __import__("shapely").geometry.LineString([(60, -100), (60, 100)]), {"railway": "rail"}, 3)
    details = [Feature("calming", Point(-50, 0.5), {"traffic_calming": "bump"}, 10),
               Feature("level_crossing", Point(60, 0), {"railway": "level_crossing"}, 11),
               Feature("hydrant", Point(-20, 1.0), {"emergency": "fire_hydrant"}, 12)]  # fmt: skip
    carriage = roads[0].geom.buffer(3.0).union(roads[1].geom.buffer(3.0))
    out = extras.build_street([*roads, rail], details, flat(5.0), AREA, rules, carriage)
    assert out["counts"]["speed_bumps"] == out["counts"]["level_crossings"] == out["counts"]["hydrants"] == 1
    pos = out["objects"].arrays()[0]
    bump = pos[(np.abs(pos[:, 0] + 50) < 2) & (pos[:, 2] < 5.2)]
    assert bump[:, 1].max() - bump[:, 1].min() > 4.0  # cruza la calzada
    hyd = pos[(np.abs(pos[:, 0] + 20) < 1) & (pos[:, 2] > 5.3)]
    assert len(hyd) and np.abs(hyd[:, 1]).min() > 2.9  # el grifo quedó en la vereda, no en la calle
    posts = pos[(pos[:, 0] > 50) & (pos[:, 0] < 70) & (pos[:, 2] > 7.0)]
    assert posts[:, 1].min() < -2 and posts[:, 1].max() > 2  # una cruz a cada lado de la vía


def test_street_names_go_on_a_corner_off_the_road_with_readable_text():
    roads = [_road([(-60, 0), (0, 0), (40, 0), (60, 0)], "Skólavörðustígur"), _road([(0, -60), (0, 0), (0, 60)], "中央通り", osm_id=2),
             _road([(40, -60), (40, 0), (40, 60)], "Bergstaðastræti", osm_id=3)]  # fmt: skip
    roads[1].tags["name:en"] = "Chuo-dori"
    carriage = __import__("shapely").union_all([r.geom.buffer(3.0) for r in roads])
    posts = extras.name_posts(roads, AREA, None, carriage, None)
    assert len(posts) == 2
    for x, y, blades in posts:
        assert carriage.distance(Point(x, y)) >= 0.6
        assert {name for _, name in blades} <= {"Skolavordustigur", "Chuo-dori", "Bergstadastraeti"}
    assert extras.display_name({"name": "中央通り"}) is None


def test_stop_sign_shape_follows_the_country():
    from mapgen import signs
    from mapgen.rules import load_rules

    rows = [(0.0, 0.0, 0.0, "stop", "")]
    jp, cl = load_rules(overrides={"country": "JP"}), load_rules(overrides={"country": "CL"})
    plate_jp = signs.build(rows, [0.0], jp)[1].arrays()[0]
    plate_cl = signs.build(rows, [0.0], cl)[1].arrays()[0]
    assert np.ptp(plate_jp[:, 1]) > np.ptp(plate_cl[:, 1])  # el triángulo japonés es más ancho que el octógono
    tri = np.asarray(signs.draw_tile("stop_triangle", "STOP"))
    assert tri[10, 128 // 2, 0] > 150 and tri[120, 10, 3] == 0  # rojo arriba, transparente en la esquina de abajo


def test_towers_follow_their_tags_and_stand_on_the_ground():
    chimney = extras.structure({"man_made": "chimney", "height": "60"}, None, 1).arrays()[0]
    mast = extras.structure({"man_made": "mast"}, None, 2).arrays()[0]
    flag = extras.structure({"man_made": "flagpole"}, None, 3).arrays()[0]
    water = extras.structure({"man_made": "water_tower"}, 6.0, 4).arrays()[0]
    assert chimney[:, 2].max() == pytest.approx(60.0, abs=0.01)
    assert 30.0 < mast[:, 2].max() < 34.0 and np.ptp(mast[:, 0]) < 3.0
    assert 8.0 < flag[:, 2].max() < 9.5
    assert np.ptp(water[:, 0]) == pytest.approx(12.0, abs=0.3)  # el estanque, del ancho que dibuja OSM
    details = [Feature("tower", Point(10, 10), {"man_made": "chimney"}, 5), Feature("tower", box(50, 50, 60, 60), {"man_made": "tower", "building": "yes"}, 6)]
    out = extras.build_structures(details, [], flat(3.0), AREA)
    assert out["counts"]["towers"] == 1 and out["objects"].arrays()[0][:, 2].min() == pytest.approx(2.7, abs=0.01)


def test_solar_panels_go_on_flat_roofs_and_fields_facing_the_sun():
    roof = {"poly": box(0, 0, 20, 20), "top": 12.0, "rise": 0.0}
    pitched = {"poly": box(40, 0, 60, 20), "top": 9.0, "rise": 3.0}
    details = [Feature("solar", box(2, 2, 18, 18), {"generator:source": "solar"}, 1),
               Feature("solar", box(42, 2, 58, 18), {"generator:source": "solar"}, 2),
               Feature("solar", box(-100, -100, -60, -70), {"generator:source": "solar"}, 3)]  # fmt: skip
    out = extras.build_structures(details, [], flat(0.0), AREA, [roof, pitched], south=True)
    assert out["counts"]["solar_roofs"] == 1 and out["counts"]["solar_farms"] == 1
    pos, nrm = out["panels"].arrays()[:2]
    up = nrm[:, 2] > 0.5
    assert (nrm[up, 1] < 0).all()  # en el hemisferio norte miran al sur
    on_roof = pos[(pos[:, 0] > 0) & (pos[:, 0] < 20)]
    assert on_roof[:, 2].min() >= 12.0 and not ((pos[:, 0] > 40) & (pos[:, 0] < 60)).any()
    assert out["keep_out"].contains(Point(-80, -85))


def test_outdoor_steps_climb_the_slope_in_even_risers():
    from shapely.geometry import LineString

    xs = np.arange(-200, 204, 4.0)
    hf = HeightField(-200, -200, 4, 4, np.tile(xs * 0.3, (len(xs), 1)))  # sube 30 cm por metro hacia el este
    stair = Feature("road", LineString([(0, 0), (10, 0)]), {"highway": "steps"}, 1)
    flat_walk = Feature("road", LineString([(0, 20), (0, 30)]), {"highway": "steps"}, 2)  # a lo largo de la curva de nivel
    out = extras.build_structures([], [stair, flat_walk], hf, AREA)
    assert out["counts"]["outdoor_steps"] == 1
    tops = np.unique(np.round(out["steps"].arrays()[0][:, 2], 2))
    risers = np.diff(tops[tops > -0.2])
    assert risers.max() < 0.2 and len(tops) > 15


class _Proj:
    """Proyección de prueba: grados = metros / 100 000."""

    def to_local(self, lat, lon):
        return lon * 1e5, lat * 1e5


def _house(poly, tags, osm_id=1, height=9.0, top=None, ref=0.0):
    return {"feat": Feature("building", poly, tags, osm_id), "poly": poly, "height": height, "min_height": 0.0,
            "top": ref + height if top is None else top, "rise": 0.0, "ref": ref}  # fmt: skip


def test_house_numbers_go_on_the_wall_that_faces_the_street_or_at_the_door():
    from shapely.geometry import LineString

    street = Feature("road", LineString([(-50, -5), (50, -5)]), {"highway": "residential"}, 9)
    a = _house(box(0, 0, 10, 12), {"building": "yes", "addr:housenumber": "12"})
    b = _house(box(20, 0, 30, 12), {"building": "yes"}, 2)
    osm = {"elements": [{"type": "node", "id": 5, "lat": 6e-5, "lon": 30e-5, "tags": {"addr:housenumber": "14bis"}},  # en el muro este
                        {"type": "node", "id": 6, "lat": 6e-5, "lon": 80e-5, "tags": {"addr:housenumber": "99"}}]}  # fmt: skip
    rows = extras.house_numbers(osm, [a, b], _Proj(), [street], flat(0.0).sample)
    by = {t: (x, y, z, yaw) for x, y, z, yaw, t in rows}
    assert set(by) == {"12", "14bis"}
    x, y, z, yaw = by["12"]
    assert y < 0 and 0 < x < 10 and z == pytest.approx(extras.PLAQUE_HEIGHT) and math_close(yaw, -np.pi / 2)  # mira a la calle
    x, y, z, yaw = by["14bis"]
    assert x > 30 and abs(y - 6) < 0.5 and math_close(yaw, 0.0)  # en la puerta, mirando al este
    assert extras._ascii("Nº 3") is None or extras._ascii("Nº 3").isascii()


def math_close(a, b):
    return abs((a - b + np.pi) % (2 * np.pi) - np.pi) < 1e-3


def test_occluders_stay_inside_the_walls_and_below_the_eaves():
    big = _house(box(0, 0, 30, 20), {"building": "yes"}, height=15.0, ref=2.0)
    small = _house(box(50, 0, 54, 4), {"building": "yes"}, 2, height=15.0)
    low = _house(box(70, 0, 100, 20), {"building": "yes"}, 3, height=3.0)
    pos = extras.occluders([big, small, low]).arrays()[0]
    assert len(pos)
    assert pos[:, 0].min() >= extras.OCCLUDER_INSET - 1e-3 and pos[:, 0].max() <= 30 - extras.OCCLUDER_INSET + 1e-3
    assert pos[:, 2].min() == pytest.approx(2.3) and pos[:, 2].max() == pytest.approx(17.0 - 0.2)
    assert pos[:, 0].max() < 50  # la casa chica y la baja no ocultan nada


def test_tiles_keep_the_occluder_suffix():
    from mapgen.gltf import MeshBuilder, Node, split_node

    mesh = MeshBuilder()
    mesh.add([[0, 0, 0], [400, 0, 0], [400, 10, 0]], np.array([0.0, 0.0, 1.0]), [0, 1, 2])
    mesh.add([[10, 0, 0], [20, 0, 0], [20, 10, 0]], np.array([0.0, 0.0, 1.0]), [0, 1, 2])
    pieces = split_node(Node("BuildingOccluders-occonly", [(mesh, 0)]), 40.0)
    assert len(pieces) > 1
    assert pieces and all(p.name.endswith("-occonly") for p in pieces)
