import pytest
import shapely
from shapely.geometry import Point, box

from mapgen.casas_portales import Entrance, link, sightline
from mapgen.photos import Photo


def row():
    entries = [Entrance(str(i), "street", i*2+1, "", Point(i*10, 1)) for i in range(3)]
    lots = {str(i): box(i*10-5, 0, i*10+5, 20) for i in range(3)}
    houses = [box(i*10-4, 3, i*10+4, 15) for i in range(3)]
    return entries, lots, houses


def test_triplet():
    entries, lots, houses = row()
    links = link(entries[::-1], lots, houses)
    assert links["1"].sequence == ("0", "1", "2")
    assert not links["0"].sequence
    assert links["1"].anchor == Point(10, 3)
    cam = Photo("test", "camera", 10, -10, 359, 360, "")
    cams = shapely.STRtree([Point(cam.x, cam.y)]), [cam]

    def seen():
        return sightline(links["1"], links, houses, shapely.STRtree(houses), cams)

    assert seen()["offset_deg"] == 1
    assert seen()["verified"] is False
    houses.append(box(4, -5, 6, -2))  # tapa sólo el vecino
    assert seen() is None


def test_boundary_and_ambiguity():
    entries, lots, houses = row()
    entries.append(Entrance("b", "street", 6, "", Point(5, 1)))
    houses[1] = box(12, 1, 14, 15)
    houses.append(box(7, 1, 8, 15))
    links = link(entries, lots, houses)
    assert links["b"].parcel is None
    assert links["1"].building is None
    with pytest.raises(ValueError):
        link(entries + entries, lots, houses)


def test_parcel_beats_nearer_neighbor():
    entries, lots, houses = row()
    houses[1] = box(6, 11, 14, 15)
    links = link(entries, lots, houses)
    assert links["1"].nearest != "1"
    assert links["1"].building == 1
    assert not links["1"].sequence


def test_reversed_and_other_street():
    entries, lots, houses = row()
    for street, number in (("other", 3), ("street", 7), ("street", 2)):
        entries[1] = Entrance("1", street, number, "", Point(10, 1))
        assert not link(entries, lots, houses)["1"].sequence
