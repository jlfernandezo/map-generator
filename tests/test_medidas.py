"""Trincheras y terraplenes, pistas centrales, anchos por pista y señales que salen de la forma de las calles."""

import math

import numpy as np
import pytest
from shapely.geometry import LineString, Point, box

from mapgen import earthworks, rails, signs, streets
from mapgen.osm import Feature
from mapgen.rules import load_rules
from mapgen.terrain import flat_heightfield

RULES = load_rules(None)
MARKS = {"solid_centre_from_lanes": 4}


def road(tags, coords=((0, 0), (200, 0))):
    return streets.classify_way(Feature("road", LineString(coords), {"highway": "secondary", **tags}), RULES)


def test_cutting_digs_and_embankment_fills_with_slopes():
    hf = flat_heightfield(-200, -200, 201, 201, 2, 2)
    feats = [Feature("rail", LineString([(-190, 0), (190, 0)]), {"railway": "rail", "cutting": "yes"}),
             Feature("road", LineString([(-190, 100), (190, 100)]), {"highway": "primary", "embankment": "yes"}),
             Feature("road", LineString([(-190, -100), (190, -100)]), {"highway": "primary", "embankment": "yes", "bridge": "yes"})]  # fmt: skip
    house = box(-10, 90, 10, 140)
    done = earthworks.apply(hf, feats, RULES, house)
    assert done["cuttings"] == 1 and done["embankments"] == 1  # el puente no cuenta
    rule = RULES["earthworks"]
    z = lambda x, y: float(hf.sample(np.array([x]), np.array([y]))[0])  # noqa: E731
    assert z(0, 0) == pytest.approx(-rule["cutting_depth"])
    assert -rule["cutting_depth"] < z(0, 6) < 0  # el talud
    assert z(0, 30) == 0 and abs(z(-189, 0)) < 0.2  # lejos de la vía y en sus extremos, el terreno no cambia
    assert z(60, 100) == pytest.approx(rule["embankment_height"] * rule["road_share"])
    assert z(0, 100) == 0  # bajo la casa no se rellena
    assert z(0, -100) == 0
    one_side = flat_heightfield(-200, -200, 201, 201, 2, 2)
    earthworks.apply(one_side, [Feature("rail", LineString([(-190, 0), (190, 0)]), {"railway": "rail", "cutting": "left"})], RULES)
    assert float(one_side.sample(np.array([0.0]), np.array([0.0]))[0]) == pytest.approx(-rule["cutting_depth"] / 2)


def test_rail_slope_softens_between_samples():
    ratio = np.array([1.5, 1.5, 1.5, 0.67, 1.5, 1.5, 1.5, 1.5, 1.5])
    soft = rails._soften(ratio)
    assert soft[1] == soft[5] == 0.67 and soft[-1] == 1.5


def test_centre_turn_lane_and_reversible_markings():
    w = road({"lanes": "5", "lanes:both_ways": "1"})
    kind, half = streets.centre_lane(w)
    assert kind == "turn" and half > 1.0
    assert streets.side_lanes(w) == (2, 2)
    lines = streets.paint_lines(w, MARKS, 3.3)
    centre = [(d, solid) for d, solid, c in lines if c]
    assert (half, True) in centre and (-half, True) in centre and any(not solid for _, solid in centre)
    # Las pistas de cada sentido empiezan al borde de la central.
    layout = streets.lane_layout(w, 1, True, 3.3)
    assert min(abs(o) for o, _ in layout) == pytest.approx(half + 3.3 / 2, abs=0.05)
    rev = road({"lanes": "3", "lanes:both_ways": "1", "turn:lanes:both_ways": "none"})
    assert streets.centre_lane(rev)[0] == "reversible"
    assert all(not solid for _, solid, c in streets.paint_lines(rev, MARKS, 3.3) if c)
    assert streets.centre_lane(road({"oneway": "reversible", "lanes": "2"}))[0] == "reversible"
    assert streets.centre_lane(road({"lanes": "2"}))[0] == ""


def test_width_per_lane():
    w = road({"oneway": "yes", "lanes": "3", "width:lanes": "3.5|3|3"})
    assert w.width == pytest.approx(10.1)
    layout = streets.lane_layout(w, 1, True, 3.3)
    assert [wide for _, wide in layout] == [3.5, 3.0, 3.0]
    assert layout[0][0] == pytest.approx(9.5 / 2 - 1.75)
    lines = [d for d, _, _ in streets.paint_lines(w, MARKS, 3.3)]
    assert sorted(lines) == pytest.approx([-1.75, 1.25])
    # Si no calza con las pistas, se ignora.
    bad = road({"oneway": "yes", "lanes": "2", "width:lanes": "3.5|3|3"})
    assert len(streets.lane_layout(bad, 1, True, 3.3)) == 2


def test_more_signs_from_street_shape():
    area = box(-300, -300, 300, 300)

    def spot(w, at, lateral, direction):
        dx, dy = streets._direction(w.line, at)
        p = w.line.interpolate(at)
        return p.x - dy * lateral, p.y + dx * lateral, dx * direction, dy * direction

    def free(x, y):
        return area.contains(Point(x, y))

    one = road({"oneway": "yes"}, ((0, 0), (100, 0)))
    ring = road({"junction": "roundabout"}, ((100, 0), (120, 20), (140, 0), (120, -20), (100, 0)))
    ban = road({"parking:both": "no_stopping"}, ((0, 50), (200, 50)))
    cross = road({}, ((0, -100), (200, -100)))
    roads = [one, ring, ban, cross]
    junctions = streets.junction_points(roads)
    rows = streets.more_signs(roads, [(cross, 100.0)], junctions, spot, free, -1.0, 0.7)
    kinds = [row[3] for row in rows]
    assert "no_entry" in kinds and "roundabout" in kinds and "no_stopping" in kinds and kinds.count("crossing") == 2
    entry = next(row for row in rows if row[3] == "no_entry")
    assert entry[0] > 90 and math.cos(entry[2]) < -0.9  # al final, mirando a quien viene en contra
    assert streets.parking_ban({"parking:lane:right": "no_parking"}, "right") == "no_parking"
    assert streets.parking_ban({"parking:right": "lane"}, "right") == ""


def test_new_sign_tiles_in_both_styles():
    for kind, shapes in signs.SHAPES.items():
        for style, shape in shapes.items():
            tile = signs.draw_tile(shape)
            assert tile.size == (signs.TILE, signs.TILE) and np.asarray(tile)[..., 3].mean() > 60, (kind, style)
    poles, plates, atlas = signs.build([(0, 0, 0, "crossing", ""), (5, 0, 0, "roundabout", "cw")], [0.0, 0.0], RULES)
    assert len(plates.arrays()[0]) == 16 and atlas[:4] == b"\x89PNG"


def test_tram_bed_and_electrification():
    assert rails.tram_bed({"surface": "grass"}) == "grass"
    assert rails.tram_bed({"railway:track_ballast": "yes"}) == "ballast"
    assert rails.tram_bed({"embedded": "no"}) == "ballast"
    assert rails.tram_bed({}) == "slab"
    from mapgen import railgear

    track = rails.Track(LineString([(0, 0), (10, 0)]), "tram", 1.435, False, 0, tags={})
    assert railgear.electrified(track)
    track.tags = {"electrified": "rail"}
    assert not railgear.electrified(track)
    track.kind, track.tags = "rail", {"electrified": "contact_line"}
    assert railgear.electrified(track)


def _rail_osm():
    import json

    from .test_mapgen import LAT, LON, _node

    def n(dx, dy):
        return _node(LAT + dy / 111000, LON + dx / 93000)

    els = [
        {"type": "way", "id": 1, "tags": {"railway": "rail", "electrified": "contact_line"}, "geometry": [n(-190, -40), n(190, -40)]},
        {"type": "way", "id": 2, "tags": {"railway": "rail"}, "geometry": [n(-60, -40), n(0, -70), n(60, -80)]},
        {"type": "way", "id": 3, "tags": {"railway": "tram", "surface": "grass"}, "geometry": [n(-190, 60), n(190, 60)]},
        {"type": "way", "id": 4, "tags": {"highway": "secondary"}, "geometry": [n(100, -190), n(100, 190)]},
        {"type": "node", "id": 10, "tags": {"railway": "switch"}, **n(-60, -40)},
        {"type": "node", "id": 11, "tags": {"railway": "buffer_stop"}, **n(60, -80)},
        {"type": "node", "id": 12, "tags": {"railway": "signal", "railway:signal:main": "x"}, **n(-120, -40)},
        {"type": "node", "id": 13, "tags": {"railway": "level_crossing", "crossing:barrier": "half"}, **n(100, -40)},
    ]
    return json.dumps({"elements": els}).encode()


def test_scene_rail_gear_and_earthworks(tmp_path, monkeypatch):
    from mapgen import scene

    from .test_mapgen import LAT, LON, FakeFetcher, read_glb

    class RailFetcher(FakeFetcher):
        def post_form(self, urls, data, **kwargs):
            return _rail_osm() if '"power"' not in data["data"] else b'{"elements": []}'

    monkeypatch.setattr(scene, "Fetcher", RailFetcher)
    out = tmp_path / "map.glb"
    stats = scene.generate(scene.Options(lat=LAT, lon=LON, radius=200, output=str(out), resolution=2.0, chunk_size=200, flat=True))["stats"]
    assert stats["catenary_masts"] >= 10 + 10  # la vía electrificada y el tranvía
    assert stats["switches"] == stats["buffer_stops"] == stats["rail_signals"] == stats["level_crossings"] == 1
    doc = read_glb(out)
    assert {"RailGear", "RailWires", "LampsRed", "LampsGreen"} <= {m["name"] for m in doc["materials"]}
    assert any(n.get("name", "").startswith("TramGrass") for n in doc["nodes"])  # el tranvía corre sobre pasto


def test_tunnel_mouth_frame_and_height_sign():
    from mapgen import portals
    from mapgen.terrain import HeightField

    xs = np.arange(-120.0, 124.0, 4.0)
    hf = HeightField(xs[0], xs[0], 4.0, 4.0, np.full((len(xs), len(xs)), 10.0))
    approach = Feature("road", LineString([(-80.0, 0.0), (0.0, 0.0)]), {"highway": "residential"}, 1)
    tunnel = Feature("road", LineString([(0.0, 0.0), (60.0, 0.0)]), {"highway": "residential", "tunnel": "yes", "layer": "-1", "maxheight": "3.2"}, 2)
    plan = portals.plan([approach, tunnel], hf, box(-110.0, -110.0, 110.0, 110.0), [], rules=RULES)
    p = plan.portals[0]
    assert p.maxheight == pytest.approx(3.2)
    meshes = portals.build(plan, hf)
    assert not meshes["wall_lamps"].empty
    rows = portals.height_signs(plan, True)
    assert len(rows) == 1 and rows[0][3] == "max_height" and rows[0][4] == "3.2 m"
    x, y, yaw = rows[0][:3]
    assert y < 0 and math.cos(yaw) > 0.9  # a la derecha de quien baja hacia la boca, mirándolo
    assert np.asarray(signs.draw_tile("max_height_vienna", "3.2 m"))[..., 3].mean() > 60


def test_subway_entrance_in_a_building_goes_on_its_street_facade():
    from mapgen import extras

    house = box(0, 0, 20, 12)
    street = Feature("road", LineString([(-10, -6), (30, -6)]), {"highway": "residential"})
    import shapely

    spot = extras.facade_spot(Point(10, 6), house, [street], shapely.STRtree([street.geom]))
    (x, y), outward = spot
    assert abs(y) < 0.1 and outward[1] < -0.9  # el muro sur, que da a la calle, mirando hacia afuera
    part = extras.subway_doorway()
    assert part.arrays()[0][:, 0].max() <= 0.53  # no se mete en la calle


def test_traffic_light_with_arrow_and_pedestrian_head():
    from mapgen import props

    plain = props.traffic_light()
    full = props.traffic_light(arrow=True, walk=True, across=1.0)
    assert set(full) - set(plain) == {"arrow", "walk_red", "walk_green"}
    walk = full["walk_green"].arrays()
    assert walk[0][:, 1].min() > 0.15  # mira hacia la calzada (+y), a lo largo del paso
    assert (walk[0][:, 2] < 2.7).all()
    left = props.traffic_light(walk=True, across=-1.0)["walk_red"].arrays()[0]
    assert left[:, 1].max() < -0.15


def test_parking_spots_follow_the_aisles():
    from mapgen import extras, streetlife

    lot = box(0, 0, 60, 40)
    aisles = [LineString([(-5, 12), (65, 12)]), LineString([(-5, 30), (65, 30)])]
    spots = streetlife.lot_spots(lot, aisles=aisles)
    ys = sorted({round(y, 1) for _, y, _ in spots})
    assert ys == [6.5, 17.5, 24.5, 35.5]
    for x, y, yaw in spots:  # el giro apunta hacia su pasillo
        near = min((12, 30), key=lambda a: abs(a - y))
        assert math.sin(yaw) * (near - y) > 0
    assert len(extras.parking_lines(lot, aisles=aisles)) == 3 * len(spots)
    road = Feature("road", LineString([(0, 0), (1, 0)]), {"highway": "service", "service": "parking_aisle"})
    assert streetlife.parking_aisles([road]) == [road.geom]


def test_shop_signs_size_and_icons():
    from mapgen import streetlife

    assert streetlife.sign_icon({"shop": "bakery"}) == streetlife.ICON + "bread"
    assert streetlife.sign_icon({"amenity": "pharmacy"}) == streetlife.ICON + "cross"
    assert streetlife.sign_icon({"shop": "yes"}) is None
    wide = streetlife.frontage_width(box(0, 0, 30, 10), 1)
    narrow = streetlife.frontage_width(box(0, 0, 30, 10), 6)
    assert wide == streetlife.SIGN_MAX and narrow == pytest.approx(3.0) and streetlife.frontage_width(box(0, 0, 2.5, 2.5), 1) == streetlife.SIGN_MIN
    png, _ = streetlife.sign_atlas([streetlife.ICON + "cup", "Bar"], [0, 1])
    assert png[:4] == b"\x89PNG"
