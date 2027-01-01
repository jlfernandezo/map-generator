"""Rebuild the public-domain OurAirports index from https://ourairports.com/data/runways.csv."""

import csv
import gzip
import sys
from pathlib import Path

with open(sys.argv[1], encoding="utf-8-sig") as source:
    rows = []
    for r in csv.DictReader(source):
        fields = (
            "airport_ident",
            "le_ident",
            "he_ident",
            "le_latitude_deg",
            "le_longitude_deg",
            "he_latitude_deg",
            "he_longitude_deg",
            "length_ft",
            "width_ft",
        )
        if r["closed"] == "0" and all(r[k] for k in fields):
            rows.append(",".join(r[k] for k in fields))
    path = Path(__file__).resolve().parents[2] / "mapgen" / "runways.csv.gz"
    path.write_bytes(gzip.compress(("\n".join(sorted(rows)) + "\n").encode(), mtime=0))
