"""Empaquetado: bibliotecas web incluidas, versión única y ``mapgen doctor``. Nada de esto usa la red."""

import io
import json
import re
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest
from PIL import Image

import mapgen
from mapgen import cli, doctor, server
from mapgen.fetch import USER_AGENT, FetchError
from mapgen.osm import OVERPASS_URLS

ROOT = Path(__file__).parent.parent
WEB = Path(server.__file__).parent / "web"
INDEX = (WEB / "index.html").read_text(encoding="utf-8")
# ruta servida -> comienzo del tipo de contenido
VENDORED = {
    "/vendor/leaflet/leaflet.js": "text/javascript",
    "/vendor/leaflet/leaflet.css": "text/css",
    "/vendor/leaflet/images/layers.png": "image/png",
    "/vendor/leaflet/images/layers-2x.png": "image/png",
    "/vendor/leaflet/images/marker-icon.png": "image/png",
    "/vendor/leaflet/images/marker-icon-2x.png": "image/png",
    "/vendor/leaflet/images/marker-shadow.png": "image/png",
    "/vendor/leaflet/LICENSE": "text/plain",
    "/vendor/three/build/three.module.min.js": "text/javascript",
    "/vendor/three/examples/jsm/loaders/GLTFLoader.js": "text/javascript",
    "/vendor/three/examples/jsm/controls/OrbitControls.js": "text/javascript",
    "/vendor/three/examples/jsm/utils/BufferGeometryUtils.js": "text/javascript",
    "/vendor/three/LICENSE": "text/plain",
}


def _pyproject() -> dict:
    tomllib = pytest.importorskip("tomllib")  # viene con Python desde la versión 3.11
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def _local_references(html: str) -> list[str]:
    """Todo lo que la página carga como código o estilo: etiquetas, mapa de importación e ``import`` del módulo."""
    refs = re.findall(r"<script[^>]*\bsrc=[\"']([^\"']+)", html) + re.findall(r"<link[^>]*\bhref=[\"']([^\"']+)", html)
    for block in re.findall(r"<script type=\"importmap\">(.*?)</script>", html, re.S):
        refs += list(json.loads(block)["imports"].values())
    return refs


def test_vendored_files_exist_with_their_licences():
    for path in VENDORED:
        target = WEB / path.lstrip("/")
        assert target.is_file() and target.stat().st_size > 500, path
    assert "BSD 2-Clause" in (WEB / "vendor/leaflet/LICENSE").read_text(encoding="utf-8")
    assert "MIT License" in (WEB / "vendor/three/LICENSE").read_text(encoding="utf-8")
    assert 'version="1.9.4"' in (WEB / "vendor/leaflet/leaflet.js").read_text(encoding="utf-8")
    assert 'const t="160"' in (WEB / "vendor/three/build/three.module.min.js").read_text(encoding="utf-8")[:400]


def test_index_loads_no_code_or_styles_from_outside():
    refs = _local_references(INDEX)
    assert len(refs) >= 4  # hoja de estilo y código de Leaflet, three y sus complementos
    for ref in refs:
        assert ref.startswith("/vendor/"), f"{ref} no viene dentro del paquete"
    for cdn in ("unpkg.com", "jsdelivr", "cdnjs", "esm.sh", "skypack"):
        assert cdn not in INDEX
    assert not re.search(r"\b(?:from|import)\s*\(?\s*[\"']https?://", INDEX)
    assert not re.search(r"@import|url\(\s*[\"']?https?://", INDEX)


def test_every_import_of_the_page_resolves_to_a_vendored_file():
    imports = {}
    for block in re.findall(r"<script type=\"importmap\">(.*?)</script>", INDEX, re.S):
        imports.update(json.loads(block)["imports"])
    assert (WEB / imports["three"].lstrip("/")).is_file()
    addons = re.findall(r"from '(three/addons/[^']+)'", INDEX)
    assert addons
    pending = [WEB / (imports["three/addons/"] + name[len("three/addons/"):]).lstrip("/") for name in addons]
    seen = set()
    while pending:  # los complementos importan a otros con rutas relativas: también tienen que estar
        module = pending.pop()
        if module in seen:
            continue
        seen.add(module)
        assert module.is_file(), f"falta {module.relative_to(WEB)}"
        for spec in re.findall(r"^\s*(?:import|export)\b[^;]*?\bfrom\s*'([^']+)'", module.read_text(encoding="utf-8"), re.M | re.S):
            assert spec == "three" or spec.startswith("."), spec
            if spec.startswith("."):
                pending.append((module.parent / spec).resolve())
    # Las imágenes que pide la hoja de estilo de Leaflet
    css = (WEB / "vendor/leaflet/leaflet.css").read_text(encoding="utf-8")
    for image in re.findall(r"url\((images/[^)]+)\)", css):
        assert (WEB / "vendor/leaflet" / image).is_file()


def test_package_data_covers_every_web_file():
    config = _pyproject()
    package = Path(mapgen.__file__).parent
    covered = {p for pattern in config["tool"]["setuptools"]["package-data"]["mapgen"] for p in package.glob(pattern) if p.is_file()}
    files = {p for p in WEB.rglob("*") if p.is_file()}
    assert files and files <= covered, sorted(str(p.relative_to(package)) for p in files - covered)


@pytest.fixture
def base_url(tmp_path):
    jobs = server.Jobs(str(tmp_path / "out"), str(tmp_path / "cache"))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(jobs))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def _get(url):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # servidor local: sin proxy
    with opener.open(url, timeout=10) as resp:
        return resp.status, resp.headers.get("Content-Type", ""), resp.read()


def test_server_serves_page_and_vendored_files(base_url):
    status, ctype, body = _get(base_url + "/")
    assert status == 200 and ctype.startswith("text/html") and body.decode("utf-8") == INDEX
    for path, expected in VENDORED.items():
        status, ctype, body = _get(base_url + path)
        assert status == 200 and ctype.startswith(expected), (path, ctype)
        assert body == (WEB / path.lstrip("/")).read_bytes()
    for ref in _local_references(INDEX):  # lo que la página pide de verdad
        if not ref.endswith("/"):
            assert _get(base_url + ref)[0] == 200


@pytest.mark.parametrize("path", [
    "/vendor/", "/vendor/no-existe.js", "/vendor/../index.html", "/vendor/%2e%2e/index.html", "/vendor/..%2f..%2fserver.py",
    "/vendor/leaflet/..%5c..%5cindex.html", "/vendor//etc/passwd", "/vendor/leaflet", "/vendor/leaflet/../../../server.py",
])  # fmt: skip
def test_server_does_not_leave_the_vendor_folder(base_url, path):
    with pytest.raises(urllib.error.HTTPError) as error:
        _get(base_url + path)
    assert error.value.code == 404


def test_version_has_a_single_source(capsys):
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["--version"])
    assert exit_info.value.code == 0
    assert capsys.readouterr().out.strip() == f"mapgen {mapgen.__version__}"
    assert re.fullmatch(r"\d+\.\d+\.\d+([.\-+\w]*)", mapgen.__version__)
    config = _pyproject()
    assert "version" not in config["project"] and "version" in config["project"]["dynamic"]
    assert config["tool"]["setuptools"]["dynamic"]["version"] == {"attr": "mapgen.__version__"}
    assert USER_AGENT.startswith(f"mapgen/{mapgen.__version__} ")


def _png() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (4, 4), (10, 20, 30)).save(out, format="PNG")
    return out.getvalue()


class DoctorFetcher:
    """Responde bien salvo a los servidores cuyo nombre contenga alguna de las palabras de ``down``."""

    def __init__(self, down=()):
        self.down = tuple(down)
        self.asked = []

    def _answer(self, url, body):
        self.asked.append(url)
        if any(word in url for word in self.down):
            raise FetchError(f"No se pudo descargar desde {url.split('/')[2]}: el servidor no respondió a tiempo ({url})")
        return body

    def get(self, url, **kwargs):
        body = _png() if ("terrarium" in url or "World_Imagery" in url) else b"{}"
        if kwargs.get("check") and not kwargs["check"](body):
            raise FetchError("la descarga llegó incompleta")
        return self._answer(url, body)

    def post_form(self, urls, data, **kwargs):
        assert len(urls) == 1 and data["data"].startswith("[out:json]")
        return self._answer(urls[0], b'{"elements": []}')


def _by_name(checks):
    return {c.name: c for c in checks}


def test_doctor_all_good(tmp_path, capsys):
    fetcher = DoctorFetcher()
    checks = doctor.run_checks(tmp_path / "cache", fetcher=fetcher)
    assert all(c.ok for c in checks), [c for c in checks if not c.ok]
    names = _by_name(checks)
    assert names["Python"].essential and "Biblioteca numpy" in names and "Biblioteca mapbox-earcut" in names
    assert names["Datos de OpenStreetMap"].detail.startswith(f"{len(OVERPASS_URLS)} de {len(OVERPASS_URLS)}")
    for url in OVERPASS_URLS:  # cada espejo se prueba por separado
        assert url in fetcher.asked and doctor.MIRROR_PREFIX + url.split("/")[2] in names
    assert any("terrarium" in url for url in fetcher.asked) and any("World_Imagery" in url for url in fetcher.asked)
    assert doctor.report(checks) == 0
    out = capsys.readouterr().out
    assert "[OK   ] Python" in out and "FALLA" not in out and "todo en orden" in out
    assert not list((tmp_path / "cache").iterdir())  # la prueba de escritura no deja basura


def test_doctor_one_mirror_is_enough_and_optional_servers_only_warn(tmp_path, capsys):
    alive = OVERPASS_URLS[-1].split("/")[2]
    down = [url.split("/")[2] for url in OVERPASS_URLS[:-1]]
    checks = doctor.run_checks(tmp_path, fetcher=DoctorFetcher(down))
    names = _by_name(checks)
    assert names[doctor.MIRROR_PREFIX + alive].ok and not names[doctor.MIRROR_PREFIX + down[0]].ok
    assert names[doctor.MIRROR_PREFIX + down[0]].detail == "el servidor no respondió a tiempo"  # sin repetir el servidor ni la dirección
    assert names["Datos de OpenStreetMap"].ok
    assert doctor.report(checks) == 0
    assert "espejos de OpenStreetMap no responden" in capsys.readouterr().out

    checks = doctor.run_checks(tmp_path, fetcher=DoctorFetcher(["terrarium", "panoramax"]))
    failed = [c for c in checks if not c.ok]
    assert len(failed) == 2 and not any(c.essential for c in failed)
    assert doctor.report(checks) == 0
    out = capsys.readouterr().out
    assert "[falla] Elevación" in out and "(no impide generar)" in out and "menos detalle" in out


def test_doctor_fails_without_any_overpass_mirror(tmp_path, capsys):
    checks = doctor.run_checks(tmp_path, fetcher=DoctorFetcher(["overpass"]))
    summary = _by_name(checks)["Datos de OpenStreetMap"]
    assert not summary.ok and summary.essential
    assert doctor.report(checks) == 1
    out = capsys.readouterr().out
    assert "[FALLA] Datos de OpenStreetMap" in out and "impiden generar" in out


def test_doctor_local_checks(tmp_path, capsys):
    assert not doctor.check_python((3, 9, 18)).ok and "3.10" in doctor.check_python((3, 9, 18)).detail
    assert doctor.check_python((3, 10, 0)).ok and doctor.check_python((4, 0, 0)).ok

    def load(name):
        if name == "shapely":
            raise ModuleNotFoundError(name)
        return type("Modulo", (), {"__version__": "1.2.3"})

    libraries = _by_name(doctor.check_libraries(load))
    assert libraries["Biblioteca numpy"].detail == "1.2.3"
    assert not libraries["Biblioteca shapely"].ok and "pip install shapely" in libraries["Biblioteca shapely"].detail

    blocker = tmp_path / "archivo"
    blocker.write_text("no soy una carpeta")
    cache = doctor.check_cache(blocker / "cache")
    assert not cache.ok and cache.essential and "--cache-dir" in cache.detail

    # Sin red no se prueba ningún servidor; una carpeta que no sirve basta para salir con error.
    checks = doctor.run_checks(blocker / "cache", fetcher=DoctorFetcher(), network=False)
    assert not any("OpenStreetMap" in c.name for c in checks)
    assert doctor.report(checks) == 1
    assert cli.main(["doctor", "--no-network", "--cache-dir", str(tmp_path / "ok")]) == 0
    assert "todo en orden" in capsys.readouterr().out
