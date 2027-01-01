"""Local, offline silhouette observations for mapgen volumes."""

import hashlib
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps


class Unresolved(ValueError):
    """The observation is insufficient to change map geometry."""


def segmenter(model):
    import cv2

    if (
        hashlib.sha256(Path(model).read_bytes()).hexdigest()
        != "309c8469258dda742793dce0ebea8e6dd393174f89934733ecc8b14c76f4ddd8"
    ):
        raise ValueError("Expected u2netp.onnx from rembg v0.0.0")
    net = cv2.dnn.readNetFromONNX(str(model))

    def segment(image):
        a = np.asarray(image.resize((320, 320)), dtype=float)
        x = (a / max(a.max(), 1) - [0.485, 0.456, 0.406]) / [0.229, 0.224, 0.225]
        net.setInput(x.transpose(2, 0, 1)[None].astype("f"))
        return net.forward(net.getUnconnectedOutLayersNames())[0].squeeze()

    return segment


def observe(image, probability):
    """Measure a dominant central silhouette; keep the mask for validation."""
    import cv2

    mask = (probability >= 0.65).astype("uint8")
    _, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
    if len(stats) < 2:
        raise Unresolved("No foreground")
    k = 1 + stats[1:, 4].argmax()
    x, y, w, h, area = stats[k].tolist()
    rows, cols = mask.shape
    if min(x, y, cols - x - w, rows - y - h) < 1 or h < rows * 0.42 or w < cols * 0.06:
        raise Unresolved("Clipped or too small")
    if area < 0.83 * mask.sum() or abs(x + w / 2 - cols / 2) > 0.19 * cols:
        raise Unresolved("Ambiguous subject")
    component = labels == k
    crop = component[y : y + h]
    left = crop.argmax(1)
    right = cols - crop[:, ::-1].argmax(1)
    widths = right - left
    mid = np.median((left + right) / 2)
    certainty = float(area / max(1, (probability > 0.35).sum()))
    if (
        certainty < 0.76
        or area < 0.90 * widths.sum()
        or np.median(abs(left + right - 2 * mid)) > 0.21 * w
    ):
        raise Unresolved("Unstable boundary, gaps or asymmetric subject")
    span = float(np.percentile(widths, 98))
    if w > span * 1.35:
        raise Unresolved("Possible foreground obstruction")
    rgb = np.asarray(image.resize((cols, rows)))[y : y + h]
    colors = np.array(
        [np.median(line[inside], axis=0) for line, inside in zip(rgb, crop)]
    )
    return dict(
        mask=component,
        centre=float(mid),
        span=span,
        top=y,
        height=h,
        stability=certainty,
        widths=np.minimum(widths / span, 1),
        colors=colors,
    )


def read(path, segment):
    with Image.open(path) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
    return observe(image, segment(image))
