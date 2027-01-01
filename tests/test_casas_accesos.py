from types import SimpleNamespace
from dataclasses import replace

import numpy as np
import pytest
from shapely.geometry import Point, box

from mapgen.casas_accesos import detail
from mapgen.casas_registro import Register, decisions
from mapgen.gltf import MeshBuilder


def solid():
    triangles = np.array([[[0, 0, 0], [7, 0, 0], [7, 0, 6]],
                          [[0, 0, 0], [7, 0, 6], [0, 0, 6]],
                          [[0, 0, 6], [7, 0, 6], [7, 4, 9]]], float)
    return SimpleNamespace(identifier="b", triangles=triangles, height=9, footprint=box(0, 0, 7, 8),
                           wall=np.array([True, True, False]), roof=np.array([False, False, True]))


def test_unit_rules():
    volume = solid()
    f = SimpleNamespace(tags={"building": "detached"}, geom=volume.footprint)
    base = Register("registry", "id", "mixed", ("adr",), (Point(3, 3),), ("b",), units=1)

    def accept(**kwargs):
        return decisions([dict(status="matched", source_id="b", osm_id=1)], {"b": volume},
                         {"b": replace(base, **kwargs)}, {1: f})["b"]["accepted"]

    assert not accept()
    assert accept(residential_primary=True)
    assert not accept(residential_primary=True, units=3)
    assert not accept(use="residential", parts=("one", "two"))
    assert not accept(use="residential", units=None)
    assert accept(use="residential", units=None, address_link=True)
    f.tags["building"] = "apartments"
    assert not accept(use="residential", units=None, address_link=True)
    assert not accept(residential_primary=True)


@pytest.mark.parametrize(("xy", "blind", "n"), [
    ([3, .3], False, 1), ([3, .3], True, 0), ([3, 2], False, 0),
    ([0, 0], False, 0), ([3, 8], False, 0)])
def test_supported_entrance(xy, blind, n):
    mesh = MeshBuilder()
    evidence = dict(entrance_xy_m={"A": xy, "B": xy}, storeys=3)
    module, report = detail(solid(), 0, mesh, {}, (4, 3.4), evidence, lambda a, b: blind)
    assert module == (4, 3)
    assert report["entrances_modelled"] == n
    assert mesh.triangle_count == 8*n
    assert not report["windows_measured"]


def test_no_estimate_over_explicit_measurement():
    tags = {"building:levels": "2", "roof:levels": "1"}
    evidence = {"classification": "house"}
    module, report = detail(solid(), 0, None, tags, (4, 3.2), evidence, None)
    assert module == (4, 3) and report["storey_source"] == "OSM"
    tags["mapgen:floor_height"] = "3.2"
    assert detail(solid(), 0, None, tags, (4, 3.2), evidence, None)[0] == (4, 3.2)


def test_address_on_perimeter_requires_unique_membership():
    import xml.etree.ElementTree as ET
    from mapgen.geo import Projection
    from examples.casas_registro import adv
    tree = ET.fromstring("""<doc xmlns:gml="http://www.opengis.net/gml">
      <Building gml:id="src">
       <externalReference><externalObject><name>007</name></externalObject></externalReference>
       <function>31001_1000</function><ThoroughfareName>Example 12</ThoroughfareName>
      </Building></doc>""")
    data = dict(elements=[dict(type="way", id=42, nodes=[1, 2, 3], tags=dict(building="house")),
                          dict(type="node", id=2, lon=0, lat=0, tags={"addr:street": "Example", "addr:housenumber": "12"})])
    f = SimpleNamespace(osm_id=42, tags={"building": "house"}, geom=box(0, -1, 1, 1))
    objects = [dict(status="matched", source_id="src", osm_id=42)]

    def read():
        return next(adv(tree, data, Projection(0, 0), {42: f}, objects))[1]

    assert read().address_link and not read().entrances and read().units is None
    data["elements"].append(dict(type="way", id=26, nodes=[1, 2, 4], tags=dict(building="house")))
    assert not read().address_link
