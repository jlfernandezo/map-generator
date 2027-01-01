import io
import json

import numpy as np
import pytest
from PIL import Image

from mapgen import catalog, gltf, textures


def png(rgb):
    out = io.BytesIO()
    Image.new("RGBA" if len(rgb) == 4 else "RGB", (8, 8), rgb).save(out, "PNG")
    return out.getvalue()


def document(path):
    data = path.read_bytes()
    return json.loads(data[20:20 + int.from_bytes(data[12:16], "little")])


@pytest.mark.parametrize("packed", [True, False])
@pytest.mark.parametrize("mode", ["MASK", "BLEND", "OPAQUE"])
def test_model_round_trip(tmp_path, packed, mode):
    path = tmp_path / "model.glb"
    mesh = gltf.MeshBuilder()
    uv = np.array([[0, 0], [0, 1], [1, 0]])
    extra = {"TEXCOORD_1": 2 * uv, "TANGENT": [[1, 0, 0, -1]] * 3}
    mesh.add(np.eye(3), [0, 0, 1], [0, 1, 2], uv, [1, 1, 1, .4], extra)
    mr = png((200, 100, 10))
    mat = gltf.Material(
        "Model", image=png((12, 34, 56, 128)), normal_image=png((120, 135, 254)),
        mr_image=mr, ao_image=mr if packed else png((77, 0, 0)), metallic=.35, roughness=.6,
        emissive=(.5, .4, .1), emissive_image=png((155, 80, 25)), emissive_strength=2,
        alpha_cutoff=.31 if mode == "MASK" else None, blend=mode == "BLEND",
        color=(1, .2, .3, .5 if mode == "OPAQUE" else 1), opaque=mode == "OPAQUE",
        texture_info={"normalTexture": {"scale": .45}, "occlusionTexture": {"strength": .7, "texCoord": 1},
                      "baseColorTexture": {"extensions": {"KHR_texture_transform": {"offset": [.2, .4]}}}},
        samplers={"normalTexture": {"wrapS": 33648, "wrapT": 33071}},
    )
    gltf.write_glb(str(path), [gltf.Node("Source", [(mesh, 0)])], [mat])
    (model, loaded), = gltf.load_glb(str(path))
    assert loaded.orm_image is (loaded.mr_image if packed else None)
    baked = gltf.bake_instances(model, np.array([[0, 0, 0, 0, 2, 1]]))
    part, = gltf.split_by_tiles(baked, 100).values()
    gltf.write_glb(str(path), [gltf.Node("Copy", [(part, 0)])], [loaded])
    doc = document(path)
    entry = doc["materials"][0]
    pbr = entry["pbrMetallicRoughness"]
    assert entry.get("alphaMode", "OPAQUE") == mode
    assert entry.get("alphaCutoff") == mat.alpha_cutoff
    assert entry["normalTexture"]["scale"] == .45
    assert entry["occlusionTexture"]["strength"] == .7 and entry["occlusionTexture"]["texCoord"] == 1
    assert (entry["occlusionTexture"]["index"] == pbr["metallicRoughnessTexture"]["index"]) == packed
    assert pbr["metallicFactor"] == .35 and pbr["roughnessFactor"] == .6
    assert pbr["baseColorFactor"] == list(mat.color)
    assert "KHR_texture_transform" in doc["extensionsUsed"]
    assert all(i["mimeType"] == "image/png" for i in doc["images"])
    (back, result), = gltf.load_glb(str(path))
    assert result.texture_info["baseColorTexture"] == mat.texture_info["baseColorTexture"]
    assert result.samplers["normalTexture"] == mat.samplers["normalTexture"]
    for key in ("image", "normal_image", "mr_image", "ao_image", "emissive_image", "emissive", "emissive_strength"):
        assert getattr(result, key) == getattr(mat, key)
    np.testing.assert_allclose(back.arrays()[3][:, 3], .4)
    for key in extra:
        np.testing.assert_allclose(back.attributes()[key], extra[key])


def test_mirrored_tangent_frame():
    nrm, attrs, idx = gltf._transform_frame(
        np.array([[1., 1., 0.]]), {"TANGENT": np.array([[1., -1., 0., 1.]])},
        np.diag([-2., 1., 1.]), np.arange(3),
    )
    assert idx.tolist() == [0, 2, 1]
    assert attrs["TANGENT"][0, 3] == -1
    assert np.dot(nrm[0], attrs["TANGENT"][0, :3]) == pytest.approx(0)


@pytest.mark.parametrize("make", [textures.asphalt, textures.concrete, textures.pavement])
def test_matte_fallback(make):
    spec = catalog.complete_surface(dict(image=make(), roughness=.9), 256)
    normal = np.asarray(Image.open(io.BytesIO(spec["normal_image"])))
    orm = np.asarray(Image.open(io.BytesIO(spec["orm_image"])))
    assert normal.shape == (256, 256, 3) and normal[:, :, 2].mean() > 240
    assert normal[:, :, :2].std() > 1
    assert orm.shape == (128, 128, 3) and not orm[:, :, 2].any()
    assert orm[:, :, 0].min() < 255 and orm[:, :, 1].std() > 0
    assert catalog.complete_surface(spec, 128) is spec


def test_user_channels(tmp_path):
    for suffix, value in (("", 120), ("_ao", 190), ("_roughness", 99), ("_metallic", 5)):
        Image.new("L", (4, 4), value).save(tmp_path / f"asphalt{suffix}.png")
    tex = catalog.Catalog(None, str(tmp_path)).get("asphalt")
    assert Image.open(io.BytesIO(tex.orm)).getpixel((0, 0)) == (190, 99, 5)
    spec = catalog.complete_surface(dict(image=tex.color, orm_image=tex.orm), 128)
    assert spec["orm_image"] == tex.orm and spec["normal_image"]
    (tmp_path / "asphalt_orm.png").write_bytes(png((212, 120, 0)))
    packed = catalog.Catalog(None, str(tmp_path)).get("asphalt")
    assert Image.open(io.BytesIO(packed.orm)).getpixel((0, 0)) == (212, 120, 0)


def test_lod_keeps_uv_seams_and_tangent_signs():
    from mapgen import lod

    mesh = gltf.MeshBuilder()
    for i in range(8):
        mesh.add(np.eye(3) + i, [0, 0, 1], [0, 1, 2], attributes={
            "TEXCOORD_1": [[i, i]] * 3, "TANGENT": [[1, 0, 0, (-1) ** i]] * 3,
        })
    low = lod.simplify(mesh, .5)
    assert low.triangle_count == 4
    attrs = low.attributes()
    np.testing.assert_array_equal(attrs["TANGENT"][:, 3], (-1.) ** attrs["TEXCOORD_1"][:, 0])
    assert len(attrs["TEXCOORD_1"]) == len(low.arrays()[0])


@pytest.mark.parametrize("channel", ["ao_image", "mr_image"])
def test_single_data_map_and_missing_normals(tmp_path, channel):
    mesh = gltf.MeshBuilder()
    mesh.add([[0, 0, 0], [1, 0, 0], [0, 0, 1]], [0, 0, 1], [0, 1, 2])
    path = tmp_path / "single.glb"
    image = png((254, 66, 12))
    gltf.write_glb(str(path), [gltf.Node("Model", [(mesh, 0)])], [gltf.Material("Data", **{channel: image})])
    # Retirar NORMAL sin cambiar el tamaño de la sección JSON.
    path.write_bytes(path.read_bytes().replace(b'"NORMAL"', b'"_OTHER"'))
    (back, mat), = gltf.load_glb(str(path))
    np.testing.assert_allclose(back.arrays()[1], [[0, -1, 0]] * 3)
    assert mat.ao_image == (image if channel == "ao_image" else None)
    assert mat.mr_image == (image if channel == "mr_image" else None)


def test_metric_projection_preserves_slopes_colours_and_geometry():
    from mapgen import detail_surfaces

    mesh = gltf.MeshBuilder()
    points = [[1, 2, 0], [4, 6, 0], [4, 6, 2], [1, 2, 2]]
    mesh.add(points, [.8, -.6, 0], [0, 1, 2, 0, 2, 3], colors=[.2, .4, .6])
    mesh.add([[0, 0, 0], [1, 0, 1], [0, 2, 0]], [-.707, 0, .707], [0, 1, 2])
    pos, nrm, uv, col, idx = detail_surfaces.project(mesh, .1).arrays()
    for data, original in zip((pos, nrm, uv, col), mesh.arrays()[:4]):
        if data is not uv:
            np.testing.assert_array_equal(data[idx], original[mesh.arrays()[4]])
    for a in (pos, uv):
        assert np.isfinite(a).all()
    def lengths(values):
        tris = values[idx].reshape(-1, 3, values.shape[1])
        return np.linalg.norm(tris - np.roll(tris, 1, axis=1), axis=2)
    np.testing.assert_allclose(lengths(uv) * .1, lengths(pos), atol=1e-5)


def test_bench_single_atlas_keeps_steel_smooth_and_wood_dielectric(tmp_path):
    from mapgen import detail_surfaces, props

    mesh, = props.bench().values()
    spec = detail_surfaces.finish(detail_surfaces.BENCH, 128)
    material = gltf.Material(detail_surfaces.BENCH, **spec)
    copies = np.array([[1., 2., 0., .7, 1., 1.], [3., 4., 0., 1., 1., 1.]])
    for instanced in (True, False):
        path = tmp_path / "bench.glb"
        gltf.write_glb(str(path), [gltf.Node("Benches", [(mesh, 0)], copies)], [material], instancing=instanced)
        doc = document(path)
        assert len(doc["meshes"]) == len(doc["meshes"][0]["primitives"]) == 1
        assert len(doc["images"]) == 2
        (back, mat), = gltf.load_glb(str(path))
        _, _, uv, col, idx = back.arrays()
        steel = np.all(np.isclose(col, props.STEEL, atol=.005), axis=1)
        assert steel.any() and (~steel).any()
        assert np.all((0 < uv) & (uv < 1))
        px, py = (uv * 128).astype(int).T
        orm = np.asarray(Image.open(io.BytesIO(mat.mr_image)))[py, px]
        np.testing.assert_array_equal(orm[:, 2], steel * 255)
        normal = np.asarray(Image.open(io.BytesIO(mat.normal_image)))[py, px]
        assert (normal[steel] == [128, 128, 255]).all()
        assert np.ptp(normal[~steel, 1]) > 0
        assert len(idx) == mesh.triangle_count * 3 * (1 if instanced else 2)


def test_shared_maps_are_not_reencoded_or_duplicated(tmp_path):
    from mapgen import detail_surfaces

    mesh = gltf.MeshBuilder()
    mesh.add(np.eye(3), [0, 0, 1], [0, 1, 2])
    spec = detail_surfaces.finish(detail_surfaces.MINERAL, 64)
    path = tmp_path / "shared.glb"
    node = gltf.Node("Detail", [(mesh, 0), (mesh, 1)])
    gltf.write_glb(str(path), [node], [gltf.Material(name, **spec) for name in ("A", "B")])
    materials = [mat for _, mat in gltf.load_glb(str(path))]
    materials[1].samplers["normalTexture"] = {"wrapS": 33071}
    gltf.write_glb(str(path), [node], materials)
    doc = document(path)
    assert len(doc["images"]) == 2 and len(doc["textures"]) == 3
    for _, mat in gltf.load_glb(str(path)):
        assert mat.normal_image == spec["normal_image"]
        assert mat.ao_image == mat.mr_image == spec["orm_image"]


def test_facade_swatches_keep_linear_albedo_and_window_uvs():
    from mapgen import detail_surfaces

    mesh, stone = gltf.MeshBuilder(), gltf.MeshBuilder()
    corners = [[0, 0, 0], [3, 0, 0], [3, 0, 1], [0, 0, 1]]
    for uv in (np.full((4, 2), .004), [[0, 0], [1, 0], [1, 1], [0, 1]]):
        mesh.add(corners, [0, -1, 0], [0, 1, 2, 0, 2, 3], uv, [.5, .4, .2])
    mat = gltf.Material("Facade_Office", image=png((128, 255, 0)))
    windows = detail_surfaces.extract_masonry(mesh, mat, stone, {})
    assert windows.triangle_count == stone.triangle_count == 2
    np.testing.assert_array_equal(windows.arrays()[2], uv)
    np.testing.assert_allclose(stone.arrays()[3][0], [.10793, .4, 0], atol=.00001)
    assert np.ptp(detail_surfaces.project(stone).arrays()[2][:, 0]) == pytest.approx(3.)
