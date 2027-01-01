import numpy as np
import pytest
from shapely.geometry import box

from mapgen import architecture, facade_types, facades, iconic


@pytest.mark.parametrize("country", ["cl", "jp", "us"])
def test_grocery_not_a_mall(country):
    tags = {"building": "retail", "shop": "supermarket"}
    poly = box(0, 0, 84, 74)
    kind = iconic.kind(tags, "mall", 8, poly.area, country)
    assert kind == "supermarket"
    pieces = iconic.decorate(kind, poly, 0, 8, 8, tags, np.ones(3))
    assert set(pieces.counts) == {"entrances"}
    assert iconic.kind(tags, "mall", 3, poly.area, country) is None
    assert iconic.kind({"building": "mall"}, None, 8, poly.area, country) == "mall"


def test_topology_before_height():
    tags = {"building": "apartments", "balcony": "yes"}
    poly = box(0, 0, 30, 30)
    assert architecture.classify(tags, poly).kind == "residential_balconies"
    for cut in [box(10, 10, 20, 20), box(10, 10, 40, 40)]:
        assert architecture.classify(tags, poly - cut).kind == "residential_complex"
    assert iconic.kind(tags, None, 120, 900, "cl") is None
    assert architecture.classify({**tags, "building:part": "yes"}, poly).kind == "part"
    assert architecture.classify({"building": "office"}, poly).preserve is False


def test_balcony_evidence():
    tags = {"building": "apartments", "balcony": "yes"}
    variant = facade_types.pick_variant("residential", tags, 24, 8, 83)
    assert variant == facades.BALCONY_VARIANT
    tags["balcony"] = "no"
    assert facade_types.balcony_kind("residential", variant, tags, 8, 83) is None
    tags["mapgen:balconies"] = "continuous"
    assert facade_types.balcony_kind("residential", variant, tags, 8, 83) == "corrido"


def test_no_solid_occlusion_across_pitch_or_courtyard():
    from mapgen.extras import occluders

    poly = box(0, 0, 120, 120)
    data = {"top": 20, "height": 20, "poly": poly}
    assert not occluders([data]).empty
    assert occluders([{**data, "iconic": "stadium"}]).empty
    assert occluders([{**data, "poly": poly - box(30, 30, 90, 90)}]).empty


@pytest.mark.parametrize(
    "kind,detail",
    [
        ("school", "school_entrance"),
        ("hospital", "covered_dropoff"),
        ("fuel", "fuel_pumps"),
    ],
)
def test_civic_access(kind, detail):
    tags = {"building": "roof" if kind == "fuel" else kind, "amenity": kind}
    poly = box(-14, -10, 14, 10)
    assert architecture.classify(tags, poly).kind == kind
    assert iconic.civic(kind, poly, 0, 6, (0, -25), lambda *_: True).counts[detail] == (
        4 if kind == "fuel" else 1
    )
    if kind != "fuel":
        assert not iconic.civic(kind, poly, 0, 6, (0, -25), lambda *_: False).counts
    else:
        assert (
            architecture.classify({"building": "retail", "amenity": "fuel"}).kind
            != "fuel"
        )


def test_church_nave_windows():
    p = iconic.decorate(
        "church",
        box(-7, -14, 7, 14),
        0,
        10,
        14,
        {"building": "church"},
        np.ones(3),
        family="gothic",
    )
    assert p.counts["nave_windows"] == 10 and p.counts["portals"] == 1


def test_civic_variants_and_chapel():
    from mapgen import civic

    poly = box(-7, -14, 7, 14)
    for kind, name in (("school", "classroom_bays"), ("hospital", "ward_bays")):
        options = [civic.bays(kind, poly, 0, 10, 3, None, i) for i in (1, 2)]
        assert options[0].counts[name] != options[1].counts[name]
        assert not civic.bays(kind, poly, 0, 10, 3, lambda a, b: True, 1).counts
    for tags in ({"building": "chapel"}, {"building": "church", "tower": "no"}):
        pieces = iconic.church(poly, 0, 10, 14, "gothic", tags, np.ones(3), False)
        assert not pieces.towers and pieces.counts["buttresses"] == 8


def test_church_uses_mapped_style():
    poly = box(-7, -14, 7, 14)
    tags = {"building": "church", "architectural_style": "modern", "tower": "no"}
    pieces = iconic.church(poly, 0, 10, 10, iconic.style_family(tags), tags, np.ones(3), False)
    assert not pieces.towers and pieces.counts["glazed_portals"] == 1
    assert not iconic.church(poly, 0, 10, 10, None, {"building": "church"}, np.ones(3), False).towers
