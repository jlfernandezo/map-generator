"""Extract a repeated rectangular sign from an authorized storefront photo."""

import argparse
import base64
import io
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps


def repeated(image):
    """Look for two spatially independent, similarly coloured, detailed panels."""
    import cv2

    image = image.copy()
    image.thumbnail((1800, 1800))
    rgb = np.asarray(image.convert("RGB"))
    h, w = rgb.shape[:2]
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    candidates = []
    for threshold in (70, 120, 170):
        mask = ((hsv[:, :, 1] > threshold) & (hsv[:, :, 2] > 60)).astype("uint8")
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        contours, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        for c in sorted(contours, key=cv2.contourArea, reverse=True)[:60]:
            area = cv2.contourArea(c)
            if not 0.002 * h * w < area < 0.25 * h * w:
                continue
            q = cv2.approxPolyDP(c, 0.035 * cv2.arcLength(c, True), True)
            if len(q) != 4 or not cv2.isContourConvex(q):
                continue
            q = q.reshape(4, 2).astype("f")
            if q.min() < 2 or q[:, 0].max() >= w - 2 or q[:, 1].max() >= h - 2:
                continue
            top, bottom = np.split(q[q[:, 1].argsort()], 2)
            a, b = top[top[:, 0].argsort()]
            d, e = bottom[bottom[:, 0].argsort()]
            if min(d[1], e[1]) <= max(a[1], b[1]):
                continue
            width = round(max(np.linalg.norm(a - b), np.linalg.norm(d - e)))
            height = round(max(np.linalg.norm(a - d), np.linalg.norm(b - e)))
            if min(width, height) < 32 or not 0.3 < width / height < 6:
                continue
            mat = cv2.getPerspectiveTransform(
                np.float32([a, b, e, d]),
                np.float32(
                    [[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]]
                ),
            )
            patch = cv2.warpPerspective(rgb, mat, (width, height))
            small = cv2.resize(patch, (40, 40), interpolation=cv2.INTER_AREA).astype(
                float
            )
            if small[6:-6, 6:-6].std(axis=(0, 1)).mean() < 30:
                continue
            candidates.append((area, q.mean(0), width, height, small, patch))
    best = None
    for area, p, x, y, s, patch in candidates:
        for other, r, u, v, t, _ in candidates:
            if (
                area < other
                or abs(p[0] - r[0]) < (x + u) * 0.55
                or not 0.5 < x * v / (y * u) < 2
            ):
                continue
            error = np.abs(s - t).mean()
            if error < 32 and (best is None or area > best[0]):
                best = area, patch
    if best is None:
        raise ValueError(
            "No matching pair of signs. Use an approved crop with --panel."
        )
    return Image.fromarray(best[1])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("photo", type=Path)
    parser.add_argument("output", type=Path)
    for key in ("brand", "shop", "country", "credit"):
        parser.add_argument("--" + key, required=True)
    parser.add_argument("--qid", default="")
    parser.add_argument("--panel", action="store_true", help="Already cropped logo")
    args = parser.parse_args(argv)
    with Image.open(args.photo) as src:
        im = ImageOps.exif_transpose(src).convert("RGBA")
    if not args.panel:
        im = repeated(im)
    im.thumbnail((512, 512))
    buf = io.BytesIO()
    im.info.clear()
    im.save(buf, "PNG")
    rule = {
        "brand": args.brand,
        "shop": args.shop,
        "country": args.country.upper(),
        "credit": args.credit,
        "qid": args.qid,
        "png": base64.b64encode(buf.getvalue()).decode(),
    }
    data = json.loads(args.output.read_text()) if args.output.exists() else {}
    entries = data.setdefault("shop_signs", {}).setdefault("catalog", [])
    if rule not in entries:
        entries.append(rule)
    args.output.write_text(json.dumps(data, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
