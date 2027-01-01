import gzip
import json
from dataclasses import replace

import numpy as np
import pytest
import shapely
from PIL import Image
from shapely.geometry import Point, box

from examples.offices.sites.district import CENTRES, HERE
from mapgen import layers, office_evidence, office_sites, osm, rules
from mapgen.geo import Projection
from mapgen.gltf import MeshBuilder

AREA = box(-154, -154, 154, 154)


def district(country):
    data = json.loads(gzip.decompress((HERE / (country + ".json.gz")).read_bytes()))
    local = rules.load_rules(HERE / "rules.json")
    rules.apply_tags(data, local)
    projection = Projection(*CENTRES[country])
    return osm.parse_osm(data, projection), data, projection, local["buildings"]["volumes"]


@pytest.mark.parametrize("country,way,heights,apex,pads,regions,hits", [
    ("US", 64388609, [340, 346], 346, 0, 1, 1),
    ("GB", 5986754, [194, 210], 235, 0, 1, 2),
    ("CL", 40519640, [44, 200], 200, 2, 2, 0),
])
def test_real_sections(country, way, heights, apex, pads, regions, hits):
    features, raw, projection, specs = district(country)
    kept, sites = office_sites.collect(features, raw, projection, specs, AREA)
    assert list(sites) == [way]
    site = sites[way]
    parent = next(f for f in layers.filter_building_parts(kept) if f.osm_id == way)
    assert [h for _, h in site.sections] == heights
    assert parent.geom.boundary.distance(site.gate) < 0.6
    assert len(site.pads) == pads
    assert site.source == ("bearing" if country == "CL" else "osm")
    assert site.sections[0][0].symmetric_difference(parent.geom).area / parent.geom.area < .02
    meshes = [MeshBuilder() for _ in range(3)]
    info = office_sites.build(site, parent, -.5, 0, lambda x, y: np.zeros_like(x), *meshes)
    assert info["photo_regions"] == regions and info["photo_hits"] == hits
    assert sum(m.triangle_count for m in meshes) < 10000
    assert max(m.arrays()[0][:, 2].max() for m in meshes[:2]) == pytest.approx(apex, abs=.05)
    for mesh in meshes:
        vertices, normals, uv, colours, indices = mesh.arrays()
        assert np.isfinite(np.column_stack((vertices, normals, uv, colours))).all()
        assert indices.max() < len(vertices)
    if country == "GB":
        assert site.pyramid[2] - site.pyramid[1] == 25
    if country == "US":
        assert info["piers"] == 56


def test_identity_gate_and_safe_fallback():
    features, raw, projection, specs = district("CL")
    record = specs["curved"]["photo"]
    for key, value in [("way", 1), ("name", "Other"), ("subject", [0, 0]), ("runs", [[1, 99, 0]]),
                       ("tones", [[1, 2, float("nan")]])]:
        wrong = {"curved": {"photo": {**record, key: value}, "entrance": 90}}
        kept, sites = office_sites.collect(features, raw, projection, wrong, AREA)
        assert not sites and len(kept) == len(features)
    cut = office_sites.collect(features, raw, projection, specs, box(-10, -10, 10, 10))[1]
    assert not cut


def test_evidence_identity_and_frequency():
    for row in json.loads((HERE / "views.json").read_text()):
        raw = json.loads(gzip.decompress((HERE / row["extract"]).read_bytes()))
        assert office_evidence.associate(raw, row).osm_id == row["way"]
        with pytest.raises(ValueError):
            office_evidence.associate(raw, {**row, "subject": [0, 0]})
    pixels = np.tile(120 + 60 * np.cos(np.arange(512) * np.pi / 16), (48, 1))
    assert office_evidence.rhythm(pixels) == pytest.approx(16, abs=.2)
    assert office_evidence.rhythm(np.ones((48, 512))) is None
    with pytest.raises(ValueError):
        office_evidence.measure(Image.new("RGB", (32, 32)), [-.1, 0, 1, 1])


def test_automatic_mapped_entry_preserves_elevated_parts_and_tracks():
    p = Projection(0, 0)
    parent = osm.Feature("building", box(-15, -20, 15, 20), {"building": "office", "height": "80"}, 9)
    tower = osm.Feature("building_part", box(-10, -12, 10, 12), {"building:part": "yes", "height": "85"}, 10)
    lat, lon = p.to_geo(0, -20)
    raw = {"elements": [{"type": "node", "tags": {"entrance": "main"}, "lat": lat, "lon": lon}]}
    kept, sites = office_sites.collect([parent, tower], raw, p, {}, AREA)
    assert kept == [parent] and sites[9].gate.distance(Point(0, -20)) < .01
    suspended = replace(tower, tags={**tower.tags, "min_height": "35"})
    rail = osm.Feature("rail", shapely.LineString([(0, -60), (0, 60)]))
    for source in ([parent, suspended], [parent, tower, rail]):
        assert office_sites.collect(source, raw, p, {}, AREA) == (source, {})


@pytest.mark.parametrize("key,centre,way,steps", [
    ("CA", (43.64877, -79.38169), 27767627, [292, 298]),
    ("DE", (50.11129, 8.67242), 11527497, []),
    ("AU", (-33.86664, 151.21105), 152583188, []),
    ("US", CENTRES["US"], 64388609, [340, 346]),
    ("CL", CENTRES["CL"], 40519640, [44, 200]),
    ("GB", CENTRES["GB"], 5986754, [194, 210]),
])
def test_unannotated_district(key, centre, way, steps):
    raw = json.loads(gzip.decompress((HERE / (key + ".json.gz")).read_bytes()))
    projection = Projection(*centre)
    features = osm.parse_osm(raw, projection)
    parent = next(f for f in features if f.osm_id == way and f.kind == "building")
    kept, sites = office_sites.collect(features, raw, projection, {}, AREA)
    if not steps:
        assert way not in sites and parent in kept
        return
    site = sites[way]
    assert not site.spec
    meshes = [MeshBuilder() for _ in range(3)]
    info = office_sites.build(site, parent, -1, 0, lambda x, y: np.zeros_like(x), *meshes)
    assert info["steps_m"] == steps
    assert info["confidence"]["sections"] == "mapped"
    assert info["confidence"]["use"] == ("inferred" if key == "GB" else "mapped")
    assert info["photo_regions"] == 0
    assert 0 < info["piers"] <= 130
    assert sum(m.triangle_count for m in meshes) < 10000
    if key == "CA":
        assert info["entry"] == "osm"
        assert abs(max(steps) - 298.1) < .2


def test_street_front_full_visibility_and_consensus(monkeypatch):
    import io
    from mapgen import photos
    from mapgen.photos import Photo, CAMERA_HEIGHT

    face = box(-12, 24, 12, 44)
    camera = Photo("test", "one", 0, 0, 0, 90, "")
    # Frente de 24 m a 24 m, focal 512 px. Doce ciclos en 512 píxeles.
    line = 125 + 65 * np.cos(2 * np.pi * np.arange(1024) * 12 / 512)
    img = np.broadcast_to(line[None, :, None], (800, 1024, 3)).astype(np.uint8)
    def detect(*others):
        return office_evidence.street_runs(camera, img, face, shapely.STRtree([face, *others]), 60, CAMERA_HEIGHT)

    assert detect() == [[180, 24., 12]]
    assert not detect(box(-3, 9, 1, 11))
    # La descarga se sustituye por una imagen de prueba. Se conserva la asignación por rayos.
    monkeypatch.setattr(photos, "search_panoramax", lambda *args: [camera])
    buf = io.BytesIO()
    Image.fromarray(img).save(buf, "PNG")
    class Fetch:
        def get_many(self, urls, **kwargs):
            return [buf.getvalue()]

    found, used, _ = photos.colours_from_photos(
        Fetch(), Projection(0, 0), (0, 0, 1, 1), [face], [60], office_indices={0})
    assert used == [camera] and found[0]["office_runs"] == detect()
    img[:249] = 0
    assert not detect()
