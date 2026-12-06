"""Edificios icónicos: clasificación por etiquetas y país, y las piezas que reciben."""

import numpy as np
from shapely.geometry import box

from mapgen import extras, iconic

GREY = np.array([0.8, 0.78, 0.74])


def test_kind_by_tags_and_country():
    assert iconic.kind({"building": "church"}, "worship", 20, 600, "cl") == "church"
    assert iconic.kind({"building": "church"}, "worship", 20, 600, "ru") == "orthodox"
    assert iconic.kind({"amenity": "place_of_worship", "religion": "christian", "denomination": "russian_orthodox"}, None, 20, 600, "fr") == "orthodox"
    assert iconic.kind({"building": "mosque"}, "worship", 20, 600, "eg") == "mosque"
    assert iconic.kind({"building": "synagogue"}, "worship", 15, 300, "us") == "synagogue"
    assert iconic.kind({"building": "temple"}, "worship", 12, 300, "jp") == "east_asian"
    assert iconic.kind({"building": "pagoda", "religion": "buddhist"}, "worship", 30, 100, "jp") == "pagoda"
    assert iconic.kind({"building": "temple"}, "worship", 12, 300, "in") == "hindu"
    assert iconic.kind({"building": "yes"}, None, 150, 900, "us") == "skyscraper"
    assert iconic.kind({"building": "yes"}, None, 60, 900, "us") is None
    assert iconic.kind({"building": "retail", "shop": "mall"}, "mall", 14, 8000, "cl") == "mall"
    assert iconic.kind({"building": "retail", "shop": "mall"}, "mall", 4, 8000, "jp") is None  # un pedazo bajo no es el mall
    assert iconic.kind({"building": "retail", "shop": "mall"}, "mall", 14, 400, "cl") is None
    assert iconic.kind({"historic": "monument", "name": "Arc de Triomphe"}, None, 50, 1000, "fr") == "arch"


def test_style_family():
    assert iconic.style_family({"building:architecture": "gothic_revival"}) == "gothic"
    assert iconic.style_family({}, ["Art Deco"]) == "art_deco"
    assert iconic.style_family({"building": "office"}, (), 1972) == "modern"
    assert iconic.style_family({"building": "church"}, (), 1972) is None  # una iglesia moderna no pierde la torre
    assert iconic.roof_tint({"roof:material": "copper"}) is not None


def test_church_has_tower_portal_and_cross():
    p = iconic.church(box(0, 0, 40, 18), 0.0, 14.0, 22.0, "gothic", {"building": "church"}, GREY, False, (-10.0, 9.0), None)
    assert len(p.towers) == 1 and p.roof_shape == "gabled"
    poly, z0, z1 = p.towers[0]
    assert z1 > 22.0 and poly.area < 0.2 * 40 * 18  # la torre sobresale y es angosta
    assert p.counts.get("portals") and not p.solid.empty


def test_cathedral_twin_towers_are_slim():
    p = iconic.church(box(0, 0, 70, 30), 0.0, 18.0, 28.0, "neoclassical", {"building": "cathedral"}, GREY, False, (-10.0, 15.0), None)
    assert len(p.towers) == 2
    for poly, _, _ in p.towers:
        assert poly.area <= 9.0 * 9.0 + 1e-6


def test_mosque_minarets_scale_with_area():
    small = iconic.mosque(box(0, 0, 20, 20), 0.0, 8.0, 10.0, None, {"building": "mosque"}, GREY, "eg", 1)
    big = iconic.mosque(box(0, 0, 70, 70), 0.0, 12.0, 15.0, None, {"building": "mosque"}, GREY, "tr", 1)
    assert 1 <= small.counts.get("minarets", 0) < big.counts.get("minarets", 0) <= 4
    assert big.counts.get("domes")


def test_skyscraper_setbacks_and_crown():
    tiers = iconic.setbacks(box(0, 0, 40, 40), 200.0, "art_deco", 7)
    assert len(tiers) >= 2
    assert all(a.area > b.area for (a, _, _), (b, _, _) in zip(tiers, tiers[1:]))
    assert tiers[0][1] == 0.0 and tiers[-1][2] == 200.0
    crown = iconic.skyscraper_crown(box(0, 0, 40, 40), 0.0, 200.0, 7, None, 260.0, True)
    assert crown.counts.get("spires")  # Wikidata dice 60 m más alto que el techo: aguja


def test_mall_rooftop_parking_replaces_skylights():
    tags = {"building": "retail", "shop": "mall", "parking": "rooftop"}
    p = iconic.decorate("mall", box(0, 0, 90, 60), 0.0, 12.0, 12.0, tags, GREY, family=None, country="cl", seed=3,
                        road_point=(45.0, -10.0), total_height=None, night=False)
    assert p.counts.get("roof_parking") and p.counts.get("entrances") and not p.counts.get("skylights")
    plain = iconic.decorate("mall", box(0, 0, 90, 60), 0.0, 12.0, 12.0, {"shop": "mall"}, GREY, family=None, country="cl", seed=3,
                            road_point=(45.0, -10.0), total_height=None, night=False)
    assert plain.counts.get("skylights") and not plain.counts.get("roof_parking")


def test_arch_is_a_gateway():
    p = iconic.arch(box(0, 0, 45, 22), 0.0, 50.0, GREY)
    pos, *_ = p.solid.arrays()
    assert pos[:, 2].max() >= 49.0 and not p.solid.empty


def test_monuments_parts():
    horse = extras.monument_parts({"historic": "memorial", "memorial": "statue", "statue": "equestrian", "name": "X"}, 5)
    assert not horse["bronze"].empty and not horse["lights"].empty and horse["reach"] > 3
    assert extras.is_equestrian({"memorial": "statue", "name": "Estatua ecuestre de San Martín"})
    assert not extras.is_equestrian({"memorial": "statue", "name": "Prat"})
    obelisk = extras.monument_parts({"historic": "monument", "height": "20"}, 9)
    pos, *_ = obelisk["stone"].arrays()
    assert abs(pos[:, 2].max() - 20.0) < 1e-6
    assert extras.monument_parts({"historic": "memorial", "memorial": "plaque"}, 1)["stone"].empty


def test_tower_drawn_in_osm_is_not_repeated():
    body = box(0, 0, 40, 30)
    minaret = (box(41, 0, 44, 3), 51.0)
    assert iconic.tall_parts_near(body, 12.0, [minaret])
    assert not iconic.tall_parts_near(body, 12.0, [(box(41, 0, 44, 3), 14.0)])  # una parte baja no es torre
    p = iconic.mosque(body, 0.0, 12.0, 12.0, None, {"building": "mosque"}, GREY, "eg", 1, towers_in_osm=True)
    assert not p.counts.get("minarets") and p.counts.get("domes")
