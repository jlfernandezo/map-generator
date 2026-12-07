"""Azoteas: estanques, equipos, extractores, antenas y casetas sobre los techos planos (mapgen.rooftops)."""

import numpy as np
import shapely
from shapely.geometry import box

from mapgen import layers, rooftops
from mapgen.gltf import MeshBuilder, view_range


def _kinds(placed):
    return [p[0] for p in placed]


def test_tanks_follow_climate():
    block = box(0, 0, 30, 16)
    hot = sum("tank" in _kinds(rooftops.plan(block, i, 18.0, 6, "residential", "arid_hot")) for i in range(200))
    cold = sum("tank" in _kinds(rooftops.plan(block, i, 18.0, 6, "residential", "boreal")) for i in range(200))
    assert hot > 120 and cold < 40 and hot > 3 * cold
    assert rooftops.tank_chance("unknown") == 0.4


def test_office_gets_ac_and_extractors_house_gets_nothing():
    office = box(0, 0, 40, 25)
    placed = [p for i in range(20) for p in rooftops.plan(office, i, 30.0, 9, "office", "temperate")]
    kinds = _kinds(placed)
    assert kinds.count("ac") >= 40 and kinds.count("extractor") >= 20 and "tank" not in kinds
    # Una casa de dos pisos no lleva nada; una nave sí (extractores), pero sin antenas.
    assert rooftops.plan(box(0, 0, 12, 10), 1, 6.0, 2, "residential", "arid_hot") == []
    hall = _kinds([p for i in range(10) for p in rooftops.plan(box(0, 0, 60, 30), i, 8.0, 1, "industrial", "temperate")])
    assert "extractor" in hall and "antenna" not in hall and "dish" not in hall


def test_plan_stays_inside_and_apart():
    plan = shapely.Polygon([(0, 0), (40, 0), (40, 12), (12, 12), (12, 30), (0, 30)])  # en L
    for i in range(30):
        taken = [(np.array([5.0, 5.0]), 2.0)]
        placed = rooftops.plan(plan, i, 20.0, 7, "residential", "subtropical", taken)
        assert len(taken) == 1 + len(placed)
        for kind, x, y, yaw, *_ in placed:
            assert plan.buffer(-1.0).contains(rooftops.footprint(kind, x, y, yaw))
        feet = [rooftops.footprint(kind, x, y, yaw) for kind, x, y, yaw, *_ in placed]
        pts = [(np.asarray(c), r) for c, r in taken]
        for a in range(len(pts)):
            for b in range(a + 1, len(pts)):
                if "solar" in (placed[a - 1][0] if a else None, placed[b - 1][0]):
                    # Los paneles son rectángulos en hileras: se mira que no se pisen con nada.
                    shape_a = feet[a - 1] if a else shapely.Point(*pts[0][0]).buffer(pts[0][1])
                    assert shape_a.intersection(feet[b - 1]).area < 1e-6
                    continue
                assert np.linalg.norm(pts[a][0] - pts[b][0]) > pts[a][1] + pts[b][1]
    # Sin antenas si OSM ya tiene un mástil en el techo.
    many = [p for i in range(40) for p in rooftops.plan(box(0, 0, 30, 20), i, 18.0, 6, "residential", "temperate", antennas=False)]
    assert not {"antenna", "dish"} & set(_kinds(many))


def test_blocked_roofs():
    assert rooftops.blocker({"roof:material": "grass"}) == "green"
    assert rooftops.blocker({"roof:garden": "yes"}) == "green"
    assert rooftops.blocker({"generator:source": "solar"}) == "solar"
    assert rooftops.blocker({"aeroway": "helipad"}) == "helipad"
    assert rooftops.blocker({"parking": "rooftop"}) == "parking"
    assert rooftops.blocker({"roof:material": "gravel", "building": "apartments"}) is None
    roof = box(0, 0, 20, 20)
    panels = [box(1, 1, 19, 12)]
    assert rooftops.solar_covered(roof, panels, shapely.STRtree(panels))
    assert not rooftops.solar_covered(roof, [box(1, 1, 4, 4)], shapely.STRtree([box(1, 1, 4, 4)]))


def test_gear_cap_and_shared_models():
    gear = rooftops.RoofGear(limit=10)
    placed = [("ac", 1.0, 2.0, 0.0, 1.0, 1.0)] * 6
    assert gear.add(0, placed, 12.0) == 6
    assert gear.add(0, placed, 12.0) == 0  # pasaría el tope de la tesela
    assert gear.add(1, placed, 12.0) == 6  # otra tesela tiene su propio tope
    nodes = gear.nodes(3)
    assert len(nodes) == 1 and nodes[0].name == "RoofGear_ac" and nodes[0].instances.shape == (12, 6)
    assert view_range("RoofGear_ac_03")["mapgen_shadow"] is False and view_range("RoofGear_tank_00")["mapgen_shadow"] is True
    assert gear.counts() == {"roof_ac_units": 12}
    for kind, make in rooftops.MODELS.items():
        pos = make().arrays()[0]
        assert pos[:, 2].min() >= -1e-6 and pos[:, 2].max() < 3.5, kind
        assert len(make().arrays()[4]) // 3 <= 120, kind  # modelos livianos


def test_lift_room_and_instanced_extras():
    block = box(0, 0, 30, 16)
    # Con 6 pisos aparece la sala de máquinas del ascensor junto a la escalera: más alta que la caseta.
    tall = [layers.add_roof_extras(MeshBuilder(), block, i, 18.0, 18.0, "office", (0.8, 0.8, 0.8), floors=6, instanced=True) for i in range(10)]
    low = [layers.add_roof_extras(MeshBuilder(), block, i, 9.0, 9.0, "office", (0.8, 0.8, 0.8), floors=3, instanced=True) for i in range(10)]
    assert sum(tall) > sum(low)
    mesh = MeshBuilder()
    taken: list = []
    for i in range(10):
        if layers.add_roof_extras(mesh, block, i, 18.0, 18.0, "office", (0.8, 0.8, 0.8), taken, floors=6, instanced=True):
            break
    z = mesh.arrays()[0][:, 2]
    assert z.max() > 18.0 + 2.5 and taken  # el espacio ocupado queda anotado para las copias
