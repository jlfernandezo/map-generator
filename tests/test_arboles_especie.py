"""Árboles por especie: especie por omisión según el clima, una sola especie por calle, edad y estación."""

import datetime as dt

import numpy as np
from shapely.geometry import LineString

from mapgen import props, trees
from mapgen.climate import PROFILES


class _Road:
    def __init__(self, osm_id, coords):
        self.osm_id, self.geom = osm_id, LineString(coords)


def test_default_species_match_family_and_palms_only_where_warm():
    for code, table in trees.DEFAULT_SPECIES.items():
        assert code in PROFILES
        for names in table.values():
            for name in names:
                family = trees._family_of(name)
                if family == "palm":
                    assert code in ("mediterranean", "subtropical", "tropical_wet", "tropical_dry", "arid_hot"), (code, name)
                if family == "broadleaf":
                    assert trees.genus_of({"species": name}) in trees.GENERA, name  # su forma y tono son conocidos
    for code in PROFILES:
        for family in ("broadleaf", "conifer", "palm", "cypress", "acacia"):
            for k in range(20):
                name = trees.default_species(family, code, "street", k / 20)
                assert name and trees._family_of(name) == family, (code, family, name)


def test_choose_keeps_osm_species_and_fills_missing():
    family, tags = trees.choose({"species": "Tilia cordata"}, 0.3, 50.0, {"broadleaf": 1.0}, "temperate", "street", 1)
    assert family == "broadleaf" and tags["species"] == "Tilia cordata"
    family, tags = trees.choose({}, 0.3, 50.0, {"broadleaf": 1.0}, "temperate", "street", 1)
    assert family == "broadleaf" and trees.genus_of(tags) in trees.GENERA
    assert tags["species"] in trees.DEFAULT_SPECIES["temperate"]["street"]
    # leaf_cycle de OSM acota la especie por omisión.
    for k in range(30):
        _, tags = trees.choose({"leaf_cycle": "evergreen"}, 0.2, -33.0, {"broadleaf": 1.0}, "mediterranean", "street", k)
        assert trees.evergreen_name(tags["species"]) is not False
    # Un clima frío nunca saca palmeras de la tabla.
    picks = {trees.choose({}, k / 50, 60.0, PROFILES["boreal"]["planted"], "boreal", "park", k)[0] for k in range(50)}
    assert "palm" not in picks


def test_genus_mistakes_fixed():
    assert props.tagged_species({"species": "Carpinus betulus"}) == "broadleaf"
    assert props.tagged_species({"species": "Robinia pseudoacacia"}) == "broadleaf"
    assert props.tagged_species({"species": "Pinus pinea"}) == "conifer"
    assert props.tagged_species({"species": "Acacia caven"}) == "acacia"
    assert props.tagged_species({"species": "Populus nigra Italica"}) == "cypress"


def test_street_row_uniform_park_mixed():
    mix = PROFILES["mediterranean"]["planted"]
    row = ("street", 1234)
    chance = trees._hash(row, 7)
    row_trees = [trees.choose({}, chance, -33.4, mix, "mediterranean", "street", row) for _ in range(12)]
    assert len({(f, t.get("species")) for f, t in row_trees}) == 1
    sizes = [trees.size(row_trees[0][0], {}, 5, 10, row, seed)[0] for seed in range(12)]
    assert np.ptp(sizes) < 1.5
    park = {trees.choose({}, trees._hash(k, 7), -33.4, mix, "mediterranean", "park", k)[1].get("species") for k in range(60)}
    assert len(park) >= 5
    park_sizes = [trees.size("broadleaf", {}, 5, 10, None, k)[0] for k in range(60)]
    assert np.ptp(park_sizes) > 2.5


def test_loose_trees_along_a_street_share_a_row():
    roads = [_Road(1, [(0, 0), (100, 0)]), _Road(2, [(0, 50), (100, 50)])]
    pts = [(10, 4), (20, 4), (30, -4), (40, 4), (50, 46), (60, 25)]
    keys = trees.street_neighbours(pts, roads)
    assert keys[:4] == [("street", 1)] * 4
    assert keys[4] is None  # uno solo junto a la calle 2: árbol suelto
    assert keys[5] is None  # lejos de toda calle


def test_rows_spacing_regular():
    pts = np.array(trees.row_points(LineString([(0, 0), (73, 0)]), trees.ROW_SPACING["round"]))
    gaps = np.diff(pts[:, 0])
    assert np.allclose(gaps, gaps[0])


def test_season_by_hemisphere():
    july, january, october, april = dt.date(2026, 7, 15), dt.date(2026, 1, 15), dt.date(2026, 10, 20), dt.date(2026, 4, 25)
    f = trees.foliage
    # Hoja caduca en clima templado: julio es verano en el norte e invierno en el sur.
    assert f(True, july, 48.8, "temperate", 1) == "leaf"
    assert f(True, july, -37.8, "temperate", 1) == "bare"
    assert f(True, january, 48.8, "temperate", 1) == "bare"
    assert f(True, january, -37.8, "temperate", 1) == "leaf"
    assert f(True, october, 48.8, "temperate", 1) == "autumn"
    assert f(True, april, -37.8, "temperate", 1) == "autumn"
    assert f(True, april, 48.8, "temperate", 1) == "spring"
    # Perennes y trópico: siempre con hojas.
    assert f(False, january, 48.8, "temperate", 1) == "leaf"
    assert f(True, january, 5.0, "tropical_wet", 1) == "leaf"
    assert trees.season_name(july, -33.4) == "invierno" and trees.season_name(july, 40.0) == "verano"
    # Toda una hilera cambia junta.
    assert len({f(True, dt.date(2026, 10, 5), 48.8, "temperate", ("street", 9)) for _ in range(5)}) == 1


def test_deciduous_from_tags_species_and_climate():
    assert trees.deciduous("broadleaf", {"leaf_cycle": "evergreen", "genus": "Platanus"}, "temperate", 1) is False
    assert trees.deciduous("broadleaf", {"species": "Platanus x acerifolia"}, "temperate", 1) is True
    assert trees.deciduous("broadleaf", {"species": "Quercus ilex"}, "mediterranean", 1) is False
    assert trees.deciduous("broadleaf", {"species": "Quercus robur"}, "temperate", 1) is True
    assert trees.deciduous("palm", {}, "temperate", 1) is False
    assert trees.deciduous("conifer", {}, "temperate", 1) is False
    share = np.mean([trees.deciduous("broadleaf", {}, "temperate", k) for k in range(300)])
    assert share > 0.8
    assert not any(trees.deciduous("broadleaf", {}, "tropical_wet", k) for k in range(100))


def test_season_tones_and_bare_model():
    assert trees.season_tone("dark", "leaf", {}) == "dark"
    assert trees.season_tone("dark", "autumn", {"genus": "Acer"}) == "autumn_red"
    assert trees.season_tone("dark", "autumn", {"species": "Tilia cordata"}) == "autumn_yellow"
    model = props.tree_broadleaf(1)
    bare = trees.tinted(model, "bare")
    assert set(bare) == {"bark"} and bare["bark"] is model["bark"]
    autumn = trees.tinted(model, "autumn_red")
    assert "autumn_cards" in autumn and "cards" not in autumn
    assert trees.model_top(model) > trees.model_top(bare)
    png = trees.autumn_cards(__import__("mapgen.textures", fromlist=["leaf_cards"]).leaf_cards(64))
    from io import BytesIO

    from PIL import Image

    img = np.asarray(Image.open(BytesIO(png)).convert("RGBA")).astype(float)
    solid = img[..., 3] > 200
    assert img[..., 0][solid].mean() > img[..., 2][solid].mean() * 2  # dorado, no verde


def test_dates():
    assert trees.parse_date("2026-04-03") == dt.date(2026, 4, 3)
    assert trees.parse_date("2025-10") == dt.date(2025, 10, 15)
    assert trees.scene_date(None, 7).month == 7
    assert trees.scene_date(None, None) is None  # sin fecha pedida: con hojas, igual cada vez
    try:
        trees.scene_date("mañana")
    except ValueError:
        pass
    else:
        raise AssertionError("una fecha sin sentido debe fallar")


def test_young_trees_small_with_stake():
    day = dt.date(2026, 6, 1)
    assert trees.is_young("broadleaf", "tree", {"start_date": "2024"}, None, day)
    assert not trees.is_young("broadleaf", "tree", {"start_date": "1990"}, None, day)
    assert trees.is_young("broadleaf", "tree", {"height": "3"}, None, day)
    assert trees.is_young("broadleaf", "street", {}, ("street", 5), day, new_street=True)
    assert not trees.is_young("palm", "street", {}, ("street", 5), day, new_street=True)
    assert not trees.is_young("broadleaf", "wood", {"start_date": "2025"}, None, day)
    rows = [("street", k) for k in range(2000)]
    share = np.mean([trees.is_young("broadleaf", "street", {}, r, day) for r in rows])
    assert 0.03 < share < 0.15
    h, w, _ = trees.size("broadleaf", {}, 6, 12, None, 3, young=True)
    assert 2.5 <= h <= 4.2 and w < 0.7
    stake = trees.stake()["bark"].arrays()[0]
    assert 1.8 < stake[:, 2].max() < 2.0 and stake[:, 2].min() < 0
