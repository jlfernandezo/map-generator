"""Agrandar un mapa por partes hacia los puntos cardinales, sin red."""

import json

import numpy as np
import pytest
from shapely.geometry import box

from mapgen import corridor, extend, scene
from mapgen.terrain import HeightField

from tests.test_corredor import LAT, LON, CorridorFetcher, _positions


@pytest.fixture(scope="module")
def grown(tmp_path_factory):
    root = tmp_path_factory.mktemp("ampliar")
    mp = pytest.MonkeyPatch()
    mp.setattr(scene, "Fetcher", CorridorFetcher)
    opts = scene.Options(lat=LAT, lon=LON, radius=128, tiles=128, output=str(root / "mapa.glb"), resolution=2.0, photos=False, landmarks=False,
                         ml_buildings=False, rules={"context": "urban"}, download_textures=False, texture_size=64)  # fmt: skip
    scene.generate(opts)
    folder = root / "mapa"
    before = json.loads((folder / "tiles.json").read_text(encoding="utf-8"))
    first = extend.extend_map(str(folder), {"norte": 256}, cache_dir=str(root / "cache"))
    second = extend.extend_map(str(folder), {"este": 128, "sur": 100}, cache_dir=str(root / "cache"))
    mp.undo()
    return folder, before, first, second


def _layer(folder, manifest, prefix, keep):
    parts = []
    for row in manifest["tiles"]:
        if keep(row):
            _, nodes = _positions(folder / row["file"])
            parts += [pos for name, pos in nodes.items() if name.startswith(prefix)]
    return np.concatenate(parts).astype(np.float64)


def test_extend_adds_tiles_on_the_same_grid(grown):
    folder, before, first, second = grown
    after = json.loads((folder / "tiles.json").read_text(encoding="utf-8"))
    assert len(before["tiles"]) == 4 and first["tiles_added"] == 4 and first["bounds_m"] == [-128.0, -128.0, 128.0, 384.0]
    # Al este y al sur: cada franja abarca todo el ancho que el mapa tiene en ese momento.
    assert second["bounds_m"] == [-128.0, -256.0, 256.0, 384.0] and len(after["tiles"]) == 4 + 4 + 2 + 5
    ids = [row["id"] for row in after["tiles"]]
    assert len(ids) == len(set(ids)) and {"0_1", "0_2", "m1_2", "1_0", "1_m2", "m1_m2"} <= set(ids)
    assert after["tiles"][:4] == before["tiles"]  # lo que ya estaba no se toca
    for row in after["tiles"]:
        assert (folder / row["file"]).is_file() and row["max"][0] - row["min"][0] == 128.0
    # La revisión automática avisa de un edificio de prueba que tapa una calle (ver mapgen.quality): no es una falla al agrandar.
    assert first["stats"]["buildings"] >= 5 and not [n for n in first["notes"] if not n.startswith("Revisión automática")]
    assert len(list(folder.glob("ampliacion_*_grafo.json"))) == len(list(folder.glob("ampliacion_*.json"))) - len(list(folder.glob("ampliacion_*_grafo.json")))
    assert not (folder / "_estado" / "pendiente.json").exists()
    # 100 m pedidos con partes de 128 m: se agranda una parte entera y se avisa.
    assert second["added"][0] == {"direction": "sur", "rect_m": [-128.0, -256.0, 128.0, -128.0]} and "múltiplo" in second["notes"][0]


def test_the_new_area_meets_the_old_one(grown):
    folder, before, _, _ = grown
    after = json.loads((folder / "tiles.json").read_text(encoding="utf-8"))
    old_ids = {row["id"] for row in before["tiles"]}
    for prefix in ("Terrain", "Roads", "Sidewalks"):
        old = _layer(folder, after, prefix, lambda row: row["id"] in old_ids)
        new = _layer(folder, after, prefix, lambda row: row["y"] in (1, 2) and row["x"] in (-1, 0))
        assert (-old[:, 2]).max() <= 128.001 and (-new[:, 2]).min() >= 127.999, prefix  # cada uno en su lado del borde
        edges = [v[np.abs(-v[:, 2] - 128.0) < 1e-3] for v in (old, new)]
        tops = [{x: float(e[np.round(e[:, 0], 2) == x, 1].max()) for x in np.unique(np.round(e[:, 0], 2))} for e in edges]
        shared = sorted(set(tops[0]) & set(tops[1]))
        assert len(shared) >= 2 and len(shared) >= 0.7 * max(len(tops[0]), len(tops[1])), prefix
        assert max(abs(tops[0][x] - tops[1][x]) for x in shared) < 0.01, prefix  # sin escalón
    # La fila de árboles de x = -20 sigue en lo nuevo (los datos de prueba la tienen desde y = -37).
    trees = _layer(folder, after, "Trees", lambda row: True)
    assert trees[:, 2].min() < -300 and trees[:, 2].max() > 30


def test_extend_explains_what_it_cannot_do(tmp_path, grown):
    folder = grown[0]
    with pytest.raises(ValueError, match="tiles.json"):
        extend.extend_map(str(tmp_path), {"norte": 100})
    with pytest.raises(ValueError, match="al menos un lado"):
        extend.extend_map(str(folder), {})
    old = tmp_path / "viejo"
    old.mkdir()
    (old / "tiles.json").write_text(json.dumps({"format": "mapgen-tiles", "tile_size": 128, "tiles": []}))
    with pytest.raises(ValueError, match="versión anterior"):
        extend.extend_map(str(old), {"norte": 100})
    assert extend.new_rectangles((0, 0, 10, 10), {"oeste": 5, "norte": 3}) == [("norte", (0, 10, 10, 13)), ("oeste", (-5, 0, 0, 13))]
    assert [part.bounds for part, _ in extend.split_rectangle((0, 0, 1500, 250), 250.0)] == [(0, 0, 750, 250), (750, 0, 1500, 250)]


def test_relief_that_disagrees_is_eased_in_without_a_step():
    # El mapa viejo llega hasta y = 0 con el suelo en 0; la descarga nueva dice 3 m en todas partes.
    old = (-40.0, -40.0, 4.0, np.zeros((11, 21)), box(-40, -40, 40, 0))
    piece = corridor.Piece(name="x", origin=(0.0, 0.0), offset=(0.0, 0.0), datum=0.0, clip=box(-40, 0, 40, 160), cell=box(-40, 0, 40, 160),
                           strip=box(-40, 0, 40, 160), neighbours=[old], fade=96.0)  # fmt: skip
    hf = HeightField(-40.0, -40.0, 4.0, 4.0, np.full((51, 21), 3.0))
    piece.stitch(hf)
    column = hf.heights[:, 10]
    assert np.allclose(hf.heights[:11], 0.0) and np.allclose(hf.heights[12], 0.0)  # igual al vecino y un poco más allá
    assert np.abs(np.diff(column)).max() < 0.2 and np.allclose(hf.heights[-5:], 3.0)  # sube de a poco hasta lo descargado
