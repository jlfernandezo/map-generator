"""Prueba el ejecutable ya armado: levanta la interfaz web y pide la página y sus bibliotecas.

    python packaging/smoke.py dist/mapgen

No usa internet: solo comprueba que el ejecutable arranca y trae dentro lo que necesita.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import time
import urllib.request

PORT = 8791
PAGES = ("/", "/vendor/leaflet/leaflet.js", "/vendor/leaflet/leaflet.css", "/vendor/three/build/three.module.min.js")


def main() -> int:
    exe = sys.argv[1]
    with tempfile.TemporaryDirectory() as tmp:
        server = subprocess.Popen([exe, "serve", "--port", str(PORT), "--output-dir", tmp + "/out", "--cache-dir", tmp + "/cache"])
        try:
            for attempt in range(40):  # el primer arranque de un ejecutable de un solo archivo tarda en desempacar
                try:
                    urllib.request.urlopen(f"http://127.0.0.1:{PORT}/", timeout=2).read()
                    break
                except OSError:
                    time.sleep(0.5)
            else:
                print("La interfaz web no respondió")
                return 1
            for page in PAGES:
                body = urllib.request.urlopen(f"http://127.0.0.1:{PORT}{page}", timeout=10).read()
                if len(body) < 1000:
                    print(f"{page}: respuesta demasiado corta")
                    return 1
                print(f"{page}: {len(body)} bytes")
        finally:
            server.terminate()
            server.wait(timeout=20)
    print("Ejecutable en orden")
    return 0


if __name__ == "__main__":
    sys.exit(main())
