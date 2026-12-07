import numpy as np
from shapely.geometry import Point, box

from mapgen import stations, streetlife
from mapgen.gltf import MeshBuilder


def test_name_comes_from_nearest_station_within_reach():
    known = [(Point(0, 0), {"name": "Estación Norte", "network:wikidata": "Q1"}), (Point(300, 0), {"name": "Estación Sur"})]
    near = stations.station_for(Point(250, 10), known)
    assert near["name"] == "Estación Sur"
    assert stations.station_for(Point(2000, 0), known) is None
    # sin estación cerca: el nombre propio del acceso; sin ninguno, nada
    assert stations.name_of({"name": "Acceso A"}, None) == "Acceso A"
    assert stations.name_of({"name": "Acceso A"}, known[0][1]) == "Estación Norte"
    assert stations.name_of({}, None) is None


def test_network_qids_from_station_and_entrance():
    qs = stations.network_qids({"operator:wikidata": "Q5;Q7"}, {"network:wikidata": "Q7", "operator:wikidata": "x"}, None)
    assert qs == ["Q5", "Q7"]


def test_boards_follow_the_long_axis_of_the_platform():
    platform = box(0, 0, 140, 6)
    spots = stations.board_spots(platform, every=45.0)
    assert len(spots) == 3
    for centre, along in spots:
        assert abs(centre[1] - 3.0) < 1e-6 and 0 < centre[0] < 140
        assert abs(abs(along[0]) - 1.0) < 1e-6
    assert stations.board_spots(box(0, 0, 5, 3)) == []  # muy corto: sin placas


def test_two_faced_board_reads_from_both_sides():
    mesh = MeshBuilder()
    add = lambda *a: streetlife.add_sign(mesh, *a[:5], a[5], tall=a[6])
    stations.two_faces(add, np.array([0.0, 0.0]), np.array([1.0, 0.0]), 2.0, 2.4, (0, 0, 1, 1), 0.5)
    pos, nrm, *_ = mesh.arrays()
    ys = {round(float(n), 3) for n in nrm[:, 1] if abs(n) > 0.5}
    assert ys == {1.0, -1.0}
    assert abs(pos[:, 2].min() - 2.4) < 1e-5 and abs(pos[:, 2].max() - 2.9) < 1e-5


def test_platform_roof_only_when_tagged_and_on_posts():
    from mapgen import rails

    assert rails.roofed({"covered": "yes"}) and rails.roofed({"shelter": "yes"}) and not rails.roofed({"covered": "no"})
    mesh = MeshBuilder()
    platform = box(0, 0, 60, 6)
    posts = rails.canopy(mesh, platform, lambda x, y: np.full(np.shape(x), 10.0), 50.0, (0, 0, 60, 6))
    assert posts == 7  # 59,3 m de techo: un poste cada ~8,5 m, repartidos parejo
    pos = mesh.arrays()[0]
    assert abs(pos[:, 2].max() - (10.0 + rails.CANOPY_HEIGHT + 0.25)) < 1e-5 and abs(pos[:, 2].min() - 10.0) < 1e-5


def test_third_rail_beside_the_track():
    from types import SimpleNamespace

    from mapgen import railgear

    xy = np.column_stack([np.linspace(0, 50, 26), np.zeros(26)])
    track = SimpleNamespace(tags={"electrified": "rail"}, s=np.linspace(0, 50, 26), xy=xy, rail_top=np.full(26, 5.0), gauge=1.435, osm_id=2)
    gear = railgear.Gear(meshes={"RailGear": MeshBuilder()})
    railgear.third_rail([track], gear)
    assert abs(gear.third_rail_m - 50.0) < 1e-6
    pos = gear.meshes["RailGear"].arrays()[0]
    off = 1.435 / 2 + railgear.THIRD_RAIL_OFFSET
    assert np.isclose(np.abs(pos[:, 1]).max(), off + 0.1, atol=0.03)  # a un costado, no sobre la vía
    railgear.third_rail([SimpleNamespace(**{**track.__dict__, "tags": {"electrified": "contact_line"}})], gear)
    assert abs(gear.third_rail_m - 50.0) < 1e-6  # con catenaria: nada abajo


def test_corridor_widths_by_range_and_elevated_sections():
    from shapely.geometry import LineString

    from mapgen import corridor

    assert corridor.parse_widths("100-300:400, 900-700:80") == [(100.0, 300.0, 400.0), (700.0, 900.0, 80.0)]
    line_geo = [np.array([[-33.5, -70.65], [-33.5, -70.6]])]  # ~4,6 km hacia el este
    base = corridor.plan(line_geo, width=100.0, chunk=500.0)
    wide = corridor.plan(line_geo, width=100.0, chunk=500.0, widths=[(1000.0, 2000.0, 300.0), (3000.0, 3500.0, 40.0)])
    assert wide.widest == 300.0
    x0 = base.lines[0].coords[0][0]
    probe = lambda x, y: wide.strip.contains(Point(x0 + x, y))
    assert probe(1500, 250) and not base.strip.contains(Point(x0 + 1500, 250))  # más ancho en el tramo dado
    assert probe(3250, 30) and not probe(3250, 70) and probe(2500, 70)  # más angosto en el otro, igual fuera de ambos
    # tramos en alto: donde el eje corre junto a una vía en puente, sin contar los pasos cortos
    axis = [LineString([(0, 0), (1000, 0)])]
    up = [LineString([(200, 3), (500, 3)]), LineString([(800, 2), (830, 2)])]
    ranges = corridor.elevated_ranges(axis, up)
    assert len(ranges) == 1 and abs(ranges[0][0] - 200) < 1 and abs(ranges[0][1] - 500) < 1


def test_photo_profile_gives_level_height_windows_and_sign_colour():
    from mapgen import photos

    z = np.arange(0.8, 22.0, 0.1)
    rgb = np.full((len(z), 3), 200.0)
    window = ((z - 3.0) % 3.2) < 1.4  # ventanas oscuras, un piso cada 3,2 m
    rgb[window & (z > 3.0)] = 40.0
    sign = (z >= 2.8) & (z <= 4.0)
    rgb[sign] = [200.0, 30.0, 30.0]  # letrero rojo sobre la vitrina
    found = photos.facade_rhythm({7: [(z, rgb), (z, rgb * 0.95)]})[7]
    assert abs(found["level_height"] - 3.2) < 0.15
    assert 0.3 < found["window_ratio"] < 0.6
    assert found["sign_colour"][0] > 0.4 and found["sign_colour"][1] < 0.05
    flat = photos.facade_rhythm({1: [(z, np.full((len(z), 3), 180.0))]})
    assert "level_height" not in flat.get(1, {})


def test_sign_atlas_takes_a_seen_colour():
    import io

    from PIL import Image

    png, _ = streetlife.sign_atlas(["Ferretería"], [(0.6, 0.02, 0.02)])
    image = np.asarray(Image.open(io.BytesIO(png)).convert("RGB"))
    corner = image[8, 8]
    assert corner[0] > 180 and corner[1] < 60


def test_open_roof_is_a_slab_and_clears_the_track():
    from mapgen import layers

    top, bottom = layers.building_heights({"building": "roof"}, 5, 800.0)
    assert abs(top - bottom - layers.ROOF_SLAB) < 1e-9 and bottom > 2.0  # losa arriba, no una caja hasta el suelo
    top, bottom = layers.building_heights({"building": "roof"}, 5, 800.0, over_track=True)
    assert bottom >= layers.TRACK_CLEARANCE
    top, bottom = layers.building_heights({"building": "roof", "height": "4.5"}, 5, 800.0, over_track=True)
    assert abs(top - 4.5) < 1e-9  # la altura de OSM manda
    top, bottom = layers.building_heights({"building": "roof", "min_height": "1"}, 5, 800.0)
    assert bottom == 1.0
    assert layers.building_heights({"building": "yes"}, 5, 800.0)[1] == 0.0


def test_edificio_sobre_una_via_a_nivel_queda_en_alto():
    from shapely.geometry import LineString, box

    from mapgen import layers

    strip = LineString([(-100, 0), (100, 0)]).buffer(layers.TRACK_STRIP, cap_style="flat")
    hall = box(-20, -15, 20, 15)
    rows = layers.split_over_tracks(hall, 12.0, 0.0, {"building": "office"}, strip)
    assert len(rows) == 2
    beside, over = rows
    assert not beside[0].intersects(strip.buffer(-0.01)) and beside[2] == 0.0
    assert over[2] == layers.TRACK_CLEARANCE and over[1] == 12.0
    # muy bajo para pasar por debajo: esa parte no se pone
    low = layers.split_over_tracks(hall, 6.5, 0.0, {"building": "yes"}, strip)
    assert len(low) == 1 and abs(low[0][0].area - (hall.area - 40 * 2 * layers.TRACK_STRIP)) < 1
    # lejos de la vía, o una parte de edificio: sin cambios
    assert layers.split_over_tracks(box(50, 50, 60, 60), 9.0, 0.0, {"building": "yes"}, strip)[0][0].equals(box(50, 50, 60, 60))
    assert len(layers.split_over_tracks(hall, 12.0, 0.0, {"building:part": "yes"}, strip)) == 1
    # una estación sobre la vía cubre también el andén: queda entera en alto, aunque OSM la dé baja
    for tags in ({"building": "train_station"}, {"building": "yes", "public_transport": "station"}):
        (whole, h, low), = layers.split_over_tracks(hall, 4.0, 0.0, tags, strip)
        assert whole.equals(hall) and low == layers.TRACK_CLEARANCE and h >= layers.TRACK_CLEARANCE + layers.LEVEL_HEIGHT
    # la estación de un viaducto pierde la franja de la vía; cualquier otro edificio bajo el viaducto se queda
    rows = layers.split_over_tracks(hall, 14.0, 0.0, {"building": "train_station"}, None, strip)
    assert len(rows) == 1 and not rows[0][0].intersects(strip.buffer(-0.01)) and rows[0][2] == 0.0
    assert layers.split_over_tracks(hall, 4.0, 0.0, {"building": "retail"}, None, strip)[0][0].equals(hall)
