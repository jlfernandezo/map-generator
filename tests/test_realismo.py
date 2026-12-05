"""Pruebas de realismo: agua a nivel, vegetación según el clima, techos y detalles de edificios, extras de noche."""

import json

import numpy as np
import pytest
from shapely.geometry import LineString, Point, Polygon, box

from mapgen import scene, water
from mapgen.osm import Feature
from mapgen.terrain import HeightField

from .test_mapgen import LAT, LON, FakeFetcher, _node, _square, fake_osm, read_glb


def _noisy_slope(size=300.0, step=4.0, slope=0.05, noise=1.5, seed=3):
    """Ladera que baja hacia el este, con ruido como el de la elevación abierta."""
    xs = np.arange(-size, size + step, step)
    gx, _ = np.meshgrid(xs, xs)
    rng = np.random.default_rng(seed)
    return HeightField(-size, -size, step, step, 100.0 - slope * gx + rng.normal(0, noise, gx.shape))


# ------------------------------------------------------------------------ agua


def test_monotone_fit_never_rises_and_respects_weights():
    fit = water.monotone_fit(np.array([5.0, 6.0, 4.0, 4.5, 1.0]))
    assert np.all(np.diff(fit) <= 1e-9) and fit[0] == pytest.approx(5.5) and fit[-1] == 1.0
    pinned = water.monotone_fit(np.array([5.0, 9.0, 4.0]), np.array([1.0, 1000.0, 1.0]))
    assert pinned[1] == pytest.approx(9.0, abs=0.01) and pinned[0] >= pinned[1]
    # Un río ancho no tiene escalones chicos; uno grande (un salto de verdad) se respeta.
    bumpy = np.array([10.0, 10.0, 8.0, 8.0])
    assert water.limit_slope(bumpy, 10.0, 80.0).max() <= 8.0 + 0.001 * 30 + 1e-9
    assert water.limit_slope(np.array([60.0, 60.0, 8.0, 8.0]), 10.0, 80.0)[0] == 60.0
    assert np.array_equal(water.limit_slope(bumpy, 10.0, 3.0), bumpy)  # un estero sí puede ser empinado


def test_lake_is_flat_and_its_shore_meets_the_water():
    hf = _noisy_slope()
    area = box(-280, -280, 280, 280)
    lake = Polygon([(-60, -50), (70, -60), (90, 40), (0, 80), (-70, 30)])
    levels = water.level_water([Feature("water", lake, {"natural": "water", "water": "lake"}, 1)], Polygon(), hf, area, 4.0)
    assert len(levels.bodies) == 1 and levels.bodies[0]["kind"] == "still"
    level = levels.bodies[0]["level"]
    # El nivel sale de la parte baja de la orilla (el lado este, que es el más bajo), no del promedio.
    assert 100.0 - 0.05 * 90 - 3.0 < level < 100.0 - 0.05 * 0
    # Bajo el agua, y en toda celda que la toca, el terreno queda exactamente a ese nivel: ni huecos ni agua trepando.
    rng = np.random.default_rng(1)
    pts = rng.uniform(-100, 100, (4000, 2))
    inside = np.array([lake.contains(Point(p)) for p in pts])
    assert np.allclose(hf.sample(pts[inside, 0], pts[inside, 1]), level, atol=1e-9)
    assert np.allclose(levels.surface(pts[inside, 0], pts[inside, 1]), level) and np.isnan(levels.surface([250.0], [250.0])[0])
    assert levels.changed_cells > 100 and levels.summary()["largest"][0]["level_m"] == round(level, 2)
    # Lejos del lago la elevación no se toca.
    untouched = _noisy_slope()
    assert np.array_equal(hf.heights[:, :20], untouched.heights[:, :20])


def test_river_only_descends_and_joins_the_lake_at_its_level():
    hf = _noisy_slope(noise=2.0)
    area = box(-280, -280, 280, 280)
    lake = box(120, -40, 200, 40)
    river = LineString([(-260, 10), (-100, -20), (0, 15), (130, 0)])
    feats = [
        Feature("water", lake, {"natural": "water"}, 1),
        Feature("waterway", river, {"waterway": "stream"}, 2),
    ]
    levels = water.level_water(feats, Polygon(), hf, area, 4.0)
    kinds = sorted(b["kind"] for b in levels.bodies)
    assert kinds == ["flowing", "still"]
    lake_level = next(b["level"] for b in levels.bodies if b["kind"] == "still")
    along = np.array([river.interpolate(d).coords[0] for d in np.arange(0, river.length - 12, 2.0)])
    z = hf.sample(along[:, 0], along[:, 1])
    assert np.all(np.diff(z) <= 0.02)  # sin subidas: el ruido de la elevación desapareció
    assert z[0] - z[-1] > 10.0  # pero sigue bajando la ladera
    assert z[-1] >= lake_level - 0.01  # nunca llega al lago por debajo de él
    assert hf.sample([128.0], [0.0])[0] == pytest.approx(lake_level)  # y dentro del lago manda el nivel del lago
    # Un túnel de agua no se toca.
    hf2 = _noisy_slope(noise=2.0)
    piped = water.level_water([Feature("waterway", river, {"waterway": "stream", "tunnel": "culvert"}, 2)], Polygon(), hf2, area, 4.0)
    assert not piped.bodies and np.array_equal(hf2.heights, _noisy_slope(noise=2.0).heights)


def test_connected_waters_share_a_level_and_sea_stays_at_zero():
    xs = np.arange(-300, 304, 4.0)
    gx, _ = np.meshgrid(xs, xs)
    hf = HeightField(-300, -300, 4.0, 4.0, np.where(gx < 0, 1.0, 2.2) + 0.0 * gx)  # un escalón falso de la elevación
    area = box(-280, -280, 280, 280)
    feats = [
        Feature("water", box(-200, -20, -12, 20), {"natural": "water", "water": "canal"}, 1),
        Feature("water", box(12, -20, 200, 20), {"natural": "water", "water": "canal"}, 2),  # el mismo canal, pasado un puente
        Feature("waterway", LineString([(-200, 0), (200, 0)]), {"waterway": "canal"}, 3),
        Feature("water", box(-100, 150, -50, 200), {"natural": "water", "water": "pond"}, 4),  # un estanque aparte
    ]
    sea = box(-280, -280, 280, -200)
    hf.heights[:25] = -7.0  # fondo marino en la elevación
    levels = water.level_water(feats, sea, hf, area, 4.0)
    by_kind = {}
    for body in levels.bodies:
        by_kind.setdefault(body["kind"], []).append(body)
    assert by_kind["sea"][0]["level"] == 0.0
    canal = [b["level"] for b in by_kind["still"] if b["geom"].area > 5000]
    assert len(canal) == 2 and canal[0] == canal[1]
    assert all("level" in b for b in levels.bodies)  # el tramo bajo el puente también quedó a nivel
    assert hf.sample([0.0], [0.0])[0] == pytest.approx(canal[0], abs=1e-6)
    assert hf.sample([0.0], [-250.0])[0] == 0.0
    levels.shift(-5.0)
    assert by_kind["sea"][0]["level"] == -5.0


def _water_osm():
    data = fake_osm()
    data["elements"].append({"type": "way", "id": 30, "tags": {"waterway": "stream"},
                             "geometry": [_node(LAT - 0.0015, LON - 0.0017), _node(LAT + 0.0002, LON - 0.0012), _node(LAT + 0.0013, LON - 0.0012)]})  # fmt: skip
    return data


class WaterFetcher(FakeFetcher):
    def post_form(self, urls, data, **kwargs):
        return json.dumps(_water_osm()).encode()


def test_scene_levels_water_and_can_be_switched_off(tmp_path, monkeypatch):
    monkeypatch.setattr(scene, "Fetcher", WaterFetcher)
    out = tmp_path / "map.glb"
    summary = scene.generate(scene.Options(lat=LAT, lon=LON, radius=200, output=str(out), resolution=2.0, chunk_size=200))
    info = summary["water"]
    assert info["bodies"] >= 1 and info["levelled_terrain_cells"] > 0
    assert any(b["kind"] == "still" and isinstance(b["level_m"], float) for b in info["largest"])
    assert "Water" in [n["name"] for n in read_glb(out)["nodes"]]
    plain = scene.generate(scene.Options(lat=LAT, lon=LON, radius=200, output=str(out), resolution=2.0, chunk_size=200, level_water=False))
    assert plain["water"] == {} and "Water" in [n["name"] for n in read_glb(out)["nodes"]]
