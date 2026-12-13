"""Huellas sintéticas, sin nombres ni coordenadas geográficas."""

from shapely.geometry import LineString, box

from mapgen import iconic, layers, rails, typology
from mapgen.osm import Feature


def building(poly, kind="yes", **tags):
    return Feature("building", poly, {"building": kind, **tags})


def test_sectors_and_outer_apron_are_not_additional_buildings():
    field = Feature("ground", box(-30, -45, 30, 45), {"leisure": "pitch"})
    ring = box(-60, -75, 60, 75).difference(box(-35, -50, 35, 50))
    bowl = building(ring, "stadium", **{"floodlights:count": "4"})
    stand = building(box(-60, -40, -35, 40), "grandstand", covered="yes")
    apron = building(box(-70, -85, 70, 85).difference(box(-60, -75, 60, 75)))
    office = building(box(42, -25, 59, 35), "office")
    features = [field, stand, bowl, apron, office]
    result, details = typology.stadiums(features)
    assert len(result) == 3 and office in result
    stadium = result[1]
    detail = details[id(stadium)]
    assert detail.canopy.equals(stand.geom) and detail.apron.equals(apron.geom)
    pieces = iconic.stadium(stadium.geom, 0, 16, stadium.tags, details=detail)
    assert pieces.counts["stands"] == pieces.counts["stand_roofs"] == pieces.counts["aprons"] == 1
    assert pieces.counts["floodlight_towers"] == 4 and pieces.counts["stepped_rows"] == 1
    assert typology.stadiums(features[1:]) == (features[1:], {})


def test_adjacent_stands_require_closed_ring_and_pitch():
    field = Feature("ground", box(1, 1, 60, 90), {"leisure": "pitch"})
    sectors = [building(shape, "stadium", **{"roof:material": "metal"}) for shape in
               (box(-10, -10, 80, 0), box(-10, 0, 0, 100), box(70, 0, 80, 100), box(-10, 100, 80, 110))]
    assert not typology.stadiums([field, *sectors[:-1]])[1]
    part = Feature("building_part", sectors[1].geom, {"building:part": "yes", "height": "22"})
    result, details = typology.stadiums([field, *sectors, part])
    ring, = layers.filter_building_parts(result)
    assert ring.tags["height"] == "22.0" and details[id(ring)].canopy.equals(ring.geom)


def test_hall_needs_use_or_industrial_site_and_low_regular_plan():
    shape = box(0, 0, 42, 76)
    hall = building(shape)
    parcel = Feature("landuse", shape.buffer(3), {"landuse": "industrial"})
    assert typology.classify([hall], [])[0] == [hall]
    result, _ = typology.classify([hall], [parcel])
    assert result[0].tags["building"] == "warehouse" and result[0].tags["roof:shape"] == "gabled"
    assert "roof:shape" not in hall.tags
    for tags in ({"building": "industrial", "height": "30"}, {"building": "yes", "amenity": "school"}):
        assert not typology.industrial_hall(tags, shape, True)
    explicit = building(shape, "warehouse", **{"roof:shape": "flat"})
    assert typology.classify([explicit], [])[0] == [explicit]


def test_repeated_low_blocks_preserve_floor_count():
    a, b, c = [building(box(x, 0, x + 38, 10), "apartments", **{"building:levels": n})
               for x, n in [(0, "3"), (55, "4"), (110, "9")]]
    assert typology.classify([a, b, c], [])[1] == {id(a), id(b)}
    assert not typology.classify([a, c], [])[1]


def test_pair_needs_common_wall_and_residential_evidence():
    a = building(box(0, 0, 6, 12), "house", **{"roof:shape": "flat"})
    b = building(box(6, 0, 12, 12))
    c = building(box(12, 12, 18, 24))
    pair, _ = typology.classify([a, b, c], [])
    assert pair[0].tags["roof:shape"] == "flat" and pair[1].tags["building"] == "semidetached_house"
    assert pair[2] == c
    row = [a, b, building(box(12, 0, 18, 12), "house")]
    assert typology.classify(row, [])[0] == row


def test_large_store_needs_parking_and_retail_landuse():
    store = building(box(0, 0, 90, 90), "commercial")
    lot = Feature("ground", box(100, 0, 150, 80), {"amenity": "parking"})
    zone = Feature("landuse", box(-5, -5, 160, 95), {"landuse": "retail"})
    for context in ([lot], [zone]):
        assert typology.classify([store], context)[0] == [store]
    assert typology.classify([store], [lot, zone])[0][0].tags["building"] == "retail"


def test_station_canopy_respects_explicit_absence_and_surface():
    track = rails.Track(LineString([(0, 0), (0, 80)]), "subway", 1.435, True, 1)
    tags = {"railway": "platform"}
    assert rails.elevated_platform(track, tags)
    assert not rails.elevated_platform(track, dict(tags, covered="no"))
    assert not rails.elevated_platform(track, dict(tags, location="surface"))
    track.bridge = False
    assert not rails.elevated_platform(track, tags)


def test_open_stadium_outline_keeps_pitch_clear_but_not_indoor_arena():
    pitch = Feature("ground", box(-30, -45, 30, 45), {"leisure": "pitch"})
    shell = building(box(-60, -75, 60, 75), "stadium")
    result, _ = typology.stadiums([pitch, shell])
    assert result[1].geom.interiors and result[1].geom.disjoint(pitch.geom)
    pitch.tags["indoor"] = "yes"
    assert not typology.stadiums([pitch, shell])[1]


def test_covered_forecourt_and_school_preserve_explicit_tags():
    pump = building(box(0, 0, 20, 10), amenity="fuel", covered="yes")
    shop = building(pump.geom, amenity="fuel", covered="yes", shop="convenience")
    school = building(box(40, 0, 80, 20), amenity="school", height="9")
    items, _ = typology.classify([pump, shop, school], [])
    assert items[0].tags["building"] == "roof" and items[1] == shop
    assert items[2].tags["building"] == "school" and items[2].tags["height"] == "9"


def test_strip_center_and_large_retail_facade():
    zone = Feature("landuse", box(-5, -5, 160, 95), {"landuse": "retail"})
    lot = Feature("ground", box(0, 15, 100, 40), {"amenity": "parking"})
    strip = building(box(0, 0, 75, 12), "commercial")
    assert typology.classify([strip], [lot, zone])[0][0].tags["building"] == "retail"
    assert iconic.mall(box(0, 0, 100, 90), 0, 11, None, 7).counts["mall_fronts"] == 4
    assert "mall_fronts" not in iconic.mall(strip.geom, 0, 7, None, 7).counts


def test_modern_tower_uses_total_height_including_cross():
    p = iconic.church(box(0, 0, 70, 50), 4, 13, 16, "modern", {}, iconic.CONCRETE, False, total_height=65)
    assert p.metal.arrays()[0][:, 2].max() == 69
