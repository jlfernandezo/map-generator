"""Compare generated metadata to independent tree surveys, in projected metres."""
from collections import Counter
import csv
import json
import math
from pathlib import Path
import sys

from mapgen.geo import Projection


def report(path, inventory):
    model = json.loads(path.read_text())
    trees = model["trees"]
    provenance = model.get("tree_evidence", [{} for _ in trees])
    positions = Counter(p.get("position") for p in provenance)
    stems = [i for i, row in enumerate(trees) if row[4] != "shrub"]
    area = model["size_m"] ** 2 / 10000
    print(path, len(stems), "stems", round(len(stems) / area, 2), "/ha", positions,
          "species", sum("species" in p for p in provenance), "MB", model["stats"]["file_mb"])
    if path.stem not in ("fr", "AU", "SG"):
        return
    proj = Projection(model["origin"]["lat"], model["origin"]["lon"])
    reference = {}
    for r in csv.DictReader(inventory.open()):
        x, y = proj.to_local(float(r["lat"]), float(r["lon"]))
        if max(abs(x), abs(y)) < model["size_m"] / 2:
            reference[r["id"]] = (x, -y, r["species"], r["genus"])
    pairs = []
    for key, (x, z, _, _) in reference.items():
        for i in stems:
            d = math.hypot(trees[i][0]-x, trees[i][2]-z)
            if d <= 2:
                pairs.append((d, key, i))
    used, found, distances = set(), set(), []
    classes, species = [], []
    for d, key, i in sorted(pairs):
        if key in used or i in found:
            continue
        used.add(key)
        found.add(i)
        distances.append(d)
        _, _, name, genus = reference[key]
        if genus in ("Phoenix", "Washingtonia", "Chamaerops"):
            classes.append(trees[i][4] == "palm")
        elif genus in ("Taxus", "Pinus", "Cedrus", "Picea", "Taxodium"):
            classes.append(trees[i][4] == "conifer")
        elif genus in ("Arbutus", "Carpinus", "Celtis", "Gleditsia", "Hippophae", "Ligustrum", "Magnolia",
                       "Platanus", "Populus", "Quercus", "Prunus", "Koelreuteria", "Broussonetia", "Syzygium", "Pistacia",
                       "Ficus", "Elaeocarpus", "Ulmus", "Acer", "Corymbia", "Agonis", "Stenocarpus", "Samanea", "Libidibia"):
            classes.append(trees[i][4] == "broadleaf")
        if name and provenance[i].get("species"):
            species.append(provenance[i]["species"].replace("×", "x") == name)
    print("coverage", len(used), "/", len(reference), "mean m", round(sum(distances)/len(distances), 4) if distances else None,
          "class", sum(classes), "/", len(classes), "species", sum(species), "/", len(species))


if __name__ == "__main__":
    for folder in sys.argv[2:]:
        for country in ("cl", "sg", "fr", "SG", "AU"):
            file = Path(folder) / (country + ".json")
            if file.exists():
                survey = Path(sys.argv[1])
                if country in ("SG", "AU"):
                    survey = survey.with_name(country + ".csv")
                    if not survey.exists():
                        continue
                report(file, survey)
