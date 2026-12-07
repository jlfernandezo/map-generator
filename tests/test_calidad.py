"""Revisión automática de la escena (``mapgen.quality``): un caso sintético por cada tipo de hallazgo."""

import json

import numpy as np
from shapely.geometry import LineString, box

from mapgen import quality
from mapgen.cli import main
from mapgen.gltf import Material, MeshBuilder, Node, write_glb
from mapgen.osm import Feature
from mapgen.quality import Scene, Solid
from mapgen.terrain import HeightField


def _flat(x, y):
    return np.zeros(np.shape(x))


def _scene(**kw):
    return Scene(area=box(-100, -100, 100, 100), terrain=_flat, **kw)


def _rails(y=0.0, z=0.0, x0=-50.0, x1=50.0):
    xs = np.arange(x0, x1, 1.0)
    return np.column_stack([xs, np.full(len(xs), y), np.full(len(xs), z)])


def _road(points, width=10.0, highway="primary", **more):
    """Fila de ``roads`` del .json: puntos en ejes de Godot (x, y arriba, -norte)."""
    row = {"id": 77, "name": "Calle Falsa", "highway": highway, "kind": "road", "width": width, "bridge": False,
           "sidewalk_left": 2.5, "sidewalk_right": 2.5, "points": [[x, 0.0, -y] for x, y in points]}
    row.update(more)
    return row


# ---- (a) edificio sobre la vía


def test_a_building_box_across_a_track_is_reported_with_its_osm_id():
    scene = _scene(solids=[Solid(box(-5, -10, 5, 10), -0.5, 12.0, 123, "way")], rails=_rails())
    found = quality.check_tracks(scene)
    assert len(found) == 1
    f = found[0]
    assert f["type"] == "edificio_sobre_via" and f["severity"] == "error" and f["osm_id"] == 123
    assert f["edit_url"] == "https://www.openstreetmap.org/edit?way=123"


def test_a_building_lifted_over_the_track_or_under_a_viaduct_is_fine():
    lifted = Solid(box(-5, -10, 5, 10), 6.5, 20.0, 1)
    assert quality.check_tracks(_scene(solids=[lifted], rails=_rails())) == []
    under_viaduct = Solid(box(-5, -10, 5, 10), 0.0, 6.0, 2)
    assert quality.check_tracks(_scene(solids=[under_viaduct], rails=_rails(z=8.0))) == []
    beside = Solid(box(-5, 3, 5, 10), 0.0, 12.0, 3)  # a 3 m del riel: el tren pasa
    assert quality.check_tracks(_scene(solids=[beside], rails=_rails())) == []


def test_rail_points_fill_long_straight_triangles():
    tris = np.array([[[0, 0, 1], [100, 0, 1], [100, 0.1, 1]]], float)
    pts = quality.rail_points(tris)
    assert len(pts) >= 50 and np.allclose(pts[:, 2], 1.0)
    assert pts[:, 0].max() - pts[:, 0].min() >= 99


# ---- (b) agua excesiva


def test_b_a_stream_drawn_far_too_wide_floods_the_scene():
    river = LineString([(-100, 0), (100, 0)])
    water = [{"geom": river.buffer(60, cap_style="flat"), "kind": "stream", "osm_id": 55, "osm_type": "way", "width": "3000"}]
    found = quality.check_water(_scene(water=water))
    assert [f["type"] for f in found] == ["agua_excesiva"]
    assert found[0]["severity"] == "error" and found[0]["osm_id"] == 55 and found[0]["share"] > 0.5


def test_b_normal_water_and_the_sea_are_fine():
    river = LineString([(-100, 0), (100, 0)])
    ok = [{"geom": river.buffer(7, cap_style="flat"), "kind": "stream", "osm_id": 1}, {"geom": box(-100, -100, 100, 60), "kind": "sea"}]
    assert quality.check_water(_scene(water=ok)) == []
    lake = [{"geom": box(-100, -100, 100, 70), "kind": "area"}]
    found = quality.check_water(_scene(water=lake))
    assert len(found) == 1 and found[0]["severity"] == "aviso"


# ---- (c) vehículos


def test_c_overlapping_vehicles_and_a_car_inside_a_building():
    cars = [(0.0, 0.0, 0.0, 0.0, 4.4, 1.8, "auto"), (2.0, 0.3, 0.0, 0.2, 4.4, 1.8, "auto"), (30.0, 0.0, 0.0, 0.0, 12.0, 2.5, "bus")]
    scene = _scene(vehicles=cars, solids=[Solid(box(28, -5, 40, 5), -0.5, 9.0, 9)])
    found = quality.check_vehicles(scene)
    kinds = sorted(f["type"] for f in found)
    assert kinds == ["vehiculo_en_edificio", "vehiculos_superpuestos"]
    assert next(f for f in found if f["type"] == "vehiculo_en_edificio")["osm_id"] == 9


def test_c_bumper_to_bumper_queue_bridge_and_carport_are_fine():
    queue = [(0.0, 0.0, 0.0, 0.0, 4.4, 1.8, "auto"), (4.45, 0.0, 0.0, 0.0, 4.4, 1.8, "auto")]
    stacked = [(20.0, 0.0, 0.0, 0.0, 4.4, 1.8, "auto"), (20.0, 0.0, 7.0, 0.0, 4.4, 1.8, "auto")]  # uno sobre un puente
    carport = [Solid(box(-3, -3, 3, 3), 2.6, 3.0, 5)]
    assert quality.check_vehicles(_scene(vehicles=queue + stacked, solids=carport)) == []


# ---- (d) flotando o enterrado


def test_d_floating_and_buried_objects():
    items = [(0.0, 0.0, 3.5, "farol"), (5.0, 0.0, -2.0, "árbol"), (10.0, 0.0, 0.1, "banca")]
    found = quality.check_ground(_scene(items=items))
    assert {(f["type"], f["what"]) for f in found} == {("objeto_flotando", "farol"), ("objeto_enterrado", "árbol")}
    assert next(f for f in found if f["what"] == "farol")["severity"] == "error"


def test_d_objects_on_a_bridge_deck_are_not_floating():
    deck = np.array([[[-10, -10, 6], [10, -10, 6], [10, 10, 6]], [[-10, -10, 6], [10, 10, 6], [-10, 10, 6]]], float)
    items = [(0.0, 2.0, 6.05, "farol"), (0.0, -2.0, 0.0, "árbol")]  # uno en el tablero y otro abajo, en el suelo
    assert quality.check_ground(_scene(items=items, surfaces=deck)) == []
    found = quality.check_ground(_scene(items=[(0.0, 0.0, 8.0, "farol")], surfaces=deck))
    assert len(found) == 1 and abs(found[0]["gap_m"] - 2.0) < 0.05


# ---- (e) calles y veredas tapadas


def test_e_building_in_the_middle_of_the_road_and_on_the_sidewalk():
    road = _road([(-80, 0), (80, 0)])
    middle = Solid(box(-10, -3, 10, 20), -0.5, 9.0, 11)
    pavement = Solid(box(30, 5.5, 50, 20), -0.5, 9.0, 12)  # la calzada llega a 5 m del eje; la vereda hasta 7,5
    found = quality.check_streets(_scene(roads=[road], solids=[middle, pavement]))
    by_id = {f["osm_id"]: f for f in found}
    assert by_id[11]["type"] == "calle_tapada" and by_id[11]["severity"] == "error" and by_id[11]["road_osm_id"] == 77
    assert by_id[12]["type"] == "vereda_tapada" and by_id[12]["severity"] == "aviso"


def test_e_edges_passages_overhead_and_bridges():
    edge = Solid(box(-10, 3.2, 10, 20), -0.5, 9.0, 1)  # solo el borde: ancho de OSM mal estimado
    found = quality.check_streets(_scene(roads=[_road([(-80, 0), (80, 0)])], solids=[edge]))
    assert len(found) == 1 and found[0]["severity"] == "aviso"
    overhead = Solid(box(-10, -3, 10, 20), 5.0, 9.0, 2)  # un piso sobre la calle (paso bajo el edificio)
    assert quality.check_streets(_scene(roads=[_road([(-80, 0), (80, 0)])], solids=[overhead])) == []
    bridge = _road([(-80, 0), (80, 0)], bridge=True)
    assert quality.check_streets(_scene(roads=[bridge], solids=[Solid(box(-10, -3, 10, 20), -0.5, 9.0, 3)])) == []
    lane = _road([(-80, 0), (80, 0)], highway="living_street")  # un pasaje: solo aviso
    found = quality.check_streets(_scene(roads=[lane], solids=[Solid(box(-10, -3, 10, 20), -0.5, 9.0, 4)]))
    assert [f["severity"] for f in found] == ["aviso"]


# ---- (f) etiquetas imposibles


def test_f_impossible_tags():
    assert [s for s, _ in quality.tag_problems({"building": "yes", "height": "5000"})] == ["error"]
    assert [s for s, _ in quality.tag_problems({"building": "yes", "building:levels": "300"})] == ["error"]
    assert ("error" in [s for s, _ in quality.tag_problems({"building": "yes", "height": "10", "min_height": "12"})])
    assert [s for s, _ in quality.tag_problems({"building": "yes", "height": "3", "building:levels": "10"})] == ["aviso"]
    assert [s for s, _ in quality.tag_problems({"highway": "primary", "width": "3000"})] == ["error"]
    assert [s for s, _ in quality.tag_problems({"highway": "primary", "lanes": "40"})] == ["error"]
    assert [s for s, _ in quality.tag_problems({"waterway": "stream", "width": "3000"})] == ["error"]
    assert [s for s, _ in quality.tag_problems({"building": "yes", "height": "alto"})] == ["aviso"]
    # lo normal no se informa
    assert quality.tag_problems({"building": "apartments", "height": "32", "building:levels": "10"}) == []
    assert quality.tag_problems({"highway": "residential", "width": "8", "lanes": "2"}) == []
    assert quality.tag_problems({"waterway": "river", "width": "120"}) == []


def test_f_tag_findings_carry_osm_type_and_edit_link():
    scene = _scene(tagged=[(42, "relation", {"building": "yes", "height": "9000"}, 1.0, 2.0), (42, "relation", {"building": "yes", "height": "9000"}, 1.0, 2.0)])
    found = quality.check_tags(scene)
    assert len(found) == 1
    assert found[0]["edit_url"] == "https://www.openstreetmap.org/edit?relation=42"
    assert found[0]["position"] == [1.0, 0.0, -2.0]


# ---- informe


def test_review_counts_sorts_and_writes_a_note(monkeypatch):
    monkeypatch.setattr(quality, "MAX_PER_TYPE", 2)
    items = [(float(i) * 3, 0.0, 5.0, "farol") for i in range(5)]
    section = quality.review(_scene(items=items, tagged=[(1, "way", {"highway": "primary", "width": "3000"}, 0.0, 0.0)]))
    assert section["counts"] == {"objeto_flotando": 5, "etiqueta_imposible": 1}
    assert len(section["findings"]) == 3 and section["truncated"]
    assert section["findings"][0]["severity"] == "error"
    text = quality.note(section)
    assert "5 objetos flotando" in text and "1 etiqueta imposible en OSM" in text
    assert quality.note(quality.review(_scene())) is None


def test_from_generation_uses_osm_ids_and_tags():
    hf = HeightField(-100.0, -100.0, 4.0, 4.0, np.zeros((51, 51)))
    feat = Feature("building", box(-5, -10, 5, 10), {"building": "yes", "height": "4000"}, 31)
    records = [{"feat": feat, "poly": feat.geom, "height": 12.0, "min_height": 0.0, "skip": False, "top": 12.0, "rise": 0.0, "ref": 0.0}]
    rail = MeshBuilder()
    rail.add([[-50, 0.7, 0.2], [50, 0.7, 0.2], [50, 0.8, 0.2], [-50, 0.8, 0.2]], [0, 0, 1], [0, 1, 2, 0, 2, 3])
    river = Feature("waterway", LineString([(-100, 50), (100, 50)]), {"waterway": "river", "width": "3000"}, 32)
    section = quality.from_generation({}, records, [feat, river], hf, box(-100, -100, 100, 100), [Node("Rails", [(rail, 0)])],
                                      [Material("RailSteel")], None)
    ids = {(f["type"], f["osm_id"]) for f in section["findings"]}
    assert ("edificio_sobre_via", 31) in ids and ("agua_excesiva", 32) in ids
    assert ("etiqueta_imposible", 31) in ids and ("etiqueta_imposible", 32) in ids


# ---- un .glb ya escrito: «mapgen check»


def _box_mesh(x0, y0, x1, y1, z0, z1) -> MeshBuilder:
    m = MeshBuilder()
    c = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
    for k in range(4):
        (ax, ay), (bx, by) = c[k], c[(k + 1) % 4]
        m.add([[ax, ay, z0], [bx, by, z0], [bx, by, z1], [ax, ay, z1]], [0, 0, 1], [0, 1, 2, 0, 2, 3])
    m.add([[x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]], [0, 0, 1], [0, 1, 2, 0, 2, 3])
    return m


def test_check_a_written_glb_from_the_command_line(tmp_path, capsys):
    terrain = MeshBuilder()
    terrain.add([[-100, -100, 0], [100, -100, 0], [100, 100, 0], [-100, 100, 0]], [0, 0, 1], [0, 1, 2, 0, 2, 3])
    rail = MeshBuilder()
    rail.add([[-90, 0.7, 0.2], [90, 0.7, 0.2], [90, 0.8, 0.2], [-90, 0.8, 0.2]], [0, 0, 1], [0, 1, 2, 0, 2, 3])
    mats = [Material("Ground"), Material("Facade"), Material("RailSteel")]
    nodes = [Node("Terrain_0_0-col", [(terrain, 0)]), Node("Buildings_0_0-col", [(_box_mesh(-5, -10, 5, 10, -0.5, 12.0), 1)]),
             Node("Rails", [(rail, 2)])]  # fmt: skip
    glb = tmp_path / "escena.glb"
    write_glb(str(glb), nodes, mats, instancing=False)
    meta = {"size_m": 200.0, "furniture": {"lamps": [[50.0, 4.0, -50.0, 0.0]]}, "trees": [[20.0, 0.0, -20.0, 8.0, "broadleaf"]],
            "quality": {"findings": [{"type": "etiqueta_imposible", "severity": "error", "position": [0, 0, 0], "osm_id": 5, "message": "x"}]}}
    glb.with_suffix(".json").write_text(json.dumps(meta), encoding="utf-8")

    solids = quality.scene_from_meshes(quality.glb_parts(glb), meta).solids
    assert len(solids) == 1 and abs(solids[0].geom.area - 200.0) < 1.0 and solids[0].top == 12.0

    assert main(["check", str(tmp_path), "--write"]) == 0
    out = capsys.readouterr().out
    assert "edificio_sobre_via" in out and "objeto_flotando" in out
    written = json.loads(glb.with_suffix(".json").read_text(encoding="utf-8"))["quality"]
    assert written["counts"] == {"edificio_sobre_via": 1, "objeto_flotando": 1, "etiqueta_imposible": 1}
