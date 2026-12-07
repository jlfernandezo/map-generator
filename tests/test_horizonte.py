"""Relieve urbano de la lejanía: bloques por celda con alturas de OSM, uso de suelo o satélite."""

import json

import numpy as np
from shapely.geometry import LineString, box

from mapgen import backdrop, skyline
from mapgen.fetch import FetchError
from mapgen.geo import Projection


def _flat(x, y):
    return np.zeros_like(np.asarray(x, float))


def test_building_height_tags():
    assert skyline.building_height({"height": "24 m"}) == 24.0
    assert skyline.building_height({"building:levels": "4"}) == 4 * skyline.LEVEL + 1.5
    assert skyline.building_height({"building": "yes"}) is None
    assert "out tags center" in skyline.buildings_query(-33.5, -70.7, -33.4, -70.6)


def test_cell_heights_percentile_landuse_and_satellite():
    grid = skyline.Grid((0, 0, 1000, 200), 100.0)  # 10 x 2 celdas
    mask = np.ones((grid.ny, grid.nx), dtype=bool)
    # Celda (0,0): cinco edificios de 10–30 m; la torre de 200 m no manda en el percentil y el tope la corta.
    known = (np.array([10, 20, 30, 40, 50, 60.0]), np.array([10, 20, 30, 40, 50, 60.0]), np.array([10, 15, 20, 25, 30, 200.0]))
    landuse = [(box(300, 0, 600, 100), 7.5)]
    sat = lambda cx, cy, cell: np.where(cx > 800, 0.9, 0.0)  # noqa: E731 - el este parece ciudad
    H, src = skyline.cell_heights(grid, mask, known, landuse, sat, cap=40.0)
    assert src[0, 0] == 1 and 20.0 <= H[0, 0] <= 30.0
    assert np.all(src[0, 3:6] == 2) and np.all((H[0, 3:6] >= 6.0) & (H[0, 3:6] < 10.0))
    assert np.all(src[:, 8:] == 3) and np.all(H[:, 8:] > 0)
    assert np.all(H[:, 1:3] == 0) and H.max() <= 40.0
    H2, _ = skyline.cell_heights(grid, mask, known, landuse, sat, cap=40.0)
    assert np.array_equal(H, H2)  # determinista


def test_blocks_leave_streets_and_vary_heights():
    grid = skyline.Grid((0, 0, 1000, 1000), 100.0)
    H = np.full((grid.ny, grid.nx), 24.0)
    L = skyline.block_layout(grid, H)
    per_cell = np.bincount(L["j"] * grid.nx + L["i"], minlength=grid.nx * grid.ny)
    assert per_cell.min() >= 1 and per_cell.max() <= 3
    covered = ((L["x1"] - L["x0"]) * (L["y1"] - L["y0"])).sum() / (1000.0 * 1000.0)
    assert 0.25 < covered < 0.8  # con calles y patios entre los bloques
    assert len(np.unique(L["h"])) >= 4 and np.all(L["h"] % skyline.STEP == 0)
    L2 = skyline.block_layout(grid, H)
    assert np.array_equal(L["x0"], L2["x0"]) and np.array_equal(L["h"], L2["h"])  # determinista
    low = skyline.block_layout(grid, np.full_like(H, 7.0))
    assert len(low["h"]) == grid.nx * grid.ny  # lo bajo, un bloque por celda


def test_blocks_skip_slopes_and_sit_on_ground():
    grid = skyline.Grid((0, 0, 400, 100), 100.0)
    H = np.full((1, 4), 15.0)
    hill = lambda x, y: np.where(np.asarray(x, float) > 200, 0.5 * (np.asarray(x, float) - 200), 0.0)  # noqa: E731
    m = skyline.blocks(grid, H, hill, np.zeros_like(H))
    pos = m.arrays()[0]
    assert pos[:, 0].max() <= 200.0 + 1e-6  # en la ladera no va ninguno
    assert pos[:, 2].min() < 0.0  # la base entra en el suelo: no flota


def test_walls_shaded_by_orientation_and_haze():
    grid = skyline.Grid((0, 0, 100, 100), 100.0)
    H = np.array([[30.0]])
    near = skyline.blocks(grid, H, _flat, np.zeros_like(H)).arrays()
    _, nrm, _, col, _ = near
    west = col[nrm[:, 0] < -0.5].mean(axis=0)
    north = col[nrm[:, 1] > 0.5].mean(axis=0)
    assert north.mean() > west.mean() * 1.15
    far = skyline.blocks(grid, H, _flat, np.full_like(H, 30_000.0)).arrays()[3]
    assert np.abs(far - skyline.HAZE).max() < np.abs(near[3] - skyline.HAZE).max()


def test_urban_score_from_imagery():
    rng = np.random.default_rng(1)
    city = rng.uniform(60, 200, (20, 20, 1)).repeat(3, axis=2)  # grises con mucho contraste
    park = np.zeros((20, 20, 3)) + [70, 130, 60]
    assert skyline.urban_score(city) > 0.6 and skyline.urban_score(park) < 0.05


class _Offline:
    def post_form(self, *a, **k):
        raise FetchError("sin conexión")


class _Cached:
    def __init__(self, buildings, landuse):
        self.data = {"center": buildings, "geom": landuse}

    def post_form(self, urls, data, **k):
        key = "center" if "center" in data["data"] else "geom"
        return json.dumps({"elements": self.data[key]}).encode()


def _way(proj, x, y, tags, size=20.0):
    xs = np.array([x, x + size, x + size, x, x])
    ys = np.array([y, y, y + size, y + size, y])
    lat, lon = proj.to_geo(xs, ys)
    return {"type": "way", "tags": tags, "geometry": [{"lat": a, "lon": o} for a, o in zip(lat, lon)]}


def test_build_skyline_offline_degrades_and_never_enters_strip():
    proj = Projection(-33.45, -70.6)
    strip = LineString([(0, 0), (2000, 0)]).buffer(100)
    nodes, info = backdrop.build(_Offline(), proj, strip, 0.0, reach_m=0, city_m=500, skyline_m=500)
    assert not any(n.name.startswith("Skyline") for n in nodes)  # sin red ni imagen: nada inventado
    assert any("Relieve urbano" in n for n in info["notes"])

    buildings = []
    for k in range(6):
        el = _way(proj, 400 + 15 * k, 400, {"building": "yes", "building:levels": str(6 + k)})
        el["center"] = el.pop("geometry")[0]
        buildings.append(el)
    inside = _way(proj, 500, -10, {"building": "yes", "height": "50"})
    inside["center"] = inside.pop("geometry")[0]
    buildings.append(inside)  # en la franja: no levanta nada ahí
    landuse = [_way(proj, -400, -900, {"landuse": "residential"}, size=600.0)]
    nodes, info = backdrop.build(_Cached(buildings, landuse), proj, strip, 0.0, reach_m=0, city_m=500, skyline_m=800)
    names = [n.name for n in nodes]
    assert "SkylineNear" in names and "SkylineFar" in names
    st = info["skyline"]
    assert st["SkylineNear"]["from_osm"] >= 1 and st["SkylineFar"]["from_landuse"] >= 1
    hole = strip.buffer(150)
    for n in nodes:
        if not n.name.startswith("Skyline"):
            continue
        pos, _, _, _, idx = n.primitives[0][0].arrays()
        mid = pos[idx.reshape(-1, 3)].mean(axis=1)
        from shapely import contains_xy

        assert not contains_xy(hole, mid[:, 0], mid[:, 1]).any()


def test_ring_skips_guessed_blocks_on_hills():
    strip = LineString([(0, 0), (100, 0)]).buffer(10)
    area = box(-1000, 300, 1000, 900)
    landuse = [(box(-1000, 300, 1000, 900), 7.5)]
    hill = lambda x, y: np.where(np.asarray(x) > 0, 0.4 * np.asarray(x, float), 0.0)  # noqa: E731 - cerro al este
    mesh, st = skyline.ring_mesh(area, None, 100.0, hill, strip, None, landuse)
    pos = mesh.arrays()[0]
    assert st["from_landuse"] > 0 and pos[:, 0].max() <= 100.0  # en el llano sí, en la ladera no


def test_far_towers_muted_shaded_and_hazy():
    from shapely.geometry import box as sbox

    proj = Projection(-33.45, -70.6)
    near = _way(proj, 400, 0, {"building": "yes", "height": "120"}, size=40.0)
    far = _way(proj, 20_000, 0, {"building": "yes", "height": "120"}, size=40.0)
    hole = sbox(-200, -200, 200, 200)
    m, count = backdrop.far_buildings([near], proj.to_local, lambda x, y: 0.0, hole=hole, roof=lambda x, y: np.array([0.1, 0.2, 0.1]))
    _, nrm, _, col, _ = m.arrays()
    walls = np.abs(nrm[:, 2]) < 0.5
    assert count == 1 and col.max() < 0.6  # nada de blanco puro
    assert len(np.unique(np.round(col[walls], 3), axis=0)) >= 3  # cada orientación con su tono
    assert np.allclose(col[~walls][0], [0.09, 0.18, 0.09], atol=0.03)  # techo con el color de la foto
    m2, _ = backdrop.far_buildings([far], proj.to_local, lambda x, y: 0.0, hole=hole)
    assert np.abs(m2.arrays()[3] - skyline.HAZE).max() < np.abs(col - skyline.HAZE).max()
