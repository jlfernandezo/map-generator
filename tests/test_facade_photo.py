import json

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFilter

from mapgen.facade_photo import build, main, rectify

QUAD = [[20, 20], [180, 20], [200, 130], [0, 130]]


def frame():
    image = Image.new("RGB", (200, 140), "gray")
    draw = ImageDraw.Draw(image)
    draw.polygon(QUAD, fill=(190, 150, 125))
    for x in (60, 140):
        for y in (45, 95):
            draw.rectangle([x-12, y-12, x+12, y+12], fill=(35, 45, 100))
    return image


def test_projective_rectification():
    image, metrics = rectify(frame(), QUAD, 16, 10)
    assert image.size == (160, 100)
    assert metrics["source_px_per_m"] == 10
    pixels = np.asarray(image)
    assert np.all(pixels[25, [40, 120], 0] < 50)
    assert np.all(pixels[75, [40, 120], 0] < 50)
    assert np.all(pixels[50, :, 0] > 160)
    assert rectify(frame(), QUAD, 16, 10, 80)[0].size == (80, 50)


@pytest.mark.parametrize("bad", [QUAD[::-1], [QUAD[i] for i in (0, 2, 1, 3)],
                                  [[-1, 0], *QUAD[1:]], [[21, 20], [22, 20], *QUAD[2:]]])
def test_reject_bad_geometry(bad):
    with pytest.raises(ValueError):
        rectify(frame(), bad, 16, 10)


def test_cli_selects_frame_and_exports_local_rules(tmp_path):
    views = []
    for name, image in (("blur.png", frame().filter(ImageFilter.GaussianBlur(8))),
                        ("bright.png", Image.new("RGB", (200, 140), "white")),
                        ("café.png", frame())):
        image.save(tmp_path / name)
        views.append({"file": name, "corners": QUAD})
    source = tmp_path / "source.json"
    spec = {"feature": "way/43", "width_m": 16, "height_m": 10, "floors": 3, "bays": 4, "views": views}
    source.write_text(json.dumps(spec))
    output = tmp_path / "out"
    main([str(source), str(output)])
    results = json.loads((output / "facade.json").read_text(encoding="utf-8"))
    assert results["selected"] == 2
    assert all("rejected" in v for v in results["views"][:2])
    assert results["rules"]["tags"]["way/43"] == {"mapgen:bay_width": 4, "mapgen:floor_height": 3.3333}
    with Image.open(output / "facade.png") as texture:
        assert texture.size == (160, 100)
    with pytest.raises(FileExistsError):
        build(source, output)
    spec["views"].pop()
    source.write_text(json.dumps(spec))
    with pytest.raises(ValueError, match="no usable"):
        build(source, tmp_path / "bad")
    assert not (tmp_path / "bad").exists()


def test_rotated_phone_image_uses_displayed_coordinates():
    photo = frame().transpose(Image.Transpose.ROTATE_90)
    photo.getexif()[274] = 6
    corrected, _ = rectify(photo, QUAD, 16, 10)
    expected, _ = rectify(frame(), QUAD, 16, 10)
    assert corrected.tobytes() == expected.tobytes()
