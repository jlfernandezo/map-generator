"""Desgaste de fachadas según la edad y el clima: estimación de la edad, intensidad, desteñido y manchas."""

import numpy as np
from shapely.geometry import box

from mapgen import grime, weathering

from .test_grime import _flat, _kinds, _quads


def _ages(tagged=(), **kw):
    return weathering.Ages([(oid, tags, poly) for oid, tags, poly in tagged], **kw)


def test_tagged_year_reads_every_key_and_rejects_nonsense():
    assert weathering.tagged_year({"start_date": "1925-03"}) == 1925
    assert weathering.tagged_year({"building:start_date": "~1930"}) == 1930
    assert weathering.tagged_year({"construction_date": "1898"}) == 1898
    assert weathering.tagged_year({"start_date": "C19"}) == 1850
    assert weathering.tagged_year({"start_date": "2190"}) is None
    assert weathering.tagged_year({"start_date": "pronto"}) is None
    assert weathering.tagged_year({}) is None


def test_age_from_osm_wins_and_is_counted():
    ages = _ages()
    age = ages.estimate(1, {"building": "office", "start_date": "1910"}, box(0, 0, 10, 10), "office", 80.0, glass=True)
    assert (age.year, age.source) == (1910, "osm") and age.years == weathering.REFERENCE_YEAR - 1910
    assert ages.counts["osm"] == 1


def test_untagged_age_is_plausible_by_type_and_deterministic():
    ages = _ages()
    tower = ages.estimate(5, {"building": "office"}, box(0, 0, 30, 30), "office", 120.0, glass=True)
    shed = ages.estimate(6, {"building": "warehouse"}, box(0, 0, 30, 30), "brick", 8.0)
    church = ages.estimate(7, {"building": "church"}, box(0, 0, 30, 30), "monumental", 20.0)
    assert tower.source == shed.source == "tipo"
    assert tower.year >= 1995 and shed.year < 1975 and church.year < 1960
    assert ages.estimate(5, {"building": "office"}, box(0, 0, 30, 30), "office", 120.0, glass=True) == tower
    # Distintos edificios del mismo tipo no salen con el mismo año.
    years = {ages.estimate(100 + k, {"building": "house"}, box(0, 0, 9, 9), "residential", 6.0).year for k in range(30)}
    assert len(years) > 8 and all(1920 < y < 2015 for y in years)


def test_neighbourhood_median_pulls_the_guess():
    old = [(k, {"building": "house", "start_date": str(1900 + k)}, box(20 * k, 0, 20 * k + 9, 9)) for k in range(6)]
    ages = _ages(old)
    near = [ages.estimate(500 + k, {"building": "house"}, box(30, 20, 39, 29), "residential", 6.0) for k in range(20)]
    far = [ages.estimate(500 + k, {"building": "house"}, box(3000, 20, 3009, 29), "residential", 6.0) for k in range(20)]
    assert all(a.source == "vecinos" for a in near) and all(a.source == "tipo" for a in far)
    assert np.mean([a.year for a in near]) < np.mean([a.year for a in far]) - 30
    # Una torre de vidrio en un barrio antiguo sigue siendo reciente: lo que se ve del edificio pesa más.
    tower = ages.estimate(900, {"building": "office"}, box(30, 20, 60, 50), "office", 90.0, glass=True)
    assert tower.year > 1975
    # Con menos de tres vecinos con fecha, no hay barrio que valga.
    assert _ages(old[:2]).neighbourhood(30, 20) == (None, 2)


def test_intensity_grows_with_age_and_new_glass_is_almost_clean():
    w = [weathering.wear(years, "residential") for years in (0, 5, 20, 60, 120)]
    levels = [x.level for x in w]
    assert levels[0] == 0.0 and all(a < b for a, b in zip(levels, levels[1:]))
    assert levels[1] < 0.2 and levels[-1] > 0.9
    assert w[0].splash == w[0].streaks == w[0].damp == w[0].fade == 0.0
    glass = weathering.wear(30, "office", glass=True)
    plain = weathering.wear(30, "residential")
    assert glass.level < 0.25 * plain.level and glass.fade == 0.0
    # También acepta un año o una ``Age``.
    assert weathering.wear(weathering.REFERENCE_YEAR - 30, "residential") == plain
    assert weathering.wear(weathering.Age(weathering.REFERENCE_YEAR - 30, "osm"), "residential") == plain


def test_climate_rain_streaks_and_moss_dry_dust_and_sun():
    rainy = weathering.wear(60, "residential", weathering.weather("tropical_wet"))
    dry = weathering.wear(60, "residential", weathering.weather("arid_hot"))
    assert rainy.streaks > 2 * dry.streaks and rainy.drips > 2 * dry.drips and rainy.damp > 3 * dry.damp
    assert rainy.green == 1.0 and dry.green == 0.0
    g = rainy.damp_colour
    assert g[1] > g[0] + 0.2 and g[1] > g[2] + 0.2  # verdín
    assert dry.fade > rainy.fade  # el sol destiñe
    assert dry.splash_colour[2] < dry.splash_colour[0]  # polvo terroso
    assert weathering.weather("no-existe") == weathering.DEFAULT_WEATHER


def test_fade_desaturates_and_keeps_range():
    red = np.array([0.7, 0.15, 0.1], np.float32)
    old = weathering.wear(80, "residential", weathering.weather("arid_hot"))
    faded = weathering.fade(red, old)
    sat = lambda c: float(c.max() - c.min())
    assert sat(faded) < 0.75 * sat(red) and faded.min() >= 0.0 and faded.max() <= 1.0
    assert float(faded.mean()) > float(red.mean())  # el sol del desierto aclara
    assert np.array_equal(weathering.fade(red, weathering.wear(0, "residential")), red)
    assert np.array_equal(weathering.fade(red, weathering.wear(80, "office", glass=True)), red)


def _decals(wear, osm_ids=range(10)):
    site = grime.Site([], _flat(), {"grime": {"enabled": True}}, True)
    for k in osm_ids:
        site.building(box(20 * k, 0, 20 * k + 14, 10), 100.0, 109.6, 7000 + k, "residential", {"building": "apartments"},
                      windows=True, wear=wear, wall_base=103.2)  # fmt: skip
    return site


def test_old_buildings_get_more_stains_than_new_ones():
    new = _decals(weathering.wear(1, "residential", weathering.weather("temperate")))
    old = _decals(weathering.wear(90, "residential", weathering.weather("temperate")))
    assert old.counts["stains"] > 30
    assert new.counts["stains"] <= 0.15 * old.counts["stains"]  # recién terminado: casi limpio (los grafitis no dependen de la edad)
    kinds = _kinds(old)
    assert {"splash", "streak", "drip"} <= set(kinds)


def test_rainy_climate_adds_green_damp_and_dry_climate_none():
    rainy = _decals(weathering.wear(90, "residential", weathering.weather("tropical_wet")))
    dry = _decals(weathering.wear(90, "residential", weathering.weather("arid_hot")))
    _, _, _, col = _quads(rainy)
    green = (col[:, 0, 1] > col[:, 0, 0] + 0.2) & (np.array(_kinds(rainy)) == "splash")
    assert green.sum() >= 5
    pos = _quads(rainy)[0][green]
    assert pos[..., 2].min() >= 100.0 - 0.06 and pos[..., 2].max() < 102.0  # al pie del muro
    _, _, _, dcol = _quads(dry)
    assert not (dcol[:, 0, 1] > dcol[:, 0, 0] + 0.2).any()
    assert _kinds(rainy).count("streak") > _kinds(dry).count("streak")
    assert _kinds(rainy).count("drip") > _kinds(dry).count("drip")


def test_scene_reports_where_each_age_came_from_and_can_switch_it_off(tmp_path, monkeypatch):
    from mapgen import scene

    from .test_grime import RailFetcher
    from .test_mapgen import LAT, LON

    monkeypatch.setattr(scene, "Fetcher", RailFetcher)
    opts = dict(lat=LAT, lon=LON, radius=200, output=str(tmp_path / "map.glb"), resolution=2.0, chunk_size=200, photos=False)
    on = scene.generate(scene.Options(**opts))
    ages = on["stats"]["building_ages"]
    assert set(ages) == {"osm", "vecinos", "tipo"} and sum(ages.values()) > 0
    off = scene.generate(scene.Options(**opts, rules={"grime": {"weathering": False}}))
    assert "building_ages" not in off["stats"]
