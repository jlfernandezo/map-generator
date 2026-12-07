"""Perspectiva aérea: niebla de distancia, color, altura y desaturación de lo lejano (``mapgen.aerial``)."""

import inspect
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image

from mapgen import aerial, atmosphere, backdrop
from mapgen.rules import load_rules

RULES = load_rules()


def _air(code="mediterranean", lat=-33.4, elevation=500.0, rules=RULES, **kw):
    return atmosphere.describe(lat, -70.6, elevation, code, rules, **kw)["aerial"]


def _sat(c):
    c = np.asarray(c, dtype=float)
    return float((c.max() - c.min()) / c.max())  # saturación (HSV)


def test_comes_with_the_atmosphere_and_is_deterministic():
    a = _air(urban=True, built_fraction=0.3, mean_height=15.0)
    assert a == _air(urban=True, built_fraction=0.3, mean_height=15.0)
    for key in ("density_per_m", "colour", "layer_top_m", "ground_fog", "aerial_perspective", "desaturation", "sun_scatter"):
        assert key in a
    assert a["density_per_m"] > 0 and 0.0 < a["aerial_perspective"] <= 1.0 and 0.0 <= a["desaturation"] <= 0.85
    assert a["ground_fog"]["height_m"] < 0  # la niebla baja no toca la calle del mapa


def test_zonal_humidity_by_latitude():
    eq, desert, mid, pole = (aerial.zonal_humidity(x) for x in (0.0, 25.0, 52.0, 85.0))
    assert eq > mid > desert and mid > pole
    assert aerial.zonal_humidity(-25.0) == desert  # igual en los dos hemisferios


def test_city_humidity_and_altitude_drive_the_fog():
    rural = _air()
    city = _air(urban=True, built_fraction=0.35, mean_height=30.0)
    smog = _air(urban=True, built_fraction=0.35, mean_height=30.0, enclosed=1.0)
    assert rural["density_per_m"] < city["density_per_m"] < smog["density_per_m"]  # bruma urbana
    assert smog["desaturation"] > rural["desaturation"]
    assert smog["layer_top_m"] < city["layer_top_m"]  # valle cerrado: la inversión aplasta la capa
    high = _air(elevation=3000.0)
    assert high["density_per_m"] < rural["density_per_m"]  # en altura el aire es más limpio
    assert high["ground_fog"]["density_per_m"] < rural["ground_fog"]["density_per_m"]
    wet = _air("tropical_wet", lat=2.0, coast=True)
    dry = _air("arid_hot", lat=25.0)
    assert wet["humidity"] > dry["humidity"] and wet["ground_fog"]["density_per_m"] > 5 * dry["ground_fog"]["density_per_m"]
    assert dry["layer_top_m"] > wet["layer_top_m"]  # calor seco: capa de mezcla gruesa


def test_colour_is_the_sky_near_the_horizon():
    clean = _air("alpine", elevation=3000.0)
    murky = _air("arid_hot", urban=True, built_fraction=0.35, mean_height=30.0, enclosed=1.0)
    assert np.abs(np.array(clean["colour"]) - aerial.CLEAR_HORIZON).sum() < np.abs(np.array(murky["colour"]) - aerial.CLEAR_HORIZON).sum()
    assert clean["colour"][2] > clean["colour"][0]  # aire limpio: azulado
    assert clean["aerial_perspective"] > murky["aerial_perspective"]


def test_rules_configure_and_turn_it_off():
    assert "aerial" not in atmosphere.describe(-33.4, -70.6, 500.0, "temperate", load_rules(overrides={"aerial": {"enabled": False}}))
    assert "aerial" not in atmosphere.describe(-33.4, -70.6, 500.0, "temperate", load_rules(overrides={"atmosphere": {"haze": False}}))
    double = _air(rules=load_rules(overrides={"aerial": {"density_scale": 2.0}}))
    assert abs(double["density_per_m"] - 2 * _air()["density_per_m"]) < 1e-7
    assert _air(rules=load_rules(overrides={"aerial": {"layer_top_m": 2000.0}}))["layer_top_m"] > _air()["layer_top_m"]


def test_path_factor_thins_above_the_layer():
    f = aerial.path_factor(np.array([0.0, 500.0, 1000.0, 2000.0, 4000.0]), 1000.0, 1200.0)
    assert np.allclose(f[:3], 1.0) and 1.0 > f[3] > f[4] > 0.0


def test_fade_far_is_lighter_bluer_and_greyer():
    p = {**_air(), "bake": 0.5}
    green = np.array([[0.10, 0.25, 0.06]] * 3)
    out = aerial.fade(green, np.array([0.0, 5000.0, 40000.0]), 0.0, p)
    assert np.allclose(out[0], green[0], atol=1e-5)  # a cero metros, igual
    assert out[2].sum() > out[1].sum() > green[0].sum()  # más claro con la distancia
    assert _sat(out[2]) < _sat(out[1]) < _sat(green[0])  # y menos saturado
    assert out[2][2] / out[2][1] > green[0][2] / green[0][1]  # y más azul
    # Una cumbre sobre la capa de mezcla queda menos velada que el valle a la misma distancia.
    peak = aerial.fade(green[:1], np.array([40000.0]), 4000.0, p)[0]
    valley = aerial.fade(green[:1], np.array([40000.0]), 0.0, p)[0]
    assert _sat(peak) > _sat(valley)
    # Sin bruma horneada (por omisión, la pone el motor) igual se azula y se aclara (Rayleigh).
    plain = aerial.fade(green[:1], np.array([40000.0]), 0.0, _air())[0]
    assert plain.sum() > green[0].sum() and plain[2] / plain[1] > green[0][2] / green[0][1]


def test_fade_image_more_with_distance():
    img = Image.new("RGB", (64, 64), (40, 90, 30))
    buf = BytesIO()
    img.save(buf, "JPEG", quality=95)
    heights = np.zeros((8, 8))
    out = aerial.fade_image(buf.getvalue(), heights, (0.0, 0.0, 40000.0, 40000.0), 0.0, lambda x, y: np.asarray(x), _air(), coarse=16)
    pix = np.asarray(Image.open(BytesIO(out)).convert("RGB"), dtype=float)
    near, far = pix[32, 2], pix[32, 61]  # oeste a 0 km, este a 40 km
    assert far.sum() > near.sum() and far[2] - far[1] > near[2] - near[1]


def test_backdrop_and_skyline_use_it():
    assert "aerial" in inspect.signature(backdrop.build).parameters
    heights = np.full((6, 6), 100.0)
    plain = backdrop.far_terrain(heights, -50000.0, -50000.0, 20000.0, 0.0, -33.0)
    faded = backdrop.far_terrain(heights, -50000.0, -50000.0, 20000.0, 0.0, -33.0,
                                 fade=lambda c, x, y, z: aerial.fade(c, np.hypot(x, y), z, _air()))  # fmt: skip
    pos, ca, cb = plain.arrays()[0], plain.arrays()[3], faded.arrays()[3]
    far = np.hypot(pos[:, 0], pos[:, 1]).argmax()
    assert cb[far].sum() > ca[far].sum() and cb[far][2] / cb[far][1] > ca[far][2] / ca[far][1]
    assert aerial.default(latitude=-33.0)["density_per_m"] > 0


def test_godot_applies_it():
    text = (Path(__file__).parents[1] / "docs/godot/addons/mapgen/mapgen_environment.gd").read_text(encoding="utf-8")
    for needle in ('get("aerial"', "fog_height_density", "fog_aerial_perspective", "fog_sun_scatter", "far_desaturation",
                   "hint_depth_texture", "hint_screen_texture", "desaturation_distance_m"):  # fmt: skip
        assert needle in text, needle
