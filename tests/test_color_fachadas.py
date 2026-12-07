"""Color de fachada por material, clima, vecinos y conjuntos (mapgen.wallcolour)."""

from itertools import pairwise

import numpy as np
from shapely.geometry import box

from mapgen import wallcolour


def _row(n, kind="house", size=9.0, gap=0.0, start=1000, tags=None, y=0.0):
    items = []
    for k in range(n):
        x = k * (size + gap)
        t = {"building": kind, **(tags or {})}
        items.append((k + start, start + k, t, box(x, y, x + size, y + size), 6.0))
    return items


def test_determinista():
    items = _row(12)
    a = wallcolour.assign(items, "mediterranean")
    b = wallcolour.assign(list(reversed(items)), "mediterranean")
    assert a.keys() == b.keys()
    for k in a:
        assert np.allclose(a[k][0], b[k][0])


def test_casas_contiguas_distintas():
    items = _row(20)
    out = wallcolour.assign(items, "tropical_wet")
    colours = [out[it[0]][0] for it in items]
    for left, right in pairwise(colours):
        assert np.abs(left - right).max() > 0.02
    # La calle no es de un solo color: salen varios colores de la paleta.
    assert len({tuple(np.round(c, 1)) for c in colours}) >= 4


def test_conjunto_de_bloques_parejo():
    blocks = _row(6, kind="apartments", size=20.0, gap=12.0, tags={"start_date": "1972"})
    out = wallcolour.assign(blocks, "temperate")
    colours = np.array([out[it[0]][0] for it in blocks])
    assert np.abs(colours - colours.mean(axis=0)).max() < 0.08  # mismo color de paleta, apenas variado


def test_material_y_epoca():
    adobe = [(1, 7, {"building": "house", "building:material": "adobe"}, box(0, 0, 9, 9), 5.0)]
    colour, source = wallcolour.assign(adobe, "arid_hot")[1]
    assert source == "material"
    srgb = colour ** (1 / 2.2)
    assert srgb[0] > srgb[2] + 0.12  # tierra: cálido
    old = [(1, 7, {"building": "house", "start_date": "1890"}, box(0, 0, 9, 9), 5.0)]
    new = [(1, 7, {"building": "house", "start_date": "2018"}, box(0, 0, 9, 9), 5.0)]
    assert wallcolour.assign(old, "temperate")[1][0].sum() < wallcolour.assign(new, "temperate")[1][0].sum()
    assert wallcolour.start_year({"start_date": "~1925-03"}) == 1925
    assert wallcolour.start_year({"start_date": "C19"}) == 1850


def test_paleta_por_clima_y_entorno():
    cold, _ = wallcolour.palette("boreal")
    tropic, _ = wallcolour.palette("tropical_wet")
    assert not np.allclose(cold.mean(axis=0), tropic.mean(axis=0))
    assert wallcolour.palette("desconocido")[0].shape == wallcolour.palette("temperate")[0].shape
    items = _row(40, gap=4.0)
    warm = wallcolour.assign(items, "mediterranean", roof_rgb=lambda p: (190, 110, 80))
    grey = wallcolour.assign(items, "mediterranean", roof_rgb=lambda p: (150, 150, 152))
    heat = lambda out: np.mean([wallcolour.warmth(out[it[0]][0] ** (1 / 2.2)) for it in items])
    assert heat(warm) > heat(grey)
