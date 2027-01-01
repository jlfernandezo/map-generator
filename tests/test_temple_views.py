from pathlib import Path
import json

import numpy as np
import pytest
from PIL import Image

from mapgen import osm, temple_access, temples, temple_views
from mapgen.geo import Projection

ROOT = Path(__file__).parents[1] / "examples" / "temples"


def read(path):
    return json.loads(path.read_text())


@pytest.mark.parametrize("site", ["lyon", "maurice", "lyon2"])
def test_georeferenced_site(site):
    folder = ROOT / "views" / site
    data = read(folder / "extract.json")
    proj = Projection(*data["center"])
    catalog = read(folder / "sources.json")
    groups = list(temple_views.groups(data, catalog))
    expected = next(row for row in read(folder / "report.json") if row["result"] == "partial")
    f, wall, rows = next((f, w, r) for f, w, r in groups if [it["id"] for it, _ in r] == expected["views"])
    tags = read(folder / "rules.json")["tags"]["way/" + str(f.osm_id)]
    views = temple_access.bind_views(tags, proj, [wall])
    assert len(views) == len(expected["accepted"])
    assert not temple_access.bind_views(tags, Projection(0, 0), [wall])
    assert len(rows) >= 3
    pytest.importorskip("cv2")
    parts = temple_views.openings(np.asarray(Image.open(folder / (expected["stem"] + "-control.png"))))
    assert list(map(list, parts)) == expected["control"]
    assert all(sum(temple_views.match(p, q) for q in parts) == 1 for p in expected["accepted"])


def test_blocked_or_unlicensed():
    folder = ROOT / "views" / "lyon"
    data = read(folder / "extract.json")
    catalog = read(folder / "sources.json")
    blocker = dict(
        type="way",
        id=5,
        tags={"building": "yes"},
        geometry=[{"lat": lat, "lon": lon} for lat, lon in [(45, 4), (46, 4), (46, 5), (45, 5), (45, 4)]],
    )
    data["elements"].append(blocker)
    assert not list(temple_views.groups(data, catalog))
    for item in catalog["features"]:
        item["properties"]["license"] = "unknown"
    assert not list(temple_views.cameras(catalog, Projection(*data["center"])))


def test_consensus_requires_support():
    part = (0.1, 2, 1, 2, 0.5)
    assert not temple_views.consensus([[part], [], []])
    assert not temple_views.consensus([[part, part], [part]])
    assert temple_views.consensus([[part], [part], []]) == [list(part)]


def test_unblinded_explicit_node_binding():
    mapped = read(ROOT / "access" / "mapped.json")
    found = []
    for sample in read(ROOT / "access" / "samples.json"):
        way = sample["elements"][0]
        key = str(way["id"])
        if key not in mapped:
            continue
        way["nodes"] = mapped[key]["nodes"]
        sample["elements"].extend(mapped[key]["entries"])
        proj = Projection(*sample["center"])
        poly = osm.parse_osm(sample, proj)[0].geom.simplify(0.15)
        tags = temple_access.node_rules(sample)["way/" + key]
        doors = temple_access.bind_nodes(tags, proj, temples.faces(poly, None, None), [])
        assert all(a.report()["source"] == "osm_entrance" for a in doors)
        found.extend(a.way for a in doors)
        sample["elements"].append(dict(way, id=999))
        assert not temple_access.node_rules(sample)
    assert len(found) == 28
    assert not set(found) & {3459089812, 12524600767}


def test_unique_ground_part_required_for_skipped_outline():
    from shapely import box

    proj = Projection(32, 21)
    node = [7, *proj.to_geo(5, 0)]
    owner = osm.Feature("building", box(0, 0, 10, 10), {"mapgen:temple_nodes": json.dumps([node])}, 90)
    piece = box(2, 0, 8, 2)
    rec = {"feat": osm.Feature("building_part", piece, {}, 91), "poly": piece, "min_height": 0}
    assert temple_access.part_nodes([owner], [rec], proj)[0][0].way == 7
    assert not temple_access.part_nodes([owner], [rec, rec], proj)
    assert not temple_access.part_nodes([owner], [dict(rec, min_height=2)], proj)
    assert not temple_access.part_nodes([owner], [rec, {"feat": owner, "min_height": 0}], proj)


def test_unsimplified_small_ground_part_keeps_entrance():
    data = read(ROOT / "access" / "parts.json")
    proj = Projection(*data["center"])
    tags = temple_access.node_rules(data)
    features = osm.parse_osm(data, proj)
    records = []
    for f in features:
        f.tags.update(tags.get("way/" + str(f.osm_id), {}))
        if f.kind == "building_part":
            records.append(
                {"feat": f, "poly": f.geom if f.geom.area < 4 else f.geom.simplify(0.15), "min_height": 0}
            )
    assigned = temple_access.part_nodes(features, records, proj)
    assert len({a.way for items in assigned.values() for a in items}) == 7
