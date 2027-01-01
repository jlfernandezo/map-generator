"""Make a plate with true projected outlines, frontage and matched Blender views."""
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from mapgen import temples
from mapgen.geo import Projection
from mapgen.osm import parse_osm

root = Path(__file__).parent
sites = json.loads((root/"footprints.json").read_text())
tags = json.loads((root/"rules.json").read_text())["tags"]
canvas = Image.new("RGB", (1496, 1540), "#f4f6f7")
draw = ImageDraw.Draw(canvas)


def label(x, y, text, size=21, color="#183342"):
    draw.text((x, y), text, font=ImageFont.truetype("DejaVuSans.ttf", size), fill=color)


label(22, 16, "Templos   /   aproximaciones 3D", 32)
label(280, 73, "01    Base 4f2475f")
label(880, 73, "02    Con datos de fachada y remates")
label(22, 73, "Planta OSM")
for i, (code, city) in enumerate([("CL", "Castro"), ("GB", "Londres"), ("NZ", "Christchurch")]):
    y = 114 + 460*i
    site = sites[code]
    way = site["way"]
    item, = parse_osm({"elements": [way]}, Projection(site["lat"], site["lon"]))
    shape = item.geom.simplify(.15)
    direction = temples.bearing(tags[f"way/{way['id']}"]["entrance:direction"])
    _, _, length, centre, _, axis = temples.faces(shape, direction, None)[0]
    label(22, y+20, city, 25)
    label(22, y+60, way["tags"]["name"], 17)
    label(22, y+92, f"way/{way['id']}", 16)
    scale = 175/max(shape.bounds[2]-shape.bounds[0], shape.bounds[3]-shape.bounds[1])

    def project(pt):
        return (135+pt[0]*scale, y+236-pt[1]*scale)

    draw.polygon([project(pt) for pt in shape.exterior.coords], "#c6d9df", "#356170", width=3)
    draw.line([project(centre+sign*axis*length/2) for sign in (-1, 1)], "#b04722", width=6)
    label(22, y+350, "Frente estimado", 18, "#b04722")
    label(22, y+386, "N ↑     10 m", 16)
    draw.line([(22, y+417), (22+10*scale, y+417)], "#183342", width=4)
    for j, directory in enumerate(sys.argv[1:3]):
        canvas.paste(Image.open(Path(directory)/(code+".png")), (276+606*j, y))
label(22, 1500, "Huellas © colaboradores de OpenStreetMap · ODbL     /     Misma cámara y escala en cada par · entorno simulado", 18)
canvas.save(root/"comparison.jpg", quality=91)
