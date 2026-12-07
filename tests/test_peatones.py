"""Peatones: figuras livianas y dónde se ponen (veredas, cruces, paraderos, plazas, andenes)."""

import json
import math

import numpy as np
from shapely.geometry import Point, box

from mapgen import pedestrians, scene
from mapgen.rules import DEFAULT_RULES

from .test_mapgen import LAT, LON, read_glb
from .test_realismo import UrbanFetcher, _winding_ok


def test_figures_are_light_human_sized_and_varied():
    for pose in pedestrians.POSES:
        tops = set()
        for outfit in range(pedestrians.OUTFITS):
            mesh = pedestrians.person(pose, outfit)["people"]
            pos, _, _, col, _ = mesh.arrays()
            assert mesh.triangle_count <= 320 and _winding_ok(mesh)
            assert abs(pos[:, 2].min()) < 1e-6 and abs(pos[:, 2].max() - pedestrians.model_height(pose)) < 0.02
            assert np.ptp(pos[:, 1]) < 0.65 and np.ptp(pos[:, 0]) < 0.7  # hombros a lo ancho (y), mira a +x
            assert len({tuple(np.round(c, 2)) for c in col}) >= 4  # piel, pelo, ropa y zapatos
            tops.add(pedestrians.outfit_colours(outfit, pose)["top"])
        assert len(tops) == pedestrians.OUTFITS  # cada tenida de una silueta se distingue
    walk = pedestrians.person("walking", 0)["people"].arrays()[0]
    stand = pedestrians.person("standing", 0)["people"].arrays()[0]
    assert np.ptp(walk[:, 0]) > np.ptp(stand[:, 0]) + 0.2  # dando un paso
    # Las alturas de las copias quedan en el rango humano.
    lo, hi = pedestrians.ADULT_RANGE
    assert 1.5 <= lo and hi <= 1.9 and pedestrians.CHILD_RANGE[1] < lo


def _line(points, highway="primary", width=10.0, walk=3.0, kind="road", osm_id=1):
    return {"id": osm_id, "kind": kind, "highway": highway, "width": width, "sidewalk_left": walk, "sidewalk_right": walk,
            "points": [[x, 0.0, -y] for x, y in points]}  # fmt: skip


def _street(length=200.0):
    """Una calle a lo largo de x, de 10 m de calzada y veredas de 3 m, con edificios detrás."""
    carriage = box(-length / 2, -5, length / 2, 5)
    walk = box(-length / 2, -8, length / 2, 8).difference(carriage)
    houses = [box(-length / 2, 8, length / 2, 20), box(-length / 2, -20, length / 2, -8)]
    return carriage, walk, houses


RULE = {**pedestrians.DEFAULTS, "max": 10_000, "per_tile": 10_000}


def _plan(lines, walk, carriage, houses=(), shops=(), stations=(), crossings=(), stops=(), shelters=(), obstacles=(), plaza=None,
          platforms=(), rule=RULE, tile=100.0):
    return pedestrians.plan(lines, walk, carriage, plaza, list(platforms), list(crossings), list(stops), list(shelters), list(shops),
                            list(stations), list(houses), list(obstacles), box(-500, -500, 500, 500), rule, tile)  # fmt: skip


def test_people_walk_on_sidewalks_and_crowd_near_shops():
    carriage, walk, houses = _street(400.0)
    line = _line([(-200, 0), (200, 0)], highway="residential")
    shops = [(x, 9.0) for x in np.linspace(110, 190, 12)]  # una cuadra comercial en el extremo este
    people = _plan([line], walk, carriage, houses, shops=shops)
    assert people
    for x, y, yaw, pose, outfit, sh, sv, z, place in people:
        assert walk.contains(Point(x, y)) and not carriage.contains(Point(x, y))
        assert place == "sidewalk" and math.isnan(z)
        assert abs(math.sin(yaw)) < 0.2  # caminan a lo largo de la calle
        height = sv * pedestrians.model_height(pose)
        assert (pedestrians.CHILD_RANGE if pose == "child" else pedestrians.ADULT_RANGE)[0] - 1e-6 <= height <= 1.86
    east = sum(1 for p in people if p[0] > 100)
    west = sum(1 for p in people if p[0] < -100)
    assert east > 2 * max(west, 1)  # el comercio atrae gente; la calle residencial casi vacía
    xy = np.array([p[:2] for p in people])
    gaps = np.linalg.norm(xy[:, None] - xy[None], axis=2)[np.triu_indices(len(xy), 1)]
    assert gaps.min() >= pedestrians.SPACING - 1e-6
    assert repr(people) == repr(_plan([line], walk, carriage, houses, shops=shops))  # determinista (NaN != NaN)


def test_nobody_on_motorways_buildings_or_obstacles():
    carriage, walk, houses = _street()
    assert _plan([_line([(-100, 0), (100, 0)], highway="motorway")], walk, carriage, houses) == []
    line = _line([(-100, 0), (100, 0)], highway="pedestrian")
    trees = [(float(x), side * 6.5, "trees") for x in np.arange(-100, 100, 4.0) for side in (-1, 1)]
    people = _plan([line], walk, carriage, houses, obstacles=trees, rule={**RULE, "busy_cap": 1.0, "streets": {"primary": 1.0}})
    for x, y, *_ in people:
        assert min(math.hypot(x - tx, y - ty) for tx, ty, _ in trees) >= pedestrians.BODY + pedestrians.OBSTACLE_GAPS["trees"] - 1e-6
        assert not any(h.contains(Point(x, y)) for h in houses)
    # Con todo el espacio ocupado por edificios, nadie.
    assert _plan([_line([(-100, 0), (100, 0)])], walk, carriage, [walk.buffer(1.0)]) == []


def test_waiting_at_crossings_stops_and_on_platforms():
    carriage, walk, houses = _street()
    line = _line([(-100, 0), (100, 0)], highway="residential")
    # Calle casi sin gente caminando (0 la dejaría sin cruces ni paraderos, como una autopista).
    busy = {**RULE, "crossing": 1.0, "busy_cap": 1.0, "streets": {**pedestrians.STREET_WEIGHT, "residential": 0.001}}
    people = _plan([line], walk, carriage, houses, crossings=[(0.0, 0.0, 42)], rule=busy)
    waiting = [p for p in people if p[8] == "crossing"]
    assert len(waiting) >= 2 and {np.sign(p[1]) for p in waiting} == {-1.0, 1.0}  # en las dos veredas
    for x, y, yaw, *_ in waiting:
        assert abs(x) < 2.5 and math.sin(yaw) * -np.sign(y) > 0.8  # mirando a la calle
    # Refugio en la vereda norte, con su frente (-y del modelo) hacia la calle: la gente mira al sur.
    people = _plan([line], walk, carriage, houses, shelters=[(20.0, 6.5, 0.0)], rule={**busy, "stop_max": 3})
    at_stop = [p for p in people if p[8] == "stop"]
    assert at_stop and all(math.sin(p[2]) < -0.7 and abs(p[0] - 20) < 3.0 for p in at_stop)
    # Andén elevado: el alto del piso viene del andén, y la gente queda lejos de los bordes.
    platform = box(-50, 30, 50, 38)
    top = lambda x, y: np.full(np.shape(x), 101.0)  # noqa: E731
    people = _plan([], None, None, platforms=[(platform, top)], rule={**RULE, "platform_density": 0.1})
    assert people and all(p[8] == "platform" and p[7] == 101.0 and platform.buffer(-0.9).contains(Point(p[0], p[1])) for p in people)


def test_plazas_and_caps_per_tile():
    plaza = box(0, 0, 60, 60)
    people = _plan([], plaza, None, plaza=plaza, rule={**RULE, "plaza_density": 0.03})
    assert len(people) > 30 and all(p[8] == "plaza" and plaza.contains(Point(p[0], p[1])) for p in people)
    capped = _plan([], plaza, None, plaza=plaza, rule={**RULE, "plaza_density": 0.03, "per_tile": 5}, tile=30.0)
    tiles = {}
    for x, y, *_ in capped:
        tiles[(int(x // 30), int(y // 30))] = tiles.get((int(x // 30), int(y // 30)), 0) + 1
    assert max(tiles.values()) <= 5 and len(capped) <= 20
    assert len(_plan([], plaza, None, plaza=plaza, rule={**RULE, "plaza_density": 0.03, "max": 7})) == 7
    # La regla por omisión trae los mismos valores que el módulo, y el tope por calle se puede cambiar.
    assert set(pedestrians.DEFAULTS) <= set(DEFAULT_RULES["pedestrians"])
    assert DEFAULT_RULES["pedestrians"]["streets"] == pedestrians.STREET_WEIGHT


def test_scene_pedestrians_switch(tmp_path, monkeypatch):
    monkeypatch.setattr(scene, "Fetcher", UrbanFetcher)
    out = tmp_path / "map.glb"
    base = dict(lat=LAT, lon=LON, radius=200, output=str(out), resolution=2.0, chunk_size=200, rules={"context": "urban"},
                power_lines=False, photos=False)  # fmt: skip
    plain = scene.generate(scene.Options(**base))
    assert "pedestrians" not in plain["stats"]
    assert not any(n["name"].startswith("Pedestrians_") for n in read_glb(out)["nodes"])
    rich = scene.generate(scene.Options(**base, pedestrians=True))
    count = rich["stats"].get("pedestrians", 0)
    assert count >= 3
    doc = read_glb(out)
    assert any(n["name"].startswith("Pedestrians_") for n in doc["nodes"]) and "People" in {m["name"] for m in doc["materials"]}
    meta = json.loads(out.with_suffix(".json").read_text())
    rows = meta["furniture"]["pedestrians"]
    assert len(rows) == count and {r[5] for r in rows} <= {"sidewalk", "crossing", "stop", "plaza", "platform"}
    off = scene.generate(scene.Options(**{**base, "rules": {"context": "urban", "pedestrians": {"enabled": False}}}, pedestrians=True))
    assert "pedestrians" not in off["stats"]


def test_peatones_junto_al_transito(tmp_path, monkeypatch):
    # El tránsito guarda filas con nombre; los peatones deben esquivarlas igual que al resto del mobiliario.
    monkeypatch.setattr(scene, "Fetcher", UrbanFetcher)
    out = tmp_path / "map.glb"
    both = scene.generate(scene.Options(lat=LAT, lon=LON, radius=200, output=str(out), resolution=2.0, chunk_size=200,
                                        rules={"context": "urban"}, power_lines=False, photos=False,
                                        pedestrians=True, traffic=True, parked_cars=True))  # fmt: skip
    assert both["stats"].get("pedestrians", 0) >= 3
