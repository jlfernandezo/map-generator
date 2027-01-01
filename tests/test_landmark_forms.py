import numpy as np
from shapely.affinity import rotate
from shapely.geometry import Point, box

from mapgen import iconic, landmark_forms as forms, layers
from mapgen.osm import Feature


def test_only_parts_of_replaced_monument_with_known_heights():
    shell = Feature("building", box(-16, -6, 16, 6), {"building": "gate", "historic": "monument"})
    part = Feature("building_part", shell.geom, {"building:part": "yes", "min_height": "16", "height": "16.8"})
    features = [shell, part]
    assert not forms.masonry(features, features)
    indexed = forms.masonry(features, layers.filter_building_parts(features))
    assert indexed[id(part)] == (shell, 16, 16.8)
    mesh = forms.monument(part.geom, part.tags, shell, 3, 16, 16.8, [0.5] * 3).solid
    pos = mesh.arrays()[0]
    assert np.allclose([pos[:, 2].min(), pos[:, 2].max()], [19, 19.8])
    for key, value in [("height", "bad"), ("min_height", "21"), ("shop", "books")]:
        other = Feature("building_part", part.geom, {**part.tags, key: value})
        assert not forms.masonry([shell, other], [other])
    shell.tags = {"building": "office"}
    assert not forms.masonry(features, [part])


def test_vault_rotates_with_osm_bridge_and_has_finite_normals():
    bridge = rotate(box(-10, -3, 10, 3), 32)
    shell = Feature("building", bridge.buffer(8), {"building": "triumphal_arch"})
    parts = forms.monument(bridge, {}, shell, 0, 18, 24, [0.5] * 3)
    assert parts.counts["estimated_vaults"] == 1
    pos, normals, _, _, idx = parts.solid.arrays()
    assert len(pos) == len(normals) and np.isclose(pos[:, 2].min(), 15)
    a, b, c = pos[idx].reshape(-1, 3, 3).transpose(1, 0, 2)
    assert (np.sum(np.cross(b - a, c - a) * normals[idx[::3]], axis=1) > 0).all()
    assert parts.solid.triangle_count <= 110


def test_ring_equipment_ignores_neighbouring_field_and_respects_height():
    ring = box(-100, -80, 100, 80).difference(box(-50, -35, 50, 35))
    light = Feature("tower", Point(101, 12), {"tower:type": "lighting", "height": "41"})
    other = Feature("tower", Point(120, 12), light.tags)
    board = Feature("video_wall", Point(-98, 13), {"height": "7.68"})
    selected = forms.equipment(ring, [light, other, board])
    assert selected == [light, board]
    assert not forms.equipment(box(-100, -80, 100, 80), selected)
    costs = []
    for low in (False, True):
        p = iconic.Pieces()
        forms.install(p, ring, selected, 3, 21, low)
        assert p.counts["tagged_light_heights"] == p.counts["mapped_screens"] == 1
        verts = p.metal.arrays()[0]
        assert np.isclose(verts[:, 2].max(), 44)
        assert np.isclose(verts[verts[:, 0] > 0, :2].mean(axis=0), [101, 12], atol=0.1).all()
        costs.append(p.metal.triangle_count)
    assert costs[1] < costs[0] < 70


def test_track_follows_actual_holes_and_preserves_surface():
    ring = box(-100, -80, 100, 80).difference(box(-80, -60, 80, 60))
    track = Feature("running_track", box(-75, -55, 75, 55).difference(box(-68, -48, 68, 48)), {"colour": "#ff0000"})
    outside = Feature("running_track", ring, {})
    selected = forms.equipment(ring, [track, outside])
    assert selected == [track]
    p = iconic.Pieces()
    forms.install(p, ring, selected, 0, 15, sample=lambda x, y: 2 + x * 0.01)
    pos, _, _, col, idx = p.solid.arrays()
    a, b, c = pos[idx].reshape(-1, 3, 3).transpose(1, 0, 2)
    assert np.isclose(np.cross(b - a, c - a)[:, 2].sum() / 2, track.geom.area)
    assert np.allclose(pos[:, 2], 2.1 + pos[:, 0] * 0.01)
    assert np.allclose(col[:, :3], [1, 0, 0])


def test_low_detail_keeps_perimeter_and_reduces_steps():
    ring = box(-110, -90, 110, 90).difference(box(-60, -40, 60, 40))
    full, low = (iconic.stadium(ring, 0, 24, {}, lights=False, low_detail=flag) for flag in (False, True))
    assert low.solid.triangle_count < full.solid.triangle_count / 2
    assert low.counts["stepped_rows"] == 1
    for func in [np.min, np.max]:
        assert np.allclose(func(low.solid.arrays()[0], axis=0), func(full.solid.arrays()[0], axis=0))


def test_tagged_pyramid_respects_thin_roof_and_total_height():
    shape = box(-6, -3, 6, 3)
    shell = Feature("building", shape, {"building": "gate"})
    p = forms.monument(shape, {"roof:shape": "pyramidal", "roof:height": "0.5"}, shell, 2, 49, 50, [0.5] * 3)
    assert p.counts["mapped_pyramids"] == 1
    assert np.allclose(np.unique(p.solid.arrays()[0][:, 2]), [51, 51.5, 52])


def test_isolated_unmeasured_light_does_not_replace_a_whole_bowl():
    ring = box(-80, -50, 80, 50).difference(box(-55, -35, 55, 35))
    light = Feature("tower", Point(-82, 6), {"tower:type": "lighting"})
    board = Feature("video_wall", Point(81, 0), {})
    assert forms.equipment(ring, [light, board]) == [board]
    opposite = Feature("tower", Point(82, -6), light.tags)
    assert forms.equipment(ring, [light, opposite]) == [light, opposite]


def test_separate_roof_keeps_visible_caps_without_texturing_walls_or_soffits():
    from mapgen.gltf import MeshBuilder

    shell = Feature("building", box(-8, -4, 8, 4), {"historic": "monument"})
    tags = {"roof:material": "copper"}
    for cap, area in [(None, 128), (box(-8, -4, 0, 4), 64), (shell.geom.difference(shell.geom), 0)]:
        roof = MeshBuilder()
        walls = forms.monument(shell.geom, tags, shell, 3, 16, 17, [0.5] * 3, cap=cap, roof_mesh=roof).solid
        assert not (walls.arrays()[1][:, 2] > 0).any()
        assert roof.empty == (area == 0)
        if not roof.empty:
            xyz, normals, _, colours, indices = roof.arrays()
            assert np.allclose(xyz[:, 2], 20) and np.allclose(normals[:, 2], 1)
            assert np.allclose(colours, iconic.roof_tint(tags))
            a, b, c = xyz[indices.reshape(-1, 3)].transpose(1, 0, 2)
            assert np.isclose(abs(np.cross(b - a, c - a)[:, 2]).sum() / 2, area)


def test_mapped_copper_cap_retains_pbr_in_export(tmp_path, monkeypatch):
    import json
    from mapgen import scene
    from mapgen.gltf import load_glb
    from .test_mapgen import FakeFetcher, LAT, LON, _square, read_glb

    class Gate(FakeFetcher):
        def post_form(self, urls, data, **kwargs):
            tags = [{"building": "gate", "historic": "monument"},
                    {"building:part": "yes", "height": "12", "roof:material": "copper"}]
            return json.dumps({"elements": [
                {"type": "way", "id": i, "tags": t, "geometry": _square(LAT, LON)}
                for i, t in enumerate(tags, 1)
            ]}).encode()

    monkeypatch.setattr(scene, "Fetcher", Gate)
    out = tmp_path / "gate.glb"
    summary = scene.generate(scene.Options(lat=LAT, lon=LON, radius=85, output=str(out), photos=False))
    assert summary["stats"]["landmark_evidence"][0]["source"] == "osm_parts"
    doc = read_glb(out)
    mat = next(m for m in doc["materials"] if m["name"] == "Roof_Metal")
    assert "normalTexture" in mat and "occlusionTexture" in mat
    assert "metallicRoughnessTexture" in mat["pbrMetallicRoughness"]
    cap = next(mesh for mesh, material in load_glb(str(out)) if material.name == "Roof_Metal")
    _, normals, uv, _, _ = cap.arrays()
    assert np.allclose(normals[:, 2], 1) and (np.ptp(uv[:, :2], axis=0) > 0).all()
