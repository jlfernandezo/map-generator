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


def test_atlas_is_a_square_png_with_transparency_and_every_cell_drawn():
    img = Image.open(io.BytesIO(pavement.atlas()))
    assert img.mode == "RGBA" and img.size == (1024, 1024)
    alpha = np.asarray(img)[..., 3]
    c = 1024 // pavement.GRID
    for name, (col, row) in pavement.CELLS.items():
        cell = alpha[row * c : (row + 1) * c, col * c : (col + 1) * c]
        assert cell.max() > 100, name  # algo se ve
        assert cell.min() < 255 or name in pavement.STRIPS or name == "slab", name  # y no tapa todo
    assert len(pavement.atlas()) < 1_200_000
    u0, v0, u1, v1 = pavement.cell_uv("lane")
    assert 0 <= u0 < u1 <= 0.25 and 0.5 <= v0 < v1 <= 0.75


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
