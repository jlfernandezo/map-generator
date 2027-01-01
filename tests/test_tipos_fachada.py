"""Más tipos de fachada: láminas nuevas y reglas de elección (mapgen.facade_types)."""

import io

import numpy as np
from PIL import Image
from shapely.geometry import box

from mapgen import facade_types as ft
from mapgen import facades


def _arrays(sheet):
    return [np.asarray(Image.open(io.BytesIO(data)).convert("RGB"), dtype=float) for data in (sheet.color, sheet.normal, sheet.orm)]


def test_new_sheets_have_relief_glass_and_share_layout():
    news = [facades.social_block(), facades.shuttered(), facades.loggia(), facades.cladding(), facades.brick(0), facades.brick(1),
            facades.concrete(0), facades.concrete(1)]  # fmt: skip
    means = []
    for sheet in news:
        color, normal, orm = _arrays(sheet)
        assert color.shape[:2] == normal.shape[:2] == (1024, 1024) and orm.shape[0] == 512
        assert normal[..., 0].std() > 3 and orm[..., 1].min() < 60  # relieve y vidrio liso
        glass = (color.mean(axis=-1) < 100) & (color[..., 2] >= color[..., 0] + 4)
        assert 0.02 < glass.mean() < 0.6  # hay ventanas que se pueden encender de noche
        means.append(round(color.mean(), 1))
    assert len(set(means)) == len(means)
    # Registradas en las variantes, sin mover las de antes.
    assert facades.VARIANTS["residential"][facades.SOCIAL_VARIANT]() is facades.social_block()
    assert facades.VARIANTS["office"][facades.CLADDING_VARIANT]() is facades.cladding()
    assert len(facades.VARIANTS["brick"]) == len(facades.VARIANTS["concrete"]) == 2
    assert facades.ground_floor("house_shutters").color != facades.ground_floor("house").color


def test_build_year_reads_common_forms():
    assert ft.build_year({"start_date": "1965"}) == 1965
    assert ft.build_year({"start_date": "~1950s"}) == 1950
    assert ft.build_year({"building:start_date": "2004-05-12"}) == 2004
    assert ft.build_year({"start_date": "C19"}) is None and ft.build_year({}) is None


def test_style_follows_type_year_and_tags():
    ids = range(1, 400)
    old_houses = sum(ft.pick_style({"building": "house", "start_date": "1925"}, 6.0, i, "residential") == "brick" for i in ids)
    new_houses = sum(ft.pick_style({"building": "house", "start_date": "2005"}, 6.0, i, "residential") == "brick" for i in ids)
    assert old_houses > 2 * new_houses > 0
    public = sum(ft.pick_style({"building": "public", "start_date": "1968"}, 15.0, i, "residential") == "concrete" for i in ids)
    assert public > 150
    # Lo que dice OSM manda: con material o color, no se cambia; una vivienda nunca sale de hormigón.
    assert all(ft.pick_style({"building": "house", "building:colour": "white"}, 6.0, i, "residential") == "residential" for i in ids)
    assert all(ft.pick_style({"building": "apartments"}, 12.0, i, "residential") != "concrete" for i in ids)
    assert all(ft.pick_style({"building": "industrial"}, 8.0, i, "industrial") == "industrial" for i in ids)
    # Con color de fotos, las fotos deciden si es ladrillo.
    assert all(ft.pick_style({"building": "house"}, 6.0, i, "residential", np.ones(3)) == "residential" for i in ids)


def test_variant_choice_is_deterministic_and_fits_the_building():
    for i in range(300):
        for style in facades.VARIANTS:
            v = ft.pick_variant(style, {"building": "apartments"}, 15.0, 5, i)
            assert 0 <= v < len(facades.VARIANTS[style]) and v == ft.pick_variant(style, {"building": "apartments"}, 15.0, 5, i)
    houses = {ft.pick_variant("residential", {"building": "house"}, 6.0, 2, i) for i in range(300)}
    assert facades.BALCONY_VARIANT not in houses and facades.SOCIAL_VARIANT not in houses and facades.SHUTTER_VARIANT in houses
    blocks = [ft.pick_variant("residential", {"building": "apartments", "start_date": "1972"}, 12.0, 4, i) for i in range(300)]
    assert blocks.count(facades.SOCIAL_VARIANT) > 120
    assert {ft.pick_variant("office", {"building": "office"}, 80.0, 20, i) for i in range(100)} == {0}  # torre: muro cortina
    assert ft.pick_variant("residential", {"building": "apartments"}, 15.0, 5, 7, {"window_ratio": 0.5, "glass": False}) == 2
    assert not ft.classic("residential", facades.SOCIAL_VARIANT) and ft.classic("residential", 0)
    assert ft.twin_night("residential", 1) and not ft.twin_night("residential", facades.LOGGIA_VARIANT)
    assert {ft.ground_kind("residential", 1, i) for i in range(100)} == {"house", "house_shutters"}


def test_continuous_balconies_run_along_long_walls():
    kinds = {ft.balcony_kind("residential", facades.BALCONY_VARIANT, {"building": "apartments"}, 8, i) for i in range(200)}
    assert kinds == {"corrido", "saliente"}
    assert ft.balcony_kind("residential", facades.BALCONY_VARIANT, {}, 3, 5) == "saliente"
    assert ft.balcony_kind("residential", 0, {}, 8, 5) is None
    spots = ft.continuous_spots(box(0, 0, 20, 8), 0.0, 15.0, 3.0, 0.85)
    assert len(spots) == 2 * 4 * 2  # dos muros largos, cuatro pisos sobre la planta baja, y los cortos de 8 m también
    assert max(s[2] for s in spots) == 19.0
    assert ft.continuous_spots(box(0, 0, 20, 8), 0.0, 15.0, 3.0, 0.85, free=lambda x, y: y > 4) and \
        all(s[0][1] > 4 for s in ft.continuous_spots(box(0, 0, 20, 8), 0.0, 15.0, 3.0, 0.85, free=lambda x, y: y > 4))  # fmt: skip


def test_scene_uses_brick_and_concrete_sheets(tmp_path, monkeypatch):
    import json

    from mapgen import scene

    from .test_mapgen import LAT, LON, FakeFetcher, _square, fake_osm, read_glb

    data = fake_osm()
    step = 0.00016
    for k in range(6):
        # Casas antiguas (alguna sale de ladrillo) y edificios públicos de los sesenta (de hormigón a la vista).
        tags = {"building": "public", "building:levels": "4", "start_date": "1968"} if k % 2 else {"building": "house", "start_date": "1920"}
        data["elements"].append({"type": "way", "id": 900 + k, "tags": tags, "geometry": _square(LAT + 0.0012, LON - 0.0012 + k * step * 2.5, step)})

    class Fetcher(FakeFetcher):
        def post_form(self, urls, payload, **kwargs):
            return json.dumps(data).encode()

    monkeypatch.setattr(scene, "Fetcher", Fetcher)
    monkeypatch.setattr(ft, "_hash", lambda value, salt: 0.01)  # todos eligen la primera opción de material
    out = tmp_path / "map.glb"
    info = scene.generate(scene.Options(lat=LAT, lon=LON, radius=200, output=str(out), resolution=2.0, chunk_size=200, rules={"context": "urban"}))
    names = {m["name"] for m in read_glb(out)["materials"]}
    assert "Facade_Brick" in names and any(n.startswith("Facade_Concrete") for n in names)
    kinds = info["stats"]["building_details"]["facade_types"]
    assert any("ladrillo" in k for k in kinds)  # los públicos son emblemáticos: no entran en esta cuenta


def test_landmark_from_the_sixties_is_exposed_concrete():
    from mapgen.landmarks import Landmark

    lm = Landmark(0, "civic", "Municipalidad")
    assert ft.landmark_style(lm, {"start_date": "1968"}, "monumental") == "concrete"
    assert ft.landmark_style(lm, {"start_date": "1890"}, "monumental") == "monumental"
    assert ft.landmark_style(lm, {}, "monumental") == "monumental"
    assert ft.landmark_style(lm, {"start_date": "1968", "building:material": "stone"}, "monumental") == "monumental"
    assert ft.landmark_style(Landmark(0, "worship", "Iglesia"), {"start_date": "1968"}, "monumental") == "monumental"


def test_reference_profiles_override_estimates_without_changing_the_atlas():
    for key, (style, variant) in ft.PROFILES.items():
        tags = {"mapgen:facade": key, "building": "apartments"}
        assert variant < len(facades.VARIANTS[style])
        assert ft.pick_variant(style, tags, 21, 7, 71, {"window_ratio": 0.12}) == variant
    assert ft.measured_module({"mapgen:bay_width": "2.25", "mapgen:floor_height": "3.6"}, 3, 3) == (2.25, 3.6)
    assert ft.measured_module({"mapgen:bay_width": "nan", "mapgen:floor_height": "x"}, 3, 3) == (3, 3)
    for key, expected in (("continuous", "corrido"), ("individual", "saliente"), ("none", None)):
        assert ft.balcony_kind("residential", 1, {"mapgen:balconies": key}, 6, 1) == expected
