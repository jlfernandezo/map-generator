"""Interfaz web local: mapa para elegir el punto, avance y vista previa 3D."""

from __future__ import annotations

import hashlib
import json
import mimetypes
import threading
import urllib.parse
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np

from . import corridor
from .scene import MAX_RADIUS, Options, generate

WEB_DIR = Path(__file__).parent / "web"
VENDOR_DIR = WEB_DIR / "vendor"
# Tipos fijos: la tabla del sistema (el registro de Windows, por ejemplo) a veces trae «text/plain» para .js,
# y el navegador se niega a cargar un módulo con ese tipo.
STATIC_TYPES = {
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".png": "image/png",
    ".md": "text/markdown; charset=utf-8",
    "": "text/plain; charset=utf-8",  # LICENSE
}
BOOL_OPTIONS = ("buildings", "roads", "water", "trees", "flat", "collision", "furniture", "photos", "barriers", "rails", "night_lights", "offline", "instancing", "parked_cars", "traffic", "pedestrians", "front_yards")
GROUND_MODES = ("tiled", "catalog", "satellite")
NUMBER_OPTIONS = {"resolution": (0.1, 20.0), "terrain_step": (1.0, 50.0), "light_temperature": (1800.0, 8000.0)}


class Jobs:
    """Cola de un solo trabajador: las generaciones corren de a una."""

    def __init__(self, output_dir: str, cache_dir: str, rules_path: str | None = None, models_dir: str | None = None):
        self.output_dir = Path(output_dir)
        self.cache_dir = cache_dir
        self.rules_path, self.models_dir = rules_path, models_dir
        self.jobs: dict[str, dict] = {}
        self.lock = threading.Lock()
        self.busy = threading.Lock()

    def submit(self, payload: dict) -> str:
        strip = corridor_request(payload["corridor"]) if payload.get("corridor") else None
        lat, lon, radius = float(payload.get("lat", 0)), float(payload.get("lon", 0)), float(payload.get("radius", 300))
        if strip is None and not (-85 <= lat <= 85 and -180 <= lon <= 180 and 20 <= radius <= MAX_RADIUS):
            raise ValueError(f"Coordenadas o radio fuera de rango (radio entre 20 y {MAX_RADIUS:.0f} m)")
        name = f"map_{lat:.5f}_{lon:.5f}_{radius:.0f}m.glb".replace("-", "m")
        if strip is not None:
            # Una carpeta por trazado y medidas: repetir la misma petición continúa una corrida interrumpida.
            corridor.plan(strip["lines"], strip["origin"], strip["width"], strip["chunk"], skip=strip["skip"])  # avisa ahora si algo no calza
            name = "corredor_" + hashlib.sha1(json.dumps(payload["corridor"], sort_keys=True).encode()).hexdigest()[:10]
        opts = Options(lat=lat, lon=lon, radius=radius, output=str(self.output_dir / name), cache_dir=self.cache_dir,
                       rules_path=self.rules_path, models_dir=self.models_dir)  # fmt: skip
        for key in BOOL_OPTIONS:
            if key in payload:
                setattr(opts, key, bool(payload[key]))
        if payload.get("visual") in ("low", "medium", "high", "ultra"):
            opts.visual = payload["visual"]
        if payload.get("ground") in GROUND_MODES:
            opts.ground = payload["ground"]
        elif payload.get("satellite"):  # versiones anteriores de la interfaz
            opts.ground = "satellite"
        token = payload.get("mapillary_token")
        if token:  # lo ingresa cada persona; no se guarda ni se devuelve
            if not isinstance(token, str) or len(token) > 300 or not token.isprintable() or " " in token:
                raise ValueError("El token de Mapillary no tiene un formato válido")
            opts.mapillary_token = token
        for key, (low, high) in NUMBER_OPTIONS.items():
            if key in payload:
                setattr(opts, key, min(high, max(low, float(payload[key]))))
        job_id = uuid.uuid4().hex[:12]
        with self.lock:
            self.jobs[job_id] = {"status": "queued", "progress": 0.0, "message": "En cola"}
        threading.Thread(target=self._run, args=(job_id, opts, name, strip), daemon=True).start()
        return job_id

    def _update(self, job_id: str, **fields) -> None:
        with self.lock:
            self.jobs[job_id].update(fields)

    def _run(self, job_id: str, opts: Options, name: str, strip: dict | None = None) -> None:
        with self.busy:
            self._update(job_id, status="running", message="Iniciando")
            try:
                if strip is not None:
                    index = corridor.generate_corridor(opts, strip["lines"], strip["width"], strip["chunk"], strip["origin"], strip["skip"],
                                                       progress=lambda f, m: self._update(job_id, progress=f, message=m))  # fmt: skip
                    index.update(corridor=True, base_url=f"/files/{name}/", index_url=f"/files/{name}/{corridor.INDEX}", folder=str(self.output_dir / name))
                    self._update(job_id, status="done", progress=1.0, message="Listo", summary=index)
                    return
                summary = generate(opts, lambda f, m: self._update(job_id, progress=f, message=m))
                summary["glb_url"] = f"/files/{name}"
                summary["metadata_url"] = f"/files/{name[:-4]}.json"
                self._update(job_id, status="done", progress=1.0, message="Listo", summary=summary)
            except Exception as exc:  # el error se muestra en la interfaz
                self._update(job_id, status="error", message=str(exc) or type(exc).__name__)

    def get(self, job_id: str) -> dict | None:
        with self.lock:
            job = self.jobs.get(job_id)
            return dict(job) if job else None


def corridor_request(data: dict) -> dict:
    """Lo que la interfaz manda para un corredor: el texto del trazado y sus medidas, ya revisados."""
    text = data.get("path")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Falta el trazado del corredor")
    width, chunk = float(data.get("width", 200)), float(data.get("chunk", 400))
    if not (10 <= width <= 2000 and 50 <= chunk <= 5000):
        raise ValueError("El ancho va de 10 a 2000 m por lado y el largo de cada tramo, de 50 a 5000 m")
    origin = None
    if str(data.get("origin") or "").strip():
        try:
            lat, lon = (float(v) for v in str(data["origin"]).replace(";", ",").split(","))
        except ValueError:
            raise ValueError("El origen se escribe LAT,LON, por ejemplo -33.4372,-70.6506") from None
        if not (-85 <= lat <= 85 and -180 <= lon <= 180):
            raise ValueError("El origen está fuera de rango")
        origin = (lat, lon)
    return {"lines": corridor.parse_path(text), "width": width, "chunk": chunk, "origin": origin, "skip": corridor.parse_ranges(str(data.get("skip") or ""))}


def corridor_preview(data: dict) -> dict:
    """La franja y sus tramos, en latitud y longitud, para dibujarlos sobre el mapa antes de generar."""
    from .geo import Projection

    strip = corridor_request(data)
    layout = corridor.plan(strip["lines"], strip["origin"], strip["width"], strip["chunk"], skip=strip["skip"])
    proj = Projection(*layout.origin)

    def rings(geom) -> list:
        out = []
        for poly in getattr(geom, "geoms", [geom]):
            lat, lon = proj.to_geo(*np.asarray(poly.exterior.simplify(1.0).coords).T)
            out.append([[round(float(a), 6), round(float(b), 6)] for a, b in zip(lat, lon)])
        return out

    lines = []
    for line in layout.lines:
        lat, lon = proj.to_geo(*np.asarray(line.coords).T)
        lines.append([[round(float(a), 6), round(float(b), 6)] for a, b in zip(lat, lon)])
    return {
        "origin": {"lat": layout.origin[0], "lon": layout.origin[1]},
        "length_m": round(layout.length, 1),
        "area_km2": round(layout.strip.area / 1e6, 3),
        "lines": lines,
        "pieces": [{"id": part.name, "from_m": part.start, "to_m": part.end, "rings": rings(part.clip)} for part in layout.parts],
    }


def output_file(root: Path, path: str) -> Path | None:
    """Archivo de la carpeta de salida para una ruta ``/files/...``: un mapa suelto o algo dentro de la carpeta de un corredor."""
    parts = urllib.parse.unquote(path).split("/")[2:]
    if not parts or len(parts) > 3 or any(part in ("", ".", "..") or "\\" in part or ":" in part for part in parts):
        return None
    if not parts[0].startswith("map_" if len(parts) == 1 else "corredor_") or corridor.STATE in parts:
        return None
    target = root.joinpath(*parts)
    return target if target.is_file() and root.resolve() in target.resolve().parents else None


def vendor_file(path: str) -> tuple[Path, str] | None:
    """Archivo y tipo de una ruta ``/vendor/...`` (Leaflet y three.js, incluidos en el paquete); ``None`` si no existe.

    Solo sirve lo que está dentro de la carpeta ``vendor`` y con una extensión conocida."""
    parts = urllib.parse.unquote(path).split("/")[2:]
    if not parts or any(part in ("", ".", "..") or "\\" in part or ":" in part for part in parts):
        return None
    target = VENDOR_DIR.joinpath(*parts)
    ctype = STATIC_TYPES.get(target.suffix.lower())
    if ctype is None or not target.is_file() or VENDOR_DIR.resolve() not in target.resolve().parents:
        return None
    return target, ctype


def make_handler(jobs: Jobs):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):  # silencioso
            pass

        def _send(self, status: int, body: bytes, ctype: str, cache: str = "no-store") -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, data: dict) -> None:
            self._send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if path in ("/", "/index.html"):
                self._send(200, (WEB_DIR / "index.html").read_bytes(), "text/html; charset=utf-8")
            elif path.startswith("/vendor/"):
                found = vendor_file(path)
                if found:  # no cambian entre generaciones: el navegador puede guardarlas un rato
                    self._send(200, found[0].read_bytes(), found[1], cache="max-age=3600")
                else:
                    self._json(404, {"error": "No encontrado"})
            elif path.startswith("/api/jobs/"):
                job = jobs.get(path.rsplit("/", 1)[1])
                self._json(200 if job else 404, job or {"error": "Trabajo no encontrado"})
            elif path.startswith("/files/"):
                target = output_file(jobs.output_dir, path)  # nada fuera de la carpeta de salida
                if target is not None:
                    name = target.name
                    ctype = "model/gltf-binary" if name.endswith(".glb") else mimetypes.guess_type(name)[0] or "application/octet-stream"
                    self._send(200, target.read_bytes(), ctype)
                else:
                    self._json(404, {"error": "Archivo no encontrado"})
            else:
                self._json(404, {"error": "No encontrado"})

        def do_POST(self):
            if self.path not in ("/api/generate", "/api/corridor/preview"):
                self._json(404, {"error": "No encontrado"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(min(length, 4 * 1024 * 1024)) or b"{}")  # un trazado de 30 km cabe de sobra
                if self.path == "/api/corridor/preview":
                    self._json(200, corridor_preview(payload))
                else:
                    self._json(200, {"job": jobs.submit(payload)})
            except (ValueError, KeyError, TypeError) as exc:
                self._json(400, {"error": str(exc)})

    return Handler


def serve(
    host: str = "127.0.0.1",
    port: int = 8765,
    output_dir: str = "output",
    cache_dir: str = ".mapgen-cache",
    rules_path: str | None = None,
    models_dir: str | None = None,
    open_browser: bool = False,
) -> None:
    jobs = Jobs(output_dir, cache_dir, rules_path, models_dir)
    httpd = ThreadingHTTPServer((host, port), make_handler(jobs))
    shown = "localhost" if host in ("127.0.0.1", "::1", "localhost") else host
    url = f"http://{shown}:{port}"
    print(f"mapgen está funcionando en este equipo: {url}")
    print("Si el navegador no se abre solo, pega esa dirección en él. Ctrl+C para salir.")
    if open_browser:
        import threading
        import webbrowser

        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
