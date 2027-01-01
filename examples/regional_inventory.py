"""Independent municipal open data. Generate OSM-only first, compare to the withheld CSV later."""
import csv
import json
from pathlib import Path
import sys
from urllib.parse import urlencode
from regional_trees import download, run

NPARKS = "d_644ff187b6d14d6316f47284a4a6c81f"
MELBOURNE = "trees-with-species-and-dimensions-urban-forest"


def records(folder, country):
    if country == "SG":
        path = folder / "heritage"
        if not path.exists():
            url = f"https://api-open.data.gov.sg/v1/public/api/datasets/{NPARKS}/poll-download"
            from urllib.request import urlopen
            with urlopen(url, timeout=60) as response:
                download(path, json.load(response)["data"]["url"])
        for item in json.loads(path.read_text())["features"]:
            lon, lat = item["geometry"]["coordinates"]
            row = item["properties"]
            parts = row["NAME"].split()
            # Only these two binomials were checked against NParks in the test area.
            name = " ".join(parts[:2])
            if name in ("Samanea saman", "Libidibia ferrea"):
                yield [row["HT"], lat, lon, parts[0], name, f"NParks Heritage Trees https://data.gov.sg/datasets/{NPARKS}/view",
                       "Singapore-Open-Data-Licence"]
    else:
        query = urlencode(dict(where="within_distance(geolocation,geom'POINT(144.974 -37.812)',250m)"))
        url = f"https://data.melbourne.vic.gov.au/api/explore/v2.1/catalog/datasets/{MELBOURNE}/exports/json?"
        for row in json.loads(download(folder / "meldata", url + query).read_text()):
            yield [row["com_id"], row["latitude"], row["longitude"], row["genus"], row["scientific_name"],
                   f"City of Melbourne https://data.melbourne.vic.gov.au/explore/dataset/{MELBOURNE}/", "CC-BY-4.0"]


def review(folder, out, country, lat, lon, bbox, radius, snapshot):
    extra = []
    if "--inventory" in sys.argv:
        path = folder / (country + ".csv")
        with path.open("w", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow("id lat lon genus species source license".split())
            writer.writerows(records(folder, country))
        extra = ["--tree-inventory", str(path)]
    run(folder, out, country, lat, lon, bbox, extra, radius, snapshot)


if __name__ == "__main__":
    folder, out = map(Path, sys.argv[1:3])
    for path in (folder, out):
        path.mkdir(parents=True, exist_ok=True)
    review(folder, out, "SG", 1.29051, 103.8538, "103.8525,1.2892,103.8551,1.2918", 105, "padang")
    review(folder, out, "AU", -37.812, 144.974, "144.969,-37.815,144.979,-37.809", 165, "mel")
