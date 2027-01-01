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
    assert {shape for *_, shape in placed} <= {"sail", "motor", "yacht"}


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


def _coast(land_height):
    """Mar al este de x = 0, tierra plana a ``land_height`` al oeste."""
    from mapgen.terrain import HeightField

    step = 4.0
    xs = np.arange(-400.0, 400.0 + step, step)
    gx, _ = np.meshgrid(xs, xs)
    heights = np.where(gx < 0, land_height, 0.0)
    hf = HeightField(xs[0], xs[0], step, step, heights.astype(float))
    area = box(-400.0, -400.0, 400.0, 400.0)
    sea = box(0.0, -400.0, 400.0, 400.0)
    return hf, area, sea


def test_built_coast_comes_down_to_the_water_and_cliffs_stay():
    from mapgen import coast
    from mapgen.rules import load_rules

    rule = load_rules(None)["terrain"]["coast"]
    road = Feature("road", LineString([(-20.0, -400.0), (-20.0, 400.0)]), {"highway": "primary"}, 1)
    # Un malecón que la elevación lee a 14 m: baja a ~2 m en la orilla y vuelve a 14 m tierra adentro.
    hf, area, sea = _coast(14.0)
    done = coast.ease(hf, [(sea, 0.0)], area, coast.low_ground([road], []), rule)
    assert done["coast_lowered_m"] > 500
    edge = float(hf.sample(np.array([-4.0]), np.array([0.0]))[0])
    assert 1.0 < edge < 3.5
    assert abs(float(hf.sample(np.array([-300.0]), np.array([0.0]))[0]) - 14.0) < 0.01
    assert float(hf.sample(np.array([8.0]), np.array([0.0]))[0]) == 0.0  # el mar no se toca
    # Una costa natural, sin nada construido: queda como está.
    hf, area, sea = _coast(14.0)
    assert coast.ease(hf, [(sea, 0.0)], area, coast.low_ground([], []), rule)["coast_lowered_m"] == 0
    # Un acantilado de 40 m, aunque tenga una calle encima: también.
    hf, area, sea = _coast(40.0)
    assert coast.ease(hf, [(sea, 0.0)], area, coast.low_ground([road], []), rule)["coast_lowered_m"] == 0
    # Una orilla recta junto a la ciudad baja aunque OSM no dibuje la explanada.
    hf, area, sea = _coast(12.0)
    house = {"poly": box(-150.0, -10.0, -130.0, 10.0)}
    done = coast.ease(hf, [(sea, 0.0)], area, None, rule, coast.built_near([], [house]))
    assert done["coast_lowered_m"] > 100


def test_short_gaps_along_a_lowered_coast_are_bridged():
    from mapgen.coast import _bridge_gaps

    got = _bridge_gaps(np.array([0, 5, 5, 0, 0, 0, 7, 7, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0.0]), 4)
    assert np.allclose(got[3:6], [5.5, 6.0, 6.5]) and not got[8:].any()


def _harbour_image(size_m=300.0, px=0.5):
    """Imagen de un puerto de juguete: mar oscuro, tierra gris a la izquierda (x < -100)."""
    from PIL import Image, ImageDraw

    n = int(size_m / px)
    im = Image.new("RGB", (n, n), (8, 22, 34))
    d = ImageDraw.Draw(im)
    half = size_m / 2

    def to_px(x, y):
        return ((x + half) / px, (half - y) / px)

    d.rectangle([to_px(-half, half), to_px(-100.0, -half)], fill=(120, 118, 112))
    return im, d, to_px, (-half, -half, half, half), box(-100.0, -half, half, half)


def _rotated(cx, cy, length, beam, angle):
    a = math.radians(angle)
    ax, sd = np.array([math.cos(a), math.sin(a)]), np.array([-math.sin(a), math.cos(a)])
    c = np.array([cx, cy])
    return [tuple(c + ax * u * length / 2 + sd * v * beam / 2) for u, v in ((1, 1), (1, -1), (-1, -1), (-1, 1))]


def test_ships_seen_on_the_water_and_crane_booms_are_not_ships():
    from mapgen import harbour
    from mapgen.rules import load_rules

    rule = load_rules(None)["harbour"]
    im, d, to_px, rect, water = _harbour_image()
    d.polygon([to_px(*p) for p in _rotated(40.0, 60.0, 120.0, 18.0, 20.0)], fill=(200, 200, 196))  # un barco suelto
    # Dos barcos abarloados, a un metro: el cierre de la máscara los junta en una sola mancha.
    d.polygon([to_px(*p) for p in _rotated(20.0, -60.0, 100.0, 16.0, 0.0)], fill=(190, 60, 50))
    d.polygon([to_px(*p) for p in _rotated(20.0, -77.0, 90.0, 16.0, 0.0)], fill=(70, 70, 75))
    # La pluma de una grúa: sale del muelle en perpendicular.
    d.polygon([to_px(*p) for p in _rotated(-75.0, 0.0, 50.0, 6.0, 0.0)], fill=(60, 110, 180))
    ships = harbour.find_ships(np.asarray(im), rect, water, rule)
    lone = [s for s in ships if abs(s.centre[1] - 60.0) < 8]
    assert len(lone) == 1 and abs(lone[0].length - 120.0) < 6 and abs(lone[0].beam - 18.0) < 4
    assert abs(abs(lone[0].axis[0]) - math.cos(math.radians(20))) < 0.05
    rafted = [s for s in ships if -90 < s.centre[1] < -50]
    assert len(rafted) == 2
    assert not [s for s in ships if s.centre[0] < -40]  # la pluma no es barco


def test_containers_only_in_blocks_and_cranes_face_the_water():
    from mapgen import harbour
    from mapgen.rules import load_rules

    rule = load_rules(None)["harbour"]
    im, d, to_px, rect, water = _harbour_image()
    land = box(-150.0, -150.0, -100.0, 150.0)
    yard = box(-148.0, -148.0, -101.0, 148.0)
    # Un bloque de pilas de colores (4 filas de cajas) y, aparte, una raya amarilla de una caja de ancho.
    colours = [(200, 40, 30), (30, 70, 170), (220, 130, 20), (40, 140, 60)]
    for i in range(4):
        y0 = 40.0 + i * 2.8
        d.rectangle([to_px(-140.0, y0 + 2.4), to_px(-125.0, y0)], fill=colours[i])
    d.rectangle([to_px(-140.0, -40.0), to_px(-110.0, -41.0)], fill=(230, 200, 20))
    stacks = harbour.find_containers(np.asarray(im), rect, [yard], water.buffer(20.0), rule)
    assert stacks
    assert all(30.0 < y < 60.0 for (x, y), *_ in stacks)  # nada en la raya
    cranes = harbour.berth_cranes([land], water, 100.0, 10)
    assert len(cranes) >= 2
    for (x, y), (sx, sy) in cranes:
        assert abs(x + 100.0) < 1.0 and sx > 0.99  # en el borde, mirando al mar


def test_container_atlas_and_box_faces_without_network():
    import io

    from PIL import Image

    from mapgen import harbour_art as art
    from mapgen.gltf import MeshBuilder

    atlas = art.container_atlas(None)  # sin red: corrugado generado por código
    img = Image.open(io.BytesIO(atlas["image"]))
    assert img.size == (art.ATLAS, art.ATLAS) and 150 < float(atlas["mean"][0]) < 240
    for a, b in ((art.SIDE, art.ROOF), (art.ROOF, art.DOOR)):
        assert a[3] < b[1]  # regiones sin traslape
    mesh = MeshBuilder()
    art.container(mesh, (0.0, 0.0), (1.0, 0.0), 0.0, art.tint((0.8, 0.1, 0.1), atlas["mean"]))
    pos, _, uv, col, idx = mesh.arrays()
    assert len(idx) == 5 * 6  # cuatro caras y el techo
    assert np.isclose(np.ptp(pos[:, 0]), art.BOX_L) and np.isclose(np.ptp(pos[:, 1]), art.BOX_W) and np.isclose(pos[:, 2].max(), art.BOX_H)
    assert (uv >= 0).all() and (uv <= 1).all()
    assert col[:, 0].max() > 0.5 and col[:, 1].max() < 0.2  # rojo: el color va por vértice


def test_ship_kinds_and_their_meshes():
    from mapgen import harbour, harbour_art as art
    from mapgen.gltf import MeshBuilder

    assert harbour.ship_kind(20.0, 6.0, 0.3, False) == "small"
    assert harbour.ship_kind(130.0, 16.0, 0.05, False) == "naval"
    assert harbour.ship_kind(190.0, 32.0, 0.3, False) == "bulk"
    assert harbour.ship_kind(70.0, 14.0, 0.3, False) == "cargo"
    assert harbour.ship_kind(250.0, 40.0, 0.4, True) == "container"
    paint = art.paint_material(None)["mean"]
    box_mean = art.container_atlas(None)["mean"]
    for kind, length, beam, stacks in (("small", 18.0, 5.0, []), ("naval", 130.0, 16.0, []), ("bulk", 190.0, 32.0, []),
                                       ("cargo", 70.0, 14.0, []), ("container", 250.0, 40.0, [(0.8, 0.2, 0.1)] * 12)):  # fmt: skip
        ship = harbour.Ship((0.0, 0.0), (1.0, 0.0), length, beam, (0.5, 0.2, 0.15), stacks, kind)
        metal, boxes = MeshBuilder(), MeshBuilder()
        harbour.ship_mesh(metal, boxes, ship, 0.0, 3, paint, box_mean)
        pos = metal.arrays()[0]
        assert pos[:, 0].min() >= -length / 2 - 1.0 and pos[:, 0].max() <= length / 2 + 1.0, kind  # cabe en su largo
        assert np.abs(pos[:, 1]).max() <= beam / 2 + 2.5, kind
        assert pos[:, 2].min() < 0.0 < pos[:, 2].max(), kind  # cala bajo el agua y sobresale
        assert boxes.empty == (kind != "container"), kind


def test_ancho_imposible_de_un_cauce_se_ignora():
    from mapgen.water import STREAM_WIDTHS, stream_width

    assert stream_width({"waterway": "canal", "width": "3000"}) == STREAM_WIDTHS["canal"]  # milímetros por error
    assert stream_width({"waterway": "stream", "width": "500"}) == 2.5
    assert stream_width({"waterway": "canal", "width": "12"}) == 12.0
    assert stream_width({"waterway": "river", "width": "300"}) == 300.0
