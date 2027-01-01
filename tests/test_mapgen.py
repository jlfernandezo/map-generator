"""Pruebas sin red: las descargas se reemplazan por datos sintéticos."""

import gzip
import io
import json
import struct
import zipfile

import numpy as np
import pytest
from PIL import Image
from shapely.geometry import LineString, Point, Polygon, box

import shapely

from mapgen import barriers, bridges, catalog, footprints, ground, landmarks, layers, photos, props, scene, streets, textures
from mapgen.geo import Projection, lonlat_to_tile_frac, meters_per_pixel, zoom_for_resolution
from mapgen.gltf import Material, MeshBuilder, Node, load_glb, write_glb
from mapgen.osm import Feature, country_of, ground_class, parse_length, parse_osm, sea_polygons
from mapgen.rules import load_rules
from mapgen.terrain import HeightField, flatten_false_relief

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
            {"type": "node", "id": 11, "lat": LAT + 0.001, "lon": LON - 0.0003, "tags": {"highway": "crossing"}},
            {"type": "node", "id": 12, "lat": LAT - 0.001, "lon": LON - 0.0003, "tags": {"highway": "traffic_signals"}},
            {"type": "node", "id": 13, "lat": LAT - 0.0012, "lon": LON + 0.001, "tags": {"amenity": "bench"}},
        ]
    }


def test_parse_osm_kinds_and_multipolygon():
    feats = parse_osm(fake_osm(), Projection(LAT, LON))
    kinds = sorted(f.kind for f in feats)
    assert kinds == ["bench", "building", "building", "building", "crossing", "park", "road", "road", "road",
                     "traffic_signals", "tree", "water"]  # fmt: skip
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


def _bump(gx, gy, cx, cy, width, height):
    return height * np.exp(-((gx - cx) ** 2 + (gy - cy) ** 2) / (2 * (width / 4) ** 2))


def test_flatten_removes_false_bumps_and_keeps_real_relief():
    cell = 4.0
    gx, gy = np.meshgrid(np.arange(200) * cell, np.arange(200) * cell)  # 800 x 800 m
    slope = gx * 0.08  # ladera real y sostenida de 8 %
    false_bump = _bump(gx, gy, 200, 200, 80, 6.0)  # lomo de 6 m en 80 m: ruido de edificios
    false_dip = -_bump(gx, gy, 600, 200, 80, 5.0)
    hill = _bump(gx, gy, 400, 600, 160, 40.0)  # cerro de 40 m: demasiado empinado para ser ruido
    out = flatten_false_relief(slope + false_bump + false_dip + hill, cell, 200.0, 5.0)
    at = lambda x, y: (int(y / cell), int(x / cell))
    assert abs(out[at(200, 200)] - slope[at(200, 200)]) < 1.0  # el lomo desaparece
    assert abs(out[at(600, 200)] - slope[at(600, 200)]) < 1.0  # el hoyo también
    assert out[at(400, 600)] - slope[at(400, 600)] > 36.0  # el cerro queda
    # Lejos de todo, la ladera queda como estaba.
    assert out[at(700, 700)] == pytest.approx(slope[at(700, 700)], abs=0.5)
    assert np.polyfit(gx[150], out[150], 1)[0] == pytest.approx(0.08, abs=0.01)


def test_flatten_uses_building_heights_and_can_be_disabled():
    cell = 4.0
    gx, gy = np.meshgrid(np.arange(150) * cell, np.arange(150) * cell)
    tower_bump = _bump(gx, gy, 300, 300, 100, 20.0)  # bulto de 20 m: supera la regla de pendiente
    assert flatten_false_relief(tower_bump, cell, 200.0, 5.0)[75, 75] > 15.0  # sin edificios, se cree real
    towers = np.where((abs(gx - 300) < 40) & (abs(gy - 300) < 40), 60.0, 0.0)
    assert flatten_false_relief(tower_bump, cell, 200.0, 5.0, building_heights=towers)[75, 75] < 2.0
    assert flatten_false_relief(tower_bump, cell, 0.0, 5.0) is tower_bump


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


def way(tags, coords=((0, 0), (100, 0))):
    return streets.classify_way(Feature("road", LineString(coords), tags, 1), load_rules())


def test_street_rules_follow_tags_then_defaults():
    plain = way({"highway": "residential"})
    assert (plain.kind, plain.width, plain.lanes, plain.sidewalk_left, plain.sidewalk_right) == ("road", 6.5, 2, 1.8, 1.8)
    wide = way({"highway": "primary", "lanes": "4"})
    assert wide.width == pytest.approx(13.8) and wide.lanes == 4
    assert way({"highway": "residential", "sidewalk": "no"}).sidewalk_left == 0.0
    one_side = way({"highway": "residential", "sidewalk": "right"})
    assert (one_side.sidewalk_left, one_side.sidewalk_right) == (0.0, 1.8)
    assert way({"highway": "secondary", "oneway": "yes"}).oneway
    assert way({"highway": "footway"}).kind == "path"
    assert way({"highway": "footway", "footway": "sidewalk"}) is None  # la vereda sale de la regla
    assert way({"highway": "primary", "tunnel": "yes"}) is None
    assert way({"highway": "proposed"}) is None


def test_rules_file_overrides_and_rejects_typos(tmp_path):
    path = tmp_path / "rules.json"
    path.write_text(json.dumps({"roads": {"residential": {"sidewalk": 3.0}}, "markings": {"dash": 2.0}}))
    rules = load_rules(str(path))
    assert rules["roads"]["residential"]["sidewalk"] == 3.0 and rules["roads"]["residential"]["width"] == 6.5
    assert rules["markings"]["dash"] == 2.0 and rules["markings"]["gap"] == 5.0
    path.write_text(json.dumps({"markings": {"dashh": 2.0}}))
    with pytest.raises(ValueError):
        load_rules(str(path))


def test_junctions_and_dashes():
    rules = load_rules()
    a = streets.classify_way(Feature("road", LineString([(0, 0), (50, 0), (100, 0)]), {"highway": "secondary"}, 1), rules)
    b = streets.classify_way(Feature("road", LineString([(50, 0), (50, 80)]), {"highway": "residential"}, 2), rules)
    c = streets.classify_way(Feature("road", LineString([(100, 0), (150, 0)]), {"highway": "secondary"}, 3), rules)
    # (50, 0) es un cruce; (100, 0) solo une dos tramos de la misma calle.
    assert streets.junction_points([a, b, c]) == {(50.0, 0.0): 9.0}
    dashes = streets.stripe_pieces(LineString([(0, 0), (40, 0)]), 3.0, 5.0, 0.12)
    assert len(dashes) == 5 and dashes[0].area == pytest.approx(3.0 * 0.12)
    solid = streets.stripe_pieces(LineString([(0, 0), (40, 0)]), 3.0, 0.0, 0.12)
    assert sum(p.area for p in solid) == pytest.approx(40 * 0.12)


def test_streets_build_sidewalks_markings_and_furniture():
    feats = [
        Feature("road", LineString([(-90, 0), (90, 0)]), {"highway": "secondary", "name": "Av. Uno"}, 1),
        Feature("road", LineString([(0, -90), (0, 0)]), {"highway": "residential"}, 2),
        Feature("road", LineString([(0, 0), (0, 90)]), {"highway": "residential"}, 3),
        Feature("crossing", Point(40, 0), {"highway": "crossing"}, 4),
        Feature("traffic_signals", Point(-40, 0), {"highway": "traffic_signals"}, 5),
        Feature("bench", Point(30, 30), {"amenity": "bench"}, 6),
    ]
    area = box(-100, -100, 100, 100)
    hf = HeightField(-100, -100, 4.0, 4.0, np.zeros((51, 51)))
    building = box(10, 6, 40, 30)
    out = streets.build_streets(feats, hf, area, load_rules(), [building], Polygon(), 8.0)
    assert out.count == 3
    assert not out.sidewalks.intersects(building.buffer(-0.1)) and not out.sidewalks.intersects(out.carriage.buffer(-0.1))
    # Vereda de 2,5 m a cada lado de 180 m de avenida, más las de la calle lateral.
    assert 900 < out.sidewalks.area < 1700
    assert out.ground_offset([50.0], [5.5])[0] == pytest.approx(0.2)  # sobre la vereda
    assert out.ground_offset([50.0], [0.0])[0] == 0.0  # sobre la calzada
    assert all(not mesh.empty for name, mesh in out.meshes.items() if name not in ("Paths", "RoadsUnpaved", "Bridges", "RampEmbankments", "ColouredLanes", "Medians", "PlazaBands"))
    assert len(out.props["traffic_lights"]) == 2 and len(out.props["benches"]) == 1
    assert len(out.props["lamps"]) >= 6
    for x, y, *_ in out.props["lamps"] + out.props["traffic_lights"]:
        assert not out.carriage.contains(Point(x, y))
    road = next(r for r in out.lines if r["name"] == "Av. Uno")
    assert (road["lanes"], road["sidewalk_left"]) == (2, 2.5)


def test_tree_species_from_tags():
    assert props.species_for({"species": "Phoenix canariensis"}, 0.1) == "palm"
    assert props.species_for({"leaf_type": "needleleaved"}, 0.1) == "conifer"
    assert props.species_for({"genus": "Platanus"}, 0.99) == "broadleaf"
    assert [props.species_for({}, v) for v in (0.1, 0.9, 0.99)] == ["broadleaf", "conifer", "palm"]
    for build, height, _ in props.TREE_SPECIES.values():
        model = build(1)
        top = max(mesh.arrays()[0][:, 2].max() for mesh in model.values())
        assert top == pytest.approx(height, rel=0.25)


def panorama(colour_east, colour_west):
    """Panorámica de 360° mirando al norte: el este queda a la derecha del centro."""
    img = np.full((180, 360, 3), (140, 180, 235), np.uint8)  # cielo
    img[:, 225:315] = colour_east  # rumbo 45°..135°
    img[:, 45:135] = colour_west  # rumbo 225°..315°
    return img


def test_photo_colours_pick_the_right_building():
    east, west = box(10, -20, 30, 20), box(-30, -20, -10, 20)
    polys, heights = [east, west], [20.0, 20.0]
    photo = photos.Photo("test", "1", 0.0, 0.0, 0.0, 360.0, "")
    import shapely as shp

    found = photos.sample_photo(photo, panorama((200, 60, 50), (240, 230, 200)), polys, heights, shp.STRtree(polys))
    colours = photos.facade_colours({k: [v] for k, v in found.items()})
    assert (colours[0]["colour"] ** (1 / 2.2) * 255).round() == pytest.approx([200, 60, 50], abs=1)
    assert (colours[1]["colour"] ** (1 / 2.2) * 255).round() == pytest.approx([240, 230, 200], abs=1)
    # Cámara dentro de un edificio: posición poco fiable, no se usa.
    inside = photos.Photo("test", "2", 20.0, 0.0, 0.0, 360.0, "")
    assert photos.sample_photo(inside, panorama((1, 1, 1), (2, 2, 2)), polys, heights, shp.STRtree(polys)) == {}


def test_photo_colours_ignore_sky_and_plants():
    sky = np.tile(np.array([[140, 180, 235]], np.uint8), (60, 1))
    plants = np.tile(np.array([[40, 120, 30]], np.uint8), (60, 1))
    assert photos.facade_colours({0: [sky, plants]}) == {}
    wall = np.tile(np.array([[210, 190, 160]], np.uint8), (40, 1))
    result = photos.facade_colours({0: [sky, plants, wall]})
    assert (result[0]["colour"] ** (1 / 2.2) * 255).round() == pytest.approx([210, 190, 160], abs=1)


def test_thin_prefers_panoramas_and_respects_limit():
    flat = photos.Photo("t", "a", 1.0, 1.0, 0.0, 70.0, "")
    pano = photos.Photo("t", "b", 2.0, 2.0, 0.0, 360.0, "")
    assert photos.thin([flat, pano]) == [pano]
    many = [photos.Photo("t", str(i), i * 20.0, 0.0, 0.0, 70.0, "") for i in range(50)]
    assert len(photos.thin(many, limit=10)) == 10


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


def test_instancing_and_baking(tmp_path):
    mesh = MeshBuilder()
    mesh.add([[0, 0, 0], [1, 0, 0], [0, 0, 2]], layers.UP, [0, 1, 2])
    copies = np.array([[10, 0, 0, 0, 1, 1], [0, 10, 5, np.pi / 2, 2, 3]], dtype=float)
    node = Node("Trees", [(mesh, 0)], copies)
    write_glb(str(tmp_path / "i.glb"), [node], [Material("M")])
    doc = read_glb(tmp_path / "i.glb")
    assert doc["extensionsUsed"] == ["EXT_mesh_gpu_instancing"]
    attrs = doc["nodes"][0]["extensions"]["EXT_mesh_gpu_instancing"]["attributes"]
    assert all(doc["accessors"][attrs[k]]["count"] == 2 for k in ("TRANSLATION", "ROTATION", "SCALE"))
    # Sin instanciado, las copias quedan fundidas: giro de 90° y escala aplicados.
    write_glb(str(tmp_path / "b.glb"), [node], [Material("M")], instancing=False)
    baked = read_glb(tmp_path / "b.glb")
    assert "extensionsUsed" not in baked
    pos = baked["accessors"][baked["meshes"][0]["primitives"][0]["attributes"]["POSITION"]]
    assert pos["count"] == 6 and pos["max"] == pytest.approx([11.0, 11.0, 0.0], abs=1e-5)
    assert pos["min"] == pytest.approx([0.0, 0.0, -12.0], abs=1e-5)


def test_load_glb_roundtrip(tmp_path):
    mesh = MeshBuilder()
    mesh.add([[0, 0, 0], [1, 0, 0], [0, 2, 3]], layers.UP, [0, 1, 2], [[0, 0], [1, 0], [0, 1]], [0.2, 0.4, 0.6])
    path = tmp_path / "model.glb"
    write_glb(str(path), [Node("M", [(mesh, 0)])], [Material("Paint", color=(0.5, 0.25, 1.0, 1.0), roughness=0.4)])
    (loaded, mat), = load_glb(str(path))
    pos, nrm, uv, col, idx = loaded.arrays()
    assert pos == pytest.approx(np.array([[0, 0, 0], [1, 0, 0], [0, 2, 3]], dtype=float))
    assert nrm[0] == pytest.approx([0, 0, 1]) and uv[2] == pytest.approx([0, 1]) and col[0] == pytest.approx([0.2, 0.4, 0.6])
    assert (mat.name, mat.color[:3], mat.roughness) == ("Paint", (0.5, 0.25, 1.0), 0.4)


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
        if "panoramax" in url:
            return json.dumps({"features": []}).encode()
        return self._tile(url)

    def get_many(self, urls, **kwargs):
        return [self._tile(u) for u in urls]

    def post_form(self, urls, data, **kwargs):
        return json.dumps(fake_osm()).encode()


def test_generate_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setattr(scene, "Fetcher", FakeFetcher)
    out = tmp_path / "map.glb"
    seen = []
    summary = scene.generate(scene.Options(lat=LAT, lon=LON, radius=200, output=str(out), resolution=2.0, chunk_size=200, rules={"context": "urban"}), lambda f, m: seen.append(f))
    assert seen == sorted(seen) and seen[-1] == 1.0
    assert summary["stats"]["buildings"] == 3 and summary["stats"]["trees"] >= 1
    doc = read_glb(out)
    names = [n["name"] for n in doc["nodes"]]
    # Cada baldosa de terreno puede llevar detrás sus parches de suelo (``Ground_*``, ver ``mapgen.soil``).
    assert [n for n in names if not n.startswith("Ground_")][:4] == ["Terrain_0_0-col", "Terrain_1_0-col", "Terrain_0_1-col", "Terrain_1_1-col"]
    assert {"Roads-col", "Sidewalks-col", "Markings", "Water", "TrafficLights", "Benches"} <= set(names)
    assert any(name.startswith("Lamps_") for name in names)  # un nodo por estilo de farol (ver ``mapgen.luminaires``)
    assert any(n.startswith("Buildings_") for n in names) and any(n.startswith("Trees_") for n in names)
    assert "EXT_mesh_gpu_instancing" not in doc.get("extensionsUsed", [])  # Godot no la lee sin complemento
    assert summary["stats"]["furniture"] >= 3 and summary["stats"]["photos"] == 0
    meta = json.loads(out.with_suffix(".json").read_text(encoding="utf-8"))
    road = next(r for r in meta["roads"] if r["name"] == "Calle Uno")
    assert road["kind"] == "road" and len(road["points"]) > 2 and road["sidewalk_left"] == 1.8
    assert set(meta["furniture"]) >= {"lamps", "traffic_lights", "benches"} and len(meta["trees"][0]) == 5
    assert all(r["id"] != 5 for r in meta["roads"])  # el túnel no se dibuja
    assert meta["origin"]["elevation_m"] == pytest.approx(512, abs=40)
    # El punto elegido queda en el origen: el terreno pasa por y = 0.
    assert meta["terrain"]["min_y"] <= 0 <= meta["terrain"]["max_y"]


def test_generate_rejects_bad_input(tmp_path):
    with pytest.raises(ValueError):
        scene.generate(scene.Options(lat=95.0, lon=0.0, output=str(tmp_path / "x.glb")))
    with pytest.raises(ValueError):
        scene.generate(scene.Options(lat=0.0, lon=0.0, radius=50000, output=str(tmp_path / "x.glb")))


# ---- edificios emblemáticos y techos


def test_landmark_category_from_tags():
    assert landmarks.category({"building": "yes", "amenity": "place_of_worship"}) == "worship"
    assert landmarks.category({"building": "hospital"}) == "hospital"
    assert landmarks.category({"building": "yes", "shop": "mall"}) == "mall"
    assert landmarks.category({"aeroway": "terminal", "building": "yes"}) == "airport"
    assert landmarks.category({"landuse": "harbour"}) == "port"
    assert landmarks.category({"building": "apartments"}) is None


def test_same_name_needs_most_of_the_shorter_name():
    assert landmarks.same_name("Catedral Metropolitana de Santiago", "Catedral Metropolitana")
    assert landmarks.same_name("Parroquia El Sagrario", "parroquia del sagrario")
    assert not landmarks.same_name("Hotel Plaza", "Hotel Central")
    assert not landmarks.same_name("", "Catedral")


def test_reference_photo_needs_sky():
    image = np.zeros((300, 300, 3), np.uint8)
    image[:100] = (120, 170, 235)
    image[100:] = (200, 180, 150)
    colour = landmarks.colour_from_reference(image)
    assert colour is not None and colour[0] > colour[1] > colour[2]
    image[:100] = (40, 40, 40)  # interior o foto nocturna: no se usa
    assert landmarks.colour_from_reference(image) is None


def test_roof_shape_rule_and_profile():
    defaults = load_rules()["buildings"]["default_roofs"]
    plan = shapely.box(0, 0, 20, 10)
    assert layers.roof_shape({"building": "church"}, defaults, plan, 12) == "gabled"
    assert layers.roof_shape({"building": "church", "roof:shape": "flat"}, defaults, plan, 12) == "flat"
    assert layers.roof_shape({"building": "church"}, defaults, plan, 80) == "flat"
    assert layers.roof_shape({"building": "office"}, defaults, plan, 12) == "flat"
    rise, profile = layers.roof_profile(plan, "gabled", {}, 12)
    ridge, eave = profile(np.array([[10.0, 5.0], [10.0, 0.0]]))
    assert rise > 1 and ridge == pytest.approx(rise) and eave == pytest.approx(0, abs=1e-6)
    rise, _ = layers.roof_profile(plan, "gabled", {"roof:height": "4"}, 12)
    assert rise == 4


class LandmarkFetcher(FakeFetcher):
    """Agrega una iglesia con ficha en Wikidata y su foto de referencia."""

    def get(self, url, **kwargs):
        if "wikidata.org" in url:
            row = {"i": {"value": "http://www.wikidata.org/entity/Q42"}, "img": {"value": "http://commons.wikimedia.org/wiki/Special:FilePath/Iglesia.jpg"},
                   "h": {"value": "21"}, "matLabel": {"value": "brick"}}  # fmt: skip
            return json.dumps({"results": {"bindings": [row]}}).encode()
        return super().get(url, **kwargs)

    def get_many(self, urls, **kwargs):
        out = []
        for url in urls:
            if "Special:FilePath" in url:
                photo = np.zeros((300, 300, 3), np.uint8)
                photo[:100] = (120, 170, 235)
                photo[100:] = (200, 120, 90)
                blob = io.BytesIO()
                Image.fromarray(photo).save(blob, format="JPEG")
                out.append(blob.getvalue())
            else:
                out.append(self._tile(url))
        return out

    def post_form(self, urls, data, **kwargs):
        osm = fake_osm()
        osm["elements"].append({"type": "way", "id": 50, "geometry": _square(LAT + 0.0012, LON + 0.0012, 0.0002),
                                "tags": {"building": "church", "name": "Iglesia de Prueba", "wikidata": "Q42"}})  # fmt: skip
        return json.dumps(osm).encode()


def test_generate_recognises_landmarks(tmp_path, monkeypatch):
    monkeypatch.setattr(scene, "Fetcher", LandmarkFetcher)
    out = tmp_path / "map.glb"
    meta = scene.generate(scene.Options(lat=LAT, lon=LON, radius=250, output=str(out), cache_dir=str(tmp_path), photos=False, save_references=True))
    assert meta["stats"]["landmarks"] == 1 and meta["stats"]["landmarks_with_reference_colour"] == 1
    mark = json.loads(out.with_suffix(".json").read_text())["landmarks"][0]
    assert mark["name"] == "Iglesia de Prueba" and mark["wikidata"] == "Q42"
    assert mark["height"] == pytest.approx(21) and mark["style"] == "brick" and mark["colour_source"] == "foto de referencia"
    assert (tmp_path / "map_referencias" / "Iglesia de Prueba.jpg").exists()


def test_generate_without_landmarks_or_wikidata(tmp_path, monkeypatch):
    monkeypatch.setattr(scene, "Fetcher", FakeFetcher)  # Wikidata devuelve basura: no debe romper nada
    meta = scene.generate(scene.Options(lat=LAT, lon=LON, radius=250, output=str(tmp_path / "a.glb"), cache_dir=str(tmp_path), photos=False))
    assert meta["stats"]["landmarks"] == 0
    meta = scene.generate(scene.Options(lat=LAT, lon=LON, radius=250, output=str(tmp_path / "b.glb"), cache_dir=str(tmp_path), photos=False, landmarks=False))
    assert meta["stats"]["landmarks"] == 0 and json.loads((tmp_path / "b.json").read_text())["landmarks"] == []


# ---- suelo de catálogo y funcionamiento en cualquier país


def test_ground_class_from_osm_tags():
    assert ground_class({"leisure": "park"}) == "grass"
    assert ground_class({"leisure": "park", "surface": "paving_stones"}) == "paved"
    assert ground_class({"natural": "beach"}) == "sand"
    assert ground_class({"highway": "pedestrian", "area": "yes"}) == "paved"
    assert ground_class({"landuse": "farmland"}) == "farmland"
    assert ground_class({"building": "yes"}) is None


def test_satellite_is_read_not_pasted():
    photo = np.zeros((64, 64, 3), np.uint8)
    photo[:, :32] = (70, 120, 50)  # pasto
    photo[:, 32:] = (150, 150, 150)  # gris
    photo[10:14, 10:14] = (10, 10, 10)  # sombra: no opina
    seen = ground.classify_satellite(photo, urban=True)
    assert seen[32, 8] == ground.INDEX["grass"] and seen[32, 56] == ground.INDEX["paved"]
    assert ground.classify_satellite(photo, urban=False)[32, 56] == ground.INDEX["rock"]
    desert = np.full((32, 32, 3), (205, 165, 115), np.uint8)
    assert ground.classify_satellite(desert, urban=False)[16, 16] == ground.INDEX["sand"]
    assert ground.classify_satellite(desert, urban=True)[16, 16] != ground.INDEX["sand"]
    classes, opined, hidden, trees, forced = ground.class_map(photo, 0, 0, 64, 64, [(shapely.box(40, 40, 60, 60), "sand")], [shapely.box(0, 0, 8, 8)], [], True, ground.INDEX["paved"])
    assert classes[12, 12] == ground.INDEX["grass"]  # la sombra se rellena con lo que la rodea
    assert classes[10, 50] == ground.INDEX["sand"]  # el área de OSM manda (y = 54, arriba es el norte)
    assert hidden[60, 4] and not hidden[10, 50]
    image = np.asarray(ground.paint(classes, 128, (0, 0), {}))
    assert image.shape == (128, 128, 3)
    # Lo pintado es la textura de catálogo, no la foto: en el pasto no queda rastro de la sombra.
    patch = image[20:28, 20:28].reshape(-1, 3).mean(axis=0)
    assert patch[1] > patch[0] and patch[1] > 90


def test_ground_tiles_repeat_and_local_tone():
    for name in textures.GROUND_CLASSES:
        tile = textures.ground_tile(name)
        assert tile.shape == (512, 512, 3) and 0 <= tile.min() and tile.max() <= 255
    dry = np.full((500, 3), (150, 140, 70), np.float32)
    shift = ground.local_tones({ground.INDEX["grass"]: [dry], ground.INDEX["paved"]: [dry]})
    assert set(shift) == {ground.INDEX["grass"]} and shift[ground.INDEX["grass"]][0] > 0  # pasto más amarillo; el pavimento no cambia


def test_roof_from_catalog():
    assert ground.roof_kind({"roof:material": "roof_tiles"}, None, False) == "tiles"
    assert ground.roof_kind({}, np.array([170.0, 90.0, 70.0]), False) == "tiles"
    assert ground.roof_kind({}, np.array([120.0, 120.0, 120.0]), False) == "flat"
    assert ground.roof_kind({}, np.array([200.0, 200.0, 205.0]), True) == "metal"
    tint = ground.roof_tint(np.array([20.0, 20.0, 20.0]), "flat")
    assert tint.shape == (3,) and 0.04 <= tint.min() and tint.max() <= 1.0


def test_country_sets_driving_side(tmp_path, monkeypatch):
    assert country_of({"elements": [{"type": "area", "id": 1, "tags": {"ISO3166-1": "GB"}}]}) == "GB"
    assert country_of(fake_osm()) == ""

    class British(FakeFetcher):
        def post_form(self, urls, data, **kwargs):
            osm = fake_osm()
            osm["elements"].insert(0, {"type": "area", "id": 3600062149, "tags": {"ISO3166-1": "GB", "name": "United Kingdom"}})
            return json.dumps(osm).encode()

    monkeypatch.setattr(scene, "Fetcher", British)
    meta = scene.generate(scene.Options(lat=LAT, lon=LON, radius=250, output=str(tmp_path / "gb.glb"), cache_dir=str(tmp_path), photos=False))
    assert meta["country"] == "GB" and meta["driving_side"] == "left"
    monkeypatch.setattr(scene, "Fetcher", FakeFetcher)
    meta = scene.generate(scene.Options(lat=LAT, lon=LON, radius=250, output=str(tmp_path / "x.glb"), cache_dir=str(tmp_path), photos=False))
    assert meta["driving_side"] == "right" and meta["ground"]["mode"] == "tiled" and meta["ground"]["surfaces"]


def test_satellite_mode_still_available(tmp_path, monkeypatch):
    monkeypatch.setattr(scene, "Fetcher", FakeFetcher)
    out = tmp_path / "sat.glb"
    meta = scene.generate(scene.Options(lat=LAT, lon=LON, radius=250, output=str(out), cache_dir=str(tmp_path), photos=False, ground="satellite"))
    assert meta["ground"]["mode"] == "satellite"
    raw = out.read_bytes()
    doc = json.loads(raw[20 : 20 + struct.unpack("<I", raw[12:16])[0]])
    assert any(m["name"].startswith("Satellite_") for m in doc["materials"])
    meta = scene.generate(scene.Options(lat=LAT, lon=LON, radius=250, output=str(out), cache_dir=str(tmp_path), photos=False))
    raw = out.read_bytes()
    doc = json.loads(raw[20 : 20 + struct.unpack("<I", raw[12:16])[0]])
    names = {m["name"] for m in doc["materials"]}
    assert any(n.startswith("Ground_") for n in names) and not any(n.startswith("Satellite_") for n in names)
    assert any(n.startswith("Roof_") for n in names)


def test_names_match_in_any_script():
    assert landmarks.same_name("東京駅", "東京駅")
    assert landmarks.same_name("Église Saint-Sulpice", "Saint-Sulpice")
    assert landmarks.same_name("Собор Василия Блаженного", "собор василия блаженного")
    assert not landmarks.same_name("東京駅", "新宿駅")


# ---- zonas con pocos datos en OSM: árboles y caminos leídos de la imagen, edificios de catálogo


def test_canopy_is_dark_and_rough_pasture_is_smooth():
    rng = np.random.default_rng(3)
    photo = np.zeros((80, 160, 3), np.uint8)
    forest = np.clip(np.array([50, 78, 44]) + rng.normal(0, 26, (80, 80, 1)), 0, 255)
    photo[:, :80] = forest
    photo[:, 80:] = np.clip(np.array([106, 122, 80]) + rng.normal(0, 3, (80, 80, 1)), 0, 255)
    trees = ground.canopy(photo)
    assert trees[:, 10:70].mean() > 0.8 and trees[:, 95:].mean() < 0.05
    seen = ground.classify_satellite(photo, urban=False)
    assert seen[40, 40] == ground.INDEX["forest"] and seen[40, 120] == ground.INDEX["grass"]
    spots = ground.trees_from_canopy(trees, 0, 0, 160, 80, 7.0, rng)
    assert len(spots) > 30 and spots[:, 0].max() < 90  # se plantan solo donde hay copas


def test_rural_roads_have_no_sidewalks_or_lamps():
    def way(tags):
        return streets.classify_way(Feature("road", LineString([(0, 0), (200, 0)]), {"highway": "unclassified", **tags}, 1), load_rules())

    city = way({})
    streets.apply_context(city, True)
    assert city.sidewalk_left > 0 and city.lit and not city.unpaved
    country = way({})
    streets.apply_context(country, False, lambda line: True)
    assert country.unpaved and country.sidewalk_left == 0 and not country.lit
    paved = way({"surface": "asphalt", "lit": "yes", "sidewalk": "both"})
    streets.apply_context(paved, False, lambda line: True)  # la etiqueta de OSM manda sobre la imagen
    assert not paved.unpaved and paved.lit and paved.sidewalk_left > 0
    gravel = way({"surface": "gravel"})
    streets.apply_context(gravel, True)
    assert gravel.unpaved and gravel.sidewalk_left == 0 and not gravel.lit


def test_default_species_follow_latitude():
    assert all(props.species_for({}, v / 100, 64.0) != "palm" for v in range(100))
    assert sum(props.species_for({}, v / 100, 64.0) == "conifer" for v in range(100)) > 50
    assert any(props.species_for({}, v / 100, 10.0) == "palm" for v in range(100))


def _footprint_file(rows):
    blob = io.BytesIO()
    with gzip.open(blob, "wb") as out:
        for ring, height in rows:
            out.write((json.dumps({"type": "Feature", "properties": {"height": height, "confidence": -1.0}, "geometry": {"type": "Polygon", "coordinates": [ring]}}) + "\n").encode())
    return blob.getvalue()


def _ring(lat, lon, size=0.0001):
    return [[lon, lat], [lon + size, lat], [lon + size, lat + size], [lon, lat + size], [lon, lat]]


def test_ml_footprints_fill_what_osm_lacks(tmp_path, monkeypatch):
    assert footprints.quadkey(-42.263917, -73.681167) == "212010131"
    data = _footprint_file([(_ring(LAT + 0.001, LON + 0.0015), 6.5), (_ring(LAT + 10, LON), -1.0)])
    found = footprints.read_buildings(data, (LAT - 0.01, LON - 0.01, LAT + 0.01, LON + 0.01))
    assert len(found) == 1 and found[0]["height"] == 6.5

    class WithCatalog(FakeFetcher):
        def _read_cache(self, key):
            return None

        def _write_cache(self, key, data):
            pass

        def get(self, url, **kwargs):
            if url == footprints.INDEX_URL:
                rows = "Location,QuadKey,Url,Size,UploadDate\nX,%s,https://example.invalid/part.csv.gz,1.0KB,2026-01-01\n" % footprints.quadkey(LAT, LON)
                return rows.encode()
            if url.endswith("part.csv.gz"):
                # Una casa nueva y otra que cae sobre un edificio que OSM ya tiene.
                # Y dos falsos: un barco en el agua y un "edificio" atravesado por la calle.
                return _footprint_file([(_ring(LAT + 0.001, LON + 0.0015), 6.5), (_ring(LAT + 0.00005, LON + 0.00005), 9.0),
                                        (_ring(LAT + 0.0012, LON - 0.0014), 8.0), (_ring(LAT + 0.0016, LON - 0.0003), 8.0)])  # fmt: skip
            return super().get(url, **kwargs)

    monkeypatch.setattr(scene, "Fetcher", WithCatalog)
    meta = scene.generate(scene.Options(lat=LAT, lon=LON, radius=250, output=str(tmp_path / "ml.glb"), cache_dir=str(tmp_path), photos=False))
    assert meta["stats"]["buildings_from_ml"] == 1 and meta["stats"]["buildings"] == 4, meta["notes"]
    assert any("Microsoft" in line for line in meta["attribution"])
    meta = scene.generate(scene.Options(lat=LAT, lon=LON, radius=250, output=str(tmp_path / "ml.glb"), cache_dir=str(tmp_path), photos=False, ml_buildings=False))
    assert meta["stats"]["buildings_from_ml"] == 0 and meta["stats"]["buildings"] == 3


def test_rural_scene_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setattr(scene, "Fetcher", FakeFetcher)
    out = tmp_path / "campo.glb"
    meta = scene.generate(scene.Options(lat=LAT, lon=LON, radius=250, output=str(out), cache_dir=str(tmp_path), photos=False, rules={"context": "rural"}))
    assert meta["context"] == "rural"
    raw = out.read_bytes()
    names = {n["name"] for n in json.loads(raw[20 : 20 + struct.unpack("<I", raw[12:16])[0]])["nodes"]}
    assert "Sidewalks-col" not in names and not any(name.startswith("Lamps") for name in names)


def _image_bytes(colour, size=64):
    out = io.BytesIO()
    Image.new("RGB", (size, size), colour).save(out, format="JPEG")
    return out.getvalue()


def test_catalog_prefers_user_folder_then_download_then_nothing(tmp_path):
    folder = tmp_path / "mine"
    folder.mkdir()
    Image.new("RGB", (32, 32), (10, 200, 10)).save(folder / "grass.png")
    Image.new("RGB", (32, 32), (128, 128, 255)).save(folder / "grass_normal.png")
    (folder / "sizes.json").write_text(json.dumps({"grass": 5.0}))

    class Online:
        asked = []

        def get(self, url, **kwargs):
            self.asked.append(url)
            if "api.polyhaven.com" in url:
                return json.dumps({k: {"1k": {"jpg": {"url": f"https://dl/{k}.jpg"}}} for k in ("Diffuse", "nor_gl", "arm")}).encode()
            return _image_bytes((90, 90, 90))

    library = catalog.Catalog(Online(), folder=str(folder), size=16)
    mine = library.get("grass")
    assert mine.source == "user" and mine.size_m == 5.0 and mine.normal and mine.orm is None
    assert mine.mean[1] > 150 and not Online.asked and not library.used_online
    dirt = library.get("dirt")
    assert dirt.source == "polyhaven" and dirt.normal and dirt.orm and library.used_online
    assert Image.open(io.BytesIO(dirt.color)).size == (16, 16)
    assert library.get("dirt") is dirt and len(Online.asked) == 4  # una sola descarga por material
    asphalt = library.get("asphalt")  # las texturas oscuras o claras de más se llevan al brillo esperado
    assert abs(asphalt.mean.mean() - catalog.BRIGHTNESS["asphalt"]) < 6

    class Broken:
        calls = 0

        def get(self, url, **kwargs):
            Broken.calls += 1
            raise OSError("sin red")

    offline = catalog.Catalog(Broken())
    assert offline.get("dirt") is None and offline.get("sand") is None and Broken.calls == 1
    assert catalog.Catalog(Online(), online=False).get("dirt") is None
    assert library.get("no_existe") is None


def test_tint_only_darkens_and_normals_come_from_height():
    tint = catalog.tint_towards((60, 120, 60), np.array([120.0, 120.0, 120.0]))
    assert tint.max() <= 1.0 and tint[1] == pytest.approx(1.0) and tint[0] < 0.5
    assert np.allclose(catalog.tint_towards((250, 250, 250), np.array([100.0, 100.0, 100.0])), 1.0)
    bump = np.zeros((32, 32), np.float32)
    bump[12:20, 12:20] = 255
    normal = np.asarray(Image.open(io.BytesIO(catalog.normal_from_height(bump))), dtype=np.float32)
    assert normal[2, 2, 2] > 240 and abs(normal[2, 2, 0] - 128) < 6  # plano: apunta hacia arriba
    assert normal[:, :, 0].max() - normal[:, :, 0].min() > 60  # los bordes del relieve se inclinan


def test_regions_turn_a_mask_into_smooth_polygons():
    mask = np.zeros((100, 100), bool)
    mask[10:40, 20:70] = True  # arriba es el norte
    mask[90, 90] = True  # una mancha mínima se descarta
    shape = ground.regions(mask, 0.0, 0.0, 200.0, 200.0)
    assert shape.area == pytest.approx(60 * 100, rel=0.12)
    x0, y0, x1, y1 = shape.bounds
    assert (x0, x1) == (pytest.approx(40, abs=3), pytest.approx(140, abs=3))
    assert (y0, y1) == (pytest.approx(120, abs=3), pytest.approx(180, abs=3))
    assert ground.regions(np.zeros((10, 10), bool), 0, 0, 20, 20) is None


def test_gltf_writes_normal_and_orm_textures(tmp_path):
    mesh = MeshBuilder()
    mesh.add(np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], np.float32), np.array([[0, 0, 1]] * 3, np.float32), np.array([0, 1, 2], np.uint32), uvs=np.zeros((3, 2), np.float32))
    material = Material("Grass", image=_image_bytes((0, 200, 0), 8), normal_image=_image_bytes((128, 128, 255), 8), orm_image=_image_bytes((255, 200, 0), 8))
    out = tmp_path / "m.glb"
    write_glb(str(out), [Node("Ground", [(mesh, 0)])], [material])
    doc = read_glb(out)
    mat = doc["materials"][0]
    pbr = mat["pbrMetallicRoughness"]
    assert {"baseColorTexture", "metallicRoughnessTexture"} <= set(pbr) and pbr["roughnessFactor"] == 1.0 and pbr["metallicFactor"] == 1.0
    assert mat["occlusionTexture"]["index"] == pbr["metallicRoughnessTexture"]["index"]
    assert "normalTexture" in mat and len(doc["images"]) == 3


def test_tiled_ground_uses_shared_materials_and_overlays(tmp_path, monkeypatch):
    class WithTextures(FakeFetcher):
        def get(self, url, **kwargs):
            if "api.polyhaven.com" in url:
                return json.dumps({k: {"1k": {"jpg": {"url": f"https://dl.polyhaven.org/{k}.jpg"}}} for k in ("Diffuse", "nor_gl", "arm")}).encode()
            if "ambientcg" in url:
                packed = io.BytesIO()
                with zipfile.ZipFile(packed, "w") as archive:
                    for kind in ("Color", "NormalGL", "Roughness", "AmbientOcclusion"):
                        archive.writestr(f"Grass004_1K-JPG_{kind}.jpg", _image_bytes((120, 150, 90)))
                return packed.getvalue()
            return super().get(url, **kwargs)

    monkeypatch.setattr(scene, "Fetcher", WithTextures)
    out = tmp_path / "t.glb"
    meta = scene.generate(scene.Options(lat=LAT, lon=LON, radius=250, output=str(out), cache_dir=str(tmp_path), photos=False, texture_size=64))
    doc = read_glb(out)
    assert meta["ground"]["mode"] == "tiled"
    textured = [m for m in doc["materials"] if "normalTexture" in m and m["name"] not in ("Bark", "Water")]  # corteza y agua: solo relieve
    assert textured and all("metallicRoughnessTexture" in m["pbrMetallicRoughness"] for m in textured)
    assert len(doc["images"]) < 60  # materiales compartidos, no una imagen por trozo de terreno
    assert any("Poly Haven" in line for line in meta["attribution"])
    # Sin descargas el modelo sale igual, con las texturas que trae la herramienta.
    monkeypatch.setattr(scene, "Fetcher", FakeFetcher)
    meta = scene.generate(scene.Options(lat=LAT, lon=LON, radius=250, output=str(out), cache_dir=str(tmp_path), photos=False, download_textures=False))
    assert not any("Poly Haven" in line for line in meta["attribution"])


def test_server_takes_the_token_from_each_person_and_never_returns_it(tmp_path, monkeypatch):
    from mapgen import server

    seen = {}

    def fake_generate(opts, say):
        seen["opts"] = opts
        return {"options": {"ground": opts.ground}, "notes": []}

    monkeypatch.setattr(server, "generate", fake_generate)
    jobs = server.Jobs(str(tmp_path), str(tmp_path))
    job = jobs.submit({"lat": LAT, "lon": LON, "radius": 100, "ground": "catalog", "mapillary_token": "MLY|123|abc"})
    for _ in range(200):
        if jobs.get(job)["status"] == "done":
            break
        import time

        time.sleep(0.01)
    assert seen["opts"].mapillary_token == "MLY|123|abc" and seen["opts"].ground == "catalog"
    assert "MLY|123|abc" not in json.dumps(jobs.get(job))
    jobs.submit({"lat": LAT, "lon": LON, "radius": 100, "ground": "otra cosa"})
    with pytest.raises(ValueError):
        jobs.submit({"lat": LAT, "lon": LON, "mapillary_token": "con espacios\ny saltos"})
    with pytest.raises(ValueError):
        jobs.submit({"lat": LAT, "lon": LON, "mapillary_token": "x" * 400})


def test_rejected_mapillary_token_is_explained():
    class Rejecting:
        def get(self, url, **kwargs):
            if "mapillary" in url:
                raise photos.FetchError(f"No se pudo descargar {url}: HTTP 401 en {url}")
            return json.dumps({"features": []}).encode()

    proj = Projection(LAT, LON)
    found, used, notes = photos.colours_from_photos(Rejecting(), proj, (LAT - 0.001, LON - 0.001, LAT + 0.001, LON + 0.001), [box(0, 0, 10, 10)], [6.0], "malo")
    assert not found and any("rechazó el token" in n for n in notes) and not any("malo" in n for n in notes)


def _flat(size=300.0):
    return HeightField(-size, -size, 4.0, 4.0, np.zeros((int(size / 2) + 1, int(size / 2) + 1)))


def test_overpass_rises_over_the_road_below_with_ramps_on_the_approaches():
    feats = [
        Feature("road", LineString([(-250, 0), (-20, 0)]), {"highway": "secondary"}, 1),
        Feature("road", LineString([(-20, 0), (20, 0)]), {"highway": "secondary", "bridge": "yes", "layer": "1"}, 2),
        Feature("road", LineString([(20, 0), (250, 0)]), {"highway": "secondary"}, 3),
        Feature("road", LineString([(0, -200), (0, 200)]), {"highway": "primary"}, 4),  # pasa por debajo
    ]
    area = box(-280, -280, 280, 280)
    out = streets.build_streets(feats, _flat(), area, load_rules(), [], Polygon(), 8.0)
    assert len(out.spans) == 1
    span = out.spans[0]
    assert span.rise == pytest.approx(bridges.CLEARANCE)
    assert span.height([0.0], [0.0])[0] == pytest.approx(bridges.CLEARANCE, abs=0.3)  # libre sobre la calle de abajo
    assert span.height([span.xy[0, 0]], [0.0])[0] < 0.2 and span.height([span.xy[-1, 0]], [0.0])[0] < 0.2  # llega a nivel
    # La rampa usa la calle de acceso: unos 79 m a cada lado (5,5 m al 7 %).
    assert span.line.length == pytest.approx(40 + 2 * bridges.CLEARANCE / bridges.GRADE, abs=2.0)
    grade = np.abs(np.diff(span.z) / np.diff(span.s)).max()
    assert grade < 0.16
    # La calle de acceso quedó más corta y la de abajo intacta, a nivel.
    lines = {row["id"]: row for row in out.lines}
    assert lines[4]["bridge"] is False and max(p[1] for p in lines[4]["points"]) < 0.2
    assert lines[2]["bridge"] is True and max(p[1] for p in lines[2]["points"]) > 5.0
    assert max(abs(p[0]) for p in lines[1]["points"]) > 240 and min(abs(p[0]) for p in lines[1]["points"]) > 90
    assert not out.meshes["Bridges"].empty
    structure = out.meshes["Bridges"].arrays()[0]
    assert structure[:, 2].max() == pytest.approx(bridges.CLEARANCE + bridges.PARAPET + 0.2, abs=0.4)
    top = out.meshes["Roads"].arrays()[0][:, 2].max()
    assert top == pytest.approx(bridges.CLEARANCE, abs=0.3)
    assert out.decks.contains(Point(0, 0)) and out.carriage.contains(Point(-60, 0))
    # Un farol al borde del tablero se apoya arriba; uno junto a la calle de abajo, en el suelo.
    assert out.ground_offset([12.0], [5.5])[0] > 5.0 and out.ground_offset([8.5], [40.0])[0] < 0.5
    # Con campo libre, los accesos bajos van sobre un talud de tierra; cerca del puente, entre muros.
    earth = out.meshes["RampEmbankments"].arrays()[0]
    assert len(earth) and np.abs(earth[:, 0]).min() > 20 and earth[:, 2].max() <= bridges.EARTH_MAX + 0.5
    reach = np.abs(earth[:, 1]).max()
    assert reach > 6.0  # el pie del talud se abre hacia afuera


def test_ramp_embankment_turns_to_walls_next_to_a_building():
    feats = [
        Feature("road", LineString([(-250, 0), (-20, 0)]), {"highway": "secondary"}, 1),
        Feature("road", LineString([(-20, 0), (20, 0)]), {"highway": "secondary", "bridge": "yes", "layer": "1"}, 2),
        Feature("road", LineString([(20, 0), (250, 0)]), {"highway": "secondary"}, 3),
        Feature("road", LineString([(0, -200), (0, 200)]), {"highway": "primary"}, 4),
    ]
    area = box(-280, -280, 280, 280)
    free = streets.build_streets(feats, _flat(), area, load_rules(), [], Polygon(), 8.0)
    blocks = [box(-100, 7, 100, 30), box(-100, -30, 100, -7)]
    tight = streets.build_streets(feats, _flat(), area, load_rules(), blocks, Polygon(), 8.0)
    assert tight.meshes["RampEmbankments"].triangle_count < free.meshes["RampEmbankments"].triangle_count / 3
    assert tight.meshes["Bridges"].triangle_count > free.meshes["Bridges"].triangle_count


def test_bridge_spans_a_valley_and_a_river_but_stays_low_without_a_crossing():
    # Quebrada de 12 m de profundidad en x = 0: el tablero va recto de borde a borde.
    xs = np.arange(-300, 304, 4.0)
    heights = np.tile(-12.0 * np.exp(-((xs / 25.0) ** 2)), (len(xs), 1))
    hf = HeightField(-300, -300, 4.0, 4.0, heights)
    feats = [
        Feature("road", LineString([(-200, 0), (-80, 0)]), {"highway": "tertiary"}, 1),
        Feature("road", LineString([(-80, 0), (80, 0)]), {"highway": "tertiary", "bridge": "viaduct"}, 2),
        Feature("road", LineString([(80, 0), (200, 0)]), {"highway": "tertiary"}, 3),
    ]
    area = box(-280, -280, 280, 280)
    out = streets.build_streets(feats, hf, area, load_rules(), [], Polygon(), 8.0)
    span = out.spans[0]
    assert span.rise == 0.0 and span.line.length == pytest.approx(160, abs=1)
    assert span.height([0.0], [0.0])[0] == pytest.approx(0.0, abs=0.3)  # 12 m sobre el fondo
    low = out.meshes["Bridges"].arrays()[0][:, 2].min()
    assert low < -11.0  # pilares hasta el fondo de la quebrada
    # Sobre agua en terreno plano sube lo justo; un puente de un mapa cortado no baja en el borde.
    river = box(-10, -300, 10, 300)
    out = streets.build_streets(feats, _flat(), area, load_rules(), [], river, 8.0)
    assert out.spans[0].rise == bridges.WATER_CLEARANCE
    assert out.spans[0].height([0.0], [0.0])[0] == pytest.approx(bridges.WATER_CLEARANCE, abs=0.2)
    # Una banca dibujada en un balcón del puente (fuera del tablero) se acerca al borde; una en pleno río se quita.
    extra = feats + [Feature("bench", Point(0, 9), {"amenity": "bench"}, 20), Feature("bench", Point(0, 120), {"amenity": "bench"}, 21)]
    out = streets.build_streets(extra, _flat(), area, load_rules(), [], river, 8.0)
    assert len(out.props["benches"]) == 1 and abs(out.props["benches"][0][1]) < 7.0
    assert out.ground_offset([out.props["benches"][0][0]], [out.props["benches"][0][1]])[0] > 1.5
    # Un puente a ras de un río ancho no queda bajo el agua en ningún punto, y llega a nivel a las orillas.
    wide = box(-70, -300, 70, 300)
    span = streets.build_streets(feats, _flat(), area, load_rules(), [], wide, 8.0).spans[0]
    over = (np.abs(span.xy[:, 0]) < 70) & span.on_bridge
    assert (span.z[over] - span.ground[over]).min() >= bridges.WATER_MARGIN
    assert span.z[0] < 0.2 and span.z[-1] < 0.2
    cut = box(-280, -280, 0, 280)
    out = streets.build_streets(feats, _flat(), cut, load_rules(), [], river, 8.0)
    assert out.spans[0].height([-1.0], [0.0])[0] == pytest.approx(bridges.WATER_CLEARANCE, abs=0.2)
    assert out.meshes["Roads"].arrays()[0][:, 0].max() <= 0.01


def test_footbridge_and_tunnel():
    feats = [
        Feature("road", LineString([(0, -200), (0, 200)]), {"highway": "trunk"}, 1),
        Feature("road", LineString([(-40, 0), (40, 0)]), {"highway": "footway", "bridge": "yes"}, 2),
        Feature("road", LineString([(-200, 50), (200, 50)]), {"highway": "primary", "tunnel": "yes"}, 3),
    ]
    out = streets.build_streets(feats, _flat(), box(-280, -280, 280, 280), load_rules(), [], Polygon(), 8.0)
    assert out.count == 2 and len(out.spans) == 1 and out.spans[0].kind == "path"
    assert out.spans[0].height([0.0], [0.0])[0] > 4.5
    assert not any(row["id"] == 3 for row in out.lines)


def test_barriers_follow_the_ground_and_leave_gates_on_roads():
    hf = HeightField(-100, -100, 4.0, 4.0, np.tile(np.arange(51) * 0.4, (51, 1)))  # sube hacia el este
    feats = [
        Feature("barrier", LineString([(-50, 10), (50, 10)]), {"barrier": "wall", "height": "3"}, 1),
        Feature("barrier", LineString([(-50, 20), (50, 20)]), {"barrier": "fence"}, 2),
        Feature("park", box(-40, -60, 40, -20), {"leisure": "park", "barrier": "hedge"}, 3),
        Feature("barrier", LineString([(-50, 30), (50, 30)]), {"barrier": "kerb"}, 4),
        Feature("barrier", Point(0, 0), {"barrier": "wall"}, 5),
    ]
    road = LineString([(0, -90), (0, 90)]).buffer(4)
    meshes, count = barriers.build(feats, hf, box(-100, -100, 100, 100), road)
    assert count == 3
    walls, fences, hedges = (meshes[k].arrays()[0] for k in ("Walls", "Fences", "Hedges"))
    assert not ((np.abs(walls[:, 0]) < 4.0).any() or (np.abs(fences[:, 0]) < 4.0).any())  # la calle queda libre
    west, east = walls[walls[:, 0] < -40], walls[walls[:, 0] > 40]
    assert east[:, 2].max() - west[:, 2].max() == pytest.approx(9.0, abs=1.0)  # sigue la pendiente
    end = walls[walls[:, 0] < -49.5]
    assert np.ptp(end[:, 2]) == pytest.approx(3.15, abs=0.3)
    assert np.ptp(fences[fences[:, 0] < -45][:, 2]) == pytest.approx(1.75, abs=0.4)
    assert hedges[:, 1].min() < -59 and hedges[:, 1].max() > -21  # el borde del parque
    png = Image.open(io.BytesIO(textures.fence()))
    assert png.mode == "RGBA" and 0 < np.asarray(png)[..., 3].mean() < 128


def test_scene_reports_bridges_and_barriers(tmp_path, monkeypatch):
    class WithExtras(FakeFetcher):
        def post_form(self, urls, data, **kwargs):
            osm = fake_osm()
            # Además de la principal: las consultas opcionales del tendido eléctrico, del mobiliario menor, de los amarres, de los estadios y de las señales de tránsito.
            assert "barrier" in data["data"] or '"power"' in data["data"] or "waste_basket" in data["data"] or "mooring" in data["data"] or "stadium" in data["data"] or "traffic_sign" in data["data"]
            osm["elements"] += [
                {"type": "way", "id": 50, "tags": {"barrier": "fence"}, "geometry": [_node(LAT + 0.0015, LON + 0.0005), _node(LAT + 0.0015, LON + 0.0015)]},
                {"type": "way", "id": 51, "tags": {"highway": "tertiary", "bridge": "yes"}, "geometry": [_node(LAT + 0.0008, LON - 0.0008), _node(LAT + 0.0008, LON + 0.0002)]},
            ]
            return json.dumps(osm).encode()

    monkeypatch.setattr(scene, "Fetcher", WithExtras)
    out = tmp_path / "b.glb"
    meta = scene.generate(scene.Options(lat=LAT, lon=LON, radius=250, output=str(out), cache_dir=str(tmp_path), photos=False, download_textures=False))
    assert meta["stats"]["bridges"] == 1 and meta["stats"]["barriers"] == 1
    doc = read_glb(out)
    names = {n["name"] for n in doc["nodes"]}
    assert {"Bridges-col", "Barriers-col"} <= names
    fences = next(m for m in doc["materials"] if m["name"] == "Fences")
    assert fences["alphaMode"] == "MASK" and fences["doubleSided"]
    meta = scene.generate(scene.Options(lat=LAT, lon=LON, radius=250, output=str(out), cache_dir=str(tmp_path), photos=False, download_textures=False, barriers=False))
    assert "Barriers-col" not in {n["name"] for n in read_glb(out)["nodes"]}


def test_night_lights_go_into_the_model_only_when_asked(tmp_path, monkeypatch):
    monkeypatch.setattr(scene, "Fetcher", FakeFetcher)
    out = tmp_path / "n.glb"
    common = dict(lat=LAT, lon=LON, radius=250, output=str(out), cache_dir=str(tmp_path), photos=False, download_textures=False, rules={"context": "urban"})
    day = scene.generate(scene.Options(**common))
    doc = read_glb(out)
    assert day["stats"]["lights"] == 0 and "extensions" not in doc
    # De día solo brillan los semáforos, que están encendidos a toda hora.
    assert not any("emissiveFactor" in m for m in doc["materials"] if not m["name"].startswith("Traffic"))
    meta = json.loads(out.with_suffix(".json").read_text())
    lamps = meta["lights"]["lamps"]
    assert lamps and meta["lights"]["in_model"] is False  # las posiciones van siempre en el .json
    assert len(lamps) == len(meta["furniture"]["lamps"])
    assert all(p[1] - q[1] == pytest.approx(8.5, abs=0.6) for p, q in zip(lamps, meta["furniture"]["lamps"]))

    night = scene.generate(scene.Options(**common, night_lights=True, max_lights=3))
    doc = read_glb(out)
    assert json.loads(out.with_suffix(".json").read_text())["lights"]["in_model"] and 1 <= night["stats"]["lights"] <= 3 < len(lamps)
    defs = doc["extensions"]["KHR_lights_punctual"]["lights"]
    assert len(defs) == 1 and defs[0]["type"] == "spot" and defs[0]["spot"]["outerConeAngle"] < 1.5
    parent = next(n for n in doc["nodes"] if n["name"] == "LampLights")
    assert len(parent["children"]) == night["stats"]["lights"]
    child = doc["nodes"][parent["children"][0]]
    assert child["extensions"]["KHR_lights_punctual"]["light"] == 0 and child["rotation"][0] < -0.7  # apunta al suelo
    assert child["translation"] == pytest.approx(lamps[0], abs=0.02)
    assert parent["children"][0] not in doc["scenes"][0]["nodes"] and doc["nodes"].index(parent) in doc["scenes"][0]["nodes"]
    glow = next(m for m in doc["materials"] if m["name"] == "LampGlow")
    assert glow["extensions"]["KHR_materials_emissive_strength"]["emissiveStrength"] > 1
    facade = next(m for m in doc["materials"] if m["name"].startswith("Facade_") and "emissiveTexture" in m)
    assert facade["emissiveFactor"] == [1.0, 1.0, 1.0]
    assert {"KHR_lights_punctual", "KHR_materials_emissive_strength"} <= set(doc["extensionsUsed"])
    # Los faroles que se quedaron sin luz real llevan un charco de luz en el suelo, translúcido y del color del farol.
    assert night["stats"]["lamp_pools"] == len(lamps) - night["stats"]["lights"]
    pools = next(m for m in doc["materials"] if m["name"] == "LampPools")
    assert pools["alphaMode"] == "BLEND" and "emissiveTexture" in pools
    assert any(str(n.get("name", "")).startswith("LampPools") for n in doc["nodes"])


def test_window_glow_lights_only_some_windows():
    for make in (textures.facade_residential, textures.facade_office):
        facade = make(256)
        glow = np.asarray(Image.open(io.BytesIO(textures.window_glow(facade, 1))), dtype=np.float32)
        lit = glow.mean(axis=-1) > 60
        assert 0.02 < lit.mean() < 0.75  # hay ventanas encendidas, y el muro queda a oscuras
        assert glow[lit][:, 0].mean() > glow[lit][:, 2].mean()  # luz cálida


def test_night_windows_follow_the_use_of_the_building():
    """De noche, las viviendas tienen muchas ventanas encendidas y cálidas; las oficinas, pocas y blancas."""

    def lit(style):
        share, light = textures.NIGHT_WINDOWS[style]
        out = []
        for seed in range(6):
            glow = np.asarray(Image.open(io.BytesIO(textures.window_glow(textures.facade_residential(256), seed, share, light))), dtype=np.float32)
            on = glow.mean(axis=-1) > 60
            out.append((on.mean(), glow[on][:, 2].mean() - glow[on][:, 0].mean() if on.any() else 0.0))
        return np.mean([a for a, _ in out]), np.mean([b for _, b in out])

    (home, home_tint), (office, office_tint), (works, _) = lit("residential"), lit("office"), lit("industrial")
    assert home > office * 1.8 > works
    assert home_tint < -40 and office_tint > -5  # cálida en la casa, blanca en la oficina


def test_colour_temperature_goes_from_orange_to_cold_white():
    sodium, warm, cold = props.kelvin_rgb(2000), props.kelvin_rgb(3000), props.kelvin_rgb(6500)
    assert max(sodium) == max(warm) == max(cold) == 1.0
    assert sodium[2] < warm[2] < cold[2] and sodium[1] < warm[1] < cold[1]
    assert sodium[0] == 1.0 and sodium[2] < 0.1 and min(cold) > 0.85


def test_signals_are_grouped_by_junction_with_opposite_phases():
    east, north = 0.0, np.pi / 2
    rows = [
        (5, -5, 0.0, 0, 0, east), (-5, 5, 0.0, 0, 0, east + np.pi),  # la misma calle, en ambos sentidos
        (5, 5, 0.0, 2, 3, north), (-5, -5, 0.0, 2, 3, -north),  # la calle que cruza, dibujada con otro nodo cercano
        (300, 0, 0.0, 300, 0, north),  # otro cruce
    ]
    assert streets.signal_phases(rows) == [(0, 0), (0, 0), (0, 1), (0, 1), (1, 0)]


def test_each_traffic_light_is_its_own_node(tmp_path, monkeypatch):
    class Crossing(FakeFetcher):
        def post_form(self, urls, data, **kwargs):
            osm = fake_osm()
            osm["elements"] += [
                {"type": "way", "id": 60, "tags": {"highway": "secondary"}, "geometry": [_node(LAT - 0.001, LON - 0.002), _node(LAT - 0.001, LON + 0.002)]},
                {"type": "node", "id": 61, "lat": LAT - 0.0013, "lon": LON - 0.0003, "tags": {"highway": "traffic_signals"}},
            ]
            return json.dumps(osm).encode()

    monkeypatch.setattr(scene, "Fetcher", Crossing)
    out = tmp_path / "s.glb"
    scene.generate(scene.Options(lat=LAT, lon=LON, radius=250, output=str(out), cache_dir=str(tmp_path), photos=False, download_textures=False,
                                 rules={"context": "urban"}, light_temperature=2000, night_lights=True))  # fmt: skip
    doc = read_glb(out)
    meta = json.loads(out.with_suffix(".json").read_text())
    signals = meta["traffic_signals"]
    assert len(signals) >= 3 and {s["phase"] for s in signals} == {0, 1} and len({s["junction"] for s in signals}) == 1
    parent = next(n for n in doc["nodes"] if n["name"] == "TrafficLights")
    kids = [doc["nodes"][i] for i in parent["children"]]
    assert [k["name"] for k in kids] == [s["name"] for s in signals]
    assert all("translation" in k and "rotation" in k and k["extras"]["phase"] in (0, 1) for k in kids)
    assert kids[0]["translation"] == pytest.approx(signals[0]["position"], abs=0.02)
    # Una malla por fase (y por si lleva flecha o cabezal peatonal), compartida: en una va el verde encendido y en la otra el rojo.
    kinds = {(k["extras"]["phase"], k["extras"]["turn_arrow"], k["extras"]["pedestrian"]) for k in kids}
    assert len({k["mesh"] for k in kids}) == len(kinds)
    names = {m["name"] for m in doc["materials"]}
    assert {"TrafficRedOn", "TrafficRedOff", "TrafficAmberOff", "TrafficGreenOn", "TrafficGreenOff"} <= names
    lit = {doc["materials"][p["material"]]["name"] for k in kids if k["extras"]["phase"] == 0 for p in doc["meshes"][k["mesh"]]["primitives"]}
    assert "TrafficGreenOn" in lit and "TrafficRedOn" not in lit
    # El color de los faroles sigue la temperatura pedida (2000 K: anaranjado).
    light = doc["extensions"]["KHR_lights_punctual"]["lights"][0]["color"]
    assert light[0] == 1.0 and light[2] < 0.1 and meta["lights"]["temperature_k"] == 2000


def test_split_node_keeps_every_triangle_and_collision_suffix():
    from mapgen.gltf import MeshBuilder, Node, split_node

    mesh = MeshBuilder()
    for x in (-70.0, -10.0, 30.0, 90.0):
        mesh.add([[x, 0, 0], [x + 5, 0, 0], [x, 5, 0]], [0, 0, 1], [0, 1, 2])
    pieces = split_node(Node("Roads-col", [(mesh, 3)]), 40.0)
    assert len(pieces) == 4
    assert all(p.name.startswith("Roads_t") and p.name.endswith("-col") and p.name.count("-") == 1 for p in pieces)
    assert sum(m.triangle_count for p in pieces for m, _ in p.primitives) == 4
    assert all(mat == 3 for p in pieces for _, mat in p.primitives)
    small = Node("Water", [(MeshBuilder(), 0)])
    assert split_node(small, 40.0) == [small]


# ------------------------------------------------------------------ red


class _Resp:
    def __init__(self, status=200, content=b"ok", headers=None):
        self.status_code, self.content, self.headers = status, content, headers or {}


class _Session:
    """Responde lo que se le deja en cola; una excepción en la cola se lanza."""

    def __init__(self, queue):
        self.queue, self.calls, self.headers = list(queue), [], {}

    def _next(self, url):
        self.calls.append(url)
        item = self.queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def get(self, url, **kwargs):
        return self._next(url)

    def post(self, url, **kwargs):
        return self._next(url)


def _fetcher(tmp_path, queue, **kwargs):
    from mapgen.fetch import Fetcher

    f = Fetcher(tmp_path / "cache", **kwargs)
    f.session = _Session(queue)
    f.sleep = lambda seconds: None
    return f


def test_fetch_retries_then_caches(tmp_path):
    import requests

    f = _fetcher(tmp_path, [requests.ConnectionError("x"), _Resp(503), _Resp(200, b"data")])
    assert f.get("https://a.example/x") == b"data"
    assert f.stats["retries"] == 2 and f.stats["downloaded"] == 1
    assert f.get("https://a.example/x") == b"data" and len(f.session.calls) == 3  # la segunda vez sale de la caché
    assert f.stats["from_cache"] == 1


def test_fetch_gives_up_fast_on_client_errors_and_explains(tmp_path):
    import requests

    from mapgen.fetch import FetchError

    f = _fetcher(tmp_path, [_Resp(403)])
    with pytest.raises(FetchError, match="HTTP 403"):
        f.get("https://a.example/x")
    assert len(f.session.calls) == 1
    f = _fetcher(tmp_path, [requests.ConnectionError("x")] * 4)
    with pytest.raises(FetchError, match="sin internet"):
        f.get("https://a.example/y")


def test_fetch_rejects_truncated_downloads_and_heals_the_cache(tmp_path):
    from mapgen.fetch import is_image

    out = io.BytesIO()
    Image.new("RGB", (64, 64), (1, 2, 3)).save(out, format="PNG")
    good = out.getvalue()
    f = _fetcher(tmp_path, [_Resp(200, good[: len(good) // 2]), _Resp(200, good)])
    assert f.get("https://a.example/t.png", check=is_image) == good
    f._cache_path("https://a.example/t.png").write_bytes(good[:20])  # caché dañada
    f.session = _Session([_Resp(200, good)])
    assert f.get("https://a.example/t.png", check=is_image) == good


def test_fetch_offline_uses_only_the_cache(tmp_path):
    from mapgen.fetch import FetchError

    _fetcher(tmp_path, [_Resp(200, b"data")]).get("https://a.example/x")
    f = _fetcher(tmp_path, [], offline=True)
    assert f.get("https://a.example/x") == b"data"
    with pytest.raises(FetchError, match="sin conexión"):
        f.get("https://a.example/otra")
    with pytest.raises(FetchError, match="sin conexión"):
        f.post_form(["https://a.example/api"], {}, cache_key="k")


def test_overpass_error_remark_is_not_cached_and_big_areas_split(tmp_path):
    from mapgen import osm

    timed_out = json.dumps({"elements": [], "remark": "runtime error: Query timed out"}).encode()

    def part(ids):
        return _Resp(200, json.dumps({"elements": [{"type": "way", "id": i} for i in ids]}).encode())

    # La consulta entera falla en los 4 espejos, dos vueltas; después cada cuarto responde.
    queue = [_Resp(200, timed_out)] * (2 * len(osm.OVERPASS_URLS)) + [part([1, 2]), part([2, 3]), part([3, 4]), part([4, 5])]
    f = _fetcher(tmp_path, queue)
    data = osm.fetch_osm(f, 0.0, 0.0, 0.02, 0.02)
    assert sorted(el["id"] for el in data["elements"]) == [1, 2, 3, 4, 5]


def test_generate_survives_without_elevation(tmp_path, monkeypatch):
    from mapgen.fetch import FetchError

    class NoRelief(FakeFetcher):
        def get_many(self, urls, **kwargs):
            if any("terrarium" in u for u in urls):
                if kwargs.get("skip_errors"):
                    return [None] * len(urls)
                raise FetchError("caído")
            return super().get_many(urls, **kwargs)

    monkeypatch.setattr(scene, "Fetcher", NoRelief)
    meta = scene.generate(scene.Options(lat=-33.45, lon=-70.66, radius=120, output=str(tmp_path / "m.glb"), cache_dir="", photos=False, landmarks=False))
    assert any("plano" in note for note in meta["notes"])
    assert meta["terrain"]["max_y"] == meta["terrain"]["min_y"] == 0


# ------------------------------------------------------------ archivos livianos


def _glb_doc(path):
    data = open(path, "rb").read()
    return json.loads(data[20 : 20 + struct.unpack("<I", data[12:16])[0]])


def test_compact_glb_welds_and_uses_small_formats(tmp_path):
    from mapgen.gltf import weld

    mesh = MeshBuilder()
    quad = [[0, 0, 0], [2, 0, 0], [2, 2, 0], [0, 2, 0]]
    uv = [[0, 0], [1, 0], [1, 1], [0, 1]]
    # El mismo cuadrado como dos triángulos sueltos: seis vértices, cuatro distintos.
    mesh.add([quad[0], quad[1], quad[2]], [0, 0, 1], [0, 1, 2], [uv[0], uv[1], uv[2]], [0.5, 0.25, 1.0])
    mesh.add([quad[0], quad[2], quad[3]], [0, 0, 1], [0, 1, 2], [uv[0], uv[2], uv[3]], [0.5, 0.25, 1.0])
    pos, nrm, tex, col, idx = weld(*mesh.arrays())
    assert len(pos) == 4 and len(idx) == 6
    assert np.allclose(pos[idx], mesh.arrays()[0][mesh.arrays()[4]])

    small, plain = tmp_path / "small.glb", tmp_path / "plain.glb"
    write_glb(str(small), [Node("Quad", [(mesh, 0)])], [Material("M")])
    write_glb(str(plain), [Node("Quad", [(mesh, 0)])], [Material("M")], compact=False)
    assert small.stat().st_size < plain.stat().st_size
    doc = _glb_doc(small)
    assert "extensionsRequired" not in doc  # Godot 4.5 no abre archivos que exijan KHR_mesh_quantization
    prim = doc["meshes"][0]["primitives"][0]
    accessor = lambda key: doc["accessors"][prim["attributes"][key]]
    assert accessor("POSITION")["count"] == 4
    assert accessor("POSITION")["componentType"] == accessor("NORMAL")["componentType"] == 5126
    assert accessor("COLOR_0")["componentType"] == 5121 and accessor("COLOR_0")["normalized"]
    assert accessor("TEXCOORD_0")["componentType"] == 5123 and accessor("TEXCOORD_0")["normalized"]
    assert doc["accessors"][prim["indices"]]["componentType"] == 5123
    # Se lee igual que el archivo sin compactar.
    (back, _), = load_glb(str(small))
    (ref, _), = load_glb(str(plain))
    a, b = back.arrays(), ref.arrays()
    assert np.allclose(a[0][a[4]], b[0][b[4]], atol=1e-6)
    assert np.allclose(a[2][a[4]], b[2][b[4]], atol=1e-4)
    assert np.allclose(a[3][a[4]], b[3][b[4]], atol=1 / 255)


def test_repeating_uvs_stay_float_and_big_meshes_keep_32_bit_indices(tmp_path):
    mesh = MeshBuilder()
    n = 70000
    pts = np.column_stack([np.arange(n), np.zeros(n), np.zeros(n)])
    mesh.add(pts, [0, 0, 1], np.arange(n - n % 3), np.column_stack([np.arange(n) * 0.5, np.zeros(n)]))
    path = tmp_path / "big.glb"
    write_glb(str(path), [Node("Big", [(mesh, 0)])], [Material("M")])
    doc = _glb_doc(path)
    prim = doc["meshes"][0]["primitives"][0]
    assert doc["accessors"][prim["attributes"]["TEXCOORD_0"]]["componentType"] == 5126
    assert doc["accessors"][prim["indices"]]["componentType"] == 5125


def test_simplify_keeps_shape_and_open_borders():
    from mapgen import lod

    rng = np.random.default_rng(3)
    crown = MeshBuilder()
    props.blob(crown, [0, 0, 5], [2, 2, 1.5], rng, (1, 1, 1))
    light = lod.simplify(crown, 0.3)
    assert light.triangle_count <= crown.triangle_count * 0.35
    before, after = crown.arrays()[0], light.arrays()[0]
    assert np.allclose(before.min(axis=0), after.min(axis=0), atol=0.8) and np.allclose(before.max(axis=0), after.max(axis=0), atol=0.8)
    # Cada vértice que queda es uno de los originales, con sus datos.
    assert all((np.abs(before - p).sum(axis=1) < 1e-6).any() for p in after)

    sheet = MeshBuilder()
    sheet.add([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]], [0, 0, 1], [0, 1, 2, 0, 2, 3])
    assert lod.simplify(sheet, 0.3).triangle_count == 2  # todo es borde: no se toca


def test_lighten_copies_only_touches_big_groups():
    from mapgen import lod

    tree = props.tree_broadleaf(1)
    whole = sum(mesh.triangle_count for mesh in tree.values())
    forest = Node("Trees", [(tree["leaves"], 0), (tree["bark"], 1), (tree["cards"], 3)], np.zeros((1000, 6)))
    lamp = props.street_lamp()
    lamps = Node("Lamps", [(mesh, 2) for mesh in lamp.values() if not mesh.empty], np.zeros((5, 6)))
    lamp_triangles = sum(mesh.triangle_count for mesh, _ in lamps.primitives)
    untouched = lod.lighten_copies([forest, lamps], 10_000_000)
    assert untouched["before"] == untouched["after"]
    result = lod.lighten_copies([forest, lamps], 200_000)
    assert result["after"] < result["before"] * 0.5
    assert sum(mesh.triangle_count for mesh, _ in lamps.primitives) == lamp_triangles
    light = sum(mesh.triangle_count for mesh, _ in forest.primitives)
    assert whole * lod.MIN_RATIO * 0.8 <= light <= whole * 0.45
    # De la copa quedan láminas enteras, más grandes; del tronco y las ramas, el tronco siempre.
    cards = forest.primitives[2][0]
    assert cards.triangle_count % 4 == 0 and 0 < cards.triangle_count < tree["cards"].triangle_count * 0.4
    assert np.ptp(cards.arrays()[0], axis=0).max() > 0.8 * np.ptp(tree["cards"].arrays()[0], axis=0).max()


def test_baked_copies_are_grouped_in_space(tmp_path):
    from mapgen.gltf import spatial_groups

    rng = np.random.default_rng(1)
    inst = np.column_stack([rng.uniform(-500, 500, (900, 2)), np.zeros(900), np.zeros(900), np.ones(900), np.ones(900)])
    groups = spatial_groups(inst, 100)
    assert sum(len(g) for g in groups) == 900 and max(len(g) for g in groups) <= 100
    spans = [np.ptp(g[:, :2], axis=0).max() for g in groups]
    assert max(spans) < 600  # grupos compactos, no franjas a lo largo de todo el mapa
    # con pocas copias igual se parte en trozos de ~150 m: Godot descarta lo que no ve (frustum) y lo lejano
    wide = spatial_groups(inst, 900)
    assert len(wide) > 1 and max(np.ptp(g[:, :2], axis=0).max() for g in wide) <= 160

    model = MeshBuilder()
    props.blob(model, [0, 0, 2], [1, 1, 1], rng, (1, 1, 1))  # 42 vértices por copia
    path = tmp_path / "forest.glb"
    write_glb(str(path), [Node("Trees", [(model, 0)], np.vstack([inst] * 3))], [Material("M")], instancing=False)
    doc = _glb_doc(path)
    parent = next(n for n in doc["nodes"] if n["name"] == "Trees")
    assert len(parent["children"]) > 1 and "mesh" not in parent
    for mesh in doc["meshes"]:
        for prim in mesh["primitives"]:
            assert doc["accessors"][prim["indices"]]["componentType"] == 5123
    assert sum(doc["accessors"][p["indices"]]["count"] for m in doc["meshes"] for p in m["primitives"]) == 2700 * 80 * 3


def test_small_things_carry_a_view_range_for_godot(tmp_path):
    from mapgen.gltf import view_range

    assert view_range("Grass_3") == {"mapgen_range": 80.0, "mapgen_shadow": False}
    assert view_range("TreePitGrates")["mapgen_range"] == 120.0  # el prefijo más largo gana
    assert not view_range("Buildings") and not view_range("Trees_broadleaf")
    model = MeshBuilder()
    props.blob(model, [0, 0, 1], [1, 1, 1], np.random.default_rng(0), (1, 1, 1))
    inst = np.array([[0.0, 0.0, 0.0, 0.0, 1.0, 1.0], [5.0, 5.0, 0.0, 0.0, 1.0, 1.0]])
    path = tmp_path / "bins.glb"
    write_glb(str(path), [Node("WasteBins", [(model, 0)], inst), Node("Buildings", [(model, 0)])], [Material("M")])
    doc = _glb_doc(path)
    ranged = [n for n in doc["nodes"] if n.get("extras", {}).get("mapgen_range")]
    assert ranged and all(n["name"].startswith("WasteBins") for n in ranged)
    assert not any(n["name"] == "Buildings" and "mapgen_range" in n.get("extras", {}) for n in doc["nodes"])
    from pathlib import Path

    addon = Path(__file__).parent.parent / "docs/godot/addons/mapgen"
    assert (addon / "view_ranges.gd").exists() and "view_ranges.gd" in (addon / "plugin.gd").read_text()


# --------------------------------------------------------------- mapa en partes


def _flat_square(x0, y0, x1, y1, z=0.0):
    mesh = MeshBuilder()
    mesh.add([[x0, y0, z], [x1, y0, z], [x1, y1, z], [x0, y1, z]], [0, 0, 1], [0, 1, 2, 0, 2, 3], [[0, 0], [1, 0], [1, 1], [0, 1]])
    return mesh


def test_tile_grid_is_fixed_and_anchored_at_the_origin():
    from mapgen.tiles import Grid, tile_name

    grid = Grid((-200, -200, 200, 200), 100)
    assert grid.key(10, 10) == (0, 0) and grid.key(-10, 10) == (-1, 0) and grid.key(150, -150) == (1, -2)
    assert grid.key(203, -207) == (1, -2)  # lo que sobresale va a la baldosa del borde
    assert grid.box((-1, 0)) == (-100, 0, 0, 100)
    assert tile_name((3, -2)) == "3_m2"
    # La misma grilla sirve a un mapa vecino: sus baldosas son índices nuevos, no los mismos corridos.
    east = Grid((200, -200, 600, 200), 100)
    assert east.key(210, 10) == (2, 0) and east.box((2, 0)) == (200, 0, 300, 100)


def test_write_tiles_splits_everything_and_shares_textures(tmp_path):
    from mapgen import tiles

    ground = MeshBuilder()
    for x in range(-200, 200, 50):
        for y in range(-200, 200, 50):
            m = _flat_square(x, y, x + 50, y + 50)
            ground.add(*[m.arrays()[i] for i in (0, 1, 4, 2, 3)])
    tree = MeshBuilder()
    props.blob(tree, [0, 0, 3], [1, 1, 1], np.random.default_rng(0), (1, 1, 1))
    spots = np.array([[x, y, 0, 0, 1, 1] for x in (-150, -50, 50, 150) for y in (-150, 150)], dtype=float)
    signal = Node("TrafficLight_j000_p0_000", [(tree, 1)], placement=(120.0, -30.0, 0.0, 0.0))
    nodes = [
        Node("Terrain_0_0-col", [(ground, 0)]),
        Node("Markings", [(_flat_square(-20, -20, 20, 20, 0.1), 1)]),
        Node("Trees_broadleaf_1", [(tree, 1)], spots),
        Node("TrafficLights", children=[signal]),
        Node("LampLights", lights=[{"x": 10.0, "y": 10.0, "z": 8.0, "color": (1, 1, 1), "intensity": 100.0, "range": 20.0, "cone": 60.0},
                                   {"x": -110.0, "y": 10.0, "z": 8.0, "color": (1, 1, 1), "intensity": 100.0, "range": 20.0, "cone": 60.0}]),
    ]
    image = io.BytesIO()
    Image.new("RGB", (8, 8), (90, 120, 60)).save(image, format="JPEG")
    materials = [Material("Ground_Grass", image=image.getvalue(), repeat=True), Material("Props"), Material("Unused", image=b"no se usa")]
    folder = tmp_path / "map"
    manifest = tiles.write_tiles(str(folder), nodes, materials, 200.0, (-200, -200, 200, 200), {"origin_lat": 1.0})
    rows = {(r["x"], r["y"]): r for r in manifest["tiles"]}
    assert set(rows) == {(-1, -1), (-1, 0), (0, -1), (0, 0)}
    assert json.loads((folder / "tiles.json").read_text(encoding="utf-8"))["tile_size"] == 200.0
    assert rows[(-1, 0)]["min"] == [-200.0, 0.0, -200.0] and rows[(-1, 0)]["max"][0] == 0.0 and rows[(-1, 0)]["max"][2] == 0.0
    # No se pierde ni se repite nada: los triángulos de las partes suman los del mapa entero.
    assert sum(r["triangles"] for r in rows.values()) == 128 + 2 + 8 * 80 + 80
    # Una sola copia de cada textura usada, fuera de los .glb.
    assert sorted(p.name for p in (folder / "textures").iterdir()) == ["Ground_Grass.jpg"]
    names = {}
    for key, row in rows.items():
        doc = _glb_doc(folder / row["file"])
        assert all("uri" in img and "bufferView" not in img for img in doc.get("images", []))
        assert doc["images"][0]["uri"] == "textures/Ground_Grass.jpg"
        names[key] = [n["name"] for n in doc["nodes"]]
        assert "Terrain_0_0-col" in names[key] and "Trees_broadleaf_1" in names[key]
        far = _glb_doc(folder / row["lod"])
        # De lejos se conservan el suelo y dos árboles simplificados, sin colisión ni mobiliario.
        assert [n["name"] for n in far["nodes"]] == ["Terrain_0_0", "DistantGrove"]
        assert row["lod_triangles"] == 32 + 2 * 14
    assert "TrafficLight_j000_p0_000" in names[(0, -1)] and not any("TrafficLight_j000_p0_000" in v for k, v in names.items() if k != (0, -1))
    assert sum(name.startswith("LampLights_") for name in names[(0, 0)]) == 1 and sum(name.startswith("LampLights_") for name in names[(-1, 0)]) == 1
    # Cada triángulo va a la baldosa donde cae su centro.
    assert "Markings" in names[(0, -1)] and "Markings" in names[(-1, 0)] and "Markings" not in names[(0, 0)]


def test_generate_in_tiles(tmp_path, monkeypatch):
    monkeypatch.setattr(scene, "Fetcher", FakeFetcher)
    out = tmp_path / "m.glb"
    opts = scene.Options(lat=LAT, lon=LON, radius=120, output=str(out), cache_dir="", photos=False, landmarks=False, tiles=120.0, night_lights=True)
    summary = scene.generate(opts)
    assert summary["glb"] is None and not out.exists()
    info = summary["tiles"]
    assert info["count"] == 4 and info["with_lod"] == 4
    manifest = json.loads(open(info["manifest"], encoding="utf-8").read())
    assert sorted((r["x"], r["y"]) for r in manifest["tiles"]) == [(-1, -1), (-1, 0), (0, -1), (0, 0)]
    folder = tmp_path / "m"
    for row in manifest["tiles"]:
        assert (folder / row["file"]).stat().st_size == row["bytes"]
        doc = _glb_doc(folder / row["file"])
        assert any(n["name"].endswith("-col") for n in doc["nodes"])
        assert not any(n["name"].endswith("-col") for n in _glb_doc(folder / row["lod"])["nodes"])
    assert summary["stats"]["file_mb"] > 0
    assert json.loads(out.with_suffix(".json").read_text(encoding="utf-8"))["tiles"]["tile_size_m"] == 120.0


# ---------------------------------------------------------------- detalles de calle


def test_lane_tags_are_read_per_side_and_direction():
    from mapgen import roadmarks

    assert roadmarks.turn_lanes({"turn:lanes": "left|through;right"}, 1, True) == [frozenset({"left"}), frozenset({"through", "right"})]
    assert roadmarks.turn_lanes({"turn:lanes:backward": "slight_left|none"}, -1, False) == [frozenset({"left"}), frozenset()]
    assert roadmarks.turn_lanes({"turn:lanes": "none|none"}, 1, True) == [] and roadmarks.turn_lanes({}, 1, False) == []
    assert roadmarks.cycle_sides({"cycleway:both": "lane"}, False, True) == {"left": "lane", "right": "lane"}
    # En una vía de un sentido la ciclovía va al lado por el que se conduce; a contramano, al otro.
    assert roadmarks.cycle_sides({"cycleway": "lane"}, True, True) == {"left": "", "right": "lane"}
    assert roadmarks.cycle_sides({"cycleway": "lane"}, True, False) == {"left": "lane", "right": ""}
    assert roadmarks.cycle_sides({"cycleway": "opposite_lane", "cycleway:right": "track"}, True, True) == {"left": "lane", "right": "track"}
    assert roadmarks.cycle_sides({"cycleway:left": "separate", "cycleway": "shared_lane"}, False, True) == {"left": "", "right": ""}
    assert roadmarks.parking_sides({"parking:lane:both": "parallel"}) == {"left": "parallel", "right": "parallel"}
    assert roadmarks.parking_sides({"parking:left": "lane", "parking:left:orientation": "diagonal", "parking:right": "no"}) == {"left": "diagonal", "right": ""}
    assert roadmarks.bus_lanes({"bus:lanes": "yes|yes|designated"}, 1, True, 3, True) == [2]
    assert roadmarks.bus_lanes({"lanes:bus": "1"}, 1, True, 3, True) == [2] and roadmarks.bus_lanes({"lanes:bus": "1"}, 1, True, 3, False) == [0]
    assert roadmarks.bus_lanes({"busway:left": "lane"}, 1, True, 2, False) == [0] and roadmarks.bus_lanes({}, 1, True, 3, True) == []
    assert [roadmarks.max_speed({"maxspeed": v}) for v in ("50", "30 mph", "walk", "RU:urban", "")] == ["50", "30", "", "", ""]


def test_painted_figures_have_the_right_size_and_direction():
    from mapgen import roadmarks

    ahead = roadmarks.arrow({"through"}, 4.0)
    assert ahead.bounds[3] == pytest.approx(4.0) and abs(ahead.centroid.x) < 1e-6
    assert roadmarks.arrow({"left"}).bounds[0] < -1.0 < roadmarks.arrow({"left"}).bounds[2] < 0.2
    assert roadmarks.arrow({"right", "through"}).bounds[2] > 1.0 and roadmarks.arrow(set()).is_empty
    word = roadmarks.text("BUS")
    assert word.bounds[3] == pytest.approx(2.4, abs=0.05) and word.bounds[2] - word.bounds[0] == pytest.approx(3 * 0.5 + 2 * 0.22, abs=0.05)
    assert roadmarks.bicycle(1.3).bounds[2] - roadmarks.bicycle(1.3).bounds[0] == pytest.approx(1.3, abs=0.1)
    # ``place`` gira la figura al rumbo de quien avanza: hacia el este, la derecha queda al sur.
    moved = roadmarks.place(Point(1.0, 2.0), 10.0, 20.0, 1.0, 0.0)
    assert (moved.x, moved.y) == pytest.approx((12.0, 19.0))


def _street_scene(extra=(), rules=None, **avenue_tags):
    feats = [
        Feature("road", LineString([(-120, 0), (0, 0)]), {"highway": "primary", "lanes": "4", **avenue_tags}, 1),
        Feature("road", LineString([(0, 0), (120, 0)]), {"highway": "primary", "lanes": "4"}, 2),
        Feature("road", LineString([(0, -120), (0, 0)]), {"highway": "residential"}, 3),
        Feature("road", LineString([(0, 0), (0, 120)]), {"highway": "residential"}, 4),
        *extra,
    ]
    area = box(-130, -130, 130, 130)
    rules = {**(rules or {}), "signs": {"implied": "none", **(rules or {}).get("signs", {})}}  # sin PARE inferidos (ver test_signage)
    return streets.build_streets(feats, _flat(140.0), area, load_rules(overrides=rules), [], Polygon(), 8.0)


def _painted_area(out, colour=None):
    """Metros cuadrados de pintura (de un color, si se pide)."""
    pos, _, _, col, idx = out.meshes["Markings"].arrays()
    tri = pos[idx.reshape(-1, 3)]
    u, v = tri[:, 1, :2] - tri[:, 0, :2], tri[:, 2, :2] - tri[:, 0, :2]
    area = np.abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]) / 2
    if colour is not None:
        area = area[np.abs(col[idx.reshape(-1, 3)[:, 0]] - colour).max(axis=1) < 0.02]
    return float(area.sum())


def test_turn_arrows_stop_lines_and_signs_follow_tags_and_driving_side():
    from mapgen import roadmarks

    plain = _street_scene()
    arrows = _street_scene(**{"turn:lanes:forward": "left|through;right"})
    want = roadmarks.arrow({"left"}).area + roadmarks.arrow({"through", "right"}).area
    assert _painted_area(arrows) - _painted_area(plain) == pytest.approx(2 * want, rel=0.02)  # dos tandas: el tramo mide más de 70 m
    # PARE en la calle lateral: línea de detención en la mitad de quien llega y señal a su derecha, mirándolo.
    stop = [Feature("stop", Point(0, -14), {"highway": "stop"}, 9)]
    right = _street_scene(stop)
    line = load_rules()["markings"]["stop_line_width"] * (6.5 / 2 - 0.25)
    assert _painted_area(right) - _painted_area(plain) == pytest.approx(line, rel=0.05)
    (x, y, yaw, kind, _), = right.signs
    assert kind == "stop" and x > 3.0 and y == pytest.approx(-14.0) and yaw == pytest.approx(np.pi / 2)
    left = _street_scene(stop, {"driving_side": "left"})
    assert left.signs[0][0] < -3.0
    # CEDA EL PASO: línea segmentada; con ``signs.enabled`` en falso no hay señal.
    give = _street_scene([Feature("give_way", Point(0, -14), {"highway": "give_way"}, 9)], {"signs": {"enabled": False}})
    assert 0 < _painted_area(give) - _painted_area(plain) < line * 0.7 and give.signs == []
    # Velocidad máxima: una señal por sentido al entrar al tramo, sin repetirla cerca.
    speed = _street_scene(maxspeed="50")
    assert [(s[3], s[4]) for s in speed.signs] == [("speed", "50")] * 2
    assert speed.signs[0][1] < -7.0 < 7.0 < speed.signs[1][1]


def test_crosswalk_and_centre_line_styles_depend_on_the_country():
    rules = load_rules()
    crossing = [Feature("crossing", Point(-60, 0), {"highway": "crossing"}, 9)]
    signal = [Feature("crossing", Point(-60, 0), {"highway": "crossing", "crossing": "traffic_signals"}, 9)]
    assert streets.crosswalk_style({}, rules["markings"], {"crosswalk": "zebra", "crosswalk_signals": "lines"}, True) == "lines"
    assert streets.crosswalk_style({"crossing:markings": "ladder:skewed"}, rules["markings"], {}, False) == "ladder"
    assert streets.crosswalk_style({"crossing:markings": "dots"}, rules["markings"], {}, False) == "dashes"
    assert len(streets.crosswalk("zebra", 10.0, 3.0, 0.5, 0.5)) == 9 and len(streets.crosswalk("lines", 10.0, 3.0, 0.5, 0.5)) == 2
    yellow = np.array(rules["markings"]["yellow"])
    chile, usa = _street_scene(crossing, {"country": "CL"}), _street_scene(crossing, {"country": "US"})
    assert _painted_area(chile, yellow) == 0.0 and _painted_area(usa, yellow) > 20.0  # eje amarillo en Estados Unidos
    assert _painted_area(usa) > _painted_area(chile)  # la escalera suma dos líneas a las franjas
    assert _painted_area(_street_scene(signal, {"country": "US"})) < _painted_area(chile)  # con semáforo, solo dos líneas y la detención
    assert _painted_area(_street_scene(crossing, {"country": "US", "markings": {"centre_colour": "white"}}), yellow) == 0.0
    # El rebaje de solera abre la vereda frente al paso.
    assert not chile.sidewalks.contains(Point(-60, 7.9)) and chile.sidewalks.contains(Point(-50, 7.9))
    assert _street_scene(crossing, {"kerb_ramps": {"enabled": False}}).sidewalks.contains(Point(-60, 7.9))


def test_cycle_bus_and_parking_lanes_widen_and_colour_the_road():
    plain = _street_scene()
    tags = {"cycleway:both": "lane", "parking:right": "lane", "lanes:bus": "2"}
    out = _street_scene(rules={"country": "NL", "bus_lanes": {"colour": "red"}}, **tags)
    # Calzada: 13,8 m de pistas + 1,5 de ciclovía por lado + 2,2 de estacionamiento a la derecha.
    assert out.carriage.contains(Point(-60, 8.2)) and not out.carriage.contains(Point(-60, 8.6))
    assert out.carriage.contains(Point(-60, -10.4)) and not out.carriage.contains(Point(-60, -10.8))
    assert not plain.carriage.contains(Point(-60, 7.2)) and plain.meshes["ColouredLanes"].empty
    assert out.sidewalks.contains(Point(-60, -12.0)) and out.ground_offset([-60.0], [-9.0])[0] == 0.0
    pos, _, _, col, _ = out.meshes["ColouredLanes"].arrays()
    red = np.array(load_rules()["cycleways"]["colours"]["red"])
    assert np.abs(col - red).max() < 0.01 and pos[:, 1].max() == pytest.approx(8.4, abs=0.1) and pos[:, 1].min() == pytest.approx(-8.4, abs=0.1)
    # El asfalto deja libre lo que va de color: no hay dos superficies a la misma altura.
    road = out.meshes["Roads"].arrays()[0]
    assert not ((np.abs(road[:, 1]) > 7.2) & (np.abs(road[:, 1]) < 8.2) & (road[:, 0] < -20) & (road[:, 0] > -100)).any()
    assert _painted_area(out) > _painted_area(plain) + 30.0  # líneas, bicicletas, cajones y BUS
    # Contra una fachada no se ensancha.
    feats = [Feature("road", LineString([(-90, 0), (90, 0)]), {"highway": "residential", "parking:both": "lane"}, 1)]
    tight = streets.build_streets(feats, _flat(100.0), box(-95, -95, 95, 95), load_rules(), [box(-20, 4, 20, 30)], Polygon(), 8.0)
    assert tight.carriage.contains(Point(50, -5.0)) and not tight.carriage.contains(Point(50, 5.0))


def test_median_fills_the_gap_between_parallel_carriageways():
    feats = [
        Feature("road", LineString([(-120, -8), (120, -8)]), {"highway": "primary", "oneway": "yes", "lanes": "2"}, 1),
        Feature("road", LineString([(120, 8), (-120, 8)]), {"highway": "primary", "oneway": "yes", "lanes": "2"}, 2),
        Feature("road", LineString([(-120, 60), (120, 60)]), {"highway": "residential", "oneway": "yes"}, 3),  # lejos: no forma bandejón
    ]
    area = box(-130, -130, 130, 130)
    out = streets.build_streets(feats, _flat(140.0), area, load_rules(), [], Polygon(), 8.0)
    assert out.medians.area == pytest.approx(240 * (16 - 7.2), rel=0.05)
    assert out.medians.contains(Point(0, 0)) and not out.medians.intersects(out.carriage.buffer(-0.1)) and not out.medians.contains(Point(0, 30))
    assert not out.meshes["Medians"].empty and out.ground_offset([0.0], [0.0])[0] == pytest.approx(0.2)  # pasto, a la altura de la solera
    assert not out.sidewalks.contains(Point(0, 0))
    # Un edificio en medio: no es un bandejón. Y la regla se puede apagar.
    built = streets.build_streets(feats, _flat(140.0), area, load_rules(), [box(-10, -2, 10, 2)], Polygon(), 8.0)
    off = streets.build_streets(feats, _flat(140.0), area, load_rules(overrides={"medians": {"enabled": False}}), [], Polygon(), 8.0)
    assert built.medians.is_empty and off.medians.is_empty
    narrow = streets.build_streets(feats[:2], _flat(140.0), area, load_rules(overrides={"medians": {"grass_from": 20.0}}), [], Polygon(), 8.0)
    assert narrow.meshes["Medians"].empty and narrow.sidewalks.contains(Point(0, 0))  # angosto: de hormigón


def test_signs_share_one_atlas_and_face_the_driver():
    from mapgen import signs

    rows = [(10.0, 0.0, 0.0, "stop", ""), (20.0, 0.0, np.pi / 2, "give_way", ""), (30.0, 0.0, 0.0, "speed", "50"), (40.0, 0.0, 0.0, "speed", "50")]
    poles, plates, atlas = signs.build(rows, np.zeros(4), load_rules(overrides={"country": "CL"}))
    image = Image.open(io.BytesIO(atlas))
    assert image.mode == "RGBA" and image.size == (3 * signs.TILE, 2 * signs.TILE)  # tres dibujos y sus reversos
    assert plates.triangle_count == 4 * 4 and poles.triangle_count == 4 * 8
    pos, nrm, uv, _, _ = plates.arrays()
    assert nrm[0] == pytest.approx([-1, 0, 0]) and nrm[4] == pytest.approx([1, 0, 0])  # frente contra el avance, reverso a favor
    assert pos[:4, 2].mean() == pytest.approx(2.2) and 0 <= uv.min() and uv.max() <= 1
    assert np.array(signs.draw_tile("stop", "PARE"))[20, 64, :3] == pytest.approx([200, 30, 35], abs=12)
    # Estados Unidos: rectángulo blanco en vez de disco rojo.
    assert np.array(signs.draw_tile("speed_mutcd", "25"))[4, 64, 3] > 200 and np.array(signs.draw_tile("speed_vienna", "50"))[4, 4, 3] == 0


# ---------------------------------------------------------------- ferrocarril


def _rail_scene(feats, rules=None, with_streets=True):
    from mapgen import rails

    area = box(-130, -130, 130, 130)
    hf = _flat(140.0)
    rules = load_rules(overrides=rules)
    tracks = rails.plan(feats, rules)
    built = streets.build_streets(feats, hf, area, rules, [], Polygon(), 8.0, reserved=rails.corridor(tracks)) if with_streets else None
    return rails.build(tracks, feats, hf, area, rules, 8.0, built), built


def test_track_has_two_rails_at_its_gauge_on_ballast_and_sleepers():
    from mapgen import rails

    feats = [
        Feature("rail", LineString([(-120, 0), (120, 0)]), {"railway": "rail", "gauge": "1067"}, 1),
        Feature("rail", LineString([(-120, 30), (120, 30)]), {"railway": "rail", "tracks": "2"}, 2),
        Feature("rail", LineString([(-120, 60), (120, 60)]), {"railway": "subway", "tunnel": "yes"}, 3),
        Feature("rail", LineString([(-120, 80), (120, 80)]), {"railway": "abandoned"}, 4),
    ]
    tracks = rails.plan(feats, load_rules())
    assert sorted((t.gauge, round(t.line.coords[0][1], 1)) for t in tracks) == [(1.067, 0.0), (1.435, 28.0), (1.435, 32.0)]
    out, _ = _rail_scene(feats, with_streets=False)
    assert out.length == pytest.approx(3 * 240, abs=1) and out.sleepers == pytest.approx(3 * 240 / 0.6, abs=3)
    steel = out.meshes["RailSteel"].arrays()[0]
    narrow = steel[(np.abs(steel[:, 1]) < 5) & (steel[:, 2] > steel[:, 2].max() - 0.01)]
    # Caras internas de los rieles a media trocha del eje; las cabezas, 7 cm más afuera.
    assert np.abs(narrow[:, 1]).min() == pytest.approx(1.067 / 2, abs=0.005) and np.abs(narrow[:, 1]).max() == pytest.approx(1.067 / 2 + 0.07, abs=0.005)
    top = rails.BASE + 0.3 + rails.SLEEPER_TOP + rails.RAIL_HEIGHT
    assert steel[:, 2].max() == pytest.approx(top, abs=0.01) and out.tracks[0].height([0.0], [0.0])[0] == pytest.approx(top, abs=0.01)
    ballast = out.meshes["Ballast"].arrays()[0]
    assert ballast[:, 2].max() == pytest.approx(rails.BASE + 0.3, abs=0.01) and ballast[:, 2].min() < 0.0  # el talud baja hasta el terreno
    assert not out.textured_sleepers and out.meshes["Sleepers"].triangle_count == out.sleepers * 6
    assert out.footprint.contains(Point(0, 0)) and not out.footprint.contains(Point(0, 15))
    # Muchos durmientes: pasan a ser una textura calada, dos triángulos por tramo.
    painted, _ = _rail_scene(feats, {"rails": {"max_sleeper_meshes": 100}}, with_streets=False)
    assert painted.textured_sleepers and painted.meshes["Sleepers"].triangle_count < 300
    assert Image.open(io.BytesIO(rails.sleeper_texture([0.6, 0.6, 0.6]))).mode == "RGBA"


def test_level_crossing_and_tram_run_flush_with_the_road():
    from mapgen import rails

    feats = [
        Feature("rail", LineString([(-120, 0), (120, 0)]), {"railway": "rail"}, 1),
        Feature("road", LineString([(0, -120), (0, 120)]), {"highway": "secondary", "sidewalk": "both"}, 2),
        Feature("rail", LineString([(1.5, -120), (1.5, 0), (60, 60), (120, 60)]), {"railway": "tram"}, 3),
    ]
    out, built = _rail_scene(feats)
    train, tram = out.tracks
    flush = rails.BASE + rails.FLUSH
    assert train.height([0.0], [0.0])[0] == pytest.approx(flush, abs=0.01)  # paso a nivel: a ras, sobre la pintura
    assert train.height([60.0], [0.0])[0] == pytest.approx(rails.BASE + 0.3 + rails.SLEEPER_TOP + rails.RAIL_HEIGHT, abs=0.01)
    assert tram.rail_top.max() == pytest.approx(flush, abs=0.01)
    ballast = out.meshes["Ballast"].arrays()[0]
    assert np.abs(ballast[:, 0]).min() > 4.0  # nada de balasto sobre la calzada
    # El tranvía corre sobre la calzada sin losa, y fuera de ella sobre la suya; la vereda le deja el paso.
    slab = out.meshes["TramBed"].arrays()[0]
    assert slab[:, 0].min() > 4.0 and slab[:, 2].max() < flush
    assert not built.sidewalks.intersects(train.line.buffer(1.0)) and built.sidewalks.contains(Point(6.5, 30))


def test_rail_bridge_rises_over_the_road_and_the_embankment_spreads_the_climb():
    feats = [
        Feature("rail", LineString([(-120, 0), (-20, 0)]), {"railway": "rail"}, 1),
        Feature("rail", LineString([(-20, 0), (20, 0)]), {"railway": "rail", "bridge": "yes", "layer": "1"}, 2),
        Feature("rail", LineString([(20, 0), (120, 0)]), {"railway": "rail"}, 3),
        Feature("rail", LineString([(-120, 5), (120, 5)]), {"railway": "rail", "bridge": "viaduct"}, 4),  # paralela: mismo viaducto
        Feature("road", LineString([(0, -40), (0, 120)]), {"highway": "secondary"}, 5),
        Feature("rail", LineString([(-120, -60), (120, -60)]), {"railway": "rail", "bridge": "yes"}, 6),  # no cruza nada: a nivel
    ]
    out, _ = _rail_scene(feats)
    before, bridge, after, beside, low = out.tracks
    base = bridge.height([0.0], [0.0])[0]
    assert base == pytest.approx(bridges.CLEARANCE + 0.55, abs=0.1)
    # Baja al 3 %: a 100 m del puente todavía va 2,5 m arriba.
    assert after.height([120.0], [0.0])[0] == pytest.approx(base - 3.0, abs=0.15) and before.height([-70.0], [0.0])[0] == pytest.approx(base - 1.5, abs=0.15)
    assert low.rail_top.max() < 0.6 and beside.rail_top.min() == pytest.approx(base, abs=0.05)
    assert len(out.spans) == 5
    structure = out.meshes["RailBridges"].arrays()[0]
    assert structure[:, 2].max() == pytest.approx(bridges.CLEARANCE + bridges.PARAPET, abs=0.2)
    # Entre las dos vías del viaducto no hay baranda.
    assert out.spans[1].open_left.all() and not out.spans[1].open_right.any()
    flat, _ = _rail_scene(feats, {"rails": {"max_grade": 0.1}})
    assert flat.tracks[2].height([120.0], [0.0])[0] < 0.6


def test_platforms_stand_above_the_nearest_rail_with_an_edge_line():
    from mapgen import rails

    feats = [
        Feature("rail", LineString([(-120, 0), (120, 0)]), {"railway": "rail"}, 1),
        Feature("platform", box(-50, 2, 50, 6), {"railway": "platform"}, 2),
        Feature("platform", LineString([(-50, 40), (50, 40)]), {"public_transport": "platform", "bus": "yes"}, 3),  # parada de bus
        Feature("platform", box(-50, -8, 50, -4), {"railway": "platform", "level": "-1"}, 4),  # subterráneo
        Feature("rail", LineString([(-120, 80), (120, 80)]), {"railway": "tram"}, 5),
        Feature("platform", LineString([(-30, 82.5), (30, 82.5)]), {"public_transport": "platform"}, 6),
    ]
    out, _ = _rail_scene(feats, with_streets=False)
    assert out.platforms == 2
    pos = out.meshes["Platforms"].arrays()[0]
    rail_top = rails.BASE + 0.3 + rails.SLEEPER_TOP + rails.RAIL_HEIGHT
    assert pos[pos[:, 1] < 20][:, 2].max() == pytest.approx(rail_top + 0.9, abs=0.01)
    assert pos[pos[:, 1] > 20][:, 2].max() == pytest.approx(rails.BASE + rails.FLUSH + 0.3, abs=0.01)  # andén bajo del tranvía
    assert pos[:, 1].min() == pytest.approx(2.0) and pos[:, 1].max() == pytest.approx(84.0)
    edge = out.meshes["PlatformEdges"].arrays()
    assert edge[0][edge[0][:, 1] < 20][:, 1].max() < 3.5 and edge[3][0] == pytest.approx([0.95, 0.72, 0.10])  # solo del lado de la vía
    none, _ = _rail_scene(feats, {"rails": {"platform_edge": "none", "platform_height": 0.5}}, with_streets=False)
    assert none.meshes["PlatformEdges"].empty and none.meshes["Platforms"].arrays()[0][:, 2].max() == pytest.approx(rail_top + 0.5, abs=0.01)


def test_generate_with_rails_signs_and_country_style(tmp_path, monkeypatch):
    def with_rail(self, urls, data, **kwargs):
        osm = fake_osm()
        osm["elements"] += [
            {"type": "area", "id": 90, "tags": {"ISO3166-1": "US"}},
            {"type": "way", "id": 91, "tags": {"railway": "rail", "gauge": "1435"}, "geometry": [_node(LAT - 0.0015, LON - 0.002), _node(LAT - 0.0015, LON + 0.002)]},
            {"type": "way", "id": 92, "tags": {"railway": "platform"}, "geometry": _square(LAT - 0.00148, LON + 0.0002, 0.0001)},
            {"type": "node", "id": 93, "lat": LAT + 0.0005, "lon": LON - 0.0003, "tags": {"highway": "stop", "direction": "forward"}},
            {"type": "way", "id": 94, "tags": {"highway": "secondary", "maxspeed": "25 mph", "cycleway:both": "lane"},
             "geometry": [_node(LAT + 0.0016, LON - 0.002), _node(LAT + 0.0016, LON - 0.0003), _node(LAT + 0.0016, LON + 0.002)]},
        ]
        return json.dumps(osm).encode()

    monkeypatch.setattr(FakeFetcher, "post_form", with_rail)
    monkeypatch.setattr(scene, "Fetcher", FakeFetcher)
    out = tmp_path / "map.glb"
    summary = scene.generate(scene.Options(lat=LAT, lon=LON, radius=200, output=str(out), resolution=2.0, chunk_size=400, rules={"context": "urban"}))
    stats = summary["stats"]
    assert stats["rail_m"] == pytest.approx(374, abs=6) and stats["platforms"] == 1 and stats["signs"] == 3 and stats["rail_bridges"] == 0
    doc = read_glb(out)
    names = {n["name"] for n in doc["nodes"]}
    assert {"Ballast-col", "Sleepers", "RailSteel", "Platforms-col", "PlatformEdges", "Signs", "ColouredLanes-col"} <= names and "Rails" not in names
    materials = {m["name"]: m for m in doc["materials"]}
    assert materials["Signs"]["alphaMode"] == "MASK" and materials["RailSteel"]["pbrMetallicRoughness"]["metallicFactor"] > 0.5
    meta = json.loads(out.with_suffix(".json").read_text(encoding="utf-8"))
    kinds = sorted((row[4], row[5]) for row in meta["furniture"]["signs"])
    assert kinds == [("speed", "25"), ("speed", "25"), ("stop", "")]
    feats = parse_osm(with_rail(None, None, None) and json.loads(with_rail(None, None, None)), Projection(LAT, LON))
    assert {"platform", "stop", "rail"} <= {f.kind for f in feats}
    # sin ferrocarril: ni vías ni andenes en el modelo, pero su franja sigue libre
    out2 = tmp_path / "sin_vias.glb"
    summary = scene.generate(scene.Options(lat=LAT, lon=LON, radius=200, output=str(out2), resolution=2.0, chunk_size=400, rules={"context": "urban"}, rails=False))
    assert summary["stats"]["rail_m"] == 0 and summary["stats"]["platforms"] == 0 and summary["stats"]["rail_bridges"] == 0
    names = {n["name"] for n in read_glb(out2)["nodes"]}
    assert not {"Ballast-col", "Sleepers", "RailSteel", "Platforms-col", "PlatformEdges"} & names and "Signs" in names


def test_tram_on_a_road_bridge_rides_on_its_deck():
    from mapgen import rails

    river = box(-10, -130, 10, 130)
    feats = []
    for number, (x0, x1, extra) in enumerate(((-120, -20, {}), (-20, 20, {"bridge": "yes", "layer": "1"}), (20, 120, {}))):
        feats.append(Feature("road", LineString([(x0, 0), (x1, 0)]), {"highway": "secondary", **extra}, number))
        feats.append(Feature("rail", LineString([(x0, 0), (x1, 0)]), {"railway": "tram", **extra}, 10 + number))
    area = box(-130, -130, 130, 130)
    rules = load_rules()
    tracks = rails.plan(feats, rules)
    built = streets.build_streets(feats, _flat(140.0), area, rules, [], river, 8.0, reserved=rails.corridor(tracks))
    out = rails.build(tracks, feats, _flat(140.0), area, rules, 8.0, built, river)
    deck = built.spans[0].height([0.0], [0.0])[0]
    assert deck > 1.5 and out.spans == [] and out.meshes["RailBridges"].empty  # usa el puente de la calle, no uno propio
    assert out.tracks[1].height([0.0], [0.0])[0] == pytest.approx(deck + rails.FLUSH, abs=0.03)
    assert out.tracks[0].height([-110.0], [0.0])[0] == pytest.approx(rails.BASE + rails.FLUSH, abs=0.03)
    assert out.meshes["TramBed"].empty  # todo el recorrido va sobre calzada


def test_repeated_objects_collide_as_simple_boxes():
    from mapgen import colliders

    car = MeshBuilder()
    props.blob(car, [0, 0, 0.7], [2.2, 0.9, 0.7], np.random.default_rng(0), (1, 1, 1))  # ~4,4 x 1,8 x 1,4 m
    tree = MeshBuilder()
    props.blob(tree, [0, 0, 6.0], [3.0, 3.0, 4.0], np.random.default_rng(1), (0, 1, 0))  # una copa de 10 m de alto
    rows = np.array([[10.0, 5.0, 2.0, np.pi / 2, 1.0, 1.0], [30.0, 5.0, 2.0, 0.0, 1.0, 1.0]])
    nodes = [Node("ParkedCars_2", [(car, 0)], rows), Node("Trees_broadleaf_1", [(tree, 0)], rows[:1]), Node("Grass_lawn", [(car, 0)], rows)]
    boxes = colliders.boxes(nodes)
    assert len(boxes) == 5  # dos autos (carrocería y cabina) y un árbol; el pasto no choca
    body, cabin, trunk = boxes[:2], boxes[2:4], boxes[4]
    assert np.allclose(body[0, :2], (10.0, 5.0), atol=0.3) and abs(body[0, 4] - 2.2) < 0.3
    # La cabina va sobre la carrocería, es más corta que ella y entre las dos llegan al techo.
    assert np.allclose(cabin[:, 2], body[:, 2] + body[:, 6]) and (cabin[:, 4] < body[:, 4]).all()
    assert body[0, 6] + cabin[0, 6] > 1.2
    assert trunk[4] < 0.4 and trunk[6] <= colliders.TRUNK_HEIGHT + 1e-6  # el tronco, no la copa
    node = colliders.node(nodes, 0)
    assert node.name.endswith("-colonly") and node.primitives[0][0].arrays()[0].shape[0] == 5 * 8
    from mapgen.gltf import split_node

    pieces = split_node(Node("PropColliders-colonly", [(colliders.mesh(np.array([[5.0, 5, 0, 0, 1, 1, 2], [550.0, 5, 0, 0, 1, 1, 2]])), 0)]), 100.0)
    assert len(pieces) == 2 and all(p.name.endswith("-colonly") for p in pieces)


def test_rail_embankments_are_earth_where_there_is_room_and_walls_in_the_city():
    feats = [
        Feature("rail", LineString([(-120, 0), (-20, 0)]), {"railway": "rail"}, 1),
        Feature("rail", LineString([(-20, 0), (20, 0)]), {"railway": "rail", "bridge": "yes", "layer": "1"}, 2),
        Feature("rail", LineString([(20, 0), (120, 0)]), {"railway": "rail"}, 3),
        Feature("road", LineString([(0, -40), (0, 120)]), {"highway": "secondary"}, 5),
    ]
    out, _ = _rail_scene(feats)
    earth = out.meshes["Embankments"].arrays()[0]
    assert len(earth) and earth[:, 2].min() < 0.5 and np.abs(earth[:, 0]).min() > 15.0  # taludes al pie, lejos de la calle
    walls = out.meshes["RailBridges"].arrays()[0]
    assert np.abs(walls[:, 0]).max() < 60.0  # los muros quedan junto al puente, donde la calle no deja lugar
    # Con edificios pegados a la vía de un lado, el terraplén de ese tramo vuelve a ser muro.
    built = feats + [Feature("building", box(-110, 4, -30, 20), {"building": "yes"}, 9)]
    out, _ = _rail_scene(built)
    earth = out.meshes["Embankments"].arrays()[0]
    assert not len(earth) or not np.any((earth[:, 0] < -35.0) & (earth[:, 0] > -105.0))


def test_a_road_alongside_the_track_does_not_sink_it():
    # Una avenida que corre a pocos metros de la vía no es un paso a nivel: durmientes y balasto completos.
    feats = [
        Feature("rail", LineString([(-120, 0), (120, 0)]), {"railway": "rail"}, 1),
        Feature("road", LineString([(-120, 9), (120, 9)]), {"highway": "primary", "lanes": "3"}, 2),
        Feature("road", LineString([(60, -120), (60, 120)]), {"highway": "secondary"}, 3),
    ]
    out, built = _rail_scene(feats)
    track = out.tracks[0]
    assert not built.carriage.is_empty and built.carriage.distance(LineString([(-120, 0), (40, 0)])) < 6.0
    beside = (track.xy[:, 0] > -100) & (track.xy[:, 0] < 40)
    assert (track.proud[beside] > 0.99).all()
    assert track.proud[np.abs(track.xy[:, 0] - 60) < 1].max() < 0.05  # el cruce sí queda a ras


@pytest.mark.parametrize("mode", ["tiled", "satellite"])
def test_grass_imagery_preserves_explicit_roofs(tmp_path, monkeypatch, mode):
    ways = [
        {"type": "way", "id": 81 + i, "geometry": _square(LAT, LON + (i - 1) * .00035),
         "tags": {"building": "school", "height": "7", "roof:shape": "flat", **tags}}
        for i, tags in enumerate([{}, {"roof:green": "yes"}, {"roof:colour": "#008000"}])
    ]

    class Rooftops(FakeFetcher):
        def post_form(self, *args, **kwargs):
            return json.dumps({"elements": ways}).encode()

    monkeypatch.setattr(scene, "Fetcher", Rooftops)
    out = tmp_path / "roofs.glb"
    meta = scene.generate(scene.Options(
        lat=LAT, lon=LON, radius=70, output=str(out), cache_dir=str(tmp_path), ground=mode,
        flat=True, resolution=3, texture_size=256, download_textures=False, trees=False,
        ml_buildings=False, photos=False, roads=False, rules={"context": "urban"},
    ))
    details = meta["stats"]["building_details"]
    assert details["roofs_estimated"] == 1
    assert details["roof_green"] == 1
    assert b"Roof_Green" in out.read_bytes()
