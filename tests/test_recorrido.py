"""Recorrido desde la ventana del tren (``mapgen recorrido``)."""

import json

import numpy as np

from mapgen import cli, ride
from mapgen.gltf import Material, MeshBuilder, Node, write_glb


def _rails(xs, offset_z):
    """Cuatro rieles (dos vías) que avanzan por x con una curva suave; vértices en ejes del mapa (x, y, z arriba)."""
    pts = []
    for x in xs:
        bend = 0.002 * x * x
        for lateral in (-2.65, -1.25, 1.25, 2.65):
            pts.append((x, offset_z + bend + lateral, 5.0))
    mesh = MeshBuilder()
    p = np.array(pts, float)
    tri = np.arange(len(p) - len(p) % 3).reshape(-1, 3)
    mesh.add(p, np.tile([0.0, 0.0, 1.0], (len(p), 1)), tri.ravel())
    return mesh


def _corridor(tmp_path):
    pieces = []
    for k, (a, b) in enumerate(((0, 200), (200, 400))):
        name = f"parte_{k:03d}.glb"
        write_glb(str(tmp_path / name), [Node("Rails", [(_rails(np.arange(a, b + 1, 1.0), 0.0), 0)])], [Material("RailSteel")])
        z = [-(0.002 * a * a) - 5, -(0.002 * b * b) + 5]
        pieces.append({"id": f"parte_{k:03d}", "file": name, "offset": [0, 0, 0], "min": [a, 0, min(z)], "max": [b, 10, max(z)]})
    (tmp_path / "corredor.json").write_text(json.dumps({"pieces": pieces}))
    return tmp_path


def test_sigue_una_sola_via_entre_tramos(tmp_path):
    data = ride.track(_corridor(tmp_path))
    pts = np.array(data["points"])
    assert data["pieces"] == ["parte_000", "parte_001"] and data["length"] > 300
    # en Godot z = -y del mapa: el centro de la vía está a ±1,95 m del eje y no salta a la otra
    lateral = -pts[:, 2] - 0.002 * pts[:, 0] ** 2
    inner = (pts[:, 0] > 20) & (pts[:, 0] < 380)
    assert np.all(np.abs(np.abs(lateral[inner]) - 1.95) < 0.5) and len(set(np.sign(lateral[inner]))) == 1
    assert np.allclose(pts[:, 1], 5.0, atol=0.05)


def test_al_reves_y_vistas(tmp_path):
    folder = _corridor(tmp_path)
    back = ride.track(folder, "parte_001", "parte_000")
    assert back["pieces"] == ["parte_001", "parte_000"] and back["points"][0][0] > back["points"][-1][0]
    frames = ride.views(back, 10.0)
    assert len(frames) > 20
    eye, aim = frames[0]
    assert abs(eye[1] - 5.0 - ride.EYE) < 0.05 and aim[0] < eye[0]


def test_comando(tmp_path, capsys):
    folder = _corridor(tmp_path)
    assert cli.main(["recorrido", str(folder), "--vistas", "25"]) == 0
    assert json.loads((folder / "recorrido.json").read_text())["points"]
    assert (folder / "recorrido.views").read_text().startswith("f00000:")
