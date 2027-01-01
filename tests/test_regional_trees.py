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
