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


def test_tower_parts_get_belfry_and_cap_by_style():
    tower = box(0, 0, 8, 8)
    neo = iconic.belfry("church", tower, 0.0, 44.0, "neoclassical", {"building:part": "yes"}, GREY)
    assert neo.counts.get("belfries") and neo.counts.get("tower_domes") and not neo.trim.empty
    pos, *_ = neo.solid.arrays()
    assert pos[:, 2].max() > 44.0  # el remate sobresale del techo plano de la parte
    gothic = iconic.belfry("church", tower, 0.0, 44.0, "gothic", {"building:part": "yes"}, GREY)
    assert gothic.counts.get("spires")
    roofed = iconic.belfry("church", tower, 0.0, 44.0, "gothic", {"building:part": "yes", "roof:shape": "pyramidal"}, GREY)
    assert roofed.counts.get("belfries") and not roofed.counts.get("spires")  # el techo de OSM manda
    minaret = iconic.belfry("mosque", box(0, 0, 3, 3), 0.0, 50.0, None, {}, GREY)
    assert minaret.counts.get("minaret_balconies")
    assert not iconic.belfry("church", box(0, 0, 1, 1), 0.0, 30.0, None, {}, GREY).counts  # muy angosta: nada


def test_covered_market_gets_roof_lantern():
    assert iconic.kind({"amenity": "marketplace", "building": "retail"}, "mall", 9, 6000, "cl") == "market"
    assert iconic.kind({"amenity": "marketplace"}, None, 0, 6000, "cl") is None  # feria al aire libre: sin edificio
    assert iconic.kind({"building": "market"}, None, 9, 200, "fr") is None  # puesto chico
    p = iconic.decorate("market", box(0, 0, 80, 50), 0.0, 9.0, 14.0, {"building": "retail"}, GREY)
    assert p.counts.get("roof_lanterns") and not p.glass.empty and p.roof_shape == "hipped"
    pos, *_ = p.solid.arrays()
    assert pos[:, 2].max() > 14.0


def test_big_statue_stands_on_its_building():
    tags = {"historic": "memorial", "memorial": "statue", "height": "14", "material": "iron", "name": "Virgen de la Inmaculada Concepción"}
    assert extras.big_statue(tags) and not extras.big_statue({"memorial": "statue", "height": "2.5"})
    assert extras.statue_colour(tags) != extras.BRONZE  # fierro pintado: clara
    assert extras.statue_colour({"material": "bronze"}) == extras.BRONZE
    parts = extras.statue_on_roof(tags, 7)
    pos, *_ = parts["stone"].arrays()
    assert 13.0 <= pos[:, 2].max() <= 15.0 and parts["bronze"].empty
    free = extras.monument_parts({"historic": "memorial", "memorial": "statue", "height": "8"}, 3)
    pos, *_ = free["bronze"].arrays()
    assert pos[:, 2].max() >= 8.0  # suelta en una plaza: túnica larga sobre su pedestal


def test_steep_roof_faces_become_facade():
    from shapely.geometry import box as rect

    from mapgen import layers
    from mapgen.gltf import MeshBuilder

    poly = rect(0, 0, 20, 20)
    tags = {"roof:shape": "skillion", "roof:height": "60", "roof:direction": "0"}
    rise, profile = layers.roof_profile(poly, "skillion", tags, 120.0, 30.0)
    roof, wall = MeshBuilder(), MeshBuilder()
    faces = layers.roof_faces(poly, "skillion")
    walled = layers.add_shaped_roof(roof, poly, profile, 60.0, lambda v: v / 6.0, GREY, 4.0, faces, steep=(wall, GREY, 3.4, 3.2))
    assert walled and not wall.empty and roof.empty
    roof2, wall2 = MeshBuilder(), MeshBuilder()
    gentle = {"roof:shape": "skillion", "roof:height": "3"}
    rise, profile = layers.roof_profile(poly, "skillion", gentle, 12.0, 30.0)
    layers.add_shaped_roof(roof2, poly, profile, 9.0, lambda v: v / 6.0, GREY, 4.0, layers.roof_faces(poly, "skillion"), steep=(wall2, GREY, 3.4, 3.2))
    assert wall2.empty and not roof2.empty


def test_tall_gable_carries_facade_uv():
    from shapely.geometry import box as rect

    from mapgen import layers
    from mapgen.gltf import MeshBuilder

    poly = rect(0, 0, 20, 20)
    rise, profile = layers.roof_profile(poly, "skillion", {"roof:shape": "skillion", "roof:height": "40"}, 100.0, 30.0)
    wall = MeshBuilder()
    layers.add_roof_gables(wall, poly, profile, 60.0, GREY, 4.0, layers.roof_faces(poly, "skillion"), facade=(3.4, 3.2))
    _, _, uv, _, _ = wall.arrays()
    assert len(uv) and np.ptp(uv[:, 1]) > 1.0  # recorre varios pisos de la textura, no un punto liso


def test_stadium_ring_has_raked_stands_and_floodlights():
    assert iconic.kind({"building": "stadium"}, "stadium", 0, 20000, "cl") == "stadium"
    assert iconic.kind({"building": "grandstand"}, None, 6, 900, "gb") == "stadium"
    assert iconic.kind({"building": "roof"}, "stadium", 6, 900, "gb") is None  # una marquesina no es gradería
    ring = box(-110, -90, 110, 90).difference(box(-60, -40, 60, 40))
    h = iconic.stand_height(ring)
    assert 6.0 <= h <= 45.0
    p = iconic.stadium(ring, 0.0, h, {"building": "stadium"})
    assert p.counts.get("stands") and p.counts.get("floodlight_towers") == 8 and p.roof_shape == "flat"  # graderías grandes, sin capacidad: 8
    pos, *_ = p.solid.arrays()
    inner = (np.abs(pos[:, 0]) < 62) & (np.abs(pos[:, 1]) < 42)
    outer = (np.abs(pos[:, 0]) > 100) | (np.abs(pos[:, 1]) > 80)
    assert pos[inner, 2].mean() < pos[outer & (pos[:, 2] < h + 1)].mean()  # la gradería sube hacia afuera
    assert p.metal.arrays()[0][:, 2].max() > h + 15  # torres sobre la tribuna


def test_grandstand_rises_away_from_pitch():
    stand = box(0, 0, 100, 20)
    p = iconic.stadium(stand, 0.0, 10.0, {"building": "grandstand"}, pitch_edge=box(0, -70, 100, -2).exterior)
    assert p.counts.get("stands") and not p.counts.get("floodlight_towers")
    pos, *_ = p.solid.arrays()
    near, far = pos[pos[:, 1] < 4, 2], pos[pos[:, 1] > 16, 2]
    assert near.mean() < far.mean()


def test_round_church_gets_tower_on_street_side():
    from shapely.geometry import Point

    circle = Point(0, 0).buffer(30)
    p = iconic.church(circle, 0.0, 18.0, 22.0, None, {"building": "church"}, np.array([0.8, 0.8, 0.8]), False, road_point=(80.0, 0.0),
                      total_height=60.0)  # fmt: skip
    assert p.counts.get("odd_plan") == 1 and len(p.towers) == 1
    x, y = p.towers[0][0].centroid.coords[0]
    assert x > 20.0 and abs(y) < 2.0  # en el borde del lado de la calle, no en un eje cualquiera
    assert iconic.church(circle, 0.0, 18.0, 22.0, None, {}, np.ones(3), False, road_point=(80.0, 0.0), towers_in_osm=True).towers == []


def test_onion_roof_is_revolved_and_bulges():
    from shapely.geometry import Point

    from mapgen.gltf import MeshBuilder

    m = MeshBuilder()
    iconic.revolved_roof(m, Point(5, 5).buffer(4), 20.0, 9.0, "onion", np.ones(3))
    pos = m.arrays()[0]
    assert np.hypot(pos[:, 0] - 5, pos[:, 1] - 5).max() > 4.2  # el bulbo es más ancho que su base
    assert abs(pos[:, 2].min() - 20.0) < 0.1 and pos[:, 2].max() > 29.0
    assert iconic.roundness(Point(0, 0).buffer(10)) > 0.98 and iconic.roundness(box(0, 0, 20, 10)) < 0.75


def test_recessed_tower():
    tags = {"mapgen:form": "recessed_tower"}
    poly = box(-18, -15, 18, 15)
    pieces = iconic.recessed_tower(poly, 7, 8, 53, tags)
    assert pieces.counts["recessed_terraces"] == 12
    assert pieces.solid.triangle_count + pieces.glass.triangle_count < 3000
    for mesh in (pieces.solid, pieces.glass):
        xyz, normals, _, _, indices = mesh.arrays()
        assert np.isfinite(xyz).all()
        assert xyz[:, 2].min() >= 7 and xyz[:, 2].max() == 53
        assert indices.max() < len(xyz)
        assert np.allclose(np.linalg.norm(normals, axis=1), 1)
    assert iconic.recessed_tower(poly, 7, 8, 53, {}) is None
    assert iconic.recessed_tower(box(0, 0, 7, 7), 7, 8, 53, tags) is None
    assert iconic.recessed_tower(poly.difference(box(0, 0, 18, 15)), 7, 8, 53, tags) is None


def test_concrete_volume_has_visible_soffit():
    poly = box(0, 0, 8, 5)
    solid = iconic.concrete_volume(poly, 29, 45).solid
    xyz, normals, _, _, indices = solid.arrays()
    assert solid.triangle_count == 12
    assert np.all(xyz[normals[:, 2] < 0, 2] == 29)
    a, b, c = xyz[indices.reshape(-1, 3)].transpose(1, 0, 2)
    assert np.all((np.cross(b-a, c-a) * normals[indices[::3]]).sum(axis=1) > 0)


def test_occluder_leaves_terraces_open():
    rec = dict(poly=box(-18, -15, 18, 15), top=45, height=45, occluder_inset=10.56)
    xyz = extras.occluders([rec]).arrays()[0]
    assert np.max(abs(xyz[:, 0])) < 8
    assert np.max(abs(xyz[:, 1])) < 5
