import io

import pytest
from PIL import Image

from mapgen import brands

photos = pytest.importorskip("mapgen.branch_photos")


def test_discovery(monkeypatch):
    monkeypatch.setattr(photos.shutil, "which", lambda _: "tesseract")
    img = Image.new("RGB", (240, 140), "orange")
    buf = io.BytesIO()
    img.save(buf, "JPEG")
    meta = b"""<table><tr><td id="fileinfotpl_aut">Author</td><td>Test</td></tr></table>
    <span class="licensetpl_short">CC BY 4.0</span>
    <div class="fullImageLink"><a href="https://upload.wikimedia.org/wikipedia/commons/8/shop.jpg"></a></div>"""

    class Web:
        def get(self, address, **kwargs):
            if "wikipedia.org/" in address:
                return b'<img src="//upload.wikimedia.org/wikipedia/commons/thumb/8/ab/Test_Chile.jpg/500px-Test_Chile.jpg">'
            return meta if "wiki/File:" in address else buf.getvalue()

    monkeypatch.setattr(photos, "extract", lambda image, brand: (image, "wordmark"))
    store = {"shop": "supermarket", "brand": "Test"}
    catalog = {}
    result = photos.fill(Web(), [store, store], "CL", {}, catalog, {})
    assert len(result) == 1 and result[0]["photo"].endswith("Test_Chile.jpg")
    logo = brands.branch_logo(store, {}, catalog, {})
    assert logo.photograph and logo.licence == "CC BY 4.0"
    assert not photos.fill(Web(), [store], "CL", {}, catalog, {})
    meta = meta.replace(b"CC BY 4.0", b"unknown")
    assert photos.source(Web(), "Test_Chile.jpg") is None


def test_conflict_or_catalog_blocks_search(monkeypatch):
    monkeypatch.setattr(photos.shutil, "which", lambda _: "tesseract")
    monkeypatch.setattr(
        photos, "search", lambda *args: pytest.fail("unexpected request")
    )
    store = {"shop": "supermarket", "brand": "Test"}
    key = brands.chain(store)
    assert not photos.fill(None, [store], "CL", {key: {"Q1", "Q2"}}, {}, {})
    assert not photos.fill(None, [store], "CL", {key: {"Q1"}}, {}, {"Q1": object()})
    assert not photos.fill(None, [store], "CL", {}, {key: []}, {})
    assert not photos.fill(None, [store], "", {}, {}, {})


def test_no_word_no_crop(monkeypatch):
    monkeypatch.setattr(photos, "ocr", lambda *args: None)
    assert photos.extract(Image.new("RGB", (400, 200), "grey"), "Test") is None


def test_country_province():
    assert photos.regional("Market_in_Franklin,_North_Carolina,_US.jpg", "US")
    assert not photos.regional("Market_in_Grundy,_Virginia_shop.jpg", "CL")
