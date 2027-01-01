import numpy as np
import pytest
from shapely.geometry import Point, box

from mapgen import climate, props, regional_trees as regional, tiles, trees
from mapgen.geo import Projection
from mapgen.gltf import Material, Node
from mapgen.osm import Feature
from .test_mapgen import read_glb


def test_inventory_match_and_licence(tmp_path):
    path = tmp_path / "trees.csv"
    path.write_text("id,lat,lon,genus,height,source,license\n"
                    "a,0,0,Jubaea,11,Survey,CC-BY-4.0\n"
                    "a,0,0,Jubaea,11,Survey,CC-BY-4.0\n"
                    "b,0,0.001,Pinus,21,Survey,CC-BY-4.0\n")
    points = [Feature("tree", Point(x, 0), {"species": "Pinus pinea"}, x) for x in (1, 4)]
    result = regional.observations(path, Projection(0, 0), box(-5, -5, 5, 5), points)
    assert len(result) == 2 and result[1] == points[1]
    assert result[0].geom.equals(Point(0, 0))
    assert props.tagged_species(result[0].tags) == "palm" and "species" not in result[0].tags
    assert trees.size("palm", result[0].tags, 6, 15, None, 0)[0] == 11
    path.write_text(path.read_text().replace("CC-BY-4.0", "CC-BY-NC-4.0"))
    with pytest.raises(ValueError, match="licencia"):
        regional.observations(path, Projection(0, 0), box(-5, -5, 5, 5), points)


def test_class_without_taxon_and_ornamental_isolation():
    observations = [Feature("tree", Point(i, 0), {"genus": "Phoenix"}, i) for i in range(12)]
    base = {"broadleaf": 1.0}
    mix = regional.palette(observations, base)
    assert mix["palm"] == 0.6 and base == {"broadleaf": 1.0}
    for raw in ({"name": "Plaza de las Palmas"}, {"species": "Acer rubrum;Pinus pinea"}, {}):
        family, tags = regional.resolve(raw, 0.99, 50, mix)
        assert family == "palm" and "species" not in tags and "genus" not in tags
    assert props.tagged_species({"species": "Acer palmatum"}) == "broadleaf"
    tags = {"species": "Quillaja saponaria"}
    assert "species" not in regional.provenance((0, 0, tags, "wood", None), tags)
    assert regional.provenance((0, 0, tags, "tree", None, 88), tags)["species"] == "Quillaja saponaria"
    assert not trees.deciduous("broadleaf", tags, "temperate", 88)


def test_kg_grid_and_manual_override():
    for lat, lon, expected in [(1.2915, 103.8515, "tropical_wet"), (48.8565, 2.3505, "temperate"),
                               (-33.4375, -70.6505, "arid_cold")]:
        veg = regional.habitat(climate.classify(lat, lon), lat, lon)
        assert veg.code == expected and "Beck" in veg.reasons[0]
    forced = climate.classify(0, 0, forced="polar")
    assert regional.habitat(forced, 48, 2) is forced


def test_clear_sites_before_limit_and_agriculture():
    entries = [(x, 0, {}, origin, None) for x, origin in
               [(0, "tree"), (5, "tree"), (7, "row"), (10, "wood"), (15, "street"), (19, "park")]]
    kept = regional.clear_sites(entries, box(-1, -2, 1, 2), box(4, -2, 11, 2), 2)
    assert [p[0] for p in kept] == [5, 15]


def test_far_grove_baked_once_per_part(tmp_path):
    model = props.tree_palm(1, stout=True)
    assert sum(mesh.triangle_count for mesh in model.values()) <= 1024
    nodes = [Node("Trees_palm_1_stout", [(mesh, 0) for mesh in model.values()],
                  np.array([[10, 20, 0, 0, 1, 1], [30, 40, 5, 0, 1, 2]]))]
    materials = [Material("Test")]
    for i in range(2):
        row = tiles.write_part(str(tmp_path / f"{i}.glb"), nodes, materials, instancing=True)
        assert row["lod_triangles"] == 28
        assert read_glb(tmp_path / row["lod"])["nodes"][0]["name"] == "DistantGrove"
    assert len(materials) == 2


def test_distribution_matches_area_and_biome():
    from mapgen.rules import load_rules
    entries = load_rules(overrides={"tree_regions": [
        {"bbox": [-75, -39, -70, -30], "habitat": "mediterranean", "wild": {"broadleaf": 3},
         "source": "fixture", "license": "CC0-1.0"}]})["tree_regions"]
    base = climate.classify(-33, -71, forced="mediterranean")
    found = regional.region(entries, base, -33, -71)
    assert found.mix == {"broadleaf": 3} and found.planted == base.planted
    assert regional.region(entries, base, 40, 1) is base
    entries[0]["wild"] = {"palm": -3}
    with pytest.raises(ValueError):
        regional.region(entries, base, -33, -71)


@pytest.mark.parametrize("visible", [True, False])
def test_inventory_clearance_in_scene(tmp_path, monkeypatch, visible):
    import json
    from mapgen import scene
    from .test_mapgen import FakeFetcher
    from .test_datos import LAT, LON, PROJ, Osm

    data = Osm()
    data.way(1, [(-70, -40), (70, -40)], highway="primary")
    data.way(2, [(-70, -20), (70, -20)], railway="rail")
    for i, tags in enumerate([{"natural": "water"}, {"building": "yes"}]):
        y = 20*i
        data.way(i+3, [(-6, y-6), (6, y-6), (6, y+6), (-6, y+6), (-6, y-6)], **tags)

    class SurveyFetcher(FakeFetcher):
        def post_form(self, urls, data=None, **kwargs):
            return payload

    payload = json.dumps(data.data).encode()
    monkeypatch.setattr(scene, "Fetcher", SurveyFetcher)
    path = tmp_path / "survey.csv"
    with path.open("w") as stream:
        stream.write("id,lat,lon,species,height,source,license\n")
        for y in (-40, -20, 0, 20, 40):
            lat, lon = PROJ.to_geo(0, y)
            stream.write(f"{y},{lat},{lon},Jubaea chilensis,12,Fixture,CC0-1.0\n")
    out = tmp_path / "test.glb"
    scene.generate(scene.Options(lat=LAT, lon=LON, radius=80, output=str(out), tree_inventory=str(path),
                                 flat=True, buildings=visible, roads=visible, water=visible, rails=visible,
                                 ground="satellite", texture_size=128, download_textures=False, ml_buildings=False,
                                 photos=False, instancing=True, resolution=2.0, chunk_size=160))
    meta = json.loads(out.with_suffix(".json").read_text())
    inventory = [t for t, p in zip(meta["trees"], meta["tree_evidence"]) if p["position"] == "inventory"]
    assert len(inventory) == 1 and inventory[0][2:] == [-40, 12, "palm"]
    assert str(path) not in json.dumps(meta)


def test_prune_whole_crown_to_clear_curved_track():
    import shapely
    from mapgen.gltf import bake_instances
    line = shapely.LineString([(-40, 0), (0, 0), (15, 15), (30, 15)])
    index = shapely.STRtree([line])
    for model in [props.tree_palm(4, stout=True), props.tree_broadleaf(1, form="umbrella")]:
        prims = [(mesh, 0) for mesh in model.values()]
        inst = np.array([[-15, 4.5, 2, 1.8, 2, 2], [0, 6, 0, 0.3, 1, 1], [10, 45, 0, 0.1, 1, 1]])
        assert regional.protect_crowns(index, prims, inst) == 2
        assert inst[-1, 4] == 1 and list(inst[:, 5]) == [2, 1, 1]
        near = Node("Trees_broadleaf_1", prims, inst)
        far = regional.distant_grove([near], [Material("Test")])
        for mesh in [bake_instances(m, inst) for m, _ in prims] + [far[0].primitives[0][0]]:
            pos, _, _, _, idx = mesh.arrays()
            tris = shapely.polygons(pos[idx.reshape(-1, 3), :2])
            assert shapely.distance(line, tris).min() >= 3.5


def test_width_only_for_repeated_evidence_without_measured_width():
    import shapely
    from mapgen.streets import classify_way
    from mapgen.rules import load_rules
    points = [Feature("tree", Point(x, 6), {}, x) for x in (10, 17, 24)]
    for extra, fit in [({}, True), ({"width": "14"}, False), ({"maxspeed": "50"}, False)]:
        tags = {"highway": "primary", "lanes": "4", "oneway": "yes", "maxspeed": "30", **extra}
        road = classify_way(Feature("road", shapely.LineString([(0, 0), (50, 0)]), tags, 1), load_rules())
        original = road.width
        regional.fit_estimated_widths([road], points[:1])
        assert road.width == original
        regional.fit_estimated_widths([road], points)
        assert road.width == (11.3 if fit else original)


def test_dense_inventory_overlaps_are_audited(tmp_path):
    path = tmp_path / "survey.csv"
    path.write_text("id,lat,lon,genus,source,license\n" + "".join(
        f"{i},0,{lon},Acer,Fixture,CC0-1.0\n" for i, lon in enumerate([0, 0.00002, -0.00002])))
    points = [Feature("tree", Point(0, 2.5), {}, 1), Feature("tree", Point(0, -2.5), {"genus": "Pinus"}, 2)]
    audit = []
    result = regional.observations(path, Projection(0, 0), box(-10, -10, 10, 10), points, audit)
    assert len(result) == 4 and result[-1].osm_id == 2
    assert [e["decision"] for e in audit] == ["overlap", "retain"]


def test_orchard_observed_has_priority_over_both_crop_lods():
    crops = [Node("Crop_orchard" + suffix, instances=np.array([[1., 1., 0., 0., 1., 1.], [20., 0., 0., 0., 1., 1.]]))
             for suffix in ("", "_far")]
    trees = [(0, 0, {}, "tree", None), (21, 0, {}, "imagery", None)]
    result, omitted = regional.reconcile_orchards(crops, trees)
    assert omitted == 2 and result == trees[:1] and all(len(n.instances) == 1 for n in crops)


def test_measured_genera_override_biome():
    for genus, family in [("Taxodium", "conifer"), ("Chamaerops", "palm"), ("Samanea", "broadleaf")]:
        assert regional.resolve({"genus": genus}, 0, -37, {"shrub": 1})[0] == family
    assert trees.look("broadleaf", {"species": "Samanea saman"}, 1, "tropical_wet")[0] == "umbrella"


def test_external_orchard_preserves_mapped_stem_without_synthetic_row(tmp_path, monkeypatch):
    import json
    from mapgen import scene
    from .test_mapgen import FakeFetcher
    from .test_datos import LAT, LON, PROJ, Osm

    osm = Osm().way(1, [(-40, 12), (40, 12)], natural="tree_row").node(2, (0, 0), natural="tree")

    class SurveyFetcher(FakeFetcher):
        def post_form(self, urls, data=None, **kwargs):
            return json.dumps(osm.data).encode()

    monkeypatch.setattr(scene, "Fetcher", SurveyFetcher)
    corners = [PROJ.to_geo(x, y)[::-1] for x, y in box(-50, -50, 50, 50).exterior.coords]
    path = tmp_path / "orchard.geojson"
    path.write_text(json.dumps({
        "type": "FeatureCollection", "source": "Synthetic", "license": "CC0-1.0",
        "features": [{"type": "Feature", "properties": {"landuse": "orchard", "row_spacing": "3"},
                      "geometry": {"type": "Polygon", "coordinates": [corners]}}],
    }))
    out = tmp_path / "orchard.glb"
    scene.generate(scene.Options(lat=LAT, lon=LON, radius=80, output=str(out), agriculture=str(path),
                                 flat=True, ground="tiled", texture_size=128, download_textures=False,
                                 ml_buildings=False, photos=False, instancing=True, resolution=2.0, chunk_size=160))
    meta = json.loads(out.with_suffix(".json").read_text())
    row = meta["stats"]["agriculture"][0]
    assert row["instances"] > 0 and row["reserved_trunks"] == 1
    assert [p["node"] for p in meta["tree_evidence"]] == [2]
    assert str(path) not in json.dumps(meta)


def test_low_branch_road_clearance_keeps_safe_overhang():
    import shapely
    from mapgen.gltf import MeshBuilder
    mesh = MeshBuilder()
    # A branch crosses the clearance plane. Both high endpoints can overhang a vehicle.
    mesh.add([[0, 0, 3], [4, 0, 5], [4, 1, 5]], [0, 0, 1], [0, 1, 2])
    index = shapely.STRtree([box(-10, -5, 10, 0)])
    inst = np.array([[0., 1., 0., 0., 1., 1.], [0., 1., 0., 1., 1., 2.], [0., 6., 0., 0., 1., 1.]])
    assert regional.protect_roads(index, [(mesh, 0)], inst) == 1
    assert 0.3 < inst[0, 4] < 0.4
    assert list(inst[1:, 4]) == [1., 1.]
    assert list(inst[:, 5]) == [1., 2., 1.]


def test_fitted_lane_paint_matches_traffic():
    import shapely
    from mapgen.streets import classify_way, lane_layout, paint_offsets
    from mapgen.rules import load_rules
    from mapgen.traffic import lane_offsets
    tags = {"highway": "primary", "lanes": "4", "oneway": "yes", "maxspeed": "30"}
    road = classify_way(Feature("road", shapely.LineString([(0, 0), (50, 0)]), tags, 1), load_rules())
    regional.fit_estimated_widths([road], [Feature("tree", Point(x, 7.15), {}, x) for x in (10, 17)])
    offsets = lane_offsets(dict(lanes=4, lanes_forward=4, width=road.width, oneway=True), True, False)
    assert [round(-d, 4) for d, _ in lane_layout(road, 1, True, 3.3)] == pytest.approx(offsets)
    assert [d for d, _ in paint_offsets(road, {}, 3.3)] == pytest.approx(np.convolve(offsets, [.5, .5], 'valid'))


def test_road_variant_keeps_instancing_height_and_distant_clearance():
    import shapely
    prims = [(mesh, 0) for mesh in props.tree_broadleaf(1).values() if not mesh.empty]
    height = max(mesh.arrays()[0][:, 2].max() for mesh, _ in prims)
    inst = np.array([[0., 0.5, 0., 0., 1., 6 / height], [0., 20., 0., 0., 1., 1.]])
    index = shapely.STRtree([box(-10, -5, 10, 0)])
    batches, count = regional.street_batches(index, "Trees_broadleaf_1", prims, inst, height, True)
    assert count == 1 and len(batches) == 2
    name, raised, close = batches[0]
    assert "_raised" in name and close[0, 4] > 0.5
    assert max(m.arrays()[0][:, 2].max() for m, _ in raised) == pytest.approx(height)
    assert batches[1][1] is prims and batches[1][2][0, 4] == 1
    far = regional.distant_grove([Node(name, raised, close)], [Material("Test")])
    xyz = far[0].primitives[0][0].arrays()[0]
    assert xyz[:6, 2].min() >= 4.19 and xyz[:, 2].max() == pytest.approx(6)



@pytest.mark.parametrize("name", ["Buildings_0_0-col", "Details_0", "HouseFront_0", "FrontFences_0", "Barriers-col"])
def test_clear_built_surfaces_without_clipping_above_low_walls(name):
    from mapgen.gltf import MeshBuilder, bake_instances
    crown = MeshBuilder()
    crown.add([[0, 0, 4], [3, 0, 5], [3, 1, 6]], [0, 0, 1], [0, 1, 2])
    tree = Node("Trees_broadleaf_1", [(crown, 0)], np.array([[-1., 0., 0., 0., 1., 1.]]))
    def wall(height):
        mesh = MeshBuilder()
        mesh.add([[0, -3, 0], [0, 3, 0], [0, 3, height], [0, -3, height]], [1, 0, 0], [0, 1, 2, 2, 3, 0])
        return Node(name, [(mesh, 0)])
    assert regional.protect_structures([wall(1.5), tree]) == 0
    assert regional.protect_structures([wall(8), tree]) == 1
    assert tree.instances[0, 5] == 1
    near = bake_instances(crown, tree.instances)
    far = regional.distant_grove([tree], [Material("Test")])[0].primitives[0][0]
    for mesh in (near, far):
        assert mesh.arrays()[0][:, 0].max() < -0.03


def test_entry_and_footway_clearance_without_losing_tall_branches():
    import shapely
    from mapgen.gltf import MeshBuilder
    branch = MeshBuilder()
    branch.add([[0, 0, 1], [1, 0, 2], [1, 1, 2]], [0, 0, 1], [0, 1, 2])
    index = shapely.STRtree([Point(0, 0), shapely.LineString([(4, 0), (8, 0)])])
    inst = np.array([[0., 1., 0., 0., 1., 1.], [6., 1., 0., 1., 1., 1.], [6., 1., 0., 1., 1., 3.]])
    assert regional.protect_roads(index, [(branch, 0)], inst, clearance=2.4, margin=0.6) == 2
    assert np.allclose(inst[:2, 4], 0.4 / np.sqrt(2))
    assert inst[2, 4] == 1
