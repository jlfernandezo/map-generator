"""Logos de marca en letreros, tiendas ancla, ladrillo visto en fotos y etiquetas propias por objeto."""

import io
import json

import numpy as np
from PIL import Image

from mapgen import brands, photos, rules


def _png(colour, size=(60, 20), alpha=True):
    img = Image.new("RGBA", size, (0, 0, 0, 0) if alpha else (255, 255, 255, 255))
    img.paste(Image.new("RGBA", (size[0] - 10, size[1] - 6), colour), (5, 3))
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def test_qids_and_anchors():
    assert brands.qids_of({"brand:wikidata": "Q123;Q45", "wikidata": "Q7"}) == ["Q123", "Q45", "Q7"]
    assert brands.qids_of({"brand:wikidata": "no"}) == []
    assert brands.is_anchor({"shop": "department_store", "name": "Ripley"})
    assert brands.is_anchor({"amenity": "cinema", "brand": "Cinemark"})
    assert not brands.is_anchor({"shop": "electronics", "name": "Samsung"})  # una tienda chica no es ancla
    assert not brands.is_anchor({"shop": "supermarket"})  # sin nombre ni marca no hay letrero que poner


def test_panel_follows_logo():
    dark = Image.open(io.BytesIO(_png((20, 90, 160, 255))))
    light = Image.open(io.BytesIO(_png((255, 255, 255, 255))))
    boxed = Image.open(io.BytesIO(_png((200, 20, 30, 255), alpha=False)))
    assert brands.panel_colour(dark) == (245, 245, 242)  # logo de color sin fondo: panel blanco
    assert brands.panel_colour(light) == (36, 38, 42)  # letras blancas: panel oscuro
    assert brands.panel_colour(boxed) == (255, 255, 255)  # logo con fondo propio: ese fondo


def test_atlas_keeps_logo_proportion():
    logos = [brands.Logo("Q1", "a.svg", Image.open(io.BytesIO(_png((20, 90, 160, 255), (120, 20))))),
             brands.Logo("Q2", "b.svg", Image.open(io.BytesIO(_png((200, 20, 30, 255), (40, 40)))))]
    for logo in logos:
        logo.image = brands._trim(logo.image)
    png, glow = brands.atlas(logos)
    sheet = Image.open(io.BytesIO(png))
    assert sheet.size == (2 * brands.CELL, brands.CELL) and glow[:2] == b"\xff\xd8"
    wide, square = logos
    assert 2.0 < wide.aspect <= 6.0 and 0.9 < square.aspect < 1.1
    u0, v0, u1, v1 = wide.uv
    assert 0 <= u0 < u1 <= 0.5 and 0 <= v0 < v1 <= 1


class FakeWiki:
    """Wikidata y Commons de mentira: un logo con licencia."""

    def get(self, url, **kw):
        if "sparql" in url:
            return json.dumps({"results": {"bindings": [{"i": {"value": "http://www.wikidata.org/entity/Q5135229"},
                                                         "logo": {"value": "http://commons.wikimedia.org/wiki/Special:FilePath/Falabella.svg"}}]}}).encode()
        if "api.php" in url:
            return json.dumps({"query": {"pages": {"1": {"title": "File:Falabella.svg", "imageinfo": [{"extmetadata": {
                "LicenseShortName": {"value": "Public domain"}, "Artist": {"value": "<a href='x'>Grupo Falabella</a>"}}}]}}}}).encode()
        raise AssertionError(url)

    def get_many(self, urls, **kw):
        return [_png((150, 200, 40, 255)) for _ in urls]


def test_fetch_logos_records_licence():
    logos = brands.fetch_logos(FakeWiki(), ["Q5135229", "Q999", "malo"])
    assert list(logos) == ["Q5135229"]
    logo = logos["Q5135229"]
    assert logo.licence == "Public domain" and logo.author == "Grupo Falabella" and logo.image.size == (50, 14)
    assert "Falabella.svg" in brands.attribution([logo]) and "marcas registradas" in brands.attribution([logo])


def test_brick_seen_in_photos():
    lin = lambda *c: np.array([(x / 255) ** 2.2 for x in c])
    assert photos.looks_like_brick(lin(150, 70, 50))
    assert photos.looks_like_brick(lin(178, 104, 78))
    assert not photos.looks_like_brick(lin(225, 210, 180))  # crema
    assert not photos.looks_like_brick(lin(200, 30, 30))  # rojo pintado
    assert not photos.looks_like_brick(lin(128, 128, 128))


def test_own_tags_per_osm_object():
    r = rules.load_rules(overrides={"tags": {"way/7": {"building:material": "brick", "height": 18, "name": ""}}})
    osm = {"elements": [{"type": "way", "id": 7, "tags": {"building": "yes", "name": "X"}}, {"type": "node", "id": 7, "tags": {}}]}
    assert rules.apply_tags(osm, r) == 1
    assert osm["elements"][0]["tags"] == {"building": "yes", "building:material": "brick", "height": "18"}
    assert osm["elements"][1]["tags"] == {}


def test_campus_tags_reach_its_buildings():
    square = lambda x0, y0, d: [{"lat": y0, "lon": x0}, {"lat": y0, "lon": x0 + d}, {"lat": y0 + d, "lon": x0 + d}, {"lat": y0 + d, "lon": x0}, {"lat": y0, "lon": x0}]
    osm = {"elements": [
        {"type": "way", "id": 1, "tags": {"amenity": "university"}, "geometry": square(0, 0, 0.01)},
        {"type": "way", "id": 2, "tags": {"building": "yes"}, "geometry": square(0.002, 0.002, 0.001)},
        {"type": "way", "id": 3, "tags": {"building": "yes", "building:material": "glass"}, "geometry": square(0.005, 0.005, 0.001)},
        {"type": "way", "id": 4, "tags": {"building": "yes"}, "geometry": square(0.02, 0.02, 0.001)},  # afuera
    ]}
    r = rules.load_rules(overrides={"tags": {"way/1": {"building:material": "brick", "name:es": "Campus"}}})
    rules.apply_tags(osm, r)
    tags = {el["id"]: el["tags"] for el in osm["elements"]}
    assert tags[1]["building:material"] == "brick" and tags[1]["name:es"] == "Campus"
    assert tags[2]["building:material"] == "brick" and "name:es" not in tags[2]
    assert tags[3]["building:material"] == "glass"  # lo que OSM ya dice manda
    assert "building:material" not in tags[4]


def test_brand_colour_from_logo():
    blue = Image.open(io.BytesIO(_png((0, 120, 200, 255), (80, 30))))
    grey = Image.open(io.BytesIO(_png((90, 90, 90, 255), (80, 30))))
    c = brands.brand_colour(blue)
    assert c is not None and c[2] > c[0] and c[2] > c[1]
    assert brands.brand_colour(grey) is None  # un logo gris no tiñe la fachada


def test_institution_names_and_lookup():
    names = brands.name_candidates({"name": "Inacap Santiago Sur", "operator": "INACAP"})
    assert names[:4] == ["INACAP", "Inacap Santiago Sur", "Inacap Santiago", "Inacap"]

    class FakeSparql:
        def get(self, url, **kw):
            assert "P297" in url and "%22CL%22" in url
            row = lambda n, q: {"n": {"value": n}, "i": {"value": "http://www.wikidata.org/entity/" + q}}
            # «Inacap» calza con un solo elemento; «Santiago» con dos: se descarta, mejor sin logo que con uno ajeno.
            return json.dumps({"results": {"bindings": [row("INACAP", "Q5914808"), row("Santiago", "Q1"), row("Santiago", "Q2")]}}).encode()

    assert brands.resolve_names(FakeSparql(), ["Inacap", "Santiago"], "cl") == {"Inacap": "Q5914808"}
    assert brands.resolve_names(FakeSparql(), ["Inacap"], "") == {}


def test_big_sign_needs_open_view():
    from shapely.geometry import Point, box

    from mapgen import streetlife

    poly = box(0, 0, 30, 20)
    wall_in_front = box(-8, -5, -4, 25)  # otro edificio a 4 m del muro oeste
    free = lambda x, y: not wall_in_front.contains(Point(x, y))
    assert streetlife.wall_spot(poly, Point(-1, 10), 6.0, free) is not None  # un letrero chico cabe
    assert streetlife.wall_spot(poly, Point(-1, 10), 6.0, free, reach=15.0) is None  # uno grande no se vería
    centre, along, out, wide = streetlife.wall_spot(poly, Point(-1, 10), 6.0, free, reach=15.0, anywhere=True)
    assert out[0] >= 0.0  # se va a un muro con vista despejada


def test_stadium_towers_and_roof_by_size():
    from shapely.geometry import box

    from mapgen import iconic

    field = box(-55, -35, 55, 35)
    big, small = box(-100, -80, 100, 80).difference(field), box(-70, -50, 70, 50).difference(field)
    assert iconic.floodlight_count({"capacity": "47.347"}, 0) == 8 and iconic.floodlight_count({"capacity": "18000"}, 0) == 6
    assert iconic.stadium(small, 0, 8, {}).counts["floodlight_towers"] == 4
    assert iconic.stadium(big, 0, 20, {}).counts["floodlight_towers"] == 8
    partial = iconic.stadium(big, 0, 20, {"capacity": "20000", "covered": "partial"})
    assert partial.counts["floodlight_towers"] == 6 and partial.counts["stand_roofs"] == 1
    assert "stand_roofs" not in iconic.stadium(big, 0, 20, {}).counts


def test_facade_material_from_osm_and_reference_photo():
    from mapgen import landmarks, textures

    assert landmarks.material_style({"building": "university", "building:material": "concrete"}) == "concrete"
    assert landmarks.material_style({"building": "yes", "building:facade:material": "metal"}) == "metal"
    assert landmarks.material_style({"building": "house", "building:material": "wood"}) == "wood"
    assert landmarks.material_style({"building": "apartments", "building:material": "concrete"}) is None  # estucado
    assert landmarks.material_style({"building": "yes"}) is None
    for style in ("concrete", "metal", "wood"):
        assert style in textures.FACADE_STYLES and style in textures.NIGHT_WINDOWS
    sky = np.full((200, 300, 3), (150, 190, 235), dtype=np.uint8)
    tower = sky.copy()
    tower[60:, 60:240] = (60, 95, 120)  # vidrio azul verdoso, más oscuro que el cielo
    wall = sky.copy()
    wall[60:, 60:240] = (200, 190, 170)  # estuco
    assert landmarks.glass_from_reference(tower) and not landmarks.glass_from_reference(wall)


def test_recognisability_report_lists_what_osm_lacks():
    from mapgen import landmarks

    temple = landmarks.Landmark(0, "worship", name="Templo", wikidata="Q1")
    row = landmarks.recognisability(temple, {"building": "church"}, "paleta", (-33.51, -70.75))
    assert row["missing"] == ["altura (height o building:levels)", "material (building:material)", "color (building:colour)",
                              "forma del techo (roof:shape)"]
    assert row["edit_url"].startswith("https://www.openstreetmap.org/edit#map=19/-33.51") and row["data_score"] == 0.2
    temple.height, temple.materials = 90.0, ["concrete"]
    full = landmarks.recognisability(temple, {"roof:shape": "dome"}, "foto de referencia", (-33.51, -70.75))
    assert full["missing"] == [] and full["edit_url"] == "" and full["data_score"] == 1.0


def test_shared_identity():
    store = {"brand": "  TEST Store ", "shop": "supermarket"}
    tagged = {**store, "brand:wikidata": "Q23"}
    remote = {"Q23": object()}
    known = brands.branch_ids([tagged, store])
    assert brands.branch_logo({**store, "brand": "test store"}, known, {}, remote) is remote["Q23"]
    assert brands.branch_logo({**store, "shop": "sports"}, known, {}, remote) is None
    assert brands.branch_logo({"name": "TEST Store", "shop": "supermarket"}, known, {}, remote) is None
    known = brands.branch_ids([tagged, {**store, "brand:wikidata": "Q24"}])
    assert brands.branch_logo(store, known, {}, remote) is None
    assert brands.branch_logo(tagged, known, {}, remote) is remote["Q23"]


def test_sign_photo_catalog(tmp_path):
    import pytest
    from PIL import ImageDraw

    from mapgen import sign_photo

    pytest.importorskip("cv2")
    photo = Image.new("RGB", (500, 250), "gray")
    draw = ImageDraw.Draw(photo)
    for x in (35, 335):
        draw.rectangle((x, 25, x + 100, 185), fill="blue")
        draw.ellipse((x + 25, 50, x + 75, 135), fill="yellow")
    with pytest.raises(ValueError):
        sign_photo.repeated(photo.crop((0, 0, 250, 250)))
    path = tmp_path / "photo.png"
    photo.save(path)
    out = tmp_path / "rules.json"
    args = [str(path), str(out), "--brand", "Test", "--shop", "supermarket", "--country", "cl", "--credit", "Synthetic"]
    sign_photo.main(args)
    sign_photo.main(args)
    entries = rules.load_rules(str(out))["shop_signs"]["catalog"]
    assert len(entries) == 1
    assert not brands.local_logos(entries, "NL")
    catalog = brands.local_logos(entries, "CL")
    store = {"shop": "supermarket", "brand": "TEST"}
    item = brands.branch_logo(store, {}, catalog, {})
    assert item.local and item.image.size == (100, 160)
    assert "Synthetic" in brands.attribution([item])
    assert brands.branch_logo({**store, "brand:wikidata": "Q3"}, {}, catalog, {}) is None
    assert brands.branch_logo(store, {}, brands.local_logos(entries * 2, "CL"), {}) is None
