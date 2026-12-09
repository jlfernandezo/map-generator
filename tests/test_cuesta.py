"""Edificios en una cuesta fuerte: en escalones, sin el lado de arriba bajo tierra (layers.step_on_slope)."""

import numpy as np
from shapely.geometry import Polygon, box
from shapely.ops import unary_union

from mapgen import layers


def slope(gx: float, gy: float = 0.0):
    return lambda x, y: gx * np.asarray(x, dtype=float) + gy * np.asarray(y, dtype=float)


def drops(pieces, sample):
    out = []
    for p in pieces:
        ring = np.asarray(p.exterior.coords)
        z = sample(ring[:, 0], ring[:, 1])
        out.append(float(z.max() - z.min()))
    return out


def test_bloque_largo_en_cuesta_se_escalona():
    sample = slope(0.2)  # 20 %: 8 m de desnivel en 40 m
    building = box(0, 0, 40, 12)
    pieces = layers.step_on_slope(building, sample)
    assert len(pieces) >= 3
    assert abs(unary_union(pieces).area - building.area) < 1.0
    # Cada escalón aguanta su desnivel sin enterrar el lado de arriba.
    for drop, piece in zip(drops(pieces, sample), pieces):
        ring = np.asarray(piece.exterior.coords)
        z = sample(ring[:, 0], ring[:, 1])
        assert z.max() - layers.floor_level(z) <= layers.FLOOR_BURY + 1e-6, drop


def test_cuesta_en_diagonal():
    sample = slope(0.15, 0.15)
    building = box(0, 0, 30, 30)
    pieces = layers.step_on_slope(building, sample)
    assert len(pieces) >= 2
    assert abs(unary_union(pieces).area - building.area) < 1.0
    assert max(drops(pieces, sample)) < max(drops([building], sample))


def test_terreno_suave_o_plano_queda_entero():
    building = box(0, 0, 40, 12)
    assert layers.step_on_slope(building, slope(0.05)) == [building]  # 2 m: lo aguanta la planta baja
    assert layers.step_on_slope(building, slope(0.0)) == [building]


def test_casa_angosta_no_se_corta_en_tiras():
    house = box(0, 0, 8, 8)  # 8 m a lo largo de una cuesta del 50 %: escalones de menos de 5 m no
    assert layers.step_on_slope(house, slope(0.5)) == [house]


def test_planta_en_l():
    building = Polygon([(0, 0), (40, 0), (40, 10), (10, 10), (10, 30), (0, 30)])
    pieces = layers.step_on_slope(building, slope(0.2))
    assert len(pieces) >= 3
    assert all(p.geom_type == "Polygon" and p.area >= 1.0 for p in pieces)
    assert abs(unary_union(pieces).area - building.area) < 1.0


def test_base_niveladora_zocalo_o_pisos():
    from mapgen.gltf import MeshBuilder

    house = box(0, 0, 10, 8)
    assert layers.add_base(MeshBuilder(), house, 10.0, 10.0, np.ones(3), 1, "residential") == ""
    assert layers.add_base(MeshBuilder(), house, 10.0, 11.0, np.ones(3), 1, "residential") == "plinth"
    tall = MeshBuilder()
    assert layers.add_base(tall, house, 10.0, 17.0, np.ones(3), 1, "residential") == "storeys"
    pos = tall.arrays()[0]
    assert pos[:, 2].min() == 10.0 and pos[:, 2].max() == 17.0  # de lo más bajo del terreno al piso, sin huecos


def test_casa_angosta_en_cuesta_fuerte_no_queda_enterrada():
    z = np.array([10.0, 12.0, 15.0, 16.0])  # 6 m de desnivel bajo una casa que no se escalona
    assert z.max() - layers.floor_level(z) <= layers.FLOOR_BURY + 1e-6
