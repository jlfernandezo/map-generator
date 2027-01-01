"""Probe manually annotated regions of a public development panorama, never used for fitting."""
import argparse
import numpy as np
from PIL import Image

from mapgen.photo_alignment import vertical_mask


# SD rectangles in pixels, exclusive right and bottom. Fraction flagged is not semantic recall.
REGIONS = {
    "canopy": (1355, 428, 1425, 438),
    "support": (1345, 452, 1352, 470),
    "pump_area": (1684, 504, 1700, 534),
    "shop_front": (1590, 483, 1656, 510),
    "tree": (1559, 463, 1568, 533),
    "lamp": (1790, 438, 1798, 505),
    "car": (1441, 514, 1479, 528),
}

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("sd")
    args = parser.parse_args()
    with Image.open(args.sd) as image:
        if image.size != (2048, 1024):
            raise ValueError("Expected SD 2048 x 1024")
        mask = vertical_mask(np.asarray(image.convert("RGB")))
    for name, (x0, y0, x1, y1) in REGIONS.items():
        print(name, round(100 * mask[y0:y1, x0:x1].mean(), 1))
