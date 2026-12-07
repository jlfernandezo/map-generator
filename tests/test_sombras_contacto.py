"""Sombras de contacto bajo objetos, junta muro-vereda, rincones interiores y manchas según la copa."""

import io

import numpy as np
import pytest
from PIL import Image
from shapely.geometry import Polygon, box

from mapgen import occlusion, pedestrians, props, signs, streetlife, traffic
from mapgen.gltf import MeshBuilder, Node, bake_instances, view_range

CFG = occlusion.settings({})


def _prims(model) -> list:
    meshes = model.values() if isinstance(model, dict) else [model]
    return [(m, 0) for m in meshes if not m.empty]


def _shadows(nodes, cfg=CFG):
    made = {}
    out, stats = occlusion.object_shadows(nodes, cfg, lambda name, k: made.setdefault(name, (len(made), k))[0])
    return out, stats, made


def _quads(node) -> np.ndarray:
    """Las cuatro esquinas de cada copia de la sombra, en el mundo: (copias, 4, 3)."""
    pos = bake_instances(node.primitives[0][0], node.instances).arrays()[0]
    return pos.reshape(-1, 4, 3)


# (nombre del nodo, modelo, forma esperada)
TYPES = [
    ("ParkedCars_sedan_1", lambda: streetlife.car("sedan", 0), "box"),
    ("Traffic_bus_1", lambda: traffic.model("bus", 0), "box"),
    ("Traffic_car_van_2", lambda: traffic.model("van", 1), "box"),
    ("BusShelters", props.bus_shelter, "box"),
    ("Benches", props.bench, "box"),
    ("Kiosks", lambda: {"body": _cube(1.2, 0.9, 2.4)}, "box"),
    ("Lamps", props.street_lamp, "disc"),
    ("Pedestrians_walking_1", lambda: pedestrians.person("walking", 0), "disc"),
    ("WasteBins", streetlife.waste_bin, "disc"),
    ("Bollards", props.bollard, "disc"),
]


def _cube(hx, hy, h) -> MeshBuilder:
    from mapgen import layers

    mesh = MeshBuilder()
    layers.add_oriented_box(mesh, (0.0, 0.0), (1.0, 0.0), hx, hy, 0.0, h, (0.5, 0.5, 0.5))
    return mesh


@pytest.mark.parametrize("name,build,shape", TYPES, ids=[t[0] for t in TYPES])
def test_each_object_gets_a_shadow_of_its_size_and_turn(name, build, shape):
    prims = _prims(build())
    yaws = np.array([0.0, 0.7, -2.1])
    inst = np.column_stack([[0.0, 30.0, -40.0], [0.0, 5.0, 12.0], [0.0, 2.0, -1.0], yaws, np.ones(3), np.ones(3)])
    out, stats, made = _shadows([Node(name, prims, inst)])
    kind = occlusion.object_kind(name)
    assert len(out) == 1 and out[0].name == f"ContactShadows_Objects_{kind}" and stats["object_shadows"] == {kind: 3}
    assert list(made) == ["ContactShadows_Objects"] and made["ContactShadows_Objects"][1] == CFG["objects"]
    x0, x1, y0, y1, _ = occlusion.base_box([m for m, _ in prims])
    pad = occlusion.OBJECT_SHADOWS[kind][1]
    want = np.array([x1 - x0 + 2 * pad, y1 - y0 + 2 * pad])
    if shape == "disc":
        want[:] = want.max()
    quads = _quads(out[0])
    for (x, y, z, yaw), quad in zip(inst[:, :4], quads):
        # Tamaño: lo que el objeto apoya en el suelo más el margen, a lo largo y a lo ancho del objeto.
        along, across = np.array([np.cos(yaw), np.sin(yaw)]), np.array([-np.sin(yaw), np.cos(yaw)])
        rel = quad[:, :2] - [x, y]
        assert np.ptp(rel @ along) == pytest.approx(want[0], abs=1e-3)
        assert np.ptp(rel @ across) == pytest.approx(want[1], abs=1e-3)
        # Orientación: los lados del cuadrado siguen el giro del objeto y el centro cae bajo su apoyo.
        edge = quad[1, :2] - quad[0, :2]
        assert abs(float(np.dot(edge / np.linalg.norm(edge), along))) == pytest.approx(1.0, abs=1e-6)
        centre = np.array([(x0 + x1) / 2, (y0 + y1) / 2])
        assert rel.mean(axis=0) == pytest.approx(centre[0] * along + centre[1] * across, abs=1e-4)
        # Pegado al suelo y mirando hacia arriba.
        assert np.allclose(quad[:, 2], z + occlusion.LIFT, atol=1e-5)
        up = np.cross(quad[1] - quad[0], quad[2] - quad[0])
        assert up[2] > 0
    uv = out[0].primitives[0][0].arrays()[2]
    assert (uv[:, 0].max() <= 0.5) if shape == "disc" else (uv[:, 0].min() >= 0.5)


def test_vehicle_shadow_is_longer_than_wide_and_covers_the_body_but_not_more():
    prims = _prims(streetlife.car("sedan", 0))
    out, _, _ = _shadows([Node("ParkedCars_sedan_1", prims, np.array([[0.0, 0.0, 0.0, np.pi / 2, 1.0, 1.0]]))])
    quad = _quads(out[0])[0]
    # Girado 90°: el largo del auto (4,4 m) va en y.
    assert np.ptp(quad[:, 1]) == pytest.approx(4.4 + 0.9, abs=0.02) and np.ptp(quad[:, 0]) == pytest.approx(1.78 + 0.9, abs=0.02)


def test_pole_shadow_ignores_the_lamp_arm_and_shelter_shadow_ignores_the_roof():
    lamp = occlusion.base_box([m for m, _ in _prims(props.street_lamp())])
    assert lamp[1] - lamp[0] < 0.4 and lamp[3] - lamp[2] < 0.4  # el brazo de 1,6 m no cuenta
    shelter = occlusion.base_box([m for m, _ in _prims(props.bus_shelter())])
    assert lamp[4] == 0.0 and shelter[4] == 0.0  # postes algo enterrados: la sombra igual queda en el suelo


def test_shadow_follows_the_slope_and_scale_of_its_object_but_not_its_height():
    prims = _prims(streetlife.car("hatch", 1))
    tilted = np.array([[0.0, 0.0, 5.0, 0.3, 1.0, 1.0, 0.1, -0.05]])
    out, _, _ = _shadows([Node("ParkedCars_hatch_2", prims, tilted)])
    assert out[0].instances.shape[1] == 8 and np.allclose(out[0].instances[0], tilted[0])
    quad = _quads(out[0])[0]
    plane = np.linalg.lstsq(np.column_stack([quad[:, :2], np.ones(4)]), quad[:, 2], rcond=None)[0]
    assert plane[:2] == pytest.approx([0.1, -0.05], abs=1e-3)  # inclinado como el auto
    # Un poste de señal estirado a 3 m (escala vertical) no levanta la sombra del suelo; una persona chica la achica.
    rows = np.array([[0.0, 0.0, 1.0, 0.0, 1.0, 3.0]])
    out, _, _ = _shadows([Node("SignPoles", [(signs.pole_mesh(), 0)], rows)])
    assert np.allclose(_quads(out[0])[0][:, 2], 1.0 + occlusion.LIFT)
    person = _prims(pedestrians.person("standing", 0))
    big, _, _ = _shadows([Node("Pedestrians_standing_1", person, np.array([[0.0, 0.0, 0.0, 0.0, 1.0, 1.0]]))])
    small, _, _ = _shadows([Node("Pedestrians_standing_1", person, np.array([[0.0, 0.0, 0.0, 0.0, 0.6, 0.6]]))])
    assert np.ptp(_quads(small[0])[0][:, 0]) == pytest.approx(0.6 * np.ptp(_quads(big[0])[0][:, 0]), rel=1e-4)


def test_one_quad_and_one_material_per_type():
    prims = _prims(streetlife.car("sedan", 0))
    other = _prims(streetlife.car("sedan", 3))  # otro color, mismo apoyo
    rows = np.array([[0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 0.0, 0.0]])
    out, stats, made = _shadows([Node("ParkedCars_sedan_1", prims, rows), Node("ParkedCars_sedan_4", other, rows + [5, 0, 0, 0, 0, 0, 0, 0]),
                                 Node("Benches", _prims(props.bench()), rows[:, :6])])  # fmt: skip
    assert [n.name for n in out] == ["ContactShadows_Objects_ParkedCars", "ContactShadows_Objects_Benches"]
    assert len(out[0].instances) == 2 and out[0].instances.shape[1] == 6  # sin pendiente, sin columnas de más
    assert len(made) == 1 and len({n.primitives[0][1] for n in out}) == 1
    assert all(len(n.primitives[0][0].arrays()[0]) == 4 for n in out)
    assert stats["object_shadows"] == {"Benches": 1, "ParkedCars": 2}


def test_traffic_lights_as_own_nodes_and_names_that_do_not_match():
    tl = _prims(props.traffic_light())
    lights = Node("TrafficLights", children=[Node(f"TrafficLight_j000_p0_{k:03d}", tl, placement=(k * 10.0, 0.0, 1.0, 0.5)) for k in range(3)])
    noise = [Node("LampPools", [(MeshBuilder(), 0)]), Node("LampLights", lights=[{}]), Node("Trees_broadleaf_1", tl, np.zeros((1, 6)))]
    out, stats, _ = _shadows([lights, *noise])
    assert [n.name for n in out] == ["ContactShadows_Objects_TrafficLights"] and len(out[0].instances) == 3
    assert out[0].instances[:, 3] == pytest.approx([0.5] * 3) and out[0].instances[:, 2] == pytest.approx([1.0] * 3)
    assert occlusion.object_kind("TrafficLights") == "TrafficLights" and occlusion.object_kind("Traffic_bus_1") == "Traffic"
    assert occlusion.object_kind("LampsRed") is None and occlusion.object_kind("Lamps") == "Lamps"
    assert out[0].extras["mapgen_shadow"] is False


def test_object_shadows_can_be_turned_off_and_draw_as_far_as_their_object():
    rows = np.zeros((1, 6))
    off, stats, made = _shadows([Node("Benches", _prims(props.bench()), rows)], {**CFG, "objects": 0.0})
    assert off == [] and stats == {} and made == {}
    assert view_range("ContactShadows_Objects_Pedestrians")["mapgen_range"] == view_range("Pedestrians_walking_1")["mapgen_range"]
    assert view_range("ContactShadows_Objects_ParkedCars")["mapgen_range"] == view_range("ParkedCars_sedan_1")["mapgen_range"]
    assert view_range("ContactShadows_Objects_Benches") == {"mapgen_range": 220.0, "mapgen_shadow": False}


def test_object_atlas_has_a_round_and_a_soft_box_cell():
    img = np.asarray(Image.open(io.BytesIO(occlusion.object_atlas(64))))
    assert img.shape == (64, 128, 4) and img[..., :3].max() == 0
    disc, rect = img[..., 3][:, :64].astype(int), img[..., 3][:, 64:].astype(int)
    assert disc[32, 32] > 230 and disc[0, 0] == 0 and disc[0, 32] == 0 and disc[32, 0] == 0
    # El rectángulo: núcleo parejo, oscuro más cerca del borde que el círculo y transparente en todo el borde.
    assert rect[32, 32] == 255 and rect[32, 12] > disc[32, 12] and rect[12, 12] > disc[12, 12]
    assert rect[0].max() == 0 and rect[:, 0].max() == 0 and rect[:, -1].max() == 0


def test_halo_is_darker_at_the_seam_and_unchanged_further_out():
    ground, seam = CFG["ground"], CFG["seam"]
    strength, mid = occlusion.seam_mid(ground, seam)
    assert strength == pytest.approx(ground + seam) and mid > occlusion.HALO_MID
    # Alfa de la textura: (1 - r)². En la junta más oscuro; en la fila intermedia y afuera, igual que antes.
    assert strength * (1 - mid) ** 2 == pytest.approx(ground * (1 - occlusion.HALO_MID) ** 2)
    assert occlusion.seam_mid(ground, 0.0) == pytest.approx((ground, occlusion.HALO_MID))
    spots = occlusion._Spots()
    occlusion._halo(spots, box(0, 0, 10, 10), 2.0, mid)
    pos, _, uv, _, _ = spots.mesh(lambda x, y: np.zeros(np.shape(x)), lambda x, y: np.zeros(np.shape(x))).arrays()
    r = np.hypot(uv[:, 0] - 0.5, uv[:, 1] - 0.5) * 2
    # La fila intermedia (a 0,4 del ancho del muro) lleva el radio de textura nuevo, también en los abanicos.
    out = np.maximum.reduce([pos[:, 0] - 10, -pos[:, 0], pos[:, 1] - 10, -pos[:, 1]])
    side = (out > 0.5) & (out < 1.1) & (np.abs(pos[:, 0] - 5) < 5.01)
    assert np.isclose(r, mid, atol=1e-6).sum() >= 8 and np.allclose(r[side], mid, atol=1e-6) and side.any()


def test_inner_corners_of_blocks_and_patios():
    w = [1.2]
    assert occlusion.inner_corners([box(0, 0, 10, 10)], w) == []
    # Una L de dos edificios vecinos: un solo rincón, en (10, 10); el muro medianero no cuenta.
    corners = occlusion.inner_corners([box(0, 0, 10, 10), box(10, 0, 16, 20)], [1.2, 2.0])
    assert len(corners) == 1 and corners[0][:2] == pytest.approx((10.0, 10.0), abs=0.2)
    assert corners[0][4] == pytest.approx(np.pi / 2, abs=0.05)
    assert corners[0][2] == pytest.approx(2.0 * 1.6)  # el ancho del halo del edificio más alto
    # Un patio: sus cuatro esquinas, con manchas más grandes que las de un rincón de afuera.
    court = Polygon([(0, 0), (30, 0), (30, 30), (0, 30)], [[(10, 10), (20, 10), (20, 20), (10, 20)]])
    found = occlusion.inner_corners([court], w)
    assert len(found) == 4 and all(10 - 0.2 <= x <= 20 + 0.2 and 10 - 0.2 <= y <= 20 + 0.2 for x, y, *_ in found)
    assert all(r == pytest.approx(1.2 * 1.6 * 1.33) for _, _, r, *_ in found)
    # Cada rincón abre 90° hacia el patio: el centro del sector apunta al centro del patio.
    for x, y, _, start, sweep in found:
        assert sweep == pytest.approx(np.pi / 2, abs=0.05)
        mid = np.array([np.cos(start + sweep / 2), np.sin(start + sweep / 2)])
        to_centre = np.array([15.0 - x, 15.0 - y]) / np.hypot(15.0 - x, 15.0 - y)
        assert mid @ to_centre > 0.99


def test_corner_wedge_covers_the_open_sector_and_faces_up():
    (x, y, r, start, sweep), = occlusion.inner_corners([box(0, 0, 10, 10), box(10, 0, 16, 20)], [1.2, 2.0])
    spots = occlusion._Spots()
    occlusion._wedge(spots, (x, y), r, start, sweep)
    flat = lambda px, py: np.zeros(np.shape(px))
    pos, _, uv, _, idx = spots.mesh(flat, flat).arrays()
    tri = pos[idx.reshape(-1, 3)]
    assert (np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])[:, 2] > 0).all()
    assert len(pos) < 21 and uv.min() >= 0 and uv.max() <= 1  # menos que una mancha redonda entera
    # Hacia el rincón abierto (x < 10, y > 10) llega al radio; hacia adentro de los edificios casi nada.
    rel = pos[:, :2] - [x, y]
    assert ((rel[:, 0] < -0.7 * r) & (rel[:, 1] > -0.1)).any() and ((rel[:, 1] > 0.7 * r) & (rel[:, 0] < 0.1)).any()
    assert not ((rel[:, 0] > 0.3 * r) & (rel[:, 1] < -0.3 * r)).any()


def test_contact_nodes_add_corner_spots_with_their_own_material():
    made = {}
    flat = lambda x, y: np.zeros(np.shape(x))
    recs = [{"poly": box(0, 0, 10, 10), "height": 9.0}, {"poly": box(10, 0, 16, 20), "height": 20.0}]
    nodes, stats = occlusion.contact_nodes(recs, [9.0, 20.0], [], [], flat, flat, flat, CFG, lambda name, k: made.setdefault(name, (len(made), k))[0])
    assert stats["inner_corners"] == 1 and {"ContactShadows_Buildings", "ContactShadows_Corners"} <= {n.name for n in nodes}
    assert made["ContactShadows_Corners"][1] == CFG["inner_corners"]
    assert made["ContactShadows_Buildings"][1] == pytest.approx(CFG["ground"] + CFG["seam"])


def test_tree_spots_follow_the_crown():
    crown = MeshBuilder()
    from mapgen import layers

    layers.add_oriented_box(crown, (0.0, 0.0), (1.0, 0.0), 0.15, 0.15, 0.0, 3.0, (0.4, 0.3, 0.2))  # tronco
    layers.add_oriented_box(crown, (0.0, 0.0), (1.0, 0.0), 2.0, 2.0, 3.0, 6.0, (0.2, 0.5, 0.2))  # copa
    inst = np.array([[0.0, 0.0, 0.0, 0.0, 1.0, 1.0], [20.0, 0.0, 0.0, 0.0, 2.0, 1.0]])
    found = occlusion.tree_crowns([Node("Trees_broadleaf_1", [(crown, 0)], inst), Node("Benches", [(crown, 0)], inst)])
    assert len(found) == 2 and found[1][2] == pytest.approx(2 * found[0][2])
    assert 2.0 <= found[0][2] <= 2.0 * np.sqrt(2) + 1e-6 and found[0][3] is False
    # La mancha toma ese radio (y un matorral algo más), no el que sale del alto.
    assert occlusion._tree_radius((0, 0, 0.0, False, 3.0)) == pytest.approx(3.0)
    assert occlusion._tree_radius((0, 0, 0.0, True, 1.0)) == pytest.approx(1.1)
    assert occlusion._tree_radius((0, 0, 10.0, False)) == pytest.approx(3.6)


def test_shadow_rises_onto_the_pavement_but_not_onto_a_curb_or_another_floor():
    prims = _prims(streetlife.car("sedan", 0))
    rows = np.array([[0.0, 0.0, 1.0, 0.4, 1.0, 1.0], [20.0, 0.0, 1.0, 0.0, 1.0, 1.0], [40.0, 0.0, 1.0, 0.0, 1.0, 1.0]])

    def surface(x, y):
        x, y = np.asarray(x, float), np.asarray(y, float)
        road = np.full(x.shape, 1.05)  # calzada 5 cm sobre el terreno
        road[(x > 15) & (x < 25) & (y > 1.0)] = 1.2  # vereda que el margen de la sombra alcanza a pisar
        road[x > 35] = 9.0  # un tablero encima (otro piso): no se sube hasta allá
        return road

    out, _ = occlusion.object_shadows([Node("ParkedCars_sedan_1", prims, rows)], CFG, lambda name, k: 0, surface)
    z = out[0].instances[:, 2]
    assert z == pytest.approx([1.05, 1.05, 1.0 + occlusion.MAX_RAISE])
    # Con pendiente, se compara contra el plano del auto y no contra su centro.
    tilted = np.array([[0.0, 0.0, 1.0, 0.0, 1.0, 1.0, 0.1, 0.0]])
    out, _ = occlusion.object_shadows([Node("ParkedCars_sedan_1", prims, tilted)], CFG, lambda name, k: 0,
                                         lambda x, y: 1.0 + 0.1 * np.asarray(x, float) + 0.05)  # fmt: skip
    assert out[0].instances[0, 2] == pytest.approx(1.05)
