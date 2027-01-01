"""Combinar dos vistas rectificadas en el plano del muro, reservando el control."""

import numpy as np
from PIL import Image, ImageFilter


def blur(array, radius):
    return np.asarray(
        Image.fromarray(np.uint8(np.clip(array, 0, 255))).filter(
            ImageFilter.GaussianBlur(radius)
        ),
        float,
    )


def register(a, b):
    """Desplazamiento local robusto. No permitir que una rama o auto se alinee solo."""
    h, w = a.shape[:2]
    x, y = blur(a.mean(2), 1), blur(b.mean(2), 1)
    padded = np.pad(y, ((4, 4), (12, 12)), mode="edge")
    costs = []
    shifts = []
    for dy in range(-4, 5, 2):
        for dx in range(-12, 13):
            delta = np.abs(x - padded[4 + dy : 4 + dy + h, 12 + dx : 12 + dx + w])
            costs.append(
                np.minimum(delta, 55).reshape(4, h // 4, 12, w // 12).mean((1, 3))
                + 0.35 * (abs(dx) + abs(dy))
            )
            shifts.append((dx, dy))
    field = np.asarray(shifts)[np.argmin(costs, axis=0)]
    # Un campo suave por columnas, no deformar el interior de cada ventana.
    dx, dy = [
        np.rint(
            np.interp(
                np.arange(w), np.arange(12) * w / 12 + w / 24, np.median(comp, axis=0)
            )
        ).astype(int)
        for comp in field.transpose(2, 0, 1)
    ]
    return b[
        np.clip(np.arange(h)[:, None] + dy, 0, h - 1),
        np.clip(np.arange(w) + dx, 0, w - 1),
    ]


def rectangles(im, other, mask, length, top):
    """Rectángulos con bordes sustentados por dos vistas. Profundidad sin medir."""
    h, w = mask.shape
    # Buscar componentes oscuros y bordes rectilíneos sin exigir ritmos repetidos.
    try:
        import cv2
    except ImportError:
        return None
    gray = np.uint8(im.mean(2))
    thresh = min(105, int(np.median(gray) * 0.72))
    binary = cv2.morphologyEx(
        np.uint8(gray < thresh), cv2.MORPH_CLOSE, np.ones((3, 2), np.uint8)
    )
    edges = cv2.morphologyEx(
        cv2.Canny(gray, 42, 105), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8)
    )
    chroma = im[:, :, 2].astype(int) - im[:, :, 0].astype(int)
    cool = cv2.morphologyEx(
        np.uint8(chroma > min(4, np.median(chroma) + 18)),
        cv2.MORPH_CLOSE,
        np.ones((3, 3), np.uint8),
    )
    proposals = []
    for bitmap in (binary, edges, cool):
        for contour in cv2.findContours(bitmap, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)[
            0
        ]:
            x, y, b, d = cv2.boundingRect(contour)
            if (
                min(x, y) < 2
                or x + b >= w - 1
                or b < 6
                or d < 10
                or not 0.48 <= b * length / w <= 5.5
                or not 0.58 <= d * top / h <= 3.5
            ):
                continue
            entry = y + d >= h - 3 and d * top / h > 1.72 and b * length / w >= 0.76
            if not entry and (y + d >= h - 3 or d * top / h > 2.65):
                continue
            if (
                mask[y : y + d, x : x + b].mean() < 0.8
                or cv2.contourArea(contour) < 0.56 * b * d
            ):
                continue

            def support(rgb):
                g = rgb.mean(2)
                vs = g[y : y + d, x : x + b]
                outside = [
                    g[y : y + d, x - 2 : x],
                    g[y : y + d, x + b : x + b + 2],
                    g[y - 2 : y, x : x + b],
                ]
                inside = [vs[:, :2], vs[:, -2:], vs[:2]]
                if not entry:
                    outside.append(g[y + d : y + d + 2, x : x + b])
                    inside.append(vs[-2:])
                return sum(
                    np.mean(np.abs(a - c)) >= 14 for a, c in zip(outside, inside)
                )

            count = min(support(im), support(other))
            if count < (2 if entry else 3):
                continue
            if (
                not entry
                and np.median(gray[y : y + d, x : x + b]) > np.median(gray) + 12
            ):
                continue
            proposals.append((count, b * d, x, y, b, d, entry))
    out = []
    occupied = np.zeros_like(mask)
    for _, _, x, y, b, d, entry in sorted(proposals, reverse=True):
        if occupied[y : y + d, x : x + b].any():
            continue
        occupied[y : y + d, x : x + b] = True
        out.append([x / w, (x + b) / w, 0 if entry else 1 - (y + d) / h, 1 - y / h])
        if len(out) >= 48:
            break
    return out


def combine(a, b, length, top):
    """Mosaico ponderado por consistencia local. El fondo neutro no cuenta como observado."""
    registered = register(a, b)
    h, w = a.shape[:2]
    diff = np.abs(blur(a, 1.4) - blur(registered, 1.4)).mean(2)
    mask = blur(np.minimum(diff, 95), 4) < 39
    # Descartar cielo, vegetación, extremos con riesgo de tomar el predio contiguo.
    for view in [a, registered]:
        r, g, blue = view.astype(float).transpose(2, 0, 1)
        bad = ((g > r + 14) & (g > blue + 12)) | (
            (blue > r + 35) & (blue > g + 12) & (blue > 155)
        )
        mask &= blur(bad * 255, 3) < 85
    margin = round(w * min(0.18, max(0.12, 1.85 / length)))
    mask[:, :margin] = False
    mask[:, -margin:] = False
    weight = np.clip((40 - diff) / 90, 0, 0.45)[:, :, None]
    fused = a * (1 - weight) + registered * weight
    if mask.mean() < 0.35:
        return None
    colour = np.median(fused[mask], axis=0)
    # Transición de baja frecuencia en zonas no observadas, sin copiar huecos.
    alpha = (blur(mask * 255, 7) / 255)[:, :, None]
    # Las pequeñas discrepancias se rellenan únicamente con color difuso local.
    footprint = blur(mask * 255, 8)[:, :, None] / 255
    local = blur(fused * mask[:, :, None], 8) / np.maximum(footprint, 0.2)
    base = np.where(mask[:, :, None], fused, np.where(footprint > 0.2, local, colour))
    blend = np.uint8(np.clip(alpha * base + (1 - alpha) * colour, 0, 255))
    boxes = rectangles(a, registered, mask, length, top)
    return (
        blend,
        mask,
        dict(
            coverage=round(float(mask.mean()), 3),
            observed_columns=round(float((mask.mean(0) > 0.5).mean()), 3),
            openings=boxes or [],
            detector="contours" if boxes is not None else "unavailable",
            median_rgb=colour.tolist(),
            fill_confidence="low",
            depth="estimated",
        ),
    )


def check_extension(texture, mask, control, margin, previous_colour):
    """Error RGB fuera de la banda inicial. No alinear ni ajustar con el control."""
    size = mask.shape[1]
    x = (np.arange(size) + 0.5) / size
    extra = mask & ((x < margin) | (x > 1 - margin))
    result = {"added_area": round(float(extra.mean()), 3)}
    if extra.any():
        target = control[extra].astype(float)
        result.update(
            mosaic_mae=round(float(np.abs(texture[extra] - target).mean()), 2),
            plain_mae=round(float(np.abs(previous_colour - target).mean()), 2),
        )
    return result
