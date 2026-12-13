"""Suelo vivo: bordes graduales, pasto seco según clima y estación, tierra con matas, sitios eriazos y senderos."""

import json

import numpy as np
import pytest
import shapely
from shapely.geometry import LineString, Point, box

from mapgen import ground, layers, scene, soil, streets
from mapgen.gltf import Material, Node, write_glb
from mapgen.osm import Feature

from .test_mapgen import LAT, LON, FakeFetcher, _node, _square, fake_osm, read_glb

# ---- clima y estación


def test_dryness_follows_climate_and_season():
    # Mediterráneo del hemisferio sur: enero (verano, seco) más seco que julio (invierno, lluvioso).
    assert soil.dryness("mediterranean", -33.4, 1) > soil.dryness("mediterranean", -33.4, 7) + 0.3
    # En el hemisferio norte, al revés.
    assert soil.dryness("mediterranean", 38.0, 7) > soil.dryness("mediterranean", 38.0, 1)
    # Sabana: se seca en el invierno local (llueve en verano).
    assert soil.dryness("tropical_dry", -15.0, 7) > soil.dryness("tropical_dry", -15.0, 1)
    assert soil.dryness("arid_hot", 25.0) > soil.dryness("mediterranean", 38.0) > soil.dryness("tropical_wet", 2.0)
    # Clima frío: pasto pardo en invierno.
    assert soil.dryness("boreal", 60.0, 1) > soil.dryness("boreal", 60.0, 7)
    assert all(0.0 <= soil.dryness(code, lat, m) <= 1.0 for code in soil.DRYNESS for lat in (-50, 0, 50) for m in range(13))


def test_seen_dryness_reads_green_and_straw():
    assert soil.seen_dryness((70, 100, 55)) < 0.1
    assert soil.seen_dryness((160, 145, 105)) > 0.6
    assert soil.seen_dryness(None) is None and soil.seen_dryness((2, 2, 2)) is None


def test_trail_tags():
    assert soil.is_trail({"highway": "path"}, "path")
    assert soil.is_trail({"highway": "footway", "surface": "dirt"}, "footway")
    assert soil.is_trail({"highway": "footway", "informal": "yes"}, "footway")
    assert not soil.is_trail({"highway": "footway"}, "footway")
    assert not soil.is_trail({"highway": "path", "surface": "asphalt"}, "path")
    assert not soil.is_trail({"highway": "path", "surface": "gravel"}, "path")


def test_irrigated_and_vacant_tags():
    assert soil.irrigated({"leisure": "park"}) and soil.irrigated({"leisure": "pitch"})
    assert not soil.irrigated({"landuse": "grass"})
    assert soil.vacant({"landuse": "brownfield"}) and not soil.vacant({"landuse": "construction"})


# ---- ruido y máscaras


def test_threshold_gives_the_asked_coverage_anywhere():
    rng = np.random.default_rng(3)
    xy = rng.uniform(-9000, -5000, (40000, 2))  # otro lugar y otra escala que la tabla
    for coverage in (0.1, 0.3, 0.6):
        share = float((soil.fbm(xy[:, 0], xy[:, 1], 4.0, 99) > soil.threshold(coverage)).mean())
        assert share == pytest.approx(coverage, abs=0.06)
    assert soil.threshold(0.0) == np.inf and soil.threshold(1.0) == -np.inf


def test_noise_patches_cover_about_the_share_and_match_across_tiles():
    zone = box(0, 0, 120, 80)
    found = soil.noise_patches(zone, 0.3, 6.0, 7)
    assert zone.buffer(0.01).contains(found)
    assert found.area / zone.area == pytest.approx(0.3, abs=0.1)
    assert soil.noise_patches(zone, 0.3, 6.0, 7).symmetric_difference(found).area < 1e-6  # determinista
    # Por baldosas sale lo mismo que de una vez: el ruido es del mundo.
    halves = soil.noise_patches(box(0, 0, 60, 80), 0.3, 6.0, 7).union(soil.noise_patches(box(60, 0, 120, 80), 0.3, 6.0, 7))
    assert halves.symmetric_difference(found).area < 0.04 * found.area
    assert soil.noise_patches(zone, 0.0, 6.0, 7).is_empty


def test_ground_patch_fades_out_over_its_neighbour():
    tile, patch, road = (0, 0, 100, 100), box(0, 20, 60, 80), box(40, 80, 50, 100)
    mesh = layers.MeshBuilder()
    layers.drape_soft(mesh, patch, layers.FlatField(2.0), tile, 6.0, 0.035, 2.0, None, "grass", 1.6, road)
    pos, _, _, col, idx = mesh.arrays()
    assert col.shape[1] == 4 and np.allclose(pos[:, 2], 2.035)
    away = shapely.distance(shapely.points(pos[:, :2]), patch)
    assert away.max() <= 1.61 and np.allclose(col[away < 1e-6, 3], 1.0) and np.allclose(col[away > 1.475, 3], 0.0)  # también en las esquinas: sin borde a la vista
    between = col[(away > 0.5) & (away < 0.6), 3]
    assert 0.0 < between.mean() < 1.0 and np.ptp(between) > 0.3  # rala a ratos, tupida a ratos
    got = shapely.union_all(shapely.polygons(pos[idx].reshape(-1, 3, 3)[:, :, :2]))
    assert got.intersection(road).area < 1e-6 and got.intersection(patch).area < 1e-6  # ni la calle ni el propio parche
    ring = patch.buffer(1.6, quad_segs=2).difference(patch).difference(road).intersection(box(*tile))
    assert ring.difference(got).area < 0.01 * ring.area  # sin rendijas junto al parche


def test_vertex_opacity_reaches_the_file(tmp_path):
    mesh = layers.MeshBuilder()
    layers.drape_soft(mesh, box(20, 20, 60, 60), layers.FlatField(0.0), (0, 0, 100, 100), 6.0, 0.0, 2.0)
    path = tmp_path / "suave.glb"
    write_glb(str(path), [Node("Ground", [(mesh, 0)])], [Material("Ground_Grass_soft", blend=True)])
    gltf, data = read_glb(path), path.read_bytes()
    binary = data[28 + int.from_bytes(data[12:16], "little"):]
    assert gltf["materials"][0]["alphaMode"] == "BLEND"
    acc = gltf["accessors"][gltf["meshes"][0]["primitives"][0]["attributes"]["COLOR_0"]]
    start = gltf["bufferViews"][acc["bufferView"]]["byteOffset"]
    alpha = np.frombuffer(binary, np.uint8, acc["count"] * 4, start).reshape(-1, 4)[:, 3]
    assert alpha.min() == 0 and alpha.max() == 255


def test_warp_keeps_neighbours_fitting():
    a, b = box(0, 0, 50, 50), box(50, 0, 100, 50)
    wa, wb = soil.warp(a), soil.warp(b)
    assert wa.intersection(wb).area < 0.05
    assert wa.union(wb).symmetric_difference(soil.warp(box(0, 0, 100, 50))).area < 0.5
    # El borde compartido ya no es recto.
    xs = [x for x, _ in wa.exterior.coords if 10 < _ < 40 and x > 40]
    assert max(xs) - min(xs) > 0.3


def test_soften_keeps_patches_apart_and_pavement_crisp():
    names = ground.CLASSES
    tile = box(0, 0, 100, 100)
    grass, dirt, paved = ground.INDEX["grass"], ground.INDEX["dirt"], ground.INDEX["paved"]
    patches = {grass: [box(10, 10, 50, 90)], dirt: [box(50, 10, 90, 50)], paved: [box(50, 50, 90, 90)]}
    out = soil.soften(patches, names)
    assert out[paved].symmetric_difference(box(50, 50, 90, 90)).area < 1e-6  # el pavimento de OSM no cambia
    for i in out:
        for j in out:
            if i < j:
                assert out[i].intersection(out[j]).area < 1e-3
    assert out[grass].symmetric_difference(box(10, 10, 50, 90)).area > 8.0  # el borde ondula
    # Pavimento que solo vio la imagen: su borde ondula un poco.
    seen = {paved: box(50, 50, 90, 90)}
    loose = soil.soften(patches, names, seen=seen)[paved]
    assert loose.symmetric_difference(box(50, 50, 90, 90)).area > 1.0


# ---- color por vértice


def test_tone_varies_dirt_and_yellows_dry_grass():
    rng = np.random.default_rng(1)
    x, y = rng.uniform(0, 400, 3000), rng.uniform(0, 400, 3000)
    tone = soil.Tone(0.9)
    dirt = tone(x, y, "dirt")
    assert dirt.shape == (3000, 3) and dirt.max() <= 1.0 + 1e-6
    assert np.ptp(dirt[:, 0] / dirt[:, 2]) > 0.08  # rojiza a ratos, grisácea a ratos
    wet, dry = soil.Tone(0.0)(x, y, "grass"), tone(x, y, "grass")
    assert np.allclose(wet, wet[0])
    assert (dry[:, 2] / dry[:, 1]).mean() < 0.95  # menos azul que verde: paja
    assert tone(x, y, "paved") is None
    shade = lambda x, y, kind: np.full((len(x), 3), 0.5, dtype=np.float32)
    assert np.allclose(soil.Tone(0.0, shade)(x, y, "dirt"), soil.Tone(0.0)(x, y, "dirt") * 0.5)
    assert np.allclose(soil.Tone(0.0, shade)(x, y, "paved"), 0.5)


def test_dry_tint_turns_withered_grass_to_straw():
    tint = soil.dry_tint((172.0, 147.0, 121.0))  # pasto marchito del catálogo: rosado
    assert tint.max() <= 1.0 and tint[2] < tint[1]
    assert soil.dry_tint(None) is None


# ---- manchones encima del suelo


def test_overlays_grow_with_dryness_and_spare_watered_lawns():
    grass = box(0, 0, 100, 100)
    wet = soil.overlays(grass, None, None, None, 0.1, False)
    dry = soil.overlays(grass, None, None, None, 0.9, False)
    assert dry["scrub"].area > 0.4 * grass.area and wet.get("scrub", box(0, 0, 0, 0)).area < 0.05 * grass.area
    watered = soil.overlays(grass, grass, None, None, 0.9, True)
    assert watered.get("scrub", box(0, 0, 0, 0)).area < 0.5 * dry["scrub"].area
    # Lo que se ve verde en la imagen manda sobre el clima.
    seen_green = soil.overlays(grass, None, None, None, 0.9, False, grass_dry=0.1)
    assert seen_green.get("scrub", box(0, 0, 0, 0)).area < 0.1 * grass.area


def test_overlays_on_dirt_and_vacant_lots():
    dirt = box(0, 0, 80, 80)
    sparse = soil.overlays(None, None, dirt, None, 0.3, True)
    assert 0.05 * dirt.area < sparse["grass"].area < 0.35 * dirt.area
    assert "grass" not in soil.overlays(None, None, dirt, None, 0.9, True)  # en clima seco las matas son secas
    lot = soil.overlays(None, None, None, dirt, 0.6, True)
    assert lot["scrub"].area > 0.3 * dirt.area and lot["scrub"].intersection(lot.get("grass", box(0, 0, 0, 0))).area < 1e-3


def test_chunk_zones_treats_bare_city_ground_as_vacant():
    names = ground.CLASSES
    tile = box(0, 0, 100, 100)
    dirt, grass = ground.INDEX["dirt"], ground.INDEX["grass"]
    patches = {dirt: box(0, 0, 20, 20).union(box(50, 50, 52, 52)), grass: box(60, 0, 100, 40)}
    seen = {dirt: box(0, 0, 20, 20).union(box(50, 50, 52, 52))}
    g, watered, d, empty = soil.chunk_zones(patches, names, "paved", tile, seen, None, None, True)
    assert g.area == pytest.approx(1600) and watered is None
    assert empty.area == pytest.approx(400) and d.area == pytest.approx(4)  # la mancha chica sigue siendo tierra
    _, _, beach, _ = soil.chunk_zones({}, names, "sand", tile, {}, None, None, False)
    assert beach.is_empty  # la arena de una playa no lleva matas: se veía como un camuflaje verde
    g, _, d, empty = soil.chunk_zones(patches, names, "grass", tile, seen, None, box(80, 80, 120, 120), False)
    assert empty.area == pytest.approx(400) and g.area > 9000


def test_litter_model_is_small_and_flat():
    for variant in (0, 1):
        mesh = soil.litter_model(variant)["props"]
        pos = mesh.arrays()[0]
        assert len(pos) >= 12 and np.abs(pos[:, :2]).max() < 0.8 and pos[:, 2].max() < 0.1


# ---- senderos


def test_shortcut_cuts_a_corner_across_grass():
    walks = [LineString([(0, 0), (30, 0), (30, 30)])]
    lawn = box(5, 1.5, 28.5, 25)
    cuts = soil.shortcuts(walks, lawn.buffer(2.0), share=1.0)
    assert len(cuts) == 1
    cut = cuts[0]
    assert cut.length < 0.8 * 18.0 and cut.distance(Point(30, 0)) > 1.0
    assert soil.shortcuts(walks, box(-5, -5, 0, 0), share=1.0) == []  # sin pasto por donde cortar
    assert soil.shortcuts(walks, lawn.buffer(2.0), share=0.0) == []
    # Un camino recto no tiene esquina que cortar.
    assert soil.shortcuts([LineString([(0, 0), (60, 0)])], box(-10, -10, 70, 10), share=1.0) == []


def test_shortcut_links_a_dead_end_to_the_next_path():
    walks = [LineString([(0, 0), (0, 40)]), LineString([(12, 10), (12, 60)])]
    links = soil.shortcuts(walks, box(-5, -5, 20, 70), share=0.9, reach=22.0)
    assert any(abs(l.length - 12.0) < 0.5 for l in links)


def test_trail_shapes_are_narrow_and_wavy():
    worn = soil.trail_shapes([LineString([(0, 0), (20, 0)])])
    assert 15.0 < worn.area < 30.0 and worn.bounds[3] < 1.0


def test_streets_split_dirt_paths_from_paved_ones():
    def way(i, coords, tags):
        return Feature("road", LineString(coords), tags, i)

    from mapgen.terrain import HeightField

    hf = HeightField(-100, -100, 4, 4, np.zeros((51, 51)))
    feats = [way(1, [(-50, 0), (50, 0)], {"highway": "path"}), way(2, [(0, -50), (0, 50)], {"highway": "footway"})]
    from mapgen.rules import load_rules

    built = streets.build_streets(feats, hf, box(-100, -100, 100, 100), load_rules(), [], None, 6.0)
    assert built.trails is not None and built.trails.area > 50.0
    assert built.trails.distance(Point(-30, 0)) == 0 and built.trails.distance(Point(0, -30)) > 0.5
    assert built.paths.contains(built.trails.representative_point())


# ---- textura pintada (modo catalog)


def test_paint_rough_makes_an_irregular_edge():
    classes = np.full((64, 64), ground.INDEX["grass"], dtype=np.uint8)
    classes[:, 32:] = ground.INDEX["dirt"]
    straight = np.asarray(ground.paint(classes, 128, (0, 0), {}), dtype=np.float32)
    rough = np.asarray(ground.paint(classes, 128, (0, 0), {}, rough=0.6), dtype=np.float32)

    def edge(img):  # primera columna, por fila, donde ya domina la tierra (más roja que el pasto)
        redness = img[..., 0] - img[..., 1]
        return np.argmax(redness > (redness[:, :20].mean() + redness[:, -20:].mean()) / 2, axis=1)

    assert np.ptp(edge(straight)) <= 2
    assert np.ptp(edge(rough)) > 4


# ---- de punta a punta


class SoilFetcher(FakeFetcher):
    def post_form(self, urls, data, **kwargs):
        osm = fake_osm()
        osm["elements"] += [
            {"type": "way", "id": 70, "tags": {"landuse": "brownfield"}, "geometry": _square(LAT - 0.0012, LON - 0.0014, 0.0007)},
            {"type": "way", "id": 71, "tags": {"leisure": "park"}, "geometry": _square(LAT + 0.0002, LON - 0.0016, 0.0009)},
            {"type": "way", "id": 72, "tags": {"highway": "footway"},
             "geometry": [_node(LAT + 0.0003, LON - 0.0015), _node(LAT + 0.0003, LON - 0.0008), _node(LAT + 0.001, LON - 0.0008)]},
            {"type": "way", "id": 73, "tags": {"highway": "path"},
             "geometry": [_node(LAT + 0.0004, LON - 0.00155), _node(LAT + 0.0010, LON - 0.00155)]},
        ]  # fmt: skip
        return json.dumps(osm).encode()


def test_scene_draws_trails_weeds_and_litter_and_can_switch_them_off(tmp_path, monkeypatch):
    monkeypatch.setattr(scene, "Fetcher", SoilFetcher)
    out = tmp_path / "map.glb"
    opts = {"lat": LAT, "lon": LON, "radius": 200, "output": str(out), "resolution": 2.0, "chunk_size": 200, "photos": False, "download_textures": False}
    summary = scene.generate(scene.Options(**opts, rules={"context": "urban", "soil": {"max_shortcuts": 20}}))
    stats = summary["stats"]
    assert stats["trails_m2"] > 20.0 and stats["weed_tufts"] > 0 and stats["litter"] > 0
    names = {n["name"] for n in read_glb(out)["nodes"]}
    assert "Trails" in names and any(n.startswith("Weeds_") for n in names) and any(n.startswith("Litter_") for n in names)
    off = scene.generate(scene.Options(**opts, rules={"context": "urban", "soil": {"enabled": False, "trails": False}}))
    assert "trails_m2" not in off["stats"] and "weed_tufts" not in off["stats"]
    assert not any(n["name"] in ("Trails",) or n["name"].startswith(("Weeds_", "Litter_")) for n in read_glb(out)["nodes"])


def test_sparse_overlay_keeps_core_and_fades_without_dense_rings():
    patch = shapely.union_all([box(i, 2, i + 1, 4) for i in range(2, 50, 5)])
    mesh = layers.MeshBuilder()
    layers.drape_soft(mesh, patch, layers.FlatField(1.0), (0, 0, 55, 8), 8, .04, 2, width=1.2, alpha=.8)
    pos, _, _, col, idx = mesh.arrays()
    cover = shapely.union_all(shapely.polygons(pos[idx].reshape(-1, 3, 3)[:, :, :2]))
    assert patch.difference(cover).area < 1e-5
    assert np.allclose(pos[:, 2], 1.04)
    assert np.isclose(col[:, 3].max(), .8) and np.isclose(col[:, 3].min(), 0)
    assert mesh.triangle_count < 350
