"""Pruebas sin red: las descargas se reemplazan por datos sintéticos."""

import io
import json
import struct

import numpy as np
import pytest
from PIL import Image
from shapely.geometry import LineString, Polygon, box

from mapgen import layers, scene
from mapgen.geo import Projection, lonlat_to_tile_frac, meters_per_pixel, zoom_for_resolution
from mapgen.gltf import Material, MeshBuilder, Node, write_glb
from mapgen.osm import Feature, parse_length, parse_osm, sea_polygons
from mapgen.terrain import HeightField

LAT, LON = -33.4372, -70.6506


def test_projection_roundtrip_and_scale():
    proj = Projection(LAT, LON)
    x, y = proj.to_local(LAT + 0.001, LON + 0.001)
    assert y == pytest.approx(111.32, abs=0.05)
    assert x == pytest.approx(111.32 * np.cos(np.radians(LAT)), abs=0.05)
    lat, lon = proj.to_geo(x, y)
    assert (lat, lon) == pytest.approx((LAT + 0.001, LON + 0.001))


def test_tile_math():
    x, y = lonlat_to_tile_frac(0.0, 0.0, 1)
    assert (x, y) == pytest.approx((1.0, 1.0))
    assert meters_per_pixel(0.0, 0) == pytest.approx(156543.03, rel=1e-4)
    assert zoom_for_resolution(LAT, 0.3, 19) == 19
    assert zoom_for_resolution(LAT, 5.0, 19) == 15


@pytest.mark.parametrize("text,expected", [("12", 12.0), ("12.5 m", 12.5), ("3,5", 3.5), ("40'", 12.192), ("", None), ("alto", None)])
def test_parse_length(text, expected):
    assert parse_length(text) == (pytest.approx(expected) if expected is not None else None)


def _node(lat, lon):
    return {"lat": lat, "lon": lon}


def _square(lat, lon, d=0.0002):
    return [_node(lat, lon), _node(lat, lon + d), _node(lat + d, lon + d), _node(lat + d, lon), _node(lat, lon)]


def fake_osm():
    outer = _square(LAT + 0.0005, LON + 0.0005, 0.0006)
    inner = _square(LAT + 0.0007, LON + 0.0007, 0.0002)
    return {
        "elements": [
            {"type": "way", "id": 1, "tags": {"building": "yes", "building:levels": "5"}, "geometry": _square(LAT, LON)},
            {"type": "way", "id": 2, "tags": {"building": "office", "height": "60"}, "geometry": _square(LAT - 0.0008, LON)},
            {"type": "way", "id": 3, "tags": {"highway": "residential", "name": "Calle Uno"},
             "geometry": [_node(LAT - 0.002, LON - 0.0003), _node(LAT + 0.002, LON - 0.0003)]},
            {"type": "way", "id": 4, "tags": {"highway": "footway"},
             "geometry": [_node(LAT - 0.0004, LON - 0.002), _node(LAT - 0.0004, LON + 0.002)]},
            {"type": "way", "id": 5, "tags": {"highway": "primary", "tunnel": "yes"},
             "geometry": [_node(LAT, LON - 0.002), _node(LAT, LON + 0.002)]},
            {"type": "relation", "id": 6, "tags": {"type": "multipolygon", "building": "apartments"},
             "members": [{"type": "way", "role": "outer", "geometry": outer}, {"type": "way", "role": "inner", "geometry": inner}]},
            {"type": "node", "id": 7, "lat": LAT + 0.0003, "lon": LON - 0.0006, "tags": {"natural": "tree"}},
            {"type": "way", "id": 8, "tags": {"leisure": "park"}, "geometry": _square(LAT - 0.0016, LON + 0.0006, 0.0006)},
            {"type": "way", "id": 9, "tags": {"natural": "water"}, "geometry": _square(LAT + 0.0012, LON - 0.0014, 0.0004)},
            {"type": "way", "id": 10, "tags": {"amenity": "bench"}, "geometry": _square(LAT, LON)},
        ]
    }


def test_parse_osm_kinds_and_multipolygon():
    feats = parse_osm(fake_osm(), Projection(LAT, LON))
    kinds = sorted(f.kind for f in feats)
    assert kinds == ["building", "building", "building", "park", "road", "road", "road", "tree", "water"]
    courtyard = next(f for f in feats if f.osm_id == 6)
    assert len(courtyard.geom.interiors) == 1
    assert courtyard.geom.area == pytest.approx(66.8 * 55.7 - 22.3 * 18.6, rel=0.02)


def test_sea_is_on_the_right_of_the_coastline():
    area = box(-100, -100, 100, 100)
    # Costa de sur a norte: la tierra queda a la izquierda (oeste) y el mar al este.
    coast = [Feature("coastline", LineString([(20, -150), (20, 150)]))]
    sea = sea_polygons(coast, area)
    assert len(sea) == 1 and sea[0].bounds == pytest.approx((20, -100, 100, 100))
    assert sea_polygons([], area) == []


def test_triangulate_keeps_area_and_holes():
    poly = Polygon([(0, 0), (10, 0), (10, 10), (0, 10)], [[(4, 4), (6, 4), (6, 6), (4, 6)]])
    verts, idx = layers.triangulate(poly)
    tri = verts[idx.reshape(-1, 3)]
    cross = (tri[:, 1, 0] - tri[:, 0, 0]) * (tri[:, 2, 1] - tri[:, 0, 1]) - (tri[:, 1, 1] - tri[:, 0, 1]) * (tri[:, 2, 0] - tri[:, 0, 0])
    assert (cross > 0).all()  # antihorario: la cara mira hacia arriba
    assert cross.sum() / 2 == pytest.approx(96.0)


@pytest.mark.parametrize("size", [100.0, 97.3, 1000.0])
def test_split_by_grid_covers_everything(size):
    geom = box(0, 0, size, size).buffer(-1.0)
    pieces = layers.split_by_grid(geom, (0, 0, size, size), 8.0)
    assert sum(p.area for p in pieces) == pytest.approx(geom.area)
    assert max(max(p.bounds[2] - p.bounds[0], p.bounds[3] - p.bounds[1]) for p in pieces) <= 8.01


def test_heightfield_matches_terrain_triangles():
    rng = np.random.default_rng(0)
    hf = HeightField(0.0, 0.0, 2.0, 2.0, rng.uniform(0, 5, (6, 6)))
    assert hf.sample(4.0, 6.0) == pytest.approx(hf.heights[3, 2])
    # En la diagonal de la celda vale el promedio de sus dos extremos.
    assert hf.sample(1.0, 1.0) == pytest.approx((hf.heights[0, 0] + hf.heights[1, 1]) / 2)
    assert hf.sample(-50.0, 999.0) == pytest.approx(hf.heights[5, 0])


def test_building_heights():
    assert layers.building_heights({"height": "25"}, 1, 100)[0] == 25.0
    assert layers.building_heights({"building:levels": "4"}, 1, 100)[0] == pytest.approx(13.4)
    height, base = layers.building_heights({"building:part": "yes", "height": "30", "min_height": "20"}, 1, 100)
    assert (height, base) == (30.0, 20.0)
    guess = layers.building_heights({"building": "yes"}, 42, 100)[0]
    assert 2.5 <= guess <= 10 and guess == layers.building_heights({"building": "yes"}, 42, 100)[0]


def test_walls_face_outwards_with_whole_windows():
    mesh = MeshBuilder()
    layers.add_walls(mesh, box(0, 0, 13.6, 6.8), 0.0, 9.6, 0.0, np.ones(3, np.float32), 5, "residential")
    pos, nrm, uv, _, idx = mesh.arrays()
    assert len(idx) == 4 * 6
    centre = np.array([6.8, 3.4, 0.0])
    assert (((pos - centre) * nrm).sum(axis=1) > 0).all()
    tri = pos[idx.reshape(-1, 3)]
    face = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    assert ((face * nrm[idx.reshape(-1, 3)[:, 0]]).sum(axis=1) > 0).all()
    # 13,6 m = 4 ventanas y 6,8 m = 2: el ancho en UV de cada muro es un número entero de módulos.
    widths = sorted(round(float(np.ptp(uv[k : k + 4, 0]) * 4), 3) for k in range(0, 16, 4))
    assert widths == [2.0, 2.0, 4.0, 4.0]


def test_road_width_rules():
    assert layers.road_width({"highway": "residential"}) == ("road", 6.5)
    assert layers.road_width({"highway": "primary", "lanes": "4"}) == ("road", pytest.approx(13.8))
    assert layers.road_width({"highway": "footway"}) == ("path", 2.0)
    assert layers.road_width({"highway": "primary", "tunnel": "yes"}) is None
    assert layers.road_width({"highway": "proposed"}) is None


def read_glb(path):
    data = open(path, "rb").read()
    magic, version, total = struct.unpack("<4sII", data[:12])
    assert magic == b"glTF" and version == 2 and total == len(data)
    json_len = struct.unpack("<I", data[12:16])[0]
    return json.loads(data[20 : 20 + json_len])


def test_write_glb_axes(tmp_path):
    mesh = MeshBuilder()
    mesh.add([[0, 0, 0], [10, 0, 0], [0, 20, 5]], layers.UP, [0, 1, 2])
    path = tmp_path / "t.glb"
    write_glb(str(path), [Node("Tri", [(mesh, 0)])], [Material("M")])
    doc = read_glb(path)
    pos = doc["accessors"][doc["meshes"][0]["primitives"][0]["attributes"]["POSITION"]]
    # este -> X, arriba -> Y, norte -> -Z
    assert pos["min"] == [0.0, 0.0, -20.0] and pos["max"] == [10.0, 5.0, 0.0]
    assert doc["nodes"][0]["name"] == "Tri"


class FakeFetcher:
    """Elevación en pendiente, imagen verde lisa y el OSM de prueba."""

    def __init__(self, *args, **kwargs):
        pass

    def _tile(self, url):
        out = io.BytesIO()
        if "terrarium" in url:
            ramp = np.zeros((256, 256, 3), np.uint8)
            ramp[..., 0] = 130  # 130*256 - 32768 = 512 m
            ramp[..., 1] = np.arange(256, dtype=np.uint8)[None, :] // 8
            Image.fromarray(ramp).save(out, format="PNG")
        else:
            Image.new("RGB", (256, 256), (60, 120, 70)).save(out, format="JPEG")
        return out.getvalue()

    def get(self, url, **kwargs):
        return self._tile(url)

    def get_many(self, urls, **kwargs):
        return [self._tile(u) for u in urls]

    def post_form(self, urls, data, **kwargs):
        return json.dumps(fake_osm()).encode()


def test_generate_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setattr(scene, "Fetcher", FakeFetcher)
    out = tmp_path / "map.glb"
    seen = []
    summary = scene.generate(scene.Options(lat=LAT, lon=LON, radius=200, output=str(out), resolution=2.0, chunk_size=200), lambda f, m: seen.append(f))
    assert seen == sorted(seen) and seen[-1] == 1.0
    assert summary["stats"]["buildings"] == 3 and summary["stats"]["trees"] >= 1
    doc = read_glb(out)
    names = [n["name"] for n in doc["nodes"]]
    assert names[:4] == ["Terrain_0_0-col", "Terrain_1_0-col", "Terrain_0_1-col", "Terrain_1_1-col"]
    assert {"Roads", "Paths", "Water", "Trees"} <= set(names)
    assert any(n.startswith("Buildings_") for n in names)
    assert len(doc["images"]) == 4 + 6  # 4 baldosas + fachadas, techo, asfalto y vereda
    meta = json.loads(out.with_suffix(".json").read_text(encoding="utf-8"))
    road = next(r for r in meta["roads"] if r["name"] == "Calle Uno")
    assert road["kind"] == "road" and len(road["points"]) > 2
    assert all(r["id"] != 5 for r in meta["roads"])  # el túnel no se dibuja
    assert meta["origin"]["elevation_m"] == pytest.approx(512, abs=40)
    # El punto elegido queda en el origen: el terreno pasa por y = 0.
    assert meta["terrain"]["min_y"] <= 0 <= meta["terrain"]["max_y"]


def test_generate_rejects_bad_input(tmp_path):
    with pytest.raises(ValueError):
        scene.generate(scene.Options(lat=95.0, lon=0.0, output=str(tmp_path / "x.glb")))
    with pytest.raises(ValueError):
        scene.generate(scene.Options(lat=0.0, lon=0.0, radius=50000, output=str(tmp_path / "x.glb")))
