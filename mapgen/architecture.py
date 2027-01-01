"""Route observations by mapped use and topology, independently of country."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Route:
    kind: str
    evidence: str
    confidence: str
    preserve: bool = True


def classify(tags, poly=None):
    building = tags.get("building")
    shop = tags.get("shop")
    if tags.get("building:part") not in (None, "no"):
        return Route("part", "building:part", "high")
    if building in ("roof", "carport") and tags.get("amenity") == "fuel":
        return Route("fuel", "covered fuel station", "high")
    for use in ("school", "hospital"):
        if building == use or tags.get("amenity") == use and building == "yes":
            return Route(use, "building or amenity", "high")
    if building == "clinic" or (building in ("yes", "public", "civic") and (
        tags.get("healthcare") in ("hospital", "clinic") or tags.get("amenity") in ("hospital", "clinic")
    )):
        return Route("hospital", "clinical building or use", "high")
    if building in ("church", "chapel", "cathedral", "basilica"):
        return Route("church", "building", "high")
    if building in ("stadium", "grandstand") or tags.get("leisure") == "stadium":
        return Route("stadium", "building or leisure", "high")
    if building in ("apartments", "residential", "flats", "condominium"):
        if poly is not None and (
            poly.interiors or poly.area < 0.9 * poly.convex_hull.area
        ):
            return Route(
                "residential_complex", "residential with courtyard or concavity", "high"
            )
        if balconies(tags) in ("continuous", "individual", "yes"):
            return Route(
                "residential_balconies", "residential and balcony tags", "high"
            )
        return Route("residential", "building", "high")
    if building == "mall" or shop == "mall":
        return Route("mall", "building or shop", "high")
    if building == "supermarket" or shop == "supermarket":
        return Route("supermarket", "building or shop", "high")
    if shop == "department_store" or building == "retail":
        return Route("retail", "shop or building", "medium")
    if poly is not None and (poly.interiors or poly.area < 0.9 * poly.convex_hull.area):
        return Route("complex", "courtyard or concavity", "medium")
    return Route("unclassified", "no specific use", "none", False)


def balconies(tags):
    explicit = tags.get("mapgen:balconies")
    if explicit in ("continuous", "individual", "none"):
        return explicit
    return {"no": "none", "yes": "yes"}.get(tags.get("balcony"))
