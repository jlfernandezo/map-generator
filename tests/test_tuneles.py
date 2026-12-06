"""Bocas de túnel: una zanja que baja desde la superficie hasta donde la vía de OSM entra bajo tierra."""

import numpy as np
import pytest
import shapely
from shapely.geometry import LineString, Point, box

from mapgen import layers, portals
from mapgen.osm import Feature
from mapgen.rules import load_rules
from mapgen.terrain import HeightField


def _flat(size=120.0, step=4.0, z=10.0):
    xs = np.arange(-size, size + step, step)
    return HeightField(xs[0], xs[0], step, step, np.full((len(xs), len(xs)), z))


def _ramp_scene(tags=None, building=None):
    hf = _flat()
    approach = Feature("road", LineString([(-80.0, 0.0), (0.0, 0.0)]), {"highway": "service"}, 1)
    tunnel = Feature("road", LineString([(0.0, 0.0), (60.0, 0.0)]), {"highway": "service", "tunnel": "yes", "layer": "-1", **(tags or {})}, 2)
    area = box(-110.0, -110.0, 110.0, 110.0)
    return portals.plan([approach, tunnel], hf, area, [building] if building is not None else [], rules=load_rules()), hf


def test_a_parking_tunnel_gets_a_ramp_down_to_a_dark_mouth():
    plan, hf = _ramp_scene()
    assert plan is not None and len(plan.portals) == 1
    p = plan.portals[0]
    assert p.kind == "ramp"
    # La rampa va por la vía que llega y termina en la boca, donde empieza el túnel.
    assert np.allclose(p.axis[-1], (0.0, 0.0), atol=0.6) and p.axis[0][0] < -10.0
    assert abs(p.floor[0] - p.ground[0]) < 0.1  # parte a ras de suelo
    assert p.depth >= p.clearance + 0.3  # la boca cabe entera bajo el suelo
    slopes = -np.diff(p.floor) / np.linalg.norm(np.diff(p.axis, axis=0), axis=1)
    assert slopes.max() <= 0.12 + 1e-6
    # El terreno tiene un hoyo justo ahí, y lo que queda de las celdas cortadas sigue a ras.
    assert plan.cells.any()
    chunk = layers.Chunk(0, 0, hf.x0, hf.y0, hf.x0 + hf.dx * (hf.nx - 1), hf.y0 + hf.dy * (hf.ny - 1), 0)
    mesh = layers.build_terrain(hf, chunk, 0, hf.nx - 1, 0, hf.ny - 1, portals=plan)
    pos, idx = mesh.arrays()[0], mesh.arrays()[-1].reshape(-1, 3)
    centres = pos[idx].mean(axis=1)
    inside = shapely.contains_xy(plan.hole.buffer(-0.05), centres[:, 0], centres[:, 1])
    assert not inside.any()
    assert np.allclose(pos[:, 2], 10.0)
    meshes = portals.build(plan, hf)
    assert not meshes["concrete"].empty and not meshes["dark"].empty
    concrete = meshes["concrete"].arrays()[0]
    assert concrete[:, 2].min() < 10.0 - p.clearance and concrete[:, 2].max() <= 10.0 + portals.COPING + 1e-4


def test_a_pedestrian_subway_gets_stairs_with_railings():
    hf = _flat()
    walk = Feature("road", LineString([(-60.0, 20.0), (0.0, 20.0)]), {"highway": "footway"}, 1)
    under = Feature("road", LineString([(0.0, 20.0), (40.0, 20.0)]), {"highway": "footway", "tunnel": "yes", "layer": "-1"}, 2)
    plan = portals.plan([walk, under], hf, box(-110.0, -110.0, 110.0, 110.0), [], rules=load_rules())
    assert plan is not None and plan.portals[0].kind == "stairs"
    meshes = portals.build(plan, hf)
    assert not meshes["rail"].empty
    rail = meshes["rail"].arrays()[0]
    assert rail[:, 2].max() >= 10.0 + portals.RAILING - 0.1


def test_no_trench_through_a_building_or_a_street():
    # Un edificio pegado a la boca por los dos lados: no hay dónde cavar.
    wall = box(-90.0, -8.0, 70.0, -2.6).union(box(-90.0, 2.6, 70.0, 8.0))
    plan, _ = _ramp_scene(building=wall)
    assert plan is None or all(not p.hole.intersects(wall) for p in plan.portals)
    # Un paso cubierto no es un túnel.
    plan, _ = _ramp_scene({"tunnel": "building_passage"})
    assert plan is None
    # Una calle que cruza encima de la rampa la corta: la zanja no la invade.
    hf = _flat()
    approach = Feature("road", LineString([(-80.0, 0.0), (0.0, 0.0)]), {"highway": "service"}, 1)
    tunnel = Feature("road", LineString([(0.0, 0.0), (60.0, 0.0)]), {"highway": "service", "tunnel": "yes"}, 2)
    cross = Feature("road", LineString([(-12.0, -60.0), (-12.0, 60.0)]), {"highway": "primary"}, 3)
    plan = portals.plan([approach, tunnel, cross], hf, box(-110.0, -110.0, 110.0, 110.0), [], rules=load_rules())
    for p in plan.portals if plan else []:
        assert p.hole.distance(cross.geom) > 3.0


def test_no_portals_without_tunnels():
    hf = _flat()
    road = Feature("road", LineString([(-80.0, 0.0), (80.0, 0.0)]), {"highway": "residential"}, 1)
    assert portals.plan([road], hf, box(-110.0, -110.0, 110.0, 110.0), [], rules=load_rules()) is None


def test_the_street_graph_follows_the_ramp_down():
    plan, hf = _ramp_scene()
    field = portals.Field(hf, plan)
    p = plan.portals[0]
    mid = p.axis[len(p.axis) // 2]
    assert abs(float(field.sample(np.array([mid[0]]), np.array([mid[1]]))[0]) - p.floor[len(p.axis) // 2]) < 0.05
    assert float(field.sample(np.array([-100.0]), np.array([50.0]))[0]) == 10.0


def test_a_road_tunnel_mouth_gets_warning_stripes_and_lamps():
    plan, hf = _ramp_scene({"highway": "service"})
    meshes = portals.build(plan, hf)
    p = plan.portals[0]
    if p.width < 4.0:  # una rampa de servicio angosta no lleva franjas: se prueba con una calle
        hf = _flat()
        approach = Feature("road", LineString([(-80.0, 0.0), (0.0, 0.0)]), {"highway": "residential"}, 1)
        tunnel = Feature("road", LineString([(0.0, 0.0), (60.0, 0.0)]), {"highway": "residential", "tunnel": "yes", "layer": "-1"}, 2)
        plan = portals.plan([approach, tunnel], hf, box(-110.0, -110.0, 110.0, 110.0), [], rules=load_rules())
        meshes, p = portals.build(plan, hf), plan.portals[0]
    stripes, lamps = meshes["stripes"].arrays(), meshes["lamps"].arrays()
    lid = p.floor[-1] + p.clearance
    assert np.allclose(stripes[0][:, 2].min(), lid) and stripes[0][:, 2].max() == pytest.approx(lid + portals.STRIPE)
    colours = np.unique(np.round(stripes[3][:, :3].astype(float), 2), axis=0)
    assert any(np.allclose(c, portals.STRIPE_YELLOW, atol=0.01) for c in colours) and any(np.allclose(c, portals.STRIPE_BLACK, atol=0.01) for c in colours)
    assert (lamps[1][:, 2] < -0.99).all() and (lamps[0][:, 0] > 0).all()  # miran hacia abajo, dentro del túnel
