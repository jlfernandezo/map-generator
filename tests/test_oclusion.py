"""Oclusión ambiental horneada: muros más oscuros abajo y en rincones, manchas de contacto en el suelo."""

import io
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image
from shapely.geometry import box

from mapgen import layers, occlusion, scene
from mapgen.gltf import MeshBuilder, Node
from mapgen.rules import load_rules
from mapgen.terrain import flat_heightfield

from .test_mapgen import LAT, LON, FakeFetcher, read_glb

CFG = occlusion.settings({})
FLAT = lambda x, y: np.zeros(np.shape(x))


def _grid(polys, tops, pitched=None):
    return occlusion.BuildingGrid(polys, tops, pitched or [False] * len(polys), (-40, -40, 40, 40), cell=0.5)


def test_rules_have_ambient_occlusion_on_by_default():
    rules = load_rules()
    assert rules["ambient_occlusion"]["enabled"] is True
    cfg = occlusion.settings(rules)
    assert 0 < cfg["walls"] < 1 and 0 < cfg["ground"] < 1
    assert occlusion.settings({"ambient_occlusion": {"enabled": False}})["enabled"] is False


def test_falloff_texture_is_opaque_at_centre_and_clear_at_edge():
    img = np.asarray(Image.open(io.BytesIO(occlusion.falloff_texture(64))))
    assert img.shape == (64, 64, 4) and img[..., :3].max() == 0
    assert img[32, 32, 3] > 230 and img[0, 32, 3] == 0 and img[0, 0, 3] == 0


def test_wall_base_is_darker_than_upper_wall():
    grid = _grid([box(0, 0, 10, 10)], [12.0])
    xy = np.array([[5.0, 10.0]] * 4)  # muro norte, normal hacia +y
    n = np.array([[0.0, 1.0]] * 4)
    f = occlusion.wall_factor(grid, FLAT, xy, np.array([0.0, 0.75, 1.5, 6.0]), n, CFG)
    assert f[0] == pytest.approx(1 - CFG["walls"], abs=0.01)
    assert f[0] < f[1] < f[2] and f[2] == pytest.approx(1.0, abs=0.01) and f[3] == pytest.approx(1.0, abs=0.01)


def test_wall_facing_a_close_neighbour_loses_sky():
    own = box(0, 0, 10, 10)
    xy, n, z = np.array([[5.0, 10.0]]), np.array([[0.0, 1.0]]), np.array([4.0])
    alone = occlusion.wall_factor(_grid([own], [12.0]), FLAT, xy, z, n, CFG)
    alley = occlusion.wall_factor(_grid([own, box(0, 13, 10, 20)], [12.0, 20.0]), FLAT, xy, z, n, CFG)
    lower = occlusion.wall_factor(_grid([own, box(0, 13, 10, 20)], [12.0, 2.0]), FLAT, xy, z, n, CFG)
    assert alone[0] == pytest.approx(1.0) and alley[0] < 0.85 and lower[0] == pytest.approx(1.0)


def test_inner_corner_of_an_l_shaped_building_is_darker():
    # L: el ala este sube junto al muro norte del ala baja.
    low, tower = box(0, 0, 10, 10), box(10, 0, 16, 20)
    grid = _grid([low, tower], [6.0, 18.0])
    n = np.array([[0.0, 1.0]] * 2)
    f = occlusion.wall_factor(grid, FLAT, np.array([[9.6, 10.0], [2.0, 10.0]]), np.array([3.0, 3.0]), n, CFG)
    assert f[0] < f[1] - 0.05


def test_wall_above_a_lower_neighbour_darkens_from_its_roof():
    # Torre sobre un zócalo: el muro de la torre se oscurece al llegar al techo del zócalo, no al suelo.
    grid = _grid([box(0, 0, 10, 10), box(10, 0, 20, 10)], [30.0, 8.0])
    xy, n = np.array([[10.0, 5.0]] * 2), np.array([[1.0, 0.0]] * 2)
    f = occlusion.wall_factor(grid, FLAT, xy, np.array([8.0, 12.0]), n, CFG)
    assert f[0] < 0.75 and f[1] == pytest.approx(1.0, abs=0.02)


def _walls(colour=(0.8, 0.5, 0.3)):
    mesh = MeshBuilder()
    layers.add_walls(mesh, box(0, 0, 12, 8), -0.5, 9.0, 0.0, np.array(colour, np.float32), 7, "residential")
    return mesh


def test_shade_walls_splits_walls_and_multiplies_colour():
    mesh = _walls()
    before = mesh.arrays()
    grid = _grid([box(0, 0, 12, 8)], [9.0])
    touched = occlusion.shade_walls(mesh, grid, FLAT, CFG)
    pos, nrm, uv, col, idx = mesh.arrays()
    assert touched == len(pos) > len(before[0])
    assert mesh.triangle_count > len(before[4]) // 3 and idx.max() < len(pos)
    # Multiplica, no reemplaza: el tono de la fachada se conserva.
    ratio = col / np.array([0.8, 0.5, 0.3])
    assert np.allclose(ratio[:, 0], ratio[:, 1], atol=1e-4) and np.allclose(ratio[:, 0], ratio[:, 2], atol=1e-4)
    low, high = col[pos[:, 2] < 0.1, 0], col[pos[:, 2] > 8.9, 0]
    assert low.max() < high.min() and high.min() == pytest.approx(0.8, abs=0.01)
    # Las coordenadas de textura siguen siendo las del rectángulo: lineales en la altura.
    wall = (np.abs(nrm[:, 1] + 1) < 1e-3) & (np.abs(pos[:, 0]) < 1e-3)  # muro sur, esquina oeste
    z, v = pos[wall, 2], uv[wall, 1]
    assert len(z) >= 3 and np.allclose(np.polyfit(z, v, 1)[0] * z + np.polyfit(z, v, 1)[1], v, atol=1e-4)


def test_eaves_darken_only_pitched_buildings():
    for pitched in (False, True):
        mesh = _walls()
        occlusion.shade_walls(mesh, _grid([box(0, 0, 12, 8)], [11.0], [pitched]), FLAT, CFG)
        pos, _, _, col, _ = mesh.arrays()
        top = col[pos[:, 2] > 8.9, 0].mean()
        assert (top < 0.8 * 0.95) if pitched else top == pytest.approx(0.8, abs=0.01)


def test_contact_shadows_face_up_and_follow_the_raised_sidewalk():
    # Vereda alzada 0,2 m pegada al muro norte.
    raised = lambda x, y: np.where((np.asarray(y) >= 10) & (np.asarray(y) <= 12) & (np.abs(np.asarray(x)) <= 20), 0.2, 0.0)
    recs = [{"poly": box(0, 0, 10, 10), "height": 9.0}]
    spans = [SimpleNamespace(s=np.array([0.0, 10.0, 20.0]), xy=np.array([[30.0, -20.0], [30.0, -10.0], [30.0, 0.0]]),
                             left=np.array([[-1.0, 0.0]] * 3), z=np.array([8.0, 8.0, 8.0]), ground=np.zeros(3),
                             on_bridge=np.array([True, True, True]), inside=np.array([True, True]), half=np.full(3, 4.0),
                             walk_left=np.full(3, 1.5), walk_right=np.full(3, 1.5))]  # fmt: skip
    trees = [(-15.0, -15.0, 10.0, False), (-25.0, -15.0, 1.0, True)]
    made = {}
    nodes, stats = occlusion.contact_nodes(recs, [9.0], trees, spans, FLAT, raised, FLAT, CFG,
                                           lambda name, k: made.setdefault(name, (len(made), k))[0])  # fmt: skip
    assert {n.name for n in nodes} == {"ContactShadows_Buildings", "ContactShadows_Trees", "ContactShadows_Bridges"}
    assert stats["building_halos"] == 1 and stats["tree_spots"] == 2 and stats["bridge_shadow_m"] == 20
    assert made["ContactShadows_Trees"][1] == CFG["trees"]
    for node in nodes:
        pos, _, uv, _, idx = node.primitives[0][0].arrays()
        tri = pos[idx.reshape(-1, 3)]
        up = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])[:, 2]
        assert (up > -1e-6).all() and uv.min() >= 0 and uv.max() <= 1
    halo = next(n for n in nodes if n.name == "ContactShadows_Buildings").primitives[0][0].arrays()[0]
    on_walk = (halo[:, 1] > 10.1) & (halo[:, 1] < 11.9) & (halo[:, 0] > -0.1) & (halo[:, 0] < 10.1)
    assert on_walk.any() and np.allclose(halo[on_walk, 2], 0.2 + occlusion.LIFT)
    assert halo[:, 1].max() <= 10 + CFG["halo_width"][1] + 1e-6  # no más ancho de lo pedido


def test_halo_corners_are_filled():
    spots = occlusion._Spots()
    occlusion._halo(spots, box(0, 0, 10, 10), 2.0)
    mesh = spots.mesh(FLAT, FLAT)
    pos = mesh.arrays()[0]
    # Las cuatro esquinas tienen abanico: hay vértices en diagonal, fuera del cuadrado.
    assert ((pos[:, 0] > 10.5) & (pos[:, 1] > 10.5)).any() and ((pos[:, 0] < -0.5) & (pos[:, 1] < -0.5)).any()


def test_bake_shades_buildings_and_can_be_turned_off():
    hf = flat_heightfield(-50, -50, 51, 51, 2.0, 2.0)
    recs = [{"poly": box(0, 0, 12, 8), "height": 9.0, "min_height": 0.0}, {"poly": box(20, 0, 30, 8), "height": 6.0, "min_height": 3.0, "skip": True}]
    materials = []

    def material(name, **kwargs):
        materials.append((name, kwargs))
        return len(materials) - 1

    for enabled in (False, True):
        mesh = _walls()
        nodes = [Node("Buildings_0_0", [(mesh, 0)])]
        stats = occlusion.bake(nodes, recs, [[1.0, 0.0, 5.0, 6.0, "broadleaf"]], [], hf, None, {"ambient_occlusion": {"enabled": enabled}}, material)
        if not enabled:
            assert stats == {} and len(nodes) == 1 and mesh.arrays()[3].min() == pytest.approx(0.3)
        else:
            assert stats["wall_vertices"] > 0 and stats["building_halos"] == 1 and stats["tree_spots"] == 1
            assert {n.name for n in nodes[1:]} == {"ContactShadows_Buildings", "ContactShadows_Trees"}
            _, kwargs = materials[0]
            assert kwargs["color"][:3] == (0.0, 0.0, 0.0) and 0 < kwargs["color"][3] < 1 and kwargs["image_mime"] == "image/png"


def test_generate_writes_contact_shadows_without_casting_shadow(tmp_path, monkeypatch):
    monkeypatch.setattr(scene, "Fetcher", FakeFetcher)
    out = tmp_path / "ao.glb"
    summary = scene.generate(scene.Options(lat=LAT, lon=LON, radius=200, output=str(out), resolution=2.0, chunk_size=200, rules={"context": "urban"}))
    ao = summary["stats"]["ambient_occlusion"]
    assert ao["wall_vertices"] > 0 and ao["building_halos"] >= 1
    doc = read_glb(out)
    shadows = [n for n in doc["nodes"] if n["name"].startswith("ContactShadows")]
    assert shadows and all(n["extras"]["mapgen_shadow"] is False for n in shadows)
    mats = {m["name"]: m for m in doc["materials"]}
    assert mats["ContactShadows_Buildings"]["alphaMode"] == "BLEND"
    off = scene.generate(scene.Options(lat=LAT, lon=LON, radius=200, output=str(tmp_path / "off.glb"), resolution=2.0, chunk_size=200,
                                       rules={"context": "urban", "ambient_occlusion": {"enabled": False}}))  # fmt: skip
    assert "ambient_occlusion" not in off["stats"]
    assert not any(n["name"].startswith("ContactShadows") for n in read_glb(tmp_path / "off.glb")["nodes"])
