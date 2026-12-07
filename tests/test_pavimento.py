"""Desgaste del pavimento (``mapgen.pavement``)."""

import io

import numpy as np
from PIL import Image
from shapely.geometry import LineString, Polygon, box

from mapgen import pavement, streets
from mapgen.gltf import MeshBuilder
from mapgen.osm import Feature
from mapgen.rules import load_rules
from mapgen.terrain import HeightField


def _flat(z: float = 0.0):
    return HeightField(-300.0, -300.0, 4.0, 4.0, np.full((151, 151), z))


def _street(osm_id: int, y: float, **tags) -> Feature:
    return Feature("road", LineString([(-150, y), (150, y)]), {"highway": "residential", **tags}, osm_id)


def _plan(features, rules=None):
    rules = rules or load_rules()
    area = box(-200, -200, 200, 200)
    built = streets.build_streets(features, _flat(), area, rules, [], Polygon(), 8.0)
    return built


def test_atlas_is_a_png_of_square_cells_with_transparency_and_every_cell_drawn():
    img = Image.open(io.BytesIO(pavement.atlas()))
    assert img.mode == "RGBA" and img.size == (1024, 1024 * pavement.ROWS // pavement.GRID)
    alpha = np.asarray(img)[..., 3]
    c = 1024 // pavement.GRID
    for name, (col, row) in pavement.CELLS.items():
        cell = alpha[row * c : (row + 1) * c, col * c : (col + 1) * c]
        assert cell.max() > 100, name  # algo se ve
        assert cell.min() < 255 or name in pavement.STRIPS or name == "slab", name  # y no tapa todo
    assert len(pavement.atlas()) < 1_200_000
    u0, v0, u1, v1 = pavement.cell_uv("lane")
    assert 0 <= u0 < u1 <= 0.25 and 2 / pavement.ROWS <= v0 < v1 <= 3 / pavement.ROWS
    assert len(set(pavement.CELLS.values())) == len(pavement.CELLS) == len(pavement.DRAW) == len(pavement.LIFT)
    assert all(col < pavement.GRID and row < pavement.ROWS for col, row in pavement.CELLS.values())


def test_wear_follows_smoothness_and_road_class():
    assert pavement.wear_level({"smoothness": "bad"}, "primary", 1) > pavement.wear_level({"smoothness": "good"}, "primary", 1) + 0.3
    assert pavement.wear_level({}, "motorway", 5) < pavement.wear_level({}, "residential", 5)
    assert pavement.wear_level({}, "residential", 7) == pavement.wear_level({}, "residential", 7)  # fijo por vía
    assert all(0.0 <= pavement.wear_level({"smoothness": s}, "service", 3) <= 1.0 for s in pavement.SMOOTHNESS)
    assert pavement.is_concrete({"surface": "concrete:plates"}) and not pavement.is_concrete({"surface": "asphalt"})


def test_bad_streets_get_more_cracks_and_concrete_gets_slabs():
    rules = load_rules()
    smooth = [_street(10 + k, -150 + 30 * k, smoothness="excellent") for k in range(10)]
    rough = [_street(10 + k, -150 + 30 * k, smoothness="very_bad") for k in range(10)]
    plans = []
    for feats in (smooth, rough):
        built = _plan(feats, rules)
        ways = [w for w in (streets.classify_way(f, rules) for f in feats)]
        plans.append(pavement.plan(ways, box(-200, -200, 200, 200), built.carriage, built.sidewalks, rules["decals"]))
    worn = lambda p: p.count("cracks") + p.count("alligator") + p.count("pothole") + p.count("patch")  # noqa: E731
    assert worn(plans[1]) > 2 * max(1, worn(plans[0]))
    assert plans[1].count("pothole") > 0 and plans[0].count("pothole") == 0
    assert plans[0].count("slab") == 0
    feats = [_street(99, 0.0, surface="concrete", lanes="2")]
    built = _plan(feats, rules)
    way = streets.classify_way(feats[0], rules)
    concrete = pavement.plan([way], box(-200, -200, 200, 200), built.carriage, built.sidewalks, rules["decals"])
    slabs = [q for q in concrete.quads if q[6] == "slab"]
    assert len(slabs) >= 2 * int(300 / 4.5) - 4  # dos pistas de losas, una junta cada 4,5 m
    assert all(abs(q[4] - 4.5) < 1e-6 for q in slabs)


def test_plan_keeps_things_on_their_floor_and_respects_the_cap():
    rules = load_rules()
    feats = [_street(20 + k, -150 + 25 * k, smoothness="horrible", lanes="2") for k in range(13)]
    built = _plan(feats, rules)
    ways = [streets.classify_way(f, rules) for f in feats]
    area = box(-200, -200, 200, 200)
    full = pavement.plan(ways, area, built.carriage, built.sidewalks, rules["decals"])
    road = [q for q in full.quads if q[7] == "road"]
    walk = [q for q in full.quads if q[7] == "walk"]
    assert road and walk and full.count("grate") > 0 and full.count("lane") > 0
    assert all(built.carriage.contains(Polygon([(q[0] - 0.01, q[1]), (q[0] + 0.01, q[1]), (q[0], q[1] + 0.01)])) for q in road)
    assert all(built.sidewalks.buffer(0.01).contains(Polygon([(q[0] - 0.01, q[1]), (q[0] + 0.01, q[1]), (q[0], q[1] + 0.01)])) for q in walk)
    capped = pavement.plan(ways, area, built.carriage, built.sidewalks, {**rules["decals"], "max_per_hectare": 5})
    loose = [q for q in capped.quads if q[6] not in ("slab", "paint_wear")]
    assert len(loose) <= 5 * 16
    assert capped.count("manhole") == min(full.count("manhole"), capped.count("manhole"))  # lo importante queda primero
    again = pavement.plan(ways, area, built.carriage, built.sidewalks, rules["decals"])
    assert again.quads == full.quads  # siempre igual


def test_paint_wears_more_on_old_streets_than_on_motorways():
    rules = load_rules()
    area = box(-200, -200, 200, 200)
    dashes = [box(x, -0.06, x + 3.0, 0.06) for x in range(-140, 140, 9)]
    for highway, smooth in (("motorway", "excellent"), ("residential", "very_bad")):
        f = Feature("road", LineString([(-150, 0), (150, 0)]), {"highway": highway, "smoothness": smooth}, 5)
        way = streets.classify_way(f, rules)
        carriage = way.line.buffer(way.width / 2)
        p = pavement.plan([way], area, carriage, Polygon(), {**rules["decals"], "wheel_tracks": False}, dashes)
        if highway == "motorway":
            fresh = p.count("paint_wear")
        else:
            assert p.count("paint_wear") > 2 * max(1, fresh)


def test_build_layers_sit_just_above_the_floor_in_drawing_order():
    hf = _flat(10.0)
    plan = pavement.Plan()
    plan.quads += [(0.0, 0.0, 1.0, 0.0, 7.0, 3.0, "patch", "road", 1.0), (0.0, 0.0, 1.0, 0.0, 0.7, 0.7, "manhole", "road", 1.0),
                   (0.0, 5.0, 1.0, 0.0, 1.0, 1.0, "stain", "walk", 1.0)]  # fmt: skip
    plan.ribbons.append((LineString([(-10, 0), (10, 0)]), 2.6, "lane", "road", 6.0, 1.0))
    mesh = MeshBuilder()
    tris = pavement.build(mesh, plan, hf, 0.05, 0.2)
    pos, nrm, uv, col, idx = mesh.arrays()
    assert tris == len(idx) // 3 > 10
    lifted = pos[:, 2] - 10.0
    assert lifted.min() >= 0.05 + 0.005 and lifted.max() <= 0.2 + 0.035
    assert uv.min() >= 0.0 and uv.max() <= 1.0
    # Caras hacia arriba (antihorario visto desde arriba).
    a, b, c = pos[idx[0::3]], pos[idx[1::3]], pos[idx[2::3]]
    cross = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    assert (cross > 0).all()
    # El parche (abajo) va antes que la cinta y la tapa (arriba) al final de la calzada.
    first_patch = np.argmax(np.isclose(lifted, 0.05 + pavement.LIFT["patch"]))
    first_lid = np.argmax(np.isclose(lifted, 0.05 + pavement.LIFT["manhole"]))
    assert first_patch < first_lid


# ---------------------------------------------------------------- asfalto con historia
def _ways(feats, rules):
    return [streets.classify_way(f, rules) for f in feats]


def _inside(geom, q) -> bool:
    return geom.contains(Polygon([(q[0] - 0.01, q[1]), (q[0] + 0.01, q[1]), (q[0], q[1] + 0.01)]))


def test_service_cuts_and_sealed_cracks_follow_street_class_and_age():
    rules = load_rules()
    area = box(-200, -200, 200, 200)
    counts = {}
    for highway, smooth in (("residential", "bad"), ("primary", "good")):
        feats = [Feature("road", LineString([(-150, -150 + 30 * k), (150, -150 + 30 * k)]), {"highway": highway, "smoothness": smooth, "lanes": "2"}, 300 + k)
                 for k in range(10)]  # fmt: skip
        built = _plan(feats, rules)
        p = pavement.plan(_ways(feats, rules), area, built.carriage, built.sidewalks, rules["decals"])
        counts[highway] = (p.count("cut"), p.count("seal"))
        cuts = [q for q in p.quads if q[6] == "cut"]
        assert all(_inside(built.carriage, q) for q in cuts)
        for line, wide, *_ in (r for r in p.ribbons if r[2] == "seal"):
            assert built.carriage.buffer(0.05).contains(line), highway  # las grietas no salen de la calzada
    assert counts["residential"][0] > 3 * max(1, counts["primary"][0])  # calles de barrio viejas: muchos cortes
    assert counts["residential"][1] > counts["primary"][1] > 0
    # Sin historia de asfalto en adoquines.
    feats = [_street(400, 0.0, surface="sett", smoothness="bad")]
    built = _plan(feats, rules)
    p = pavement.plan(_ways(feats, rules), area, built.carriage, built.sidewalks, rules["decals"])
    assert p.count("cut") == p.count("seal") == p.count("patch") == 0


def test_sewer_manholes_run_along_the_axis():
    rules = load_rules()
    feats = [_street(500, 0.0, lanes="2")]
    built = _plan(feats, rules)
    p = pavement.plan(_ways(feats, rules), box(-200, -200, 200, 200), built.carriage, built.sidewalks, {**rules["decals"], "wheel_tracks": False})
    axis = [q for q in p.quads if q[6] == "manhole" and abs(q[1]) < 0.3]
    assert 2 <= len(axis) <= 6  # 300 m con una tapa cada 60 a 100 m


def test_oil_drips_where_cars_wait_at_bus_stops_and_in_parking_lots():
    from shapely.geometry import Point

    rules = load_rules()
    area = box(-200, -200, 200, 200)
    feats = [_street(600, 0.0, lanes="2")]
    built = _plan(feats, rules)
    way = streets.classify_way(feats[0], rules)
    lot = box(20, 30, 60, 60)
    waits = [(way, 250.0, 1, -way.width / 2 + 0.15, -0.1)]  # se conduce por la derecha: avanza hacia +x por y < 0
    p = pavement.plan([way], area, built.carriage, built.sidewalks, rules["decals"], None, None, waits, [Point(-80.0, -way.width / 2 - 1.5)], [(lot, {}, 7)])
    drips = [q for q in p.quads if q[6] == "drip"]
    queue = [q for q in drips if 0.0 < q[0] < 100.0 and q[7] == "road" and q[0] > 70.0]
    assert queue and all(q[1] < 0 for q in queue)  # antes de la línea, en la pista que llega
    stop = [q for q in drips if -110.0 < q[0] < -60.0]
    assert stop and all(q[1] < -1.0 for q in stop)  # en la pista de la orilla, junto al paradero
    parked = [q for q in drips if q[7] == "lot"]
    assert 10 < len(parked) <= 120 and all(lot.contains(Point(q[0], q[1])) for q in parked)
    assert all(_inside(built.carriage, q) for q in drips if q[7] == "road")
    skids = [r for r in p.ribbons if r[2] == "skid"]
    assert len(skids) >= 2 and all(r[0].bounds[1] < 0 for r in skids)
    # Sin estacionamiento pavimentado: nada.
    gravel = pavement.plan([way], area, built.carriage, built.sidewalks, rules["decals"], lots=[(lot, {"surface": "gravel"}, 7)])
    assert not [q for q in gravel.quads if q[7] == "lot"]
    again = pavement.plan([way], area, built.carriage, built.sidewalks, rules["decals"], None, None, waits, [Point(-80.0, -way.width / 2 - 1.5)], [(lot, {}, 7)])
    assert again.quads == p.quads  # determinista


def test_paint_wears_most_under_the_wheels():
    rules = load_rules()
    area = box(-200, -200, 200, 200)
    f = Feature("road", LineString([(-150, 0), (150, 0)]), {"highway": "residential", "smoothness": "intermediate", "lanes": "2"}, 8)
    way = streets.classify_way(f, rules)
    half = way.width / 2
    lane = way.width / 2
    wheel_y = -half + lane / 2 + 0.85  # una línea de rodado de la pista de la derecha
    between = -half + lane / 2  # centro de la pista: entre las ruedas
    stripes = [box(x, y - 0.25, x + 3.0, y + 0.25) for x in range(-140, 140, 4) for y in (wheel_y, between)]
    p = pavement.plan([way], area, way.line.buffer(half), Polygon(), {**rules["decals"], "wheel_tracks": False, "history": False}, stripes)
    worn = [q for q in p.quads if q[6] == "paint_wear"]
    on = sum(1 for q in worn if abs(q[1] - wheel_y) < 0.3)
    off = sum(1 for q in worn if abs(q[1] - between) < 0.3)
    assert on > 1.5 * max(1, off)
    # Una línea de detención de lado a lado se gasta en trozos cortos, sobre todo bajo las ruedas.
    stop = [box(-0.15 + x, -half + 0.15, 0.15 + x, -0.1) for x in range(-100, 100, 10)]
    p = pavement.plan([way], area, way.line.buffer(half), Polygon(), {**rules["decals"], "wheel_tracks": False, "history": False}, stop)
    pieces = [q for q in p.quads if q[6] == "paint_wear"]
    assert pieces and max(q[4] for q in pieces) < 1.3
