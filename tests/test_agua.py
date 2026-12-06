"""Agua de ciudad: muelles verticales, cierres que no se repiten ni se mojan y botes solo donde OSM los amarra."""

import math

import numpy as np
import shapely
from shapely.geometry import LineString, Point, box

from mapgen import barriers, boats, quays
from mapgen.osm import Feature
from mapgen.terrain import HeightField


class _Levels:
    """Lo que ``quays.plan`` usa de ``water.WaterLevels``: la geometría y el nivel."""

    def __init__(self, geom, hf, level):
        self.geom, self.hf, self.level = geom, hf, level

    def surface(self, x, y):
        x, y = np.atleast_1d(x), np.atleast_1d(y)
        return np.where(shapely.contains_xy(self.geom, x, y), self.level, np.nan)


def _canal(width=12.0, level=0.0, land=2.0):
    """Un canal recto de ``width`` metros entre dos calles, con el agua ya nivelada en la grilla (como la deja
    ``water.level_water``: cada vértice de una celda que toca el agua queda al nivel)."""
    step = 4.0
    xs = np.arange(-60.0, 60.0 + step, step)
    gx, _ = np.meshgrid(xs, xs)
    canal = box(-100.0, -width / 2, 100.0, width / 2)
    heights = np.full(gx.shape, land)
    hf = HeightField(xs[0], xs[0], step, step, heights)
    from mapgen.water import _touched_vertices

    heights[_touched_vertices(canal, hf)] = level
    area = box(-60.0, -60.0, 60.0, 60.0)
    water = canal.intersection(area)
    hard = box(-60.0, -60.0, 60.0, 60.0).difference(canal)
    return hf, _Levels(water, hf, level), area, hard, step


def test_a_city_canal_gets_vertical_quays_at_street_level():
    hf, levels, area, hard, step = _canal()
    plan = quays.plan(levels, hf, area, hard, None, step)
    assert plan is not None and len(plan.runs) == 2  # una por orilla
    assert sum(run.length for run in plan.runs) > 150.0
    for run in plan.runs:
        assert np.allclose(run.level, 0.0)
        assert np.all(run.top - run.level >= quays.MIN_FREEBOARD - 1e-6)
        assert np.all(run.top - run.level <= quays.MAX_FREEBOARD + 1e-6)
    field = plan.field
    # tierra a la altura de la calle hasta el canto, y el agua abajo: un escalón, no una rampa
    for y in (7.0, 6.2, -6.2, -7.0):
        assert abs(float(field.sample(np.array([10.0]), np.array([y]))[0]) - 2.0) < 0.15
    for y in (5.0, 0.0, -5.0):
        assert float(plan.below.sample(np.array([10.0]), np.array([y]))[0]) < 0.3
    wall, coping = quays.walls(plan, 3.6)
    assert not wall.empty and not coping.empty
    pos = wall.arrays()[0]
    assert pos[:, 2].max() >= 1.9 and pos[:, 2].min() < -0.5  # del borde hasta bajo el agua


def test_soft_banks_and_narrow_ditches_keep_a_natural_shore():
    hf, levels, area, hard, step = _canal()
    assert quays.plan(levels, hf, area, hard, area, step) is None  # un parque a la orilla: talud
    hf, levels, area, hard, step = _canal(width=3.0)
    assert quays.plan(levels, hf, area, hard, None, step) is None  # una zanja


def test_the_terrain_never_ramps_from_a_quay_top_down_to_the_water():
    """Donde el muelle termina, la grilla no une lo alto del muelle con el fondo por una celda sin cortar."""
    hf, levels, area, hard, step = _canal()
    hard = hard.difference(box(20.0, -60.0, 60.0, 60.0))  # al este, orilla blanda: ahí el muelle se acaba
    soft = box(20.0, -60.0, 60.0, 60.0)
    plan = quays.plan(levels, hf, area, hard, soft, step)
    assert plan is not None
    h = hf.heights
    wet = np.zeros(h.shape, bool)
    gx, gy = np.meshgrid(hf.x0 + np.arange(hf.nx) * hf.dx, hf.y0 + np.arange(hf.ny) * hf.dy)
    wet = shapely.contains_xy(levels.geom, gx, gy)
    for j in range(hf.ny - 1):
        for i in range(hf.nx - 1):
            if plan.cells[j, i]:
                continue
            corners = [(j, i), (j + 1, i), (j, i + 1), (j + 1, i + 1)]
            if any(wet[c] for c in corners):
                assert max(h[c] for c in corners) - min(h[c] for c in corners) <= 2.0 + 1e-6  # nunca más que la orilla


def test_osm_walls_on_a_quay_or_in_the_water_are_not_drawn():
    hf, levels, area, hard, step = _canal()
    plan = quays.plan(levels, hf, area, hard, None, step)
    wet, strip = quays.keep_out(plan)
    flat = HeightField(-60.0, -60.0, 4.0, 4.0, np.zeros((31, 31)))
    along_quay = Feature("barrier", LineString([(-40.0, 6.5), (40.0, 6.5)]), {"barrier": "retaining_wall"}, 1)
    in_water = Feature("barrier", LineString([(-40.0, 0.0), (40.0, 0.0)]), {"barrier": "wall"}, 2)
    railing = Feature("barrier", LineString([(-40.0, 6.8), (40.0, 6.8)]), {"barrier": "fence"}, 3)
    inland = Feature("barrier", LineString([(-40.0, 30.0), (40.0, 30.0)]), {"barrier": "wall"}, 4)
    meshes, count = barriers.build([along_quay, in_water, railing, inland], flat, area, wet, strip)
    assert count == 2  # la baranda del muelle y el muro tierra adentro
    walls = meshes["Walls"].arrays()[0]
    assert np.all(np.abs(walls[:, 1] - 30.0) < 1.0)
    assert not meshes["Fences"].empty


def test_no_boats_without_osm_moorings():
    water = box(-50, -50, 50, 50)
    assert boats.plan([], water, [], box(-60, -60, 60, 60)) == []


def test_boats_tie_up_along_a_mooring_line_and_float_inside_the_water():
    water = box(-60, -20, 60, 20)
    area = box(-70, -70, 70, 70)
    line = LineString([(-50, 20), (50, 20)])  # el canto del muelle, con mooring=yes
    placed = boats.plan([("line", line, {"mooring": "yes"})], water, [], area)
    assert len(placed) >= 5
    inner = water.buffer(-0.2)
    for x, y, yaw, shape in placed:
        hull = boats.footprint(x, y, yaw, shape)
        assert inner.contains(hull)
        assert abs(math.sin(yaw)) < 0.05  # de costado, paralelo al muelle
        assert line.distance(Point(x, y)) < SHAPE_BEAM(shape)
    polys = [boats.footprint(*p) for p in placed]
    assert all(not a.intersects(b) for k, a in enumerate(polys) for b in polys[k + 1 :])


def SHAPE_BEAM(shape):
    return boats.SHAPES[shape][1] + 1.0


def test_marina_boats_moor_bow_on_to_the_pontoons_and_never_on_them():
    water = box(-80, -80, 80, 80)
    area = box(-90, -90, 90, 90)
    pontoon = box(-50, -1.5, 50, 1.5)
    marina = box(-70, -70, 70, 70)
    placed = boats.plan([("marina", marina, {"leisure": "marina"})], water, [pontoon], area)
    assert len(placed) >= 20
    for x, y, yaw, shape in placed:
        hull = boats.footprint(x, y, yaw, shape)
        assert not hull.intersects(pontoon)
        assert abs(math.cos(yaw)) < 0.05  # de punta (o de popa) contra el pantalán
    assert {shape for *_, shape in placed} <= {"sail", "motor"}


def test_a_narrow_canal_gets_long_barges():
    water = box(-100, -5, 100, 5)
    placed = boats.plan([("line", LineString([(-80, 5), (80, 5)]), {"mooring": "yes"})], water, [], box(-120, -120, 120, 120))
    assert placed and all(shape == "barge" for *_, shape in placed)


def test_boat_models_float_with_their_hull_in_the_water():
    for shape in boats.SHAPES:
        model = boats.boat(shape, 0)
        hull = model["hull"].arrays()[0]
        length, beam, freeboard, _ = boats.SHAPES[shape]
        assert hull[:, 2].min() < -0.1 and abs(hull[:, 2].max() - freeboard) < 0.4
        assert abs(np.ptp(hull[:, 0]) - length) < 0.1 and np.ptp(hull[:, 1]) <= beam + 1e-6


def test_a_mapped_quay_makes_a_wall_even_behind_a_park_and_takes_its_material():
    hf, levels, area, hard, step = _canal()
    north = Feature("quay", LineString([(-60.0, 6.0), (60.0, 6.0)]), {"man_made": "quay", "material": "sandstone"}, 1)
    south_wall = Feature("barrier", LineString([(-60.0, -6.0), (60.0, -6.0)]), {"barrier": "retaining_wall", "material": "steel"}, 2)
    park_north = box(-60.0, 6.0, 60.0, 60.0)
    plan = quays.plan(levels, hf, area, hard, park_north, step, [north, south_wall])
    assert plan is not None and len(plan.runs) == 2  # el parque no gana: OSM dice que ahí hay muelle
    by_side = {("north" if run.points[:, 1].mean() > 0 else "south"): run.material for run in plan.runs}
    assert by_side == {"north": "stone", "south": "steel"}
    wall, _ = quays.walls(plan, 3.6, "steel")
    assert not wall.empty and wall.arrays()[0][:, 1].max() < 0  # solo el tramo de acero
    # sin el muelle dibujado, el parque deja la orilla natural en ese lado
    alone = quays.plan(levels, hf, area, hard, park_north, step)
    assert alone is not None and len(alone.runs) == 1 and alone.runs[0].material == ""


def test_quay_material_names():
    assert quays.material_of({"material": "Brick"}) == "brick"
    assert quays.material_of({"wall:material": "reinforced_concrete"}) == "concrete"
    assert quays.material_of({"material": "timber"}) == "wood"
    assert quays.material_of({"material": "unobtainium"}) == ""
