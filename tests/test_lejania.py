"""Lejanía del corredor: relieve lejano y edificios altos fuera de la franja."""

import numpy as np
from shapely.geometry import box

from mapgen import backdrop
from mapgen.geo import Projection


def test_curvature_and_snow():
    assert 240 < backdrop.curvature_drop(60_000.0) < 250  # a 60 km el horizonte ya baja más de 200 m
    assert backdrop.snow_line(0) > backdrop.snow_line(33) > backdrop.snow_line(60)


def test_far_terrain_leaves_hole_and_snows_on_peaks():
    h = np.zeros((21, 21))
    h[:, 15:] = 5000.0  # una cordillera al este
    hole = box(-300, -300, 300, 300)
    m = backdrop.far_terrain(h, -1000, -1000, 100.0, 0.0, -33.4, hole)
    pos, _, _, col, idx = m.arrays()
    mid = pos[idx.reshape(-1, 3)].mean(axis=1)
    assert not np.any((np.abs(mid[:, 0]) < 250) & (np.abs(mid[:, 1]) < 250))
    assert col[pos[:, 0] > 600].min() > 0.85  # nieve en las cumbres
    assert col[pos[:, 0] < -600][:, 0].max() < 0.5


def test_far_buildings_only_tall_and_outside_strip():
    proj = Projection(-33.45, -70.6)

    def way(dx, dy, tags):
        lat, lon = proj.to_geo(np.array([dx, dx + 30, dx + 30, dx, dx]), np.array([dy, dy, dy + 30, dy + 30, dy]))
        return {"type": "way", "tags": tags, "geometry": [{"lat": a, "lon": o} for a, o in zip(lat, lon)]}

    elements = [way(1000, 0, {"building": "yes", "height": "120"}), way(1200, 0, {"building": "yes", "building:levels": "5"}),
                way(0, 0, {"building": "yes", "height": "90"}), way(1400, 0, {"building": "yes", "building:levels": "20"})]
    m, count = backdrop.far_buildings(elements, proj.to_local, lambda x, y: 0.0, hole=box(-200, -200, 200, 200))
    assert count == 2  # 120 m y 20 pisos; el de 5 pisos no, y el de la franja ya está en ella
    assert m.arrays()[0][:, 2].max() >= 120.0


def test_satellite_shade_breaks_flat_ground():
    from mapgen import ground

    sat = np.full((100, 100, 3), 160.0)
    sat[:, 50:] = 110.0  # la mitad este del estacionamiento, más oscura (asfalto nuevo, manchas)
    hidden = np.zeros((100, 100), dtype=bool)
    hidden[:20] = True  # un edificio tapa el norte: ahí la imagen no opina
    shade = ground.SatShade(blur_m=1.0)
    shade.add(sat, hidden, (0.0, 0.0, 100.0, 100.0))
    shade.set_reference("paved", (160, 160, 160))
    out = shade(np.array([20.0, 80.0, 80.0]), np.array([50.0, 50.0, 95.0]), "paved")
    assert np.all(abs(out[0] - 1.0) < 0.03) and np.all(out[1] < 0.8)  # lo oscuro de la imagen se nota
    assert np.all(out[2] == 1.0)  # bajo el edificio, sin cambio
    assert shade(np.array([1.0]), np.array([1.0]), "grass") is None  # sin referencia para ese suelo


def test_far_terrain_with_photo_has_uv_and_overlaps_border():
    h = np.zeros((11, 11))
    near = box(-200, -200, 200, 200)
    m = backdrop.far_terrain(h, -500, -500, 100.0, 0.0, -33.4, uv_rect=(-500, -500, 500, 500), covered=near, sink=3.0)
    pos, _, uv, col, idx = m.arrays()
    assert uv.min() >= 0.0 and uv.max() <= 1.0 and np.allclose(col, 1.0)
    tri = pos[idx.reshape(-1, 3)]
    inner = np.all((np.abs(tri[:, :, 0]) < 200) & (np.abs(tri[:, :, 1]) < 200), axis=1)
    assert not inner.any() and pos[:, 2].max() < -2.9  # bajo la malla fina, sin triángulos enteros adentro
