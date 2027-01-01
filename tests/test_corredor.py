"""Pruebas del modo corredor, sin red: una línea recta de 900 m con datos sintéticos."""

import json
import struct

import numpy as np
import pytest
import shapely
import shapely.ops
from shapely.geometry import Polygon, box

from mapgen import corridor, scene
from mapgen.geo import Projection
from mapgen.gltf import MeshBuilder

from tests.test_mapgen import FakeFetcher, _node

LAT, LON = -33.5, -70.6
PROJ = Projection(LAT, LON)
LINE = np.array([[LAT, LON], [LAT + 0.0081, LON]])  # 900 m hacia el norte


def _geo(x, y):
    lat, lon = PROJ.to_geo(x, y)
    return _node(float(lat), float(lon))


def _rect(x0, y0, x1, y1):
    return [_geo(x0, y0), _geo(x1, y0), _geo(x1, y1), _geo(x0, y1), _geo(x0, y0)]


def corridor_osm():
    elements = [
        {"type": "way", "id": 1, "tags": {"highway": "residential", "name": "Avenida del Eje"}, "geometry": [_geo(12, -150), _geo(12, 1050)]},
        {"type": "way", "id": 2, "tags": {"highway": "residential", "name": "Calle del Corte"}, "geometry": [_geo(-200, 280), _geo(200, 320)]},
        {"type": "way", "id": 3, "tags": {"highway": "residential", "name": "Calle Norte"}, "geometry": [_geo(-200, 700), _geo(200, 700)]},
        # Un edificio a caballo del corte entre el primer tramo y el segundo (y = 300) y otro que cruza el borde de la franja.
        {"type": "way", "id": 10, "tags": {"building": "yes", "building:levels": "4"}, "geometry": _rect(-50, 270, -25, 345)},
        {"type": "way", "id": 11, "tags": {"building": "yes", "building:levels": "2"}, "geometry": _rect(48, 440, 80, 460)},
        # Fuera de la franja: no debe salir.
        {"type": "way", "id": 12, "tags": {"building": "yes"}, "geometry": _rect(120, 500, 140, 520)},
        {"type": "way", "id": 20, "tags": {"barrier": "wall"}, "geometry": [_geo(-40, 560), _geo(-40, 640)]},
    ]
    number = 100
    for y in range(-40, 950, 45):
        elements.append({"type": "way", "id": number, "tags": {"building": "house"}, "geometry": _rect(30, y, 42, y + 12)})
        elements.append({"type": "node", "id": number + 1, "lat": _geo(-20, y + 3)["lat"], "lon": _geo(-20, y + 3)["lon"], "tags": {"natural": "tree"}})
        number += 2
    # Árboles justo sobre el corte y = 600.
    for x in (-30, -10, 25):
        elements.append({"type": "node", "id": number, "lat": _geo(x, 600.0)["lat"], "lon": _geo(x, 600.0)["lon"], "tags": {"natural": "tree"}})
        number += 1
    return {"elements": elements}


class CorridorFetcher(FakeFetcher):
    def post_form(self, urls, data, **kwargs):
        return json.dumps(corridor_osm()).encode()


def test_path_formats(tmp_path):
    geojson = {"type": "FeatureCollection", "features": [{"type": "Feature", "geometry": {"type": "LineString", "coordinates": [[LON, LAT], [LON, LAT + 0.01]]}}]}
    lines = corridor.parse_path(json.dumps(geojson))
    assert len(lines) == 1 and lines[0][0].tolist() == [LAT, LON]  # GeoJSON viene lon, lat
    multi = {"type": "MultiLineString", "coordinates": [[[LON, LAT], [LON, LAT + 0.01]], [[LON + 0.01, LAT], [LON + 0.02, LAT]]]}
    assert len(corridor.parse_path(json.dumps(multi))) == 2
    assert corridor.parse_path(json.dumps([[LAT, LON], [LAT + 0.01, LON]]))[0].shape == (2, 2)
    assert corridor.parse_path(f"lat,lon\n{LAT},{LON}\n{LAT + 0.01},{LON}\n")[0][1, 0] == pytest.approx(LAT + 0.01)
    with pytest.raises(ValueError):
        corridor.parse_path(json.dumps({"type": "Point", "coordinates": [LON, LAT]}))
    with pytest.raises(ValueError):
        corridor.parse_path(json.dumps([[-120.5, 40.0], [-120.5, 40.01]]))  # lat y lon al revés
    assert corridor.parse_ranges("1200-1850, 4000-4600") == [(1200.0, 1850.0), (4000.0, 4600.0)]
    with pytest.raises(ValueError):
        corridor.parse_ranges("desde aquí")


def test_plan_splits_the_strip_without_overlaps_and_skips_ranges():
    layout = corridor.plan([LINE], width=60, chunk=300)
    assert [(p.start, p.end) for p in layout.parts] == [(0.0, 300.0), (300.0, 600.0), (600.0, pytest.approx(901.7, abs=1))]
    total = sum(p.clip.area for p in layout.parts)
    assert total == pytest.approx(layout.strip.area, rel=1e-6)
    assert shapely.unary_union([p.clip for p in layout.parts]).area == pytest.approx(total, rel=1e-6)  # sin traslapes
    # El corte entre tramos es perpendicular al eje, justo donde cambia el tramo.
    assert layout.parts[0].clip.bounds[3] == pytest.approx(300.0, abs=0.01) and layout.parts[1].clip.bounds[1] == pytest.approx(300.0, abs=0.01)
    for part in layout.parts:
        # Las esquinas del cuadrado de trabajo caen en la grilla común, y el cuadrado cubre el tramo con margen.
        corner = np.array(part.centre) - part.radius
        assert np.allclose(corner / 64.0, np.round(corner / 64.0))
        assert box(*corner, *(np.array(part.centre) + part.radius)).contains(part.clip.buffer(corridor.MARGIN - 1))
    # En una línea con curvas cada tramo queda pegado a su trecho de eje, y la franja se reparte entera.
    bend = np.array([[LAT, LON], [LAT + 0.004, LON], [LAT + 0.006, LON + 0.004], [LAT + 0.006, LON + 0.012]])
    curved = corridor.plan([bend], width=80, chunk=250)
    assert sum(p.clip.area for p in curved.parts) == pytest.approx(curved.strip.area, rel=1e-6)
    for part in curved.parts:
        stretch = shapely.ops.substring(curved.lines[0], part.start, part.end)
        assert part.clip.buffer(-1).within(stretch.buffer(81)), part.name
    skipping = corridor.plan([LINE], width=60, chunk=300, skip=[(250, 650)])
    assert shapely.unary_union([p.clip for p in skipping.parts]).intersection(box(-100, 255, 100, 645)).area < 1.0
    assert [p.start for p in skipping.parts] == [0.0, 600.0] and skipping.strip.area < layout.strip.area  # el tramo del medio desaparece entero
    hole = [np.array([[LAT + 0.0030, LON - 0.002], [LAT + 0.0030, LON + 0.002], [LAT + 0.0050, LON + 0.002], [LAT + 0.0050, LON - 0.002]])]
    assert corridor.plan([LINE], width=60, chunk=300, skip_polygons=[hole]).strip.area < layout.strip.area - 20000


def test_clip_mesh_cuts_triangles_exactly_and_keeps_heights():
    mesh = MeshBuilder()
    xy = np.array([[0, 0], [10, 0], [10, 10], [0, 10]], dtype=float)
    mesh.add(np.column_stack([xy, xy[:, 0] * 0.5]), (0, 0, 1), [0, 1, 2, 0, 2, 3], xy / 4.0)
    left, right = Polygon([(-1, -1), (3.3, -1), (6.1, 11), (-1, 11)]), Polygon([(3.3, -1), (11, -1), (11, 11), (6.1, 11)])

    def area(m):
        pos, _, _, _, idx = m.arrays()
        a, b, c = (pos[idx.reshape(-1, 3)[:, k]] for k in range(3))
        cross = np.cross(b - a, c - a)
        assert (cross[:, 2] > 0).all()  # siguen mirando hacia arriba
        return float(np.abs(cross[:, 2]).sum() / 2)

    a, b = corridor.clip_mesh(mesh, left), corridor.clip_mesh(mesh, right)
    assert area(a) + area(b) == pytest.approx(100.0, abs=1e-4)
    for part in (a, b):
        pos, _, uv, _, _ = part.arrays()
        assert np.allclose(pos[:, 2], pos[:, 0] * 0.5, atol=1e-5) and np.allclose(uv, pos[:, :2] / 4.0, atol=1e-5)
    assert corridor.clip_mesh(mesh, box(20, 20, 30, 30)).empty
    # Un muro vertical de 10 m se corta por donde su traza cruza el borde, y conserva su alto.
    wall = MeshBuilder()
    wall.add([[0, 5, 0], [10, 5, 0], [10, 5, 2], [0, 5, 2]], (0, 1, 0), [0, 1, 2, 0, 2, 3])
    pos, _, _, _, idx = corridor.clip_mesh(wall, box(-1, -1, 4, 11)).arrays()
    a, b, c = (pos[idx.reshape(-1, 3)[:, k]] for k in range(3))
    assert np.linalg.norm(np.cross(b - a, c - a), axis=1).sum() / 2 == pytest.approx(8.0, abs=1e-4)
    assert pos[:, 0].max() == pytest.approx(4.0) and pos[:, 2].max() == pytest.approx(2.0) and np.allclose(pos[:, 1], 5.0)


def _positions(path):
    """Vértices de cada nodo de un .glb, en ejes de Godot."""
    data = path.read_bytes()
    size = struct.unpack_from("<I", data, 12)[0]
    doc = json.loads(data[20 : 20 + size])
    blob = data[20 + size + 8 :]
    out = {}
    for node in doc["nodes"]:
        if "mesh" not in node:
            continue
        parts = []
        for prim in doc["meshes"][node["mesh"]]["primitives"]:
            acc = doc["accessors"][prim["attributes"]["POSITION"]]
            view = doc["bufferViews"][acc["bufferView"]]
            start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
            parts.append(np.frombuffer(blob, np.float32, acc["count"] * 3, start).reshape(-1, 3))
        out[node["name"]] = np.concatenate(parts)
    return doc, out


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    folder = tmp_path_factory.mktemp("corredor")
    mp = pytest.MonkeyPatch()
    mp.setattr(scene, "Fetcher", CorridorFetcher)
    mp.setattr("mapgen.fetch.Fetcher", CorridorFetcher)
    opts = scene.Options(lat=0, lon=0, output=str(folder / "linea"), resolution=2.0, photos=False, landmarks=False, ml_buildings=False,
                         rules={"context": "urban"}, download_textures=False, texture_size=64, rails=False)  # fmt: skip
    seen = []
    index = corridor.generate_corridor(opts, [LINE], width=60, chunk=300, progress=lambda f, m: seen.append((f, m)))
    mp.undo()
    return folder / "linea", index, seen


def test_corridor_writes_one_piece_per_stretch_and_an_index(built):
    folder, index, seen = built
    assert [f for f, _ in seen] == sorted(f for f, _ in seen) and seen[-1][0] == 1.0 and "Tramo 2/3" in "".join(m for _, m in seen)
    stored = json.loads((folder / "corredor.json").read_text(encoding="utf-8"))
    assert stored["format"] == "mapgen-corridor" and stored["origin"]["lat"] == LAT and stored["width_m"] == 60
    assert [(p["from_m"], p["to_m"]) for p in stored["pieces"]][:2] == [(0.0, 300.0), (300.0, 600.0)] and len(stored["pieces"]) == 3
    for piece in stored["pieces"]:
        for key in ("file", "lod", "metadata", "graph"):
            assert (folder / piece[key]).is_file(), piece[key]
        lat, lon = PROJ.to_geo(piece["offset"][0], -piece["offset"][2])
        assert piece["origin"]["lat"] == pytest.approx(float(lat), abs=1e-7) and piece["origin"]["lon"] == pytest.approx(float(lon), abs=1e-7)
        assert piece["min"][0] >= -61 and piece["max"][0] <= 61  # la caja, en metros del origen común
        meta = json.loads((folder / piece["metadata"]).read_text(encoding="utf-8"))
        assert meta["corridor"]["offset"] == piece["offset"] and meta["options"]["rails"] is False
    assert (folder / "textures").is_dir() and index["bytes"] > 0
    assert stored["pieces"][0]["offset"] != stored["pieces"][1]["offset"]


def _global(folder, index, layer, key="trees"):
    rows = []
    for piece in index["pieces"]:
        meta = json.loads((folder / piece["metadata"]).read_text(encoding="utf-8"))
        items = meta[layer] if key is None else meta[layer]
        for item in items if isinstance(items, list) else [v for values in items.values() for v in values]:
            rows.append((piece["id"], item[0] + piece["offset"][0], -(item[2] + piece["offset"][2])))
    return rows


def test_nothing_is_duplicated_between_pieces(built):
    folder, index, _ = built
    trees = _global(folder, index, "trees")
    spots = np.round([(x, y) for _, x, y in trees], 1)
    assert len(spots) == len(np.unique(spots, axis=0)) and len(spots) >= 20
    assert all(abs(x) <= 60.5 for _, x, _ in trees)
    # Los tres árboles sobre el corte y = 600 están una sola vez.
    assert sum(1 for _, x, y in trees if abs(y - 600.0) < 0.2) == 3
    lamps = np.round([(x, y) for _, x, y in _global(folder, index, "furniture")], 1)
    assert len(lamps) == len(np.unique(lamps, axis=0)) and len(lamps) > 5
    # Cada edificio sale entero y en un solo tramo: el que cruza el corte, el que cruza el borde de la franja y ninguno de fuera.
    counts = [p["stats"]["buildings"] for p in index["pieces"]]
    assert sum(counts) == 22 + 2
    walls = {}
    for piece in index["pieces"]:
        _, nodes = _positions(folder / piece["file"])
        for name, pos in nodes.items():
            if name.startswith("Buildings"):
                walls[piece["id"]] = pos + np.array(piece["offset"])
    everything = np.concatenate(list(walls.values()))
    straddler = [pid for pid, pos in walls.items() if ((pos[:, 0] < -24) & (pos[:, 0] > -51) & (-pos[:, 2] > 269) & (-pos[:, 2] < 346)).any()]
    assert len(straddler) == 1
    mine = walls[straddler[0]]
    mine = mine[(mine[:, 0] < -24) & (mine[:, 0] > -51)]
    assert -mine[:, 2].max() < 271 and -mine[:, 2].min() > 344  # entero: de y = 270 a y = 345, a los dos lados del corte
    assert everything[:, 0].max() == pytest.approx(80.0, abs=0.6)  # el del borde de la franja, completo hasta x = 80
    assert not ((everything[:, 0] > 100)).any()


def test_terrain_and_streets_meet_at_the_cuts(built):
    folder, index, _ = built
    layers = {}
    for piece in index["pieces"]:
        _, nodes = _positions(folder / piece["file"])
        layers[piece["id"]] = {name: pos + np.array(piece["offset"]) for name, pos in nodes.items()}
    for (a, b), cut in ((("parte_000", "parte_001"), 300.0), (("parte_001", "parte_002"), 600.0)):
        for prefix in ("Terrain", "Roads", "Sidewalks"):
            edges = []
            for pid, side in ((a, 1), (b, -1)):
                pos = np.concatenate([p for name, p in layers[pid].items() if name.startswith(prefix)])
                north = -pos[:, 2]
                assert (north * side <= cut * side + 1e-3).all(), (pid, prefix)  # nadie pasa del corte
                edges.append(pos[np.abs(north - cut) < 1e-3])
            assert len(edges[0]) >= 2 and len(edges[1]) >= 2, prefix
            # En cada punto del corte la superficie queda a la misma altura en los dos tramos (bajo ella solo hay solera).
            tops = [{x: float(edge[np.round(edge[:, 0], 2) == x, 1].max()) for x in np.unique(np.round(edge[:, 0], 2))} for edge in edges]
            shared = sorted(set(tops[0]) & set(tops[1]))
            assert len(shared) >= 0.7 * max(len(tops[0]), len(tops[1])) and len(shared) >= 2, (a, b, prefix)  # salvo la astilla de una vereda que cruza en diagonal
            assert max(abs(tops[0][x] - tops[1][x]) for x in shared) < 0.01, (a, b, prefix)


def test_rerun_keeps_finished_pieces(built, monkeypatch):
    folder, index, _ = built
    monkeypatch.setattr("mapgen.fetch.Fetcher", CorridorFetcher)

    def boom(*args, **kwargs):
        raise AssertionError("no debería generar nada de nuevo")

    monkeypatch.setattr(scene, "generate", boom)
    opts = scene.Options(lat=0, lon=0, output=str(folder), resolution=2.0, photos=False, landmarks=False, ml_buildings=False,
                         rules={"context": "urban"}, download_textures=False, texture_size=64, rails=False)  # fmt: skip
    again = corridor.generate_corridor(opts, [LINE], width=60, chunk=300)
    assert [p["id"] for p in again["pieces"]] == [p["id"] for p in index["pieces"]]


def test_web_previews_and_serves_a_corridor(built, tmp_path):
    from mapgen import server

    folder, index, _ = built
    text = json.dumps({"type": "LineString", "coordinates": [[LON, LAT], [LON, LAT + 0.0081]]})
    preview = server.corridor_preview({"path": text, "width": 60, "chunk": 300, "skip": "", "origin": ""})
    assert len(preview["pieces"]) == 3 and preview["length_m"] == pytest.approx(901.7, abs=1) and len(preview["lines"][0]) == 2
    ring = np.array(preview["pieces"][0]["rings"][0])
    assert abs(ring[:, 0] - LAT).max() < 0.004 and abs(ring[:, 1] - LON).max() < 0.001  # en latitud y longitud, alrededor del eje
    for bad in ({"path": ""}, {"path": text, "width": 5}, {"path": text, "origin": "aquí"}, {"path": text, "skip": "0-5000"}):
        with pytest.raises(ValueError):
            server.corridor_preview(bad)
    # Los archivos del corredor se sirven desde su carpeta; nada de fuera ni el estado interno.
    root = tmp_path / "salida"
    root.mkdir()
    (root / "corredor_abc").symlink_to(folder, target_is_directory=True)
    assert server.output_file(root, "/files/corredor_abc/parte_000.glb") is None  # un enlace que sale de la carpeta no vale
    (root / "corredor_abc").unlink()
    (root / "corredor_abc" / "textures").mkdir(parents=True)
    (root / "corredor_abc" / "corredor.json").write_text("{}")
    (root / "corredor_abc" / "textures" / "a.jpg").write_bytes(b"x")
    (root / "map_1.glb").write_bytes(b"x")
    (root / "secreto.txt").write_text("x")
    assert server.output_file(root, "/files/corredor_abc/corredor.json") and server.output_file(root, "/files/corredor_abc/textures/a.jpg")
    assert server.output_file(root, "/files/map_1.glb")
    for path in ("/files/secreto.txt", "/files/corredor_abc/../secreto.txt", "/files/otra/corredor.json", "/files/corredor_abc/_estado/parte_000.npz"):
        assert server.output_file(root, path) is None, path


def test_restart_forgets_the_previous_run(tmp_path, monkeypatch):
    monkeypatch.setattr("mapgen.fetch.Fetcher", CorridorFetcher)
    folder = tmp_path / "linea"
    (folder / "_estado").mkdir(parents=True)
    for name in ("parte_000.glb", "parte_007.glb", "parte_007.json", "_estado/parte_007.npz"):
        (folder / name).write_bytes(b"viejo")

    def stop(*args, **kwargs):
        raise RuntimeError("se cortó la luz")

    monkeypatch.setattr(scene, "generate", stop)
    opts = scene.Options(lat=0, lon=0, output=str(folder), flat=True)
    with pytest.raises(RuntimeError):
        corridor.generate_corridor(opts, [LINE], width=60, chunk=300, restart=True)
    assert not list(folder.glob("parte_*")) and not list((folder / "_estado").glob("*"))


def test_reanchor_only_shifts_primary_water_coordinates():
    pos = np.array([[0., 0., 0.], [2., 0., 0.], [0., 2., 0.]], dtype=np.float32)
    uv = np.column_stack((pos[:, :2] / 2, [[0., 1.], [.5, .25], [1., 0.]])).astype(np.float32)
    original = uv.copy()
    moved = corridor._reanchor_uv(pos, uv, (3., -5.))
    np.testing.assert_array_equal(moved[:, :2], original[:, :2] + [.5, -.5])
    np.testing.assert_array_equal(moved[:, 2:], original[:, 2:])
    np.testing.assert_array_equal(uv, original)


@pytest.mark.parametrize("edge", [1, 3])
def test_clip_preserves_secondary_coordinates_and_tangent_sign(edge):
    mesh = MeshBuilder()
    pos = np.array([[0., 0., 0.], [2., 0., 0.], [0., 2., 0.]])
    mesh.add(pos, [0., 0., 1.], [0, 1, 2], pos[:, :2] / 2,
             attributes={"TEXCOORD_1": pos[:, :2] / 4, "TANGENT": [[1., 0., 0., -1.]] * 3})
    clipped = corridor.clip_mesh(mesh, box(-1, -1, edge, 3))
    points = clipped.arrays()[0]
    assert len(points) >= 3 and points[:, 0].max() <= edge
    np.testing.assert_allclose(clipped.attributes()["TEXCOORD_1"], points[:, :2] / 4)
    np.testing.assert_allclose(clipped.attributes()["TANGENT"], [[1., 0., 0., -1.]] * len(points))


def test_reanchor_large_water_section_matches_two_channel_mapping():
    pos = np.zeros((84322, 3), dtype=np.float32)
    pos[:, 0] = np.arange(len(pos)) % 50
    uv = np.column_stack((pos[:, :2] / 4, pos[:, :2] / 64))
    original = uv.copy()
    moved = corridor._reanchor_uv(pos, uv, (6, -3))
    np.testing.assert_array_equal(moved[:, :2], original[:, :2] + [.5, -.75])
    np.testing.assert_array_equal(moved[:, 2:], original[:, 2:])
    np.testing.assert_array_equal(uv, original)
    np.testing.assert_array_equal(corridor._reanchor_uv(pos, uv[:, :2], (6, -3)), moved[:, :2])
