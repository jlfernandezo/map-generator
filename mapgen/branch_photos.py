"""Optional search for public, credited store photographs on Commons."""

import csv
import io
import os
import re
import shutil
import subprocess
import urllib.parse as url
from functools import lru_cache

import cv2
import geonamescache
import numpy as np
import pycountry
from bs4 import BeautifulSoup
from PIL import Image, ImageOps

from . import brands
from .fetch import FetchError
from .sign_photo import repeated

HEADERS = {
    "User-Agent": "MapGenerator/1.0 (https://github.com/jlfernandezo/map-generator)"
}


def get(fetcher, address):
    try:
        return fetcher.get(address, retries=1, allow_404=True, headers=HEADERS) or b""
    except FetchError:
        return b""


@lru_cache(maxsize=1)
def places():
    index = {}
    for place in geonamescache.GeonamesCache().get_cities().values():
        index.setdefault(place["name"].casefold(), set()).add(place["countrycode"])
    for region in pycountry.subdivisions:
        index.setdefault(region.name.casefold(), set()).add(region.country_code)
    return index


def regional(text, country):
    text = text.replace("_", " ").casefold()
    code = pycountry.countries.get(alpha_2=country)
    if not code:
        return False
    if re.search(r"\b" + re.escape(code.name.casefold()) + r"\b", text):
        return True
    if "," in text:
        # A comma-separated state/province in a location caption.
        suffix = text.split(",", 1)[1].replace(",", " ").strip()
        regions = {
            (len(r.name), r.country_code)
            for r in pycountry.subdivisions
            if suffix.startswith(r.name.casefold() + " ")
        }
        if regions:
            longest = max(regions)[0]
            return {c for n, c in regions if n == longest} == {country}
    words = re.findall(r"[^\W\d_]+", text)
    return any(
        places().get(" ".join(words[i : i + n])) == {country}
        for i in range(len(words))
        for n in (1, 2, 3)
    )


def candidates(fetcher, brand, shop, country):
    # Search the chain's article, including common disambiguation titles.
    titles = [("en", brand)]
    if shop in ("supermarket", "hypermarket"):
        titles.append(("en", brand + "_(supermarket)"))
        if country in [
            "AR",
            "BO",
            "CL",
            "CO",
            "CR",
            "CU",
            "DO",
            "EC",
            "ES",
            "GT",
            "HN",
            "MX",
            "NI",
            "PA",
            "PE",
            "PR",
            "PY",
            "SV",
            "UY",
            "VE",
        ]:
            titles[:0] = [("es", brand + "_(supermercado)"), ("es", brand)]
    seen = set()
    for lang, title in titles:
        address = f"https://{lang}.wikipedia.org/wiki/" + url.quote(
            title.replace(" ", "_"), safe="()"
        )
        page = BeautifulSoup(get(fetcher, address) or b"<html/>", "html.parser")
        for img in page.select('img[src*="/wikipedia/commons/thumb/"]'):
            name = url.unquote(url.urlsplit(img["src"]).path.split("/")[-2])
            plain = name.replace("_", " ").casefold()
            if (
                name in seen
                or not plain.endswith((".jpg", ".jpeg"))
                or not re.search(r"\b" + re.escape(brand.casefold()) + r"\b", plain)
            ):
                continue
            seen.add(name)
            if re.search(
                r"interior|checkout|truck|charger|pharmacy|distribution|solar|flota|logo|parking|gas station",
                plain,
            ):
                continue
            if not regional(plain, country):
                continue
            yield name


def source(fetcher, name):
    page = "https://commons.wikimedia.org/wiki/File:" + url.quote(name, safe=",()")
    html = BeautifulSoup(get(fetcher, page) or b"<html/>", "html.parser")
    author = html.select_one("#fileinfotpl_aut")
    link = html.select_one(".fullImageLink a[href]")
    licence = next(
        (
            s.get_text(strip=True)
            for s in html.select(".licensetpl_short")
            if re.fullmatch(
                r"CC0|CC BY(?:-SA)? [1-4]\.0|Public domain", s.get_text(strip=True)
            )
        ),
        None,
    )
    if not (link and licence and author):
        return None
    address = link["href"]
    if not address.startswith("https://upload.wikimedia.org/wikipedia/commons/"):
        return None
    credit = author.find_next_sibling("td")
    if not credit or not credit.get_text(strip=True):
        return None
    raw = get(fetcher, address)
    if not raw:
        return None
    with Image.open(io.BytesIO(raw), formats=["JPEG"]) as image:
        if image.width * image.height > 42000000:
            return None
        return (
            ImageOps.exif_transpose(image).convert("RGB"),
            credit.get_text(" ", strip=True)[:150],
            licence,
            page,
        )


def ocr(im, brand, mode="11"):
    buf = io.BytesIO()
    im.save(buf, "PNG")
    output = subprocess.run(
        ["tesseract", "stdin", "stdout", "--psm", mode, "tsv"],
        input=buf.getvalue(),
        capture_output=True,
        timeout=9,
        check=True,
        env={**os.environ, "OMP_THREAD_LIMIT": "1"},
    )
    for row in csv.DictReader(
        output.stdout.decode(errors="replace").splitlines(), delimiter="\t"
    ):
        if row["text"].casefold() == brand.casefold() and float(row["conf"]) >= 65:
            x, y, w, h = [int(row[k]) for k in ("left", "top", "width", "height")]
            if h >= 16 and w >= im.width * 0.07 and y < im.height * 0.75:
                return x, y, w, h
    return None


def round_panels(image):
    rgb = np.asarray(image)
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    mask = ((hsv[:, :, 1] > 85) & (hsv[:, :, 2] > 45)).astype("uint8")
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:12]:
        if len(contour) < 12:
            continue
        (x, y), (a, b), angle = cv2.fitEllipse(contour)
        if (
            a < 40
            or b > 2 * a
            or y > image.height * 0.75
            or not 0.9 < 4 * cv2.contourArea(contour) / (np.pi * a * b) < 1.1
        ):
            continue
        theta = np.radians(angle)
        R = np.array([[np.cos(theta), -np.sin(theta)], [np.sin(theta), np.cos(theta)]])
        M = R @ np.diag([360 / a, 360 / b]) @ R.T
        patch = cv2.warpAffine(rgb, np.column_stack([M, 192 - M @ [x, y]]), (384, 384))
        alpha = np.zeros((384, 384), np.uint8)
        cv2.circle(alpha, (192, 192), 181, 255, -1)
        yield Image.fromarray(np.dstack([patch, alpha]))


def extract(image, brand):
    image = image.copy()
    try:
        panel = repeated(image)
        line = (
            panel.resize((400, 400))
            .crop((40, 224, 360, 324))
            .convert("L")
            .point(lambda v: 255 if v < 150 else 0)
        )
        if ocr(line, brand, "7") or ocr(panel.resize((400, 400)), brand):
            return panel, "repeat"
    except ValueError:
        pass
    image.thumbnail((2100, 2100))
    box = ocr(image, brand)
    if box:
        x, y, w, h = box
        pad = round(0.12 * h)
        return image.crop(
            (
                max(0, x - pad),
                max(0, y - pad),
                min(image.width, x + w + pad),
                min(image.height, y + h + pad),
            )
        ), "wordmark"
    for index, panel in enumerate(round_panels(image)):
        if index >= 2:
            break
        for tilt in (0, 6, -6, 12, -12):
            aligned = panel.rotate(tilt, resample=Image.Resampling.BICUBIC)
            line = (
                aligned.convert("RGB")
                .crop((7, 122, 377, 262))
                .convert("L")
                .point(lambda v: 255 if v < 115 else 0)
            )
            if ocr(line, brand, "7"):
                return aligned, "round"
    return None


def search(fetcher, brand, shop, country, qid="", review=None):
    if not country or len(brand) < 3 or len(brand) > 64:
        return None
    for i, name in enumerate(candidates(fetcher, brand, shop, country)):
        if i >= 4:
            break
        try:
            photo = source(fetcher, name)
            if not photo:
                continue
            image, author, licence, page = photo
            pair = extract(image, brand)
            if review:
                review(image, page, author, licence, pair)
            if pair:
                panel, method = pair
                image = panel.convert("RGBA")
                return brands.Logo(
                    qid,
                    name,
                    image,
                    licence,
                    f"{author}, {page}, recorte {method}",
                    brands.panel_colour(image),
                )
        except (
            OSError,
            ValueError,
            Image.DecompressionBombError,
            cv2.error,
            subprocess.SubprocessError,
        ):
            continue
    return None


def fill(fetcher, stores, country, known, catalog, remote, limit=4):
    """Budget searches per chain, never per outlet. Skip disputed identities."""
    if not shutil.which("tesseract"):
        return []
    checked = set()
    results = []
    for tags in stores:
        key = brands.chain(tags)
        if not key or key in checked or key in catalog or not country:
            continue
        shop, _ = key
        if (
            shop not in brands.ANCHOR_SHOPS
            or len(known.get(key, ())) > 1
            or brands.branch_logo(tags, known, catalog, remote)
        ):
            continue
        if len(checked) >= limit:
            break
        checked.add(key)
        brand = " ".join(tags["brand"].split())
        if brand.isupper() and len(brand) > 3:
            brand = brand.title()
        qid = next(iter(known.get(key, ())), "")
        logo = search(fetcher, brand, shop, country, qid)
        if logo:
            logo.photograph = True
            catalog[key] = [logo]
        results.append(
            {"brand": brand, "country": country, "photo": logo.page if logo else None}
        )
    return results
