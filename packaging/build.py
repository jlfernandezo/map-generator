"""Arma el ejecutable de mapgen para el sistema en que se corre (Windows, Linux o macOS).

    pip install . pyinstaller
    python packaging/build.py

Deja ``dist/mapgen`` (``dist/mapgen.exe`` en Windows): un solo archivo que no necesita Python instalado.
PyInstaller no compila para otro sistema: el de Windows se arma en Windows y el de Linux en Linux
(el flujo ``.github/workflows/ejecutables.yml`` hace ambos).
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    web = ROOT / "mapgen" / "web"
    command = [
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile", "--console", "--name", "mapgen",
        "--distpath", str(ROOT / "dist"), "--workpath", str(ROOT / "build" / "pyinstaller"), "--specpath", str(ROOT / "build"),
        # La interfaz web y sus bibliotecas van dentro del ejecutable, en la misma ruta que en el paquete.
        "--add-data", f"{web}{os.pathsep}mapgen/web",
        "--add-data", f"{web.parent / 'runways.csv.gz'}{os.pathsep}mapgen",
        "--add-data", f"{web.parent / 'apron_data.json'}{os.pathsep}mapgen",
        "--add-data", f"{ROOT / 'mapgen' / 'assets'}{os.pathsep}mapgen/assets",
        "--add-data", f"{web.parent / 'koppen_1991_2020.tif'}{os.pathsep}mapgen",
        "--collect-submodules", "mapgen",
        "--collect-data", "certifi",
        "--exclude-module", "tkinter", "--exclude-module", "matplotlib", "--exclude-module", "pytest",
        str(ROOT / "packaging" / "entry.py"),
    ]  # fmt: skip
    return subprocess.call(command, cwd=ROOT)


if __name__ == "__main__":
    sys.exit(main())
