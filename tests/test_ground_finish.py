import io

import numpy as np
import pytest
from PIL import Image
from shapely.geometry import box

from mapgen import catalog, ground, ground_finish as finish, layers, terrain


@pytest.mark.parametrize("name", ["grass", "dirt", "gravel", "rock", "paved", "concrete", "sidewalk", "asphalt"])
def test_repeatable_relief(name):
    material = finish.fallback(name, 128)
    assert material == finish.fallback.__wrapped__(name, 128)
    for slot in ("image", "normal_image", "orm_image"):
        a = np.asarray(Image.open(io.BytesIO(material[slot])))
        assert a.shape == (128, 128, 3)
        assert a[:, :, 1].std() > 1


def test_world_noise_and_dry_grass():
    classes = np.full((64, 64), ground.INDEX["grass"], dtype="u1")
    def paint(offset, dry=0):
        return np.asarray(ground.paint(classes, 64, (offset, -32), {}, pixel=.3, dry=dry))
    a = paint(0)
    assert np.array_equal(a[:, 32:], paint(32)[:, :32])
    assert np.mean(abs(a.astype(float)-paint(512))) > 3
    assert paint(0, 1)[:, :, 0].mean() > a[:, :, 0].mean() + 5


def test_terminal_respects_explicit_surface_holes_and_neighbours():
    tags = {"man_made": "container_terminal"}
    assert finish.terminal_material(tags) == "concrete"
    assert finish.terminal_material(dict(tags, surface="fine_gravel")) == "gravel"
    assert finish.terminal_material(dict(tags, surface="unknown")) is None
    assert finish.terminal_material({"industrial": "port"}) is None
    classes = np.full((32, 32), ground.INDEX["concrete"], dtype="u1")
    classes[:5] = ground.INDEX["grass"]
    image = Image.new("RGB", (32, 32))
    shape = box(0, 0, 32, 32).difference(box(10, 10, 20, 20))
    finish.yard(image, shape, (0, 0, 32, 32), True, classes, 0)
    assert image.getpixel((15, 15)) == image.getpixel((2, 3)) == (0, 0, 0)
    assert min(image.getpixel((8, 8))) > 0


def test_detail_conserves_opaque_triangles_and_feathers_only_inside():
    field = terrain.HeightField(0, 0, 4, 4, np.arange(121).reshape(11, 11))
    mesh = layers.build_terrain(field, layers.Chunk(0, 0, 0, 0, 40, 40, 1), 0, 10, 0, 10)
    classes = np.full((80, 80), ground.INDEX["grass"], dtype="u1")
    classes[:, 50:] = ground.INDEX["sand"]
    rings = []
    result = finish.detail_faces(mesh, 1, classes, 0, Image.new("RGB", (80, 80), "gray"),
                                 lambda name: (2, 6, [100]*3), ["grass"],
                                 lambda part, name: rings.append(part))
    assert [m for _, m in result] == [1, 2]
    def triangles(parts):
        return sorted(xyz[idx].tobytes() for part in parts for xyz, _, _, _, indices in [part.arrays()]
                      for idx in indices.reshape(-1, 3))
    assert triangles([m for m, _ in result]) == triangles([mesh])
    xyz, _, uv, rgba, _ = rings[0].arrays()
    assert xyz[:, 0].max() < 25
    assert np.allclose(uv, xyz[:, :2]/6)
    assert set(rgba[:, 3]) == {0, 1}


def test_missing_offline_asset_does_not_disable_other_slots():
    class Cache:
        offline = True
        calls = 0
        def get(self, *args, **kwargs):
            self.calls += 1
            raise FileNotFoundError
    cache = Cache()
    library = catalog.Catalog(cache)
    assert library.get("asphalt") is library.get("concrete") is None
    assert cache.calls == 2


def test_setts_have_separate_repeatable_colour_and_relief():
    from mapgen.street_finish import paving
    stone = paving(True)
    assert stone == paving(True)
    assert stone["image"] != paving(False)["image"]
    assert Image.open(io.BytesIO(stone["normal_image"])).size == (512, 512)
