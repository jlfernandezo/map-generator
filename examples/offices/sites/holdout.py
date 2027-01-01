"""Escenas nuevas sin etiquetas adicionales, perfiles, dimensiones ni fotos de entrenamiento."""
import json
import sys
from pathlib import Path

from district import export

# Centros de los mapas de evaluación. El motor no recibe identificadores ni nombres.
CENTRES = {"CA": (43.64877, -79.38169), "DE": (50.11129, 8.67242), "AU": (-33.86664, 151.21105)}

if __name__ == "__main__":
    folder = Path(sys.argv[1])
    for code, centre in CENTRES.items():
        if export(code, folder, sys.argv[2:], centre=centre, radius=85, profile=False):
            raise SystemExit(1)
        model = json.loads((folder / (code + ".json")).read_text())
        print(code, model["stats"].get("office_sites", []), model["stats"]["building_details"].get("office_approximate", 0))
