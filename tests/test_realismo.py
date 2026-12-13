"""Pruebas de realismo: agua a nivel, vegetación según el clima, techos y detalles de edificios, extras de noche."""

import io
import json

import math
import numpy as np
import pytest
import shapely
from shapely.geometry import LineString, Point, Polygon, box

from mapgen import props, scene, water
from mapgen.osm import Feature
from mapgen.terrain import HeightField

from .test_mapgen import LAT, LON, FakeFetcher, _node, _square, fake_osm, read_glb


def _noisy_slope(size=300.0, step=4.0, slope=0.05, noise=1.5, seed=3):
    """Ladera que baja hacia el este, con ruido como el de la elevación abierta."""
    xs = np.arange(-size, size + step, step)
    gx, _ = np.meshgrid(xs, xs)
    rng = np.random.default_rng(seed)
    return HeightField(-size, -size, step, step, 100.0 - slope * gx + rng.normal(0, noise, gx.shape))


# ------------------------------------------------------------------------ agua


def test_monotone_fit_never_rises_and_respects_weights():
    fit = water.monotone_fit(np.array([5.0, 6.0, 4.0, 4.5, 1.0]))
    assert np.all(np.diff(fit) <= 1e-9) and fit[0] == pytest.approx(5.5) and fit[-1] == 1.0
    pinned = water.monotone_fit(np.array([5.0, 9.0, 4.0]), np.array([1.0, 1000.0, 1.0]))
    assert pinned[1] == pytest.approx(9.0, abs=0.01) and pinned[0] >= pinned[1]
    # Un río ancho no tiene escalones chicos; uno grande (un salto de verdad) se respeta.
    bumpy = np.array([10.0, 10.0, 8.0, 8.0])
    assert water.limit_slope(bumpy, 10.0, 80.0).max() <= 8.0 + 0.001 * 30 + 1e-9
    assert water.limit_slope(np.array([60.0, 60.0, 8.0, 8.0]), 10.0, 80.0)[0] == 60.0
    assert np.array_equal(water.limit_slope(bumpy, 10.0, 3.0), bumpy)  # un estero sí puede ser empinado


def test_lake_is_flat_and_its_shore_meets_the_water():
    hf = _noisy_slope()
    area = box(-280, -280, 280, 280)
    lake = Polygon([(-60, -50), (70, -60), (90, 40), (0, 80), (-70, 30)])
    levels = water.level_water([Feature("water", lake, {"natural": "water", "water": "lake"}, 1)], Polygon(), hf, area, 4.0)
    assert len(levels.bodies) == 1 and levels.bodies[0]["kind"] == "still"
    level = levels.bodies[0]["level"]
    # El nivel sale de la parte baja de la orilla (el lado este, que es el más bajo), no del promedio.
    assert 100.0 - 0.05 * 90 - 3.0 < level < 100.0 - 0.05 * 0
    # Bajo el agua, y en toda celda que la toca, el terreno queda exactamente a ese nivel: ni huecos ni agua trepando.
    rng = np.random.default_rng(1)
    pts = rng.uniform(-100, 100, (4000, 2))
    inside = np.array([lake.contains(Point(p)) for p in pts])
    assert np.allclose(hf.sample(pts[inside, 0], pts[inside, 1]), level, atol=1e-9)
    assert np.allclose(levels.surface(pts[inside, 0], pts[inside, 1]), level) and np.isnan(levels.surface([250.0], [250.0])[0])
    assert levels.changed_cells > 100 and levels.summary()["largest"][0]["level_m"] == round(level, 2)
    # Lejos del lago la elevación no se toca.
    untouched = _noisy_slope()
    assert np.array_equal(hf.heights[:, :20], untouched.heights[:, :20])


def test_river_only_descends_and_joins_the_lake_at_its_level():
    hf = _noisy_slope(noise=2.0)
    area = box(-280, -280, 280, 280)
    lake = box(120, -40, 200, 40)
    river = LineString([(-260, 10), (-100, -20), (0, 15), (130, 0)])
    feats = [
        Feature("water", lake, {"natural": "water"}, 1),
        Feature("waterway", river, {"waterway": "stream"}, 2),
    ]
    levels = water.level_water(feats, Polygon(), hf, area, 4.0)
    kinds = sorted(b["kind"] for b in levels.bodies)
    assert kinds == ["flowing", "still"]
    lake_level = next(b["level"] for b in levels.bodies if b["kind"] == "still")
    along = np.array([river.interpolate(d).coords[0] for d in np.arange(0, river.length - 12, 2.0)])
    z = hf.sample(along[:, 0], along[:, 1])
    assert np.all(np.diff(z) <= 0.02)  # sin subidas: el ruido de la elevación desapareció
    assert z[0] - z[-1] > 10.0  # pero sigue bajando la ladera
    assert z[-1] >= lake_level - 0.01  # nunca llega al lago por debajo de él
    assert hf.sample([128.0], [0.0])[0] == pytest.approx(lake_level)  # y dentro del lago manda el nivel del lago
    # Un túnel de agua no se toca.
    hf2 = _noisy_slope(noise=2.0)
    piped = water.level_water([Feature("waterway", river, {"waterway": "stream", "tunnel": "culvert"}, 2)], Polygon(), hf2, area, 4.0)
    assert not piped.bodies and np.array_equal(hf2.heights, _noisy_slope(noise=2.0).heights)


def test_connected_waters_share_a_level_and_sea_stays_at_zero():
    xs = np.arange(-300, 304, 4.0)
    gx, _ = np.meshgrid(xs, xs)
    hf = HeightField(-300, -300, 4.0, 4.0, np.where(gx < 0, 1.0, 2.2) + 0.0 * gx)  # un escalón falso de la elevación
    area = box(-280, -280, 280, 280)
    feats = [
        Feature("water", box(-200, -20, -12, 20), {"natural": "water", "water": "canal"}, 1),
        Feature("water", box(12, -20, 200, 20), {"natural": "water", "water": "canal"}, 2),  # el mismo canal, pasado un puente
        Feature("waterway", LineString([(-200, 0), (200, 0)]), {"waterway": "canal"}, 3),
        Feature("water", box(-100, 150, -50, 200), {"natural": "water", "water": "pond"}, 4),  # un estanque aparte
    ]
    sea = box(-280, -280, 280, -200)
    hf.heights[:25] = -7.0  # fondo marino en la elevación
    levels = water.level_water(feats, sea, hf, area, 4.0)
    by_kind = {}
    for body in levels.bodies:
        by_kind.setdefault(body["kind"], []).append(body)
    assert by_kind["sea"][0]["level"] == 0.0
    canal = [b["level"] for b in by_kind["still"] if b["geom"].area > 5000]
    assert len(canal) == 2 and canal[0] == canal[1]
    assert all("level" in b for b in levels.bodies)  # el tramo bajo el puente también quedó a nivel
    assert hf.sample([0.0], [0.0])[0] == pytest.approx(canal[0], abs=1e-6)
    assert hf.sample([0.0], [-250.0])[0] == 0.0
    levels.shift(-5.0)
    assert by_kind["sea"][0]["level"] == -5.0


def _water_osm():
    data = fake_osm()
    data["elements"].append({"type": "way", "id": 30, "tags": {"waterway": "stream"},
                             "geometry": [_node(LAT - 0.0015, LON - 0.0017), _node(LAT + 0.0002, LON - 0.0012), _node(LAT + 0.0013, LON - 0.0012)]})  # fmt: skip
    return data


class WaterFetcher(FakeFetcher):
    def post_form(self, urls, data, **kwargs):
        return json.dumps(_water_osm()).encode()


def test_scene_levels_water_and_can_be_switched_off(tmp_path, monkeypatch):
    monkeypatch.setattr(scene, "Fetcher", WaterFetcher)
    out = tmp_path / "map.glb"
    summary = scene.generate(scene.Options(lat=LAT, lon=LON, radius=200, output=str(out), resolution=2.0, chunk_size=200))
    info = summary["water"]
    assert info["bodies"] >= 1 and info["levelled_terrain_cells"] > 0
    assert any(b["kind"] == "still" and isinstance(b["level_m"], float) for b in info["largest"])
    assert "Water" in [n["name"] for n in read_glb(out)["nodes"]]
    plain = scene.generate(scene.Options(lat=LAT, lon=LON, radius=200, output=str(out), resolution=2.0, chunk_size=200, level_water=False))
    assert plain["water"] == {} and "Water" in [n["name"] for n in read_glb(out)["nodes"]]


# ------------------------------------------------------------------ vegetación


def test_climate_classes_around_the_world():
    from mapgen import climate

    places = {
        "temperate": [(51.5, -0.12, 10), (48.85, 2.34, 35), (-42.26, -73.68, 60), (40.75, -73.98, 10)],
        "mediterranean": [(-33.44, -70.65, 550), (43.35, 11.35, 300), (34.06, -118.25, 90)],
        "arid_hot": [(24.85, 55.4, 60), (30.04, 31.24, 20)],
        "arid_cold": [(-45.0, -68.0, 400)],
        "tropical_wet": [(6.45, 3.39, 5), (18.93, 72.83, 10)],
        "tropical_dry": [(-0.42, 36.95, 1750)],
        "subtropical": [(35.68, 139.77, 5), (-33.86, 151.21, 10)],
        "boreal": [(59.33, 18.07, 20), (55.75, 37.62, 150)],
        "subpolar": [(64.15, -21.94, 20), (-16.5, -68.15, 3650)],
        "alpine": [(45.99, 7.72, 2400), (27.99, 86.93, 5300 - 900)],
        "polar": [(-80.0, 0.0, 2000), (78.2, 15.6, 10)],
    }
    for expected, points in places.items():
        for lat, lon, elevation in points:
            assert climate.classify(lat, lon, elevation).code == expected, (expected, lat, lon)
    # La misma latitud, distinta altura: del trópico a la alta montaña.
    codes = [climate.classify(0.0, -78.0, h).code for h in (100, 2800, 3800, 4300, 5200)]
    assert codes == ["tropical_wet", "temperate", "subpolar", "alpine", "polar"]
    assert climate.treeline(0.0) > climate.treeline(46.0) > climate.treeline(65.0) and climate.treeline(-45.0) < climate.treeline(45.0)


def test_climate_listens_to_local_evidence_and_can_be_forced():
    from mapgen import climate

    base = climate.classify(48.0, 2.0, 100)
    assert base.code == "temperate" and "shrub" not in base.planted and base.summary()["climate_name"] == "templado"
    # Fuera de la ciudad, suelo casi todo desnudo seca la clase un paso; en ciudad no se opina (riego, obras).
    bare = {"sand": 0.5, "dirt": 0.35, "grass": 0.05}
    assert climate.classify(48.0, 2.0, 100, {"surfaces": bare}).code == "arid_cold"
    assert climate.classify(48.0, 2.0, 100, {"surfaces": bare, "urban": True}).code == "temperate"
    oasis = climate.classify(25.0, 30.0, 100, {"surfaces": {"grass": 0.6, "farmland": 0.3, "sand": 0.05}})
    assert oasis.code == "tropical_dry" and any("verde" in why for why in oasis.reasons)
    assert climate.classify(40.0, -3.7, 650, {"surfaces": {"snow": 0.6, "rock": 0.3}}).code == "alpine"
    # Las especies que OSM trae en el lugar acercan la mezcla a lo que hay.
    pines = climate.classify(48.0, 2.0, 100, {"tagged": {"conifer": 30, "broadleaf": 2}})
    assert pines.mix["conifer"] > 0.5 > base.mix["conifer"] and any("OpenStreetMap" in why for why in pines.reasons)
    assert climate.classify(48.0, 2.0, 100, {"tagged": {"conifer": 3}}).mix == base.mix  # muy pocos: no cuentan
    forced = climate.classify(48.0, 2.0, 100, forced="arid_hot")
    assert forced.code == "arid_hot" and forced.forced and forced.profile["house_roof"] == "flat"
    with pytest.raises(ValueError):
        climate.classify(0.0, 0.0, 0.0, forced="marciano")
    for profile in climate.PROFILES.values():
        assert sum(profile["mix"].values()) == pytest.approx(1.0) and sum(profile["planted"].values()) == pytest.approx(1.0)
        assert "shrub" not in profile["planted"] and set(profile["mix"]) | set(profile["planted"]) <= set(climate.DEFAULT_HEIGHTS)


def test_new_species_from_tags_and_models_stay_low_poly():
    from mapgen import props

    assert props.species_for({"species": "Cupressus sempervirens"}, 0.5) == "cypress"
    assert props.species_for({"genus": "Vachellia"}, 0.5) == "acacia"
    assert props.species_for({"natural": "scrub"}, 0.5) == "shrub"
    assert {props.species_for({"leaf_type": "mixed"}, v) for v in (0.1, 0.9)} == {"conifer", "broadleaf"}
    assert props.tagged_species({"natural": "tree"}) is None and props.tagged_species({"leaf_type": "broadleaved"}) == "broadleaf"
    # Con mezcla de clima, lo que no trae etiqueta sale de ella; la etiqueta sigue mandando.
    mix = {"acacia": 0.5, "shrub": 0.5}
    assert {props.species_for({}, v / 20, 10.0, mix) for v in range(20)} == {"acacia", "shrub"}
    assert props.species_for({"leaf_type": "needleleaved"}, 0.1, 10.0, mix) == "conifer"
    triangles = {name: sum(mesh.triangle_count for mesh in build(1).values()) for name, (build, _, _) in props.TREE_SPECIES.items()}
    assert triangles["shrub"] <= 200 and triangles["cypress"] < 450 and triangles["acacia"] <= triangles["broadleaf"] <= 900
    for name in ("cypress", "acacia"):
        build, height, _ = props.TREE_SPECIES[name]
        xyz = np.concatenate([mesh.arrays()[0] for mesh in build(2).values()])
        width = np.ptp(xyz[:, 0])
        assert (width < 0.35 * height) if name == "cypress" else (width > 0.9 * height)  # angosto y alto / ancho y plano


def _scrub_osm():
    data = fake_osm()
    data["elements"].append({"type": "way", "id": 40, "tags": {"natural": "scrub"}, "geometry": _square(LAT - 0.0016, LON - 0.0016, 0.0008)})
    data["elements"].append({"type": "way", "id": 41, "tags": {"natural": "wood"}, "geometry": _square(LAT + 0.0006, LON - 0.0016, 0.0004)})
    return data


class ScrubFetcher(FakeFetcher):
    def post_form(self, urls, data, **kwargs):
        return json.dumps(_scrub_osm()).encode()


def test_scene_plants_by_climate_and_explains_it(tmp_path, monkeypatch):
    monkeypatch.setattr(scene, "Fetcher", ScrubFetcher)
    out = tmp_path / "map.glb"
    summary = scene.generate(scene.Options(lat=LAT, lon=LON, radius=200, output=str(out), resolution=2.0, chunk_size=200))
    veg = summary["vegetation"]
    assert veg["climate"] == "mediterranean" and veg["why"] and veg["wild_mix"]["broadleaf"] > 0.3
    assert veg["planted"].get("shrub", 0) > 20  # el matorral de OSM se llena de arbustos
    assert sum(veg["planted"].values()) == summary["stats"]["trees"]
    names = [n["name"] for n in read_glb(out)["nodes"]]
    assert any(n.startswith("Trees_shrub_") for n in names)
    meta = json.loads(out.with_suffix(".json").read_text(encoding="utf-8"))
    assert {row[4] for row in meta["trees"]} == set(veg["planted"])
    # Con otro clima fijado a mano, cambia lo plantado en el bosque sin etiquetar.
    desert = scene.generate(scene.Options(lat=LAT, lon=LON, radius=200, output=str(out), resolution=2.0, chunk_size=200, climate="arid_hot"))
    assert desert["vegetation"]["climate"] == "arid_hot" and "clima fijado a mano" in desert["vegetation"]["why"][0]
    assert "acacia" in desert["vegetation"]["planted"] or "palm" in desert["vegetation"]["planted"]


# ------------------------------------------------------------------- edificios


def _plan_area(tri: np.ndarray) -> float:
    a, b = tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]
    return float(0.5 * np.abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]).sum())


def test_pitched_roofs_are_exact_planes_with_few_triangles():
    import shapely
    from mapgen import layers
    from mapgen.gltf import MeshBuilder

    plan = shapely.box(0, 0, 20, 10)
    uv = lambda v: v[:, :2] / 4.0
    for shape, planes, peak in (("gabled", 2, (10, 5)), ("hipped", 4, (10, 5)), ("pyramidal", 4, (10, 5)), ("skillion", 1, (10, 10))):
        rise, profile = layers.roof_profile(plan, shape, {}, 12)
        faces = layers.roof_faces(plan, shape)
        assert len(faces) == planes
        mesh = MeshBuilder()
        layers.add_shaped_roof(mesh, plan, profile, 9.0, uv, None, 2.0, faces)
        pos, nrm, *_ = mesh.arrays()
        assert mesh.triangle_count <= 8, shape  # antes: cientos, cortando en celdas
        assert pos[:, 2].max() == pytest.approx(9.0 + rise, abs=1e-4) and pos[:, 2].min() == pytest.approx(9.0, abs=1e-4)
        assert profile(np.array([peak], dtype=float))[0] == pytest.approx(rise)
        assert len({tuple(np.round(n, 3)) for n in nrm}) == planes and np.all(nrm[:, 2] > 0.3)
        # La superficie en planta se conserva: no quedan hoyos.
        tri = pos.reshape(-1, 3, 3)[:, :, :2]
        assert _plan_area(tri) == pytest.approx(200.0, rel=1e-6)
    # Cuatro aguas en una planta en L: sigue cerrando sin hoyos, y los muros suben hasta el techo.
    ell = shapely.Polygon([(0, 0), (20, 0), (20, 6), (8, 6), (8, 12), (0, 12)])
    rise, profile = layers.roof_profile(ell, "hipped", {}, 10)
    mesh, walls = MeshBuilder(), MeshBuilder()
    layers.add_shaped_roof(mesh, ell, profile, 7.0, uv, None, 2.0, layers.roof_faces(ell, "hipped"))
    layers.add_roof_gables(walls, ell, profile, 7.0, None, 2.0, layers.roof_faces(ell, "hipped"))
    tri = mesh.arrays()[0].reshape(-1, 3, 3)[:, :, :2]
    assert _plan_area(tri) == pytest.approx(ell.area, rel=1e-6)
    assert not walls.empty and walls.arrays()[0][:, 2].max() > 7.5
    # Formas curvas o plantas muy irregulares: sin planos, se usa el método general.
    assert layers.roof_faces(plan, "dome") is None
    star = shapely.Polygon([(0, 0), (30, 0), (30, 3), (3, 3), (3, 30), (0, 30)])
    assert layers.roof_faces(star, "hipped") is None and layers.roof_faces(star, "gabled") is not None
    # roof:angle y la pendiente por clima cambian la altura del techo.
    low, _ = layers.roof_profile(plan, "gabled", {}, 30, pitch=25.0)
    steep, _ = layers.roof_profile(plan, "gabled", {}, 30, pitch=40.0)
    tagged, _ = layers.roof_profile(plan, "gabled", {"roof:angle": "45"}, 30)
    assert low < steep < tagged == pytest.approx(5.0)


def test_untyped_small_buildings_become_houses_only_with_evidence():
    import shapely
    from mapgen import layers
    from mapgen.rules import load_rules

    defaults = load_rules()["buildings"]["default_roofs"]
    small, long_one = shapely.box(0, 0, 10, 9), shapely.box(0, 0, 18, 7)
    assert layers.looks_like_house({"building": "yes"}, small, 6.0, urban=False, tiled_roof_seen=False)
    assert not layers.looks_like_house({"building": "yes"}, small, 6.0, urban=True, tiled_roof_seen=False)
    assert layers.looks_like_house({"building": "yes"}, small, 6.0, urban=True, tiled_roof_seen=True)
    assert not layers.looks_like_house({"building": "yes", "shop": "bakery"}, small, 6.0, False, True)
    assert not layers.looks_like_house({"building": "yes"}, shapely.box(0, 0, 40, 30), 6.0, False, True)
    assert not layers.looks_like_house({"building": "yes"}, small, 20.0, False, True)
    assert not layers.looks_like_house({"building": "office"}, small, 6.0, False, True)
    assert layers.roof_shape({"building": "yes"}, defaults, small, 6.0) == "flat"
    assert layers.roof_shape({"building": "yes"}, defaults, small, 6.0, assume_house=True) == "hipped"
    assert layers.roof_shape({"building": "yes"}, defaults, long_one, 6.0, assume_house=True) == "gabled"
    assert layers.roof_shape({"building": "yes", "roof:shape": "flat"}, defaults, small, 6.0, assume_house=True) == "flat"


def test_shopfront_parapet_and_rooftop_units():
    import shapely
    from mapgen import layers, textures
    from mapgen.gltf import MeshBuilder

    assert layers.is_retail({"shop": "bakery"}) and layers.is_retail({"building": "retail"}) and layers.is_retail({"amenity": "cafe"})
    assert not layers.is_retail({"building": "yes"}) and not layers.is_retail({"shop": "vacant"}) and not layers.is_retail({"amenity": "school"})
    plan = shapely.box(0, 0, 36, 24)
    band = MeshBuilder()
    layers.add_shopfront(band, plan, 0.0, layers.SHOPFRONT_HEIGHT, None, 7)
    pos, nrm, uv, *_ = band.arrays()
    assert band.triangle_count == 8 and pos[:, 2].max() == layers.SHOPFRONT_HEIGHT
    assert set(np.round(uv[:, 1], 3)) == {0.0, 1.0}  # la textura cubre justo el alto del zócalo
    spans = np.ptp(uv[:, 0].reshape(-1, 4), axis=1) * textures.FACADE_BAYS
    assert np.allclose(spans, np.round(spans)) and spans.sum() == 2 * (10 + 7)  # vitrinas enteras: 36/3,6 y 24/3,6 por lado
    image, glow = textures.facade_shopfront(), textures.shopfront_glow()
    from PIL import Image
    import io

    day, night = np.asarray(Image.open(io.BytesIO(image))), np.asarray(Image.open(io.BytesIO(glow)))
    assert day.shape == night.shape and day.shape[1] == 2 * day.shape[0]
    lit = night.max(axis=-1) > 60
    assert 0.3 < lit.mean() < 0.75 and not lit[:, : day.shape[1] // 50].any()  # vitrinas encendidas, machones a oscuras
    rim = MeshBuilder()
    layers.add_parapet(rim, plan, 20.0, 0.6, (1.0, 1.0, 1.0))
    assert rim.triangle_count == 16 and rim.arrays()[0][:, 2].max() == pytest.approx(20.6)
    units = layers.rooftop_units(plan, 99, 30.0, 4)
    assert 1 <= len(units) <= 4 and units[0][4] > 2.5  # la primera, en un edificio alto, es la sala de ascensores
    for c, axis, hu, hv, tall in units:
        assert plan.buffer(-2.4).contains(shapely.Point(c)) and tall < 4.0
    assert layers.rooftop_units(shapely.box(0, 0, 5, 5), 1, 10.0, 2) == []  # no caben: ninguna
    boxes = MeshBuilder()
    layers.add_oriented_box(boxes, (0, 0), (1.0, 0.0), 1.0, 0.5, 10.0, 12.0, (0.5, 0.5, 0.5))
    assert boxes.triangle_count == 10
    corners = layers.beacon_points(plan)
    assert len(corners) == 4 and all(plan.contains(shapely.Point(p)) for p in corners)
    flood = np.asarray(Image.open(io.BytesIO(textures.floodlit(textures.facade_monumental(256)))), dtype=float)
    assert flood[..., 0].mean() > flood[..., 2].mean() * 1.3 and 20 < flood.mean() < 110  # luz cálida y pareja


def _details_osm():
    data = fake_osm()
    data["elements"][0]["tags"].update({"shop": "supermarket"})  # edificio 1: comercio en el primer piso
    data["elements"][1]["tags"].update({"building:levels": "20"})  # la torre de oficinas de 60 m
    data["elements"].append({"type": "way", "id": 50, "tags": {"building": "yes", "building:part": "yes", "min_height": "9", "height": "13"},
                             "geometry": _square(LAT - 0.0012, LON - 0.0012, 0.0002)})  # fmt: skip
    data["elements"].append({"type": "way", "id": 51, "tags": {"building": "house"}, "geometry": _square(LAT + 0.0012, LON + 0.0012, 0.0001)})
    return data


class DetailsFetcher(FakeFetcher):
    def post_form(self, urls, data, **kwargs):
        return json.dumps(_details_osm()).encode()


def test_scene_building_details_by_day_and_night(tmp_path, monkeypatch):
    monkeypatch.setattr(scene, "Fetcher", DetailsFetcher)
    out = tmp_path / "map.glb"
    base = dict(lat=LAT, lon=LON, radius=200, output=str(out), resolution=2.0, chunk_size=200, rules={"context": "urban"})
    day = scene.generate(scene.Options(**base))
    info = day["stats"]["building_details"]
    assert info["shopfronts"] == 1 and info["parapets"] >= 2 and info["pitched_roofs"] >= 1 and info["beacons"] == 0
    doc = read_glb(out)
    materials = {m["name"]: m for m in doc["materials"]}
    assert "Facade_Shopfront" in materials and "emissiveTexture" not in materials["Facade_Shopfront"]
    assert "AviationLight" not in materials
    night = scene.generate(scene.Options(**base, night_lights=True))
    doc = read_glb(out)
    materials = {m["name"]: m for m in doc["materials"]}
    assert "emissiveTexture" in materials["Facade_Shopfront"]
    assert materials["AviationLight"]["emissiveFactor"][0] == 1.0 and night["stats"]["building_details"]["beacons"] == 4
    lights = doc.get("extensions", {}).get("KHR_lights_punctual", {}).get("lights", [])
    assert len(lights) <= max(1, night["stats"]["lights"])  # balizas y vitrinas solo brillan: no suman luces reales
    # Sin detalles: ni zócalo ni pretiles ni balizas, y menos triángulos.
    plain = scene.generate(scene.Options(**base, night_lights=True, roof_details=False))
    assert plain["stats"]["building_details"]["shopfronts"] == 0 and plain["stats"]["building_details"]["beacons"] == 0
    assert plain["stats"]["triangles"] < night["stats"]["triangles"]
    assert "Facade_Shopfront" not in {m["name"] for m in read_glb(out)["materials"]}
    # En desierto cálido las casas van con techo plano; donde nieva, a dos aguas.
    desert = scene.generate(scene.Options(**base, climate="arid_hot"))
    snowy = scene.generate(scene.Options(**base, climate="boreal"))
    assert desert["stats"]["building_details"]["pitched_roofs"] < snowy["stats"]["building_details"]["pitched_roofs"]


def test_facade_sheets_have_relief_and_differ_by_variant():
    import io

    from PIL import Image

    from mapgen import facades

    seen = []
    for style, makers in facades.VARIANTS.items():
        for make in makers:
            sheet = make()
            color, normal, orm = (np.asarray(Image.open(io.BytesIO(data)).convert("RGB"), dtype=float) for data in (sheet.color, sheet.normal, sheet.orm))
            assert color.shape[:2] == normal.shape[:2] == (1024, 1024) and orm.shape[0] == 512
            assert normal[..., 2].mean() > 200 and normal[..., 0].std() > 3  # mira hacia afuera, con relieve en los huecos
            assert orm[..., 1].min() < 60 and orm[..., 1].max() > orm[..., 1].min() + 60  # vidrio liso, muro áspero
            seen.append(color.mean())
    assert len({round(v, 1) for v in seen}) == len(seen)
    house, block, lobby = facades.ground_floor("house"), facades.ground_floor("residential"), facades.ground_floor("office")
    assert house.color != block.color != lobby.color and Image.open(io.BytesIO(house.color)).size == (1024, 256)
    assert facades.residential(0) is facades.residential(0)  # se pinta una sola vez


def _street_block_osm():
    """Una fila de edificios de vivienda de cinco pisos, pegados, y una torre de oficinas."""
    data = fake_osm()
    step = 0.00016
    for k in range(4):
        data["elements"].append({"type": "way", "id": 70 + k, "tags": {"building": "apartments", "building:levels": "5"},
                                 "geometry": _square(LAT + 0.0012, LON - 0.0012 + k * step * 2, step)})  # fmt: skip
    return data


class BlockFetcher(FakeFetcher):
    def post_form(self, urls, data, **kwargs):
        return json.dumps(_street_block_osm()).encode()


def test_scene_facade_details_can_be_switched_off(tmp_path, monkeypatch):
    monkeypatch.setattr(scene, "Fetcher", BlockFetcher)
    out = tmp_path / "map.glb"
    base = dict(lat=LAT, lon=LON, radius=200, output=str(out), resolution=2.0, chunk_size=200, rules={"context": "urban"})
    rich = scene.generate(scene.Options(**base))
    info = rich["stats"]["building_details"]
    assert info["ground_floors"] >= 4 and info["cornices"] >= 1 and info["balconies"] >= 1
    doc = read_glb(out)
    names = [n["name"] for n in doc["nodes"]]
    assert any(n.startswith("Details_") for n in names) and not any(n.startswith("Details_") and n.endswith("-col") for n in names)
    materials = {m["name"]: m for m in doc["materials"]}
    facade = [m for name, m in materials.items() if name.startswith("Facade_Residential")]
    assert len(facade) >= 2 and all("normalTexture" in m and "metallicRoughnessTexture" in m["pbrMetallicRoughness"] for m in facade)
    assert {"Facade_Ground", "BuildingTrim"} <= set(materials)
    plain = scene.generate(scene.Options(**base, facade_details=False))
    doc = read_glb(out)
    assert not any(n["name"].startswith("Details_") for n in doc["nodes"]) and plain["stats"]["triangles"] < rich["stats"]["triangles"]
    assert all("normalTexture" not in m for m in doc["materials"] if m["name"].startswith("Facade_"))
    assert plain["stats"]["building_details"]["ground_floors"] == 0


def test_trees_have_branches_and_cut_out_leaves(tmp_path, monkeypatch):
    from mapgen import props

    for name in ("broadleaf", "conifer", "palm", "cypress", "acacia"):
        build, height, variants = props.TREE_SPECIES[name]
        model = build(1)
        assert model["cards"].triangle_count >= 200 and model["bark"].triangle_count >= 10
        uv = model["cards"].arrays()[2]
        assert uv.min() >= 0.0 and uv.max() <= 1.0  # cada lámina usa un dibujo de la lámina, sin repetir
        assert np.ptp(np.concatenate([m.arrays()[0] for m in model.values()])[:, 2]) > 0.8 * height
        other = build(2)
        assert not np.array_equal(model["cards"].arrays()[0][:12], other["cards"].arrays()[0][:12])
    monkeypatch.setattr(scene, "Fetcher", FakeFetcher)
    out = tmp_path / "map.glb"
    scene.generate(scene.Options(lat=LAT, lon=LON, radius=200, output=str(out), resolution=2.0))
    materials = {m["name"]: m for m in read_glb(out)["materials"]}
    assert materials["LeafCards"]["alphaMode"] == "MASK" and not materials["LeafCards"]["doubleSided"]
    assert "normalTexture" in materials["Bark"]


def test_roofs_and_pavement_get_small_things(tmp_path, monkeypatch):
    from mapgen import layers
    from mapgen.gltf import MeshBuilder

    # Un bloque de vivienda de 15 m: salida de escalera, estanque, equipos o ductos, todo dentro del techo.
    block = box(0, 0, 30, 14)
    mesh = MeshBuilder()
    counts = [layers.add_roof_extras(mesh, block, osm_id, 15.0, 15.0, "residential", (0.8, 0.8, 0.8)) for osm_id in range(1, 9)]
    assert min(counts) >= 1 and len(set(counts)) > 1
    pos = mesh.arrays()[0]
    assert pos[:, 2].min() >= 15.0 and pos[:, 2].max() <= 18.0 and block.contains(box(*pos[:, :2].min(axis=0), *pos[:, :2].max(axis=0)))
    assert layers.add_roof_extras(MeshBuilder(), box(0, 0, 6, 6), 1, 15.0, 15.0, "residential", (1, 1, 1)) == 0  # techo chico: nada
    hall = MeshBuilder()
    assert layers.add_roof_extras(hall, box(0, 0, 60, 30), 3, 8.0, 8.0, "industrial", (1, 1, 1)) >= 2  # tragaluces
    # Chimenea: nace bajo el techo y lo sobrepasa.
    stack = MeshBuilder()
    assert layers.add_chimney(stack, box(0, 0, 12, 8), lambda xy: np.full(len(xy), 2.0), 3.0, 5, (0.6, 0.3, 0.2))
    z = stack.arrays()[0][:, 2]
    assert z.min() < 5.0 < z.max() <= 6.1

    monkeypatch.setattr(scene, "Fetcher", BlockFetcher)
    out = tmp_path / "map.glb"
    base = dict(lat=LAT, lon=LON, radius=200, output=str(out), resolution=2.0, chunk_size=200, rules={"context": "urban"})
    rich = scene.generate(scene.Options(**base))
    assert rich["stats"]["building_details"]["roof_extras"] >= 4
    doc = read_glb(out)
    materials = {m["name"]: m for m in doc["materials"]}
    assert "Decals" in [n["name"] for n in doc["nodes"]] and materials["PavementWear"]["alphaMode"] == "BLEND"
    scene.generate(scene.Options(**{**base, "rules": {"context": "urban", "decals": {"enabled": False}}}))
    assert "Decals" not in [n["name"] for n in read_glb(out)["nodes"]]


def _winding_ok(mesh) -> bool:
    """¿Todas las caras miran hacia donde dice su normal? (si no, Godot las descarta vistas de frente)"""
    pos, nrm, _, _, idx = mesh.arrays()
    tri = idx.reshape(-1, 3)
    face = np.cross(pos[tri[:, 1]] - pos[tri[:, 0]], pos[tri[:, 2]] - pos[tri[:, 0]])
    return bool(((face * nrm[tri[:, 0]]).sum(axis=1) > 0).all())


def test_shop_sign_texts_atlas_and_geometry():
    from PIL import Image

    from mapgen import streetlife
    from mapgen.gltf import MeshBuilder

    assert streetlife.sign_text({"name": "Panaderia  La   Espiga"}) == "Panaderia La Espiga"
    assert streetlife.sign_text({"shop": "bakery"}) is None
    # Un nombre que no se puede escribir bien no se inventa: se usa el nombre latino si lo hay, o no hay letrero.
    assert streetlife.sign_text({"name": "مخبز", "name:en": "Bakery"}) == "Bakery"
    assert streetlife.sign_text({"name": "مخبز"}) is None
    long = streetlife.sign_text({"name": "Sociedad Comercial e Industrial del Sur Limitada"})
    assert long is not None and len(long) <= streetlife.MAX_TEXT
    accented = streetlife.sign_text({"name": "Café Ñandú"})
    assert accented in ("Café Ñandú", "Cafe Nandu")  # con tildes si la letra del sistema las trae

    png, jpeg = streetlife.sign_atlas(["Uno", "Dos", "Tres", "Cuatro", "Cinco"], [1, 2, 3, 4, 5])
    sheet = Image.open(io.BytesIO(png))
    assert sheet.size == (streetlife.SIGN_CELL[0] * streetlife.SIGN_COLS, streetlife.SIGN_CELL[1] * 2)
    assert Image.open(io.BytesIO(jpeg)).size == sheet.size
    u0, v0, u1, v1 = streetlife.sign_uv(4, 5)
    assert (u0, v0, u1, v1) == pytest.approx((0.0, 0.5, 0.25, 1.0))

    block = box(0, 0, 20, 10)
    taken: list = []
    centre, along, out, wide = streetlife.wall_spot(block, Point(6, 1), 3.2, None, taken)
    assert centre == pytest.approx((6, 0)) and out == pytest.approx((0, -1)) and wide == pytest.approx(3.2)
    # El segundo local del mismo punto se corre al lado del primero; un muro medianero no lleva letrero.
    beside = streetlife.wall_spot(block, Point(6.5, 1), 3.2, None, taken)
    assert beside[0][1] == pytest.approx(0.0) and abs(beside[0][0] - 6.0) >= 3.5
    assert streetlife.wall_spot(block, Point(6, 1), 3.2, lambda x, y: y > 0) is None
    sign, cloth = MeshBuilder(), MeshBuilder()
    streetlife.add_sign(sign, centre, along, out, wide, 2.9, (0.0, 0.0, 0.25, 0.5))
    streetlife.add_awning(cloth, centre, along, out, wide, 2.8, (0.5, 0.1, 0.1), True)
    assert _winding_ok(sign) and _winding_ok(cloth)
    pos = sign.arrays()[0]
    assert pos[:, 1].min() == pytest.approx(-0.11, abs=0.01) and pos[:, 2].min() == pytest.approx(2.9)
    assert cloth.arrays()[0][:, 2].min() > 2.0  # se pasa por debajo sin agacharse


def test_parked_cars_models_and_lots():
    from mapgen import streetlife

    for shape in streetlife.CAR_SHAPES:
        mesh = streetlife.car(shape, 0)["paint"]
        pos = mesh.arrays()[0]
        assert _winding_ok(mesh) and len(mesh.arrays()[4]) // 3 <= 200
        assert 3.5 < np.ptp(pos[:, 0]) < 5.2 and 1.6 < np.ptp(pos[:, 1]) < 2.0 and pos[:, 2].min() == pytest.approx(0.0, abs=0.03)
    lot = box(0, 0, 40, 18)
    spots = streetlife.lot_spots(lot)
    assert len(spots) >= 20 and all(lot.contains(Point(x, y)) for x, y, _ in spots)
    xy = np.array([[x, y] for x, y, _ in spots])
    gaps = np.linalg.norm(xy[:, None] - xy[None], axis=2)[np.triu_indices(len(xy), 1)]
    assert gaps.min() >= 2.5  # ningún auto encima de otro
    assert streetlife.lot_spots(box(0, 0, 6, 6)) == []


def test_power_lines_only_hang_from_real_supports():
    from mapgen import streetlife
    from mapgen.gltf import MeshBuilder

    area = box(-200, -200, 200, 200)
    # Una línea con tres torres dibujadas y, entre medio, vértices de subestación cada pocos metros.
    line = LineString([(-150, 0), (-20, 0), (-12, 0), (-4, 0), (100, 0), (320, 0)])
    towers = [(Point(-150, 0), "tower"), (Point(-20, 0), "tower"), (Point(100, 0), "tower"), (Point(320, 0), "tower")]
    supports, spans = streetlife.power_layout([("line", line)], towers, area, area)
    assert sorted(round(s[0]) for s in supports) == [-150, -20, 100] and {s[3] for s in supports} == {"tower"}
    assert len(spans) == 3  # el último vano llega al borde del mapa, hacia la torre que quedó fuera
    # Sin postes dibujados, valen los vértices de la línea separados por vanos creíbles.
    supports, spans = streetlife.power_layout([("minor_line", LineString([(0, 0), (40, 0), (80, 5)]))], [], area, area)
    assert len(supports) == 3 and len(spans) == 2 and {s[3] for s in supports} == {"pole"}
    # Postes sueltos en fila se unen de uno en uno, salvo que el cable tuviera que cruzar un edificio.
    row = [(Point(x, 50), "pole") for x in (0, 35, 70, 105)] + [(Point(70.5, 50.5), "pole")]
    supports, spans = streetlife.power_layout([], row, area, area)
    assert len(supports) == 4 and len(spans) == 3
    wall = box(50, 40, 55, 60)
    _, spans = streetlife.power_layout([], row, area, area, lambda cable: cable.intersects(wall))
    assert len(spans) == 2
    masts, cables = MeshBuilder(), MeshBuilder()
    for style in streetlife.SUPPORTS:
        streetlife.add_power_support(masts, 0.0, 0.0, 0.0, (1.0, 0.0), style)
    streetlife.add_span(cables, (0, 0, 0), (40, 0, 0), (0, 1), (0, 1), "pole", "pole")
    pos = cables.arrays()[0]
    assert pos[:, 2].max() == pytest.approx(9.06, abs=0.05) and pos[:, 2].min() == pytest.approx(9.06 - 1.0, abs=0.1)  # flecha al medio
    streetlife.add_span(cables := MeshBuilder(), (0, 0, 0), (40, 0, 0), (0, 1), (0, 1), "pole", "pole", steps=20, inside=lambda x, y: x <= 20)
    assert cables.arrays()[0][:, 0].max() <= 20.5


def _urban_osm():
    data = _street_block_osm()
    step = 0.00016
    # Un café con nombre dentro del primer edificio, pegado a su muro sur; una playa de estacionamiento; una línea.
    data["elements"].append({"type": "node", "id": 900, "lat": LAT + 0.0012 + step * 0.05, "lon": LON - 0.0012 + step * 0.5,
                             "tags": {"amenity": "cafe", "name": "Café Central"}})  # fmt: skip
    data["elements"].append({"type": "way", "id": 901, "tags": {"amenity": "parking"}, "geometry": _square(LAT - 0.0016, LON + 0.0008, 0.0005)})
    return data


def _power_osm():
    nodes = [_node(LAT - 0.0015, LON - 0.0016 + k * 0.0004) for k in range(4)]
    elements = [{"type": "node", "id": 950 + k, "tags": {"power": "pole"}, **n} for k, n in enumerate(nodes)]
    elements.append({"type": "way", "id": 960, "tags": {"power": "minor_line"}, "geometry": nodes})
    return {"elements": elements}


class UrbanFetcher(FakeFetcher):
    def post_form(self, urls, data, **kwargs):
        return json.dumps(_power_osm() if '"power"' in data["data"] else _urban_osm()).encode()


def test_scene_urban_details_cars_and_power_lines(tmp_path, monkeypatch):
    monkeypatch.setattr(scene, "Fetcher", UrbanFetcher)
    out = tmp_path / "map.glb"
    base = dict(lat=LAT, lon=LON, radius=200, output=str(out), resolution=2.0, chunk_size=200, rules={"context": "urban"})
    plain = scene.generate(scene.Options(**base, urban_details=False, power_lines=False))
    doc = read_glb(out)
    assert not {"ShopSigns", "Awnings", "CarPaint", "Cables"} & {m["name"] for m in doc["materials"]}
    assert plain["stats"]["building_details"]["shop_signs"] == 0 and "parked_cars" not in plain["stats"]

    rich = scene.generate(scene.Options(**base, parked_cars=True, night_lights=True))
    stats = rich["stats"]
    assert stats["building_details"]["shop_signs"] == 1 and stats["building_details"]["shopfronts"] >= 1
    assert stats["parked_cars"] >= 10 and stats["power_supports"] == 4 and stats["power_spans"] == 3
    doc = read_glb(out)
    materials = {m["name"]: m for m in doc["materials"]}
    assert {"ShopSigns", "CarPaint", "PowerPoles", "Cables"} <= set(materials)
    assert "emissiveTexture" in materials["ShopSigns"]  # de noche el letrero se lee
    names = [n["name"] for n in doc["nodes"]]
    assert any(n.startswith("PowerLines") for n in names) and any(n.startswith("ParkedCars_") for n in names)
    meta = json.loads(out.with_suffix(".json").read_text())
    assert len(meta["furniture"]["parked_cars"]) == stats["parked_cars"]


# ------------------------------------------------------- calidad: fachadas y suelo


def test_shopfront_sheet_has_glass_glow_and_plain_fascia():
    from PIL import Image

    from mapgen import facades

    images, glow = facades.shopfront()
    color = np.asarray(Image.open(io.BytesIO(images.color)).convert("RGB"), dtype=np.float32)
    assert color.shape[:2] == (facades.SHOPFRONT_SIZE[1], facades.SHOPFRONT_SIZE[0])
    lit = np.asarray(Image.open(io.BytesIO(glow)).convert("L"), dtype=np.float32)
    assert lit.max() > 100 and (lit > 20).mean() < 0.6  # brilla el vidrio, no todo
    # La franja del letrero va lisa: el texto real lo pone el letrero de la tienda.
    h = color.shape[0]
    band = color[int(h * facades.FASCIA[0]) + 3 : int(h * facades.FASCIA[1]) - 3, 20:236]
    assert band.std(axis=(0, 1)).max() < 25


def test_blind_walls_tile_in_metres():
    from mapgen import facades, layers
    from mapgen.gltf import MeshBuilder

    for kind in ("plaster", "brick"):
        assert facades.blind_wall(kind).color
    mesh = MeshBuilder()
    layers.add_blind_wall(mesh, (0.0, 0.0), (8.0, 0.0), 0.0, 6.0, [0.8, 0.7, 0.6], size=4.0)
    uv = np.concatenate([np.asarray(u, dtype=np.float32).reshape(-1, 2) for u in mesh._uv])
    assert np.ptp(uv[:, 0]) == pytest.approx(2.0, abs=1e-3) and np.ptp(uv[:, 1]) == pytest.approx(1.5, abs=1e-3)


def test_party_wall_test_finds_shared_walls_only():
    from mapgen import layers

    own = box(0, 0, 10, 10)
    blind = layers.party_wall_test([box(10, 0, 20, 10)], own)
    assert blind((10, 0), (10, 10))  # pegado al vecino
    assert not blind((0, 0), (10, 0)) and not blind((0, 0), (0, 10))  # da a la calle
    assert layers.party_wall_test([], own) is None
    # Un vecino que se monta encima no cuenta: son datos dudosos.
    assert layers.party_wall_test([box(2, 2, 12, 12)], own) is None


def test_ground_variation_is_seamless_and_deterministic():
    from mapgen import layers

    x = np.array([0.0, 100.0, 1234.5, -77.0])
    y = np.array([0.0, -50.0, 9.0, 3000.0])
    a, b = layers.ground_variation(x, y, "grass"), layers.ground_variation(x, y, "grass")
    assert np.array_equal(a, b) and a.shape == (4, 3) and a.max() <= 1.0 and a.min() > 0.6
    # Continuo: dos puntos a un centímetro casi no cambian (no hay costura entre partes del mapa).
    n0, n1 = layers.world_noise(np.array([64.0]), np.array([10.0]), 9.0), layers.world_noise(np.array([64.01]), np.array([10.0]), 9.0)
    assert abs(float(n0[0] - n1[0])) < 0.01
    grid = np.mgrid[0:400:7.0, 0:400:7.0].reshape(2, -1)
    assert np.ptp(layers.ground_variation(grid[0], grid[1], "grass")[:, 1]) > 0.08  # sí varía a escala de decenas de metros


def test_grass_cards_and_tufts():
    from PIL import Image

    from mapgen import props, textures

    img = Image.open(io.BytesIO(textures.grass_cards()))
    assert img.mode == "RGBA" and img.width == 3 * img.height
    alpha = np.asarray(img)[..., 3]
    assert 0.03 < (alpha > 100).mean() < 0.7
    for kind in ("lawn", "wild", "flowers"):
        model = props.grass_tuft(kind, [0.3, 0.5, 0.15])
        assert model


def test_pedestrian_areas_are_paved_whole_with_bands():
    from mapgen import streets

    outline = LineString([(0, 0), (60, 0), (60, 60), (0, 60), (0, 0)])
    pond = Polygon([(25, 25), (35, 25), (35, 35), (25, 35)])
    features = [
        Feature("road", outline, {"highway": "pedestrian", "area": "yes"}, 1),
        Feature("road", LineString([(0, -5), (60, -5)]), {"highway": "pedestrian"}, 2),  # calle peatonal, no plaza
        Feature("water", pond, {"natural": "water"}, 3),
    ]
    plaza = streets.plaza_areas(features, box(-100, -100, 100, 100))
    assert plaza.area == pytest.approx(3600 - 100, rel=1e-3)
    assert not plaza.contains(Point(30, 30)) and plaza.contains(Point(10, 10))
    bands = streets.plaza_bands(plaza)
    assert plaza.buffer(1e-6).contains(bands) and 0.05 < bands.area / plaza.area < 0.35
    assert streets.plaza_areas(features[1:], box(-100, -100, 100, 100)).is_empty


def test_shopfront_steps_down_a_slope():
    from mapgen import layers
    from mapgen.gltf import MeshBuilder

    assert layers.shop_span(10.0, 14.0, 10.5) == (10.0, 14.0)  # terreno más alto: queda igual, el suelo la tapa
    assert layers.shop_span(10.0, 14.0, 9.0) == (9.0, 14.0)  # falta poco: se alarga
    assert layers.shop_span(10.0, 14.0, 6.0) == (6.0, 10.0)  # falta mucho: baja entera
    assert layers.place_in_span(12.0, 10.0, 14.0, (6.0, 10.0)) == pytest.approx(8.0)
    # Calle que baja 6 m a lo largo de 40 m de fachada: cada módulo llega a su vereda.
    slope = lambda x, y: 10.0 - 0.15 * np.asarray(x, dtype=float)  # noqa: E731
    mesh, filler = MeshBuilder(), MeshBuilder()
    layers.add_shopfront(mesh, box(0, 0, 40, 8), 7.0, 11.5, [0.8, 0.8, 0.8], 5, ground=slope, filler=(filler, [0.7, 0.7, 0.7]))
    pos = np.concatenate([np.asarray(p, dtype=np.float32).reshape(-1, 3) for p in mesh._pos])
    front = pos[np.abs(pos[:, 1]) < 0.1]
    low_end = front[front[:, 0] > 36]
    assert low_end[:, 2].min() <= 10.0 - 0.15 * 40 + 0.05  # llega abajo, al final de la cuesta
    assert not filler.empty  # y sobre la vitrina que bajó entera queda muro liso


# ------------------------------------------------------------------- techos


def test_roof_wear_varies_and_darkens_eaves_and_edges():
    from mapgen import layers

    grid = np.mgrid[0:200:5.0, 0:200:5.0].reshape(2, -1).T
    f = layers.roof_wear(grid)
    assert np.array_equal(f, layers.roof_wear(grid)) and np.ptp(f) > 0.15  # manchas a lo largo de un techo grande
    pts = np.array([[10.0, 10.0], [10.0, 10.0]])
    assert layers.roof_wear(pts, rise=np.array([0.0, 2.0]))[0] < layers.roof_wear(pts, rise=np.array([0.0, 2.0]))[1]
    assert layers.roof_wear(pts, edge=np.array([0.0, 3.0]))[0] < layers.roof_wear(pts, edge=np.array([0.0, 3.0]))[1]


def test_flat_roof_has_dirty_rim():
    from mapgen import layers
    from mapgen.gltf import MeshBuilder

    mesh, roof = MeshBuilder(), box(0, 0, 30, 20)
    layers.add_flat_roof(mesh, roof, 12.0, lambda v: v / 4.0, [0.6, 0.6, 0.6], roof)
    pos = np.concatenate([np.asarray(p, dtype=np.float32).reshape(-1, 3) for p in mesh._pos])
    col = np.concatenate([np.asarray(c, dtype=np.float32).reshape(-1, 3) for c in mesh._col])
    assert np.allclose(pos[:, 2], 12.0) and len(pos) > 12  # cortado en grilla y franja
    on_edge = (pos[:, 0] < 0.01) | (pos[:, 0] > 29.99) | (pos[:, 1] < 0.01) | (pos[:, 1] > 19.99)
    assert col[on_edge, 0].mean() < col[~on_edge, 0].mean()
    # Charcos y mugre a escala de pocos metros, y parda: un techo plano no es una losa de un solo tono.
    inner = col[~on_edge]
    assert inner[:, 0].std() > 0.03 and (inner[:, 2] / inner[:, 0]).min() < 0.97


def test_white_roofs_are_weathered():
    from mapgen import ground

    level = lambda kind: float(ground.roof_tint(np.array([250.0, 250.0, 250.0]), kind).mean()) * 0.76
    assert level("cool") < 0.62 and level("concrete") < level("cool")  # reflectancia lineal, no blanco puro


def test_leaves_are_olive_and_glass_is_not_navy():
    import io

    from PIL import Image

    from mapgen import facades, textures

    img = np.asarray(Image.open(io.BytesIO(textures.leaf_cards(128))).convert("RGBA"), dtype=float)
    r, g, b = img[img[..., 3] > 200][:, :3].mean(axis=0)
    assert 0.68 < r / g < 0.9 and b < r  # hoja al sol, no verde esmeralda
    r, _, b = np.asarray(Image.open(io.BytesIO(facades.office(0, 256).color)).convert("RGB"), dtype=float).reshape(-1, 3).mean(axis=0)
    assert b / r < 1.35  # vidrio azulado, no azul marino


def test_pitched_roof_eaves_and_ridges():
    from mapgen import layers
    from mapgen.gltf import MeshBuilder

    house = box(0, 0, 10, 6)
    rise, profile = layers.roof_profile(house, "gabled", {}, 6.0)
    assert profile(np.array([[5.0, -0.4]]))[0] < 0.0  # el alero sigue la pendiente hacia abajo
    faces = layers.roof_faces(house, "gabled")
    outer = house.buffer(0.45, join_style="mitre")
    ridges = layers.ridge_lines(outer, faces)
    assert len(ridges) == 1 and ridges[0].length == pytest.approx(10.9, abs=0.2)
    hip = layers.ridge_lines(house, layers.roof_faces(house, "hipped"))
    assert len(hip) == 5  # cumbrera y cuatro limatesas
    trim, top = MeshBuilder(), MeshBuilder()
    layers.add_eaves(trim, house, outer, profile, 6.0, [0.9, 0.9, 0.9], faces)
    layers.add_ridges(top, ridges, profile, 6.0, (0.1, 0.1), [0.5, 0.3, 0.3])
    assert not trim.empty and not top.empty
    pos = np.concatenate([np.asarray(p, dtype=np.float32).reshape(-1, 3) for p in top._pos])
    assert pos[:, 2].max() == pytest.approx(6.0 + rise + 0.09, abs=0.02)


def test_godot_import_turns_off_lod_for_foliage_and_soft_ground_only(tmp_path):
    from mapgen import gltf

    glb = tmp_path / "mapa.glb"
    gltf.write_godot_import(str(glb), ["Terrain_0_0-col", "Buildings_0_0-col", "Trees_palm_1", "Grass_lawn_1", "Ground_0_0"])
    text = (tmp_path / "mapa.glb.import").read_text()
    assert '"Map_Trees_palm_1"' in text and '"Map_Grass_lawn_1"' in text and '"Map_Ground_0_0"' in text and "Buildings" not in text
    assert text.count('"generate/lods": 2') == 3
    # Uno que Godot ya escribió (con su uid) solo se completa; uno con ajustes propios no se toca.
    (tmp_path / "otro.glb.import").write_text('[remap]\nuid="uid://abc"\n[params]\n_subresources={}\n')
    gltf.write_godot_import(str(tmp_path / "otro.glb"), ["Trees_palm_1"])
    done = (tmp_path / "otro.glb.import").read_text()
    assert 'uid="uid://abc"' in done and '"Map_Trees_palm_1"' in done
    (tmp_path / "propio.glb.import").write_text('[params]\n_subresources={"meshes": {}}\n')
    gltf.write_godot_import(str(tmp_path / "propio.glb"), ["Trees_palm_1"])
    assert (tmp_path / "propio.glb.import").read_text() == '[params]\n_subresources={"meshes": {}}\n'
    gltf.write_godot_import(str(tmp_path / "nada.glb"), ["Buildings_0_0-col"])
    assert not (tmp_path / "nada.glb.import").exists()


def test_floor_level_keeps_uphill_windows_above_ground():
    from mapgen import layers

    assert layers.floor_level(np.array([10.0, 10.0, 10.0])) == pytest.approx(10.0)  # plano
    assert layers.floor_level(np.array([10.0, 11.0, 12.0])) == pytest.approx(11.7)  # casa en cuesta: casi arriba
    # Cuesta fuerte: el piso sigue a nivel del lado de arriba y una base lo nivela abajo.
    assert layers.floor_level(np.array([10.0, 14.0])) == pytest.approx(13.7)
    assert layers.floor_level(np.array([10.0, 20.0])) == pytest.approx(19.7)
    # Un acantilado (30 m bajo la planta): ni base de diez pisos ni enterrado entero; queda a media altura.
    assert layers.floor_level(np.array([10.0, 40.0])) == pytest.approx(25.0)


def test_flat_roof_finishes_follow_tags_use_and_climate():
    from mapgen import ground, textures

    assert ground.roof_kind({"roof:material": "grass"}, None, False) == "green"
    assert ground.roof_kind({"roof:material": "tar_paper"}, None, False) == "membrane"
    assert ground.roof_kind({"roof:material": "concrete"}, None, False) == "pavers"
    assert ground.roof_kind({"roof:material": "gravel"}, None, False) == "flat"
    assert ground.flat_finish({}, 5000.0, "industrial", True, 0.9) == "cool"  # nave en clima cálido: membrana blanca
    assert ground.flat_finish({}, 5000.0, "retail", False, 0.9) == "membrane"
    assert ground.flat_finish({}, 400.0, "residential", False, 0.2) == "pavers"
    assert ground.flat_finish({}, 400.0, "residential", False, 0.9) == "flat"
    assert ground.flat_finish({"roof:garden": "yes"}, 400.0, "office", False, 0.9) == "green"
    for kind in ground.FLAT_FINISHES:
        assert textures.roof_texture(kind) and ground.roof_tint(None, kind).shape == (3,)


def test_flowerbeds_shrubberies_and_garden_borders():
    from mapgen import layers, osm, props, textures

    assert "flowerbed" in osm.QUERY and "shrubbery" in osm.QUERY
    assert osm.ground_class({"landuse": "flowerbed"}) == "dirt" and osm.ground_class({"natural": "shrubbery"}) == "scrub"
    # Las flores traen su color en la lámina: en su casillero hay rojos y amarillos, no solo verde.
    from PIL import Image

    img = np.asarray(Image.open(io.BytesIO(textures.grass_cards())).convert("RGBA")).astype(float)
    cell = img[:, int(img.shape[1] * textures.GRASS_CELLS["flowers"]) :]
    solid = cell[cell[..., 3] > 200]
    assert ((solid[:, 0] > solid[:, 1] * 1.4) & (solid[:, 0] > 150)).mean() > 0.02
    # Arbustos de borde: puntos a lo largo del borde, en tramos con huecos, siempre los mismos.
    ring = box(0, 0, 200, 100).boundary
    a, b = layers.border_points(ring, 3.0, 0.2), layers.border_points(ring, 3.0, 0.2)
    every = layers.border_points(ring, 3.0, -2.0)
    assert np.array_equal(a, b) and 0 < len(a) < len(every) == pytest.approx(200, abs=2)
    assert np.allclose(shapely.distance(shapely.points(a), ring), 0.0, atol=1e-6)
    model = props.shrub(3)
    assert not model["cards"].empty and not model["leaves"].empty  # ramilletes de hojas sobre un relleno


def test_street_items_models_and_generated_bins():
    from mapgen import streetlife

    for model in (streetlife.waste_bin(), streetlife.post_box((0.7, 0.1, 0.1)), streetlife.drinking_fountain(), streetlife.bike_rack(3, 1)):
        assert not model["props"].empty
    assert streetlife.bike_rack(4, 1)["props"].triangle_count < 1300  # unas 250 caras por bicicleta
    items = [("waste_basket", Point(0, 0), {}), ("bicycle_parking", Point(50, 0), {"capacity": "8"}), ("post_box", Point(500, 0), {})]
    free = lambda x, y: x < 400  # noqa: E731  (el buzón cae "dentro de un edificio")
    shelters, benches = [(5.0, 0.0, 0.0), (100.0, 0.0, 0.0)], [(200.0, 0.0, 0.0), (210.0, 0.0, 0.0), (220.0, 0.0, 0.0)]
    placed = streetlife.place_street_items(items, benches, shelters, True, lambda x, y: 0.3, free, 50)
    kinds = [p[0] for p in placed]
    assert "post_box" not in kinds and kinds.count("bicycle_parking") == 1
    generated = [p for p in placed if p[4].get("generated")]
    # El paradero a 5 m del basurero de OSM no recibe otro; el de 100 m sí; de las bancas, una de cada dos.
    assert len(generated) == 1 + 2 and all(abs(p[3] - 0.0) < 1e-9 for p in generated)
    assert len(streetlife.place_street_items(items, benches, shelters, False, lambda x, y: None, free, 50)) == 2


def test_street_items_are_optional_offline(tmp_path):
    from mapgen import osm
    from mapgen.fetch import Fetcher
    from mapgen.geo import Projection

    assert osm.fetch_street_items(Fetcher(str(tmp_path), offline=True), -33.44, -70.66, -33.43, -70.64, Projection(-33.437, -70.65)) == []


def test_street_items_keep_clear_of_tree_trunks():
    """Un bicicletero no atraviesa un tronco: se corre a lo largo de la vereda hasta que cabe."""
    from mapgen import streetlife

    trunks = np.array([[0.4, 0.0]])
    half = streetlife.rack_half_length(4)
    assert streetlife.hits_trunk(0.0, 0.0, 0.0, half, streetlife.RACK_DEPTH, trunks)
    spot = streetlife.fit_along(0.0, 0.0, 0.0, half, lambda x, y: not streetlife.hits_trunk(x, y, 0.0, half, streetlife.RACK_DEPTH, trunks))
    assert spot is not None and abs(spot[1]) < 1e-9 and abs(spot[0] - 0.4) >= half + streetlife.TRUNK_CLEARANCE
    # Girado 90°, el tronco al costado de la vereda no estorba si queda fuera de las bicicletas.
    assert not streetlife.hits_trunk(0.0, 0.0, math.pi / 2, 0.3, 0.3, np.array([[1.5, 0.0]]))


def test_furniture_rests_on_highest_ground_under_it():
    """Un mueble se apoya en lo más alto del suelo bajo lo que lo toca: ninguna rueda ni pata queda bajo tierra."""
    from mapgen import streetlife
    from mapgen.layers import contact_box, ground_under

    rack = streetlife.bike_rack(4, 1)["props"]
    x0, x1, y0, y1 = contact_box([rack])
    assert x1 - x0 > 2.0 and y1 - y0 > 1.5  # las ruedas sobresalen de los arcos

    def slope(pts):  # sube 10 cm por metro hacia +x
        return 0.1 * pts[:, 0]

    high, low = ground_under(slope, [[0.0, 0.0]], [0.0], (x0, x1, y0, y1))
    assert abs(high[0] - 0.1 * x1) < 1e-6 and abs(low[0] - 0.1 * x0) < 1e-6
    # El modelo, apoyado en ``high``, no tiene ningún vértice bajo el suelo en los puntos que toca.
    pts = rack.arrays()[0]
    wheels = pts[pts[:, 2] < 0.05]
    assert np.all(high[0] + wheels[:, 2] >= slope(wheels[:, :2]) - 0.11)  # solo los arcos, enterrados 10 cm a propósito
    # Girado 90°, el largo queda a lo largo de y y la pendiente en x pesa menos.
    high90, low90 = ground_under(slope, [[0.0, 0.0]], [math.pi / 2], (x0, x1, y0, y1))
    assert high90[0] - low90[0] < high[0] - low[0]


def test_cars_and_racks_follow_the_slope():
    """Un objeto que sigue la pendiente se inclina con el suelo y ningún punto de su planta queda bajo tierra."""
    from mapgen.gltf import GLTF_AXES, MeshBuilder, Node, _quaternions, bake_instances, instance_rotations
    from mapgen.layers import ground_plane

    def hill(pts):  # 12 % hacia +x, 5 % hacia -y, con una vereda de 15 cm desde y > 1
        return 0.12 * pts[:, 0] - 0.05 * pts[:, 1] + np.where(pts[:, 1] > 1.0, 0.15, 0.0)

    box = (-2.2, 2.2, -0.9, 0.9)
    z, gx, gy, bump = ground_plane(hill, [[3.0, 0.0]], [0.4], box)
    assert abs(gx[0] - 0.12) < 0.03 and abs(gy[0] + 0.05) < 0.1 and bump[0] < 0.2
    # Una caja con la planta del auto, apoyada así, no tiene ningún vértice de abajo bajo el suelo.
    m = MeshBuilder()
    xs, ys = np.meshgrid(np.linspace(box[0], box[1], 12), np.linspace(box[2], box[3], 6))
    pts = np.column_stack([xs.ravel(), ys.ravel(), np.zeros(xs.size)])
    m.add(pts, np.tile([0.0, 0.0, 1.0], (len(pts), 1)), np.zeros((0, 3), dtype=np.uint32), np.zeros((len(pts), 2)), np.ones((len(pts), 3)))
    placed = bake_instances(m, np.array([[3.0, 0.0, z[0], 0.4, 1.0, 1.0, gx[0], gy[0]]])).arrays()[0]
    assert np.all(placed[:, 2] >= hill(placed[:, :2]) - 0.02)
    # La normal del modelo es la del plano, y en glTF el giro es un cuaternión unitario.
    up = instance_rotations(np.array([[0, 0, 0, 0.4, 1, 1, gx[0], gy[0]]]))[0] @ [0, 0, 1]
    assert np.allclose(up, np.array([-gx[0], -gy[0], 1]) / np.linalg.norm([-gx[0], -gy[0], 1]))
    q = _quaternions(GLTF_AXES[None] @ instance_rotations(np.array([[0, 0, 0, 0.4, 1, 1, gx[0], gy[0]]])) @ GLTF_AXES.T[None])
    assert abs(np.linalg.norm(q) - 1) < 1e-9
    # Sin pendiente queda igual que antes: solo el giro.
    assert np.allclose(instance_rotations(np.array([[0, 0, 0, 0.4, 1, 1, 0, 0]])), instance_rotations(np.array([[0, 0, 0, 0.4, 1, 1]])))
    assert Node("x").instances is None


def test_tree_trunks_have_real_proportions():
    """Un árbol de calle de 9 m tiene un tronco de unos 35 cm, no de medio metro; la base apenas se abre."""
    for species, (build, height, _) in props.TREE_SPECIES.items():
        if species == "shrub":
            continue
        bark = build(1)["bark"].arrays()[0]
        low = bark[(bark[:, 2] > 1.0) & (bark[:, 2] < 1.6)]  # a la altura del pecho
        if not len(low):
            continue
        radius = np.median(np.hypot(low[:, 0] - low[:, 0].mean(), low[:, 1] - low[:, 1].mean()))
        assert 0.08 < radius / height * 9.0 < 0.26, species
        base = bark[bark[:, 2] < 0.05]
        assert np.hypot(base[:, 0], base[:, 1]).max() < height * 0.045, species


def test_tree_pits_sit_at_the_foot_of_street_trees(tmp_path, monkeypatch):
    model = props.tree_pit()
    pos = np.concatenate([m.arrays()[0] for m in model.values()])
    assert np.allclose(pos[:, :2].min(0), -0.5) and np.allclose(pos[:, :2].max(0), 0.5)
    assert pos[:, 2].max() <= 0.031 and model["soil"].arrays()[0][:, 2].max() < 0.0  # la tierra, bajo el borde
    assert not props.tree_pit(grate=True)["props"].empty

    class TreeFetcher(FakeFetcher):
        def post_form(self, urls, data, **kwargs):
            osm = _urban_osm()
            road = [_node(LAT - 0.0005, LON - 0.0010), _node(LAT - 0.0005, LON + 0.0010)]
            osm["elements"].append({"type": "way", "id": 990, "tags": {"highway": "residential"}, "geometry": road})
            osm["elements"].append({"type": "node", "id": 991, "lat": LAT - 0.0005 + 0.00006, "lon": LON, "tags": {"natural": "tree"}})
            return json.dumps(osm).encode()

    monkeypatch.setattr(scene, "Fetcher", TreeFetcher)
    out = tmp_path / "map.glb"
    rules = {"context": "urban", "street_trees": {"pit": 1.2, "grates": 0.0}}
    stats = scene.generate(scene.Options(lat=LAT, lon=LON, radius=200, output=str(out), resolution=2.0, chunk_size=200, rules=rules))["stats"]
    names = {n.get("name") for n in read_glb(out)["nodes"]}
    assert stats.get("tree_pits", 0) > 0 and "TreePits" in names and "TreePitGrates" not in names
    off = scene.generate(scene.Options(lat=LAT, lon=LON, radius=200, output=str(out), resolution=2.0, chunk_size=200,
                                       rules={"context": "urban", "street_trees": {"pit": 0}}))["stats"]
    assert "tree_pits" not in off


def test_bike_racks_never_stand_on_the_carriageway(tmp_path, monkeypatch):
    """Un bicicletero que OSM deja en medio de la calle pasa a la vereda, y lleva al menos una bicicleta."""
    road = [_node(LAT - 0.0005, LON - 0.0010), _node(LAT - 0.0005, LON + 0.0010)]

    class RackFetcher(FakeFetcher):
        def post_form(self, urls, data, **kwargs):
            if "waste_basket" in data["data"]:
                return json.dumps({"elements": [{"type": "node", "id": 995, "lat": LAT - 0.0005, "lon": LON + 0.0002,
                                                 "tags": {"amenity": "bicycle_parking", "capacity": "6"}}]}).encode()  # fmt: skip
            osm = _urban_osm()
            osm["elements"].append({"type": "way", "id": 990, "tags": {"highway": "secondary"}, "geometry": road})
            return json.dumps(osm).encode()

    monkeypatch.setattr(scene, "Fetcher", RackFetcher)
    out = tmp_path / "map.glb"
    scene.generate(scene.Options(lat=LAT, lon=LON, radius=200, output=str(out), resolution=2.0, chunk_size=200, rules={"context": "urban"}))
    racks = json.loads(out.with_suffix(".json").read_text())["furniture"]["bicycle_parkings"]
    assert len(racks) == 1
    names = {n.get("name") for n in read_glb(out)["nodes"]}
    assert "BikeParking_0" not in names and any(str(n).startswith("BikeParking_") for n in names)
    from mapgen.geo import Projection

    x, _, gz = racks[0][:3]
    cx, cy = Projection(LAT, LON).to_local(LAT - 0.0005, LON)
    assert abs(-gz - cy) > 4.5  # lejos del eje: fuera de la calzada (9 m de ancho)


def test_shopfronts_only_on_the_walls_that_face_a_street():
    """Un local da a la calle por delante; el fondo hacia el patio y el costado pegado a otro edificio quedan lisos."""
    from shapely.geometry import LineString, box

    from mapgen import layers

    shop = box(0.0, 0.0, 20.0, 12.0)
    street = LineString([(-50.0, -6.0), (70.0, -6.0)]).buffer(4.0)  # al sur, frente al muro de abajo
    behind = box(-5.0, 25.0, 25.0, 40.0)  # al norte, al otro lado del patio
    back = layers.street_front_test(shop, street, [behind])
    assert back is not None
    assert not back((0.0, 0.0), (20.0, 0.0))  # el frente, mirando a la calle
    assert back((20.0, 12.0), (0.0, 12.0))  # el fondo, hacia el patio y el edificio de atrás
    # Sin calle a la vista desde ningún muro, lleva vitrinas solo el más cercano a una.
    far = LineString([(-50.0, -25.0), (70.0, -25.0)]).buffer(1.0)
    back = layers.street_front_test(shop, far, [box(-5.0, -20.0, 25.0, -5.0)])
    assert back is not None and not back((0.0, 0.0), (20.0, 0.0)) and back((20.0, 0.0), (20.0, 12.0))
    assert layers.street_front_test(shop, None, []) is None


def test_class_map_accepts_satellite_crop_one_row_short():
    from mapgen import ground

    sat = np.full((479, 480, 3), 120, dtype=np.uint8)  # Mercator: el recorte de un cuadrado puede perder una fila
    out = ground.class_map(sat, 0.0, 0.0, 160.0, 160.0, [], [], [], True, ground.INDEX["grass"])
    assert out[0].shape == (480, 480)


def test_window_glass_varies_reflects_and_lights_by_use():
    """Mejora 18: cada ventana es distinta (reflejo de cielo arriba, interior oscuro abajo, cortinas de colores,
    marcos variados), el vidrio es liso en el ORM y el muro no, y de noche la luz sale solo por los vidrios."""
    import io

    from PIL import Image

    from mapgen import facades, textures

    sheet = facades.residential(0)
    color = np.asarray(Image.open(io.BytesIO(sheet.color)).convert("RGB"), dtype=float)
    light = np.asarray(Image.open(io.BytesIO(sheet.light)), dtype=float) / 255.0
    orm = np.asarray(Image.open(io.BytesIO(sheet.orm)).convert("RGB").resize((1024, 1024)), dtype=float)
    assert light.shape == color.shape[:2]
    glass = light > 0.6
    assert 0.05 < glass.mean() < 0.4  # hay vidrio, y el muro no deja pasar luz
    assert orm[..., 1][glass].mean() < 80 < orm[..., 1][light == 0].mean()  # el vidrio refleja, el muro no
    # Ventanas distintas entre sí, y en cada una el reflejo de arriba más claro que el interior de abajo.
    cell, means, brighter_top = 256, [], 0
    for fl in range(4):
        for bay in range(4):
            block = (slice(fl * cell, (fl + 1) * cell), slice(bay * cell, (bay + 1) * cell))
            ys, xs = np.nonzero(light[block] > 0.6)
            if len(ys) < 200:
                continue
            mid = (ys.min() + ys.max()) / 2
            top = color[block][ys[ys < mid], xs[ys < mid]].mean()
            low = color[block][ys[ys >= mid], xs[ys >= mid]].mean()
            brighter_top += top > low
            means.append(color[block][ys, xs].mean())
    assert len(means) >= 6 and np.std(means) > 4 and brighter_top >= len(means) * 0.6
    # Telas de varios colores tras el vidrio (cortinas, visillos, enrollables) en alguna ventana.
    cloth = (light > 0.25) & (light < 0.6) & (color.mean(axis=-1) > 120)
    assert cloth.mean() > 0.005
    hue = color[cloth]
    assert np.ptp(hue[:, 0] - hue[:, 2]) > 30
    # Muro cortina de oficina: paños parejos entre sí.
    office = facades.office(0)
    oc = np.asarray(Image.open(io.BytesIO(office.color)).convert("RGB"), dtype=float)
    ol = np.asarray(Image.open(io.BytesIO(office.light)), dtype=float) / 255.0
    panes = [oc[f * 256 : (f + 1) * 256, x * 128 : (x + 1) * 128][ol[f * 256 : (f + 1) * 256, x * 128 : (x + 1) * 128] > 0.5].mean() for f in range(4) for x in range(8)]
    assert np.std(panes) < np.std(means)
    # De noche, con el mapa de paso: vivienda más encendida que oficina, y nada de luz en el muro.
    def share(style):
        lit_share, tone = textures.NIGHT_WINDOWS[style]
        out = []
        for seed in range(6):
            glow = np.asarray(Image.open(io.BytesIO(textures.window_glow(sheet.color, seed, lit_share, tone, sheet.light))), dtype=float).mean(axis=-1)
            assert glow[light == 0].mean() < 6
            out.append((glow > 40).mean())
        return np.mean(out)

    assert share("residential") > share("office") * 1.8
