"""Offline residential selection from a complete #41 CLI audit. No geometry importer here."""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import Point

from mapgen import osm
from mapgen.casas_registro import Register, decisions
from mapgen.geo import Projection


def bag(model, buildings, units, proj):
    """PDOK BAG OGC v2. Resolve both directions of each pand / verblijfsobject link."""
    by_id = {b["properties"]["identificatie"]: b for b in buildings}
    by_unit = {u["id"]: u for u in units}
    if len(by_id) != len(buildings) or len(by_unit) != len(units):
        raise ValueError("duplicate_registry_id")
    for item in model["features"]:
        buildings_in_feature = [o for o in item["CityObjects"].values() if o["type"] == "Building"]
        if len(buildings_in_feature) != 1:
            continue
        for key, obj in item["CityObjects"].items():
            if obj["type"] != "Building" or not key.startswith("NL.IMBAG.Pand."):
                continue
            code = key.removeprefix("NL.IMBAG.Pand.")
            b = by_id.get(code)
            if not b:
                continue
            p = b["properties"]
            addresses, points = [], []
            uses = set((p["gebruiksdoel"] or "").split(","))
            kind = ("residential" if uses == {"woonfunctie"} else "mixed" if "woonfunctie" in uses
                    else "nonresidential" if p["gebruiksdoel"] else "unknown")
            for link in p.get("verblijfsobject.href") or []:
                unit = by_unit.get(link.split("/")[-1])
                if not unit or not unit.get("geometry") or unit["geometry"]["type"] != "Point":
                    continue
                u = unit["properties"]
                if (u["status"] != "Verblijfsobject in gebruik" or u["hoofdadres_status"] != "Naamgeving uitgegeven"
                        or [h.split("/")[-1] for h in (u.get("pand.href") or [])] != [b["id"]]
                        or (kind == "residential" and u["gebruiksdoel"] != "woonfunctie")):
                    continue
                addresses.append(u["hoofdadres_identificatie"])
                lon, lat = unit["geometry"]["coordinates"][:2]
                points.append(Point(*proj.to_local(lat, lon)))
            yield key, Register("BAG", code, kind, tuple(addresses), tuple(points),
                                tuple(obj.get("children") or [key]), p.get("bouwjaar"),
                                units=p["aantal_verblijfsobjecten"], roof=obj["attributes"].get("b3_dak_type"),
                                active=(len(addresses) == p["aantal_verblijfsobjecten"]
                                        and p["status"] == "Pand in gebruik"))


def gwr(tree, cache, local):
    """Swiss GWR. EDID 0 only. Unresolved IDs remain absent."""
    for obj in tree.findall(".//{*}Building"):
        key = obj.get("{http://www.opengis.net/gml}id")
        code = obj.findtext('./*[@name="EGID"]/{*}value')
        if not code or not code.isdigit() or not (cache / f"gwr-{code}.json").exists():
            continue
        a = json.loads((cache / f"gwr-{code}.json").read_text())["feature"]["attributes"]
        if str(a["egid"]) != code or str(a["edid"]) != "0":
            continue
        kind = {1020: "residential", 1030: "mixed", 1040: "mixed", 1060: "nonresidential"}.get(a["gkat"], "unknown")
        address = str(a.get("egaid") or "")

        def point(x, y):
            return Point(local(np.array([[x, y, 0.]]))[0, :2])

        doors = ()
        if a.get("dkode") and a.get("dkodn") and a.get("doffadr") == 1:
            doors = ((address, point(a["dkode"], a["dkodn"])),)
        pts = (point(a["gkode"], a["gkodn"]),) if a.get("gkode") and a.get("gkodn") else ()
        parts = tuple(e.get("{http://www.opengis.net/gml}id") for e in obj.findall(".//{*}BuildingPart"))
        yield key, Register("GWR", code, kind, (address,), pts, parts or (key,), a.get("gbauj"),
                            doors, storeys=a.get("gastw"), units=a.get("ganzwhg"),
                            residential_primary=a["gkat"] == 1030 and a["gklas"] in (1110, 1121),
                            active=a["gstat"] == 1004 and a["doffadr"] == 1)


def adv(tree, data, proj, features, objects):
    """AdV CityGML 1.0 with cadastral reference, function and xAL address."""
    from collections import defaultdict
    import hashlib

    def address(value):
        return " ".join(value.casefold().split())

    nodes = defaultdict(list)
    owners = defaultdict(set)
    for way in data["elements"]:
        if way["type"] == "way" and way.get("tags", {}).get("building"):
            for node in way["nodes"]:
                owners[node].add(way["id"])
    for e in data["elements"]:
        t = e.get("tags", {})
        if e["type"] == "node" and t.get("addr:street") and t.get("addr:housenumber"):
            nodes[address(t["addr:street"] + " " + t["addr:housenumber"])].append(
                (e["id"], Point(*proj.to_local(e["lat"], e["lon"]))))
    matched = {o["source_id"]: o["osm_id"] for o in objects if o["status"] == "matched"}
    for b in tree.findall(".//{*}Building"):
        key = b.get("{http://www.opengis.net/gml}id")
        if key not in matched:
            continue
        ref = b.findtext("./{*}externalReference/{*}externalObject/{*}name")
        function = b.findtext("./{*}function")
        use = {"31001_1000": "residential", "31001_1100": "mixed"}.get(function, "unknown")
        names = [address(e.text) for e in b.findall(".//{*}ThoroughfareName") if e.text]
        f = features[matched[key]]
        tags = f.tags
        way = address(tags.get("addr:street", "") + " " + tags.get("addr:housenumber", ""))
        anchors = []
        if len(names) == 1 and (not way or way == names[0]):
            # A node that belongs to a single building way identifies the perimeter
            # even when it is not strictly inside. Never interpret it as a door.
            candidates = nodes[names[0]]
            if len(candidates) == 1:
                node, point = candidates[0]
                if owners[node] == {f.osm_id} and f.geom.covers(point):
                    anchors = [f.geom.representative_point()]
                elif not owners[node] and f.geom.contains(point):
                    anchors = [point]
            elif not candidates and way == names[0]:
                anchors = [f.geom.representative_point()]
        # A label hash serves only to detect duplicates, never as an official door ID.
        keys = tuple(hashlib.sha256(n.encode()).hexdigest() for n in names)
        yield key, Register("AdV", ref, use, keys, tuple(anchors), (key,),
                            roof=b.findtext("./{*}roofType"), address_link=len(anchors) == 1,
                            active=len(names) == 1 and len(anchors) == 1)


def select(folder, name, provider, *, check=None):
    from mapgen import citymodel  # available on #41
    from defusedxml import ElementTree
    meta = json.loads((folder / f"{name}after.json").read_text())
    proj = Projection(meta["origin"]["lat"], meta["origin"]["lon"])
    r = meta["options"]["radius"]
    manifest = folder / f"{name}-source.json"
    spec = json.loads(manifest.read_text())
    model = folder / spec["file"]
    objects = meta["city_model"]["objects"]
    solids = {s.identifier: s for s in citymodel.read(manifest, proj, shapely.box(-r, -r, r, r),
                                                      dict(rejected=Counter()))}
    data = json.loads((folder / f"{name}.osm.json").read_text())
    features = {f.osm_id: f for f in osm.parse_osm(data, proj) if f.kind == "building"}
    if provider == "bag":
        def pages(prefix):
            pages = [json.loads((folder / (prefix + ".json")).read_text())]
            while any(link["rel"] == "next" for link in pages[-1]["links"]):
                path = folder / f"{prefix}.{len(pages)+1}.json"
                pages.append(json.loads(path.read_text()))
            return [f for page in pages for f in page["features"]]
        doc = json.loads(model.read_text())
        records = dict(bag(doc, pages("pand"), pages("verblijfsobject"), proj))
    else:
        doc = ElementTree.parse(model)
        if provider == "adv":
            raw = json.loads((folder / f"{name}.full.json").read_text())
            records = dict(adv(doc, raw, proj, features, objects))
        else:
            records = dict(gwr(doc, folder, citymodel._projection("EPSG:2056", proj)))
    rows = decisions(objects, solids, records, features)
    from mapgen.casas_altura import improvement, protect_neighbours
    for obj in objects:
        key = obj["source_id"]
        if obj["status"] != "matched" or not rows[key]["accepted"]:
            continue
        row = rows[key]
        survey = check(solids[key], obj) if check else None
        issue = improvement(obj["previous_height_m"], obj["height_m"], survey)
        row.update(candidate=True, previous=obj["previous_height_m"], check=survey)
        if issue:
            row.update(accepted=False, reason=issue)
    protect_neighbours(rows, solids, features)
    allowed = {key for key, row in rows.items() if row["accepted"]}
    target = folder / (name + "-residential" + model.suffix)
    if provider == "bag":
        # 3DBAG provides self-contained CityJSONFeatures. Never include an extra building.
        doc["features"] = [f for f in doc["features"]
                           if len([k for k, o in f["CityObjects"].items() if o["type"] == "Building"]) == 1
                           and allowed.intersection(f["CityObjects"])]
        target.write_text(json.dumps(doc))
    else:
        root = doc.getroot()
        for member in root.findall("./{*}cityObjectMember"):
            buildings = member.findall("./{*}Building")
            if len(buildings) != 1 or buildings[0].get("{http://www.opengis.net/gml}id") not in allowed:
                root.remove(member)
        doc.write(target, encoding="utf-8", xml_declaration=True)
    spec.update(file=target.name, residential_register=provider, house_details={
        key: {k: row[k] for k in ("osm_id", "storeys", "entrance_xy_m", "classification")}
        for key, row in rows.items() if row["accepted"]})
    (folder / f"{name}-residential-source.json").write_text(json.dumps(spec))
    (folder / f"{name}-register.json").write_text(json.dumps(rows, indent=2))
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("name")
    parser.add_argument("provider", choices=["bag", "gwr", "adv"])
    print(Counter(row["reason"] for row in select(**vars(parser.parse_args())).values()))
