"""Descargas HTTP con caché en disco y reintentos."""

from __future__ import annotations

import hashlib
import os
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

import requests

from . import __version__

USER_AGENT = f"mapgen/{__version__} (generador de mapas 3D)"


_LAST_GOOD: dict[str, str] = {}


class FetchError(RuntimeError):
    pass


def is_image(data: bytes) -> bool:
    """¿Es una imagen completa? Una descarga cortada a medias no pasa."""
    import io

    from PIL import Image

    try:
        with Image.open(io.BytesIO(data)) as img:
            img.load()
        return True
    except Exception:  # noqa: BLE001
        return False


def _why(exc: Exception) -> str:
    """El motivo de una falla, en palabras que le sirvan a quien usa la herramienta."""
    if isinstance(exc, requests.exceptions.SSLError):
        return "falló la conexión segura (revisa la fecha del equipo o el proxy)"
    if isinstance(exc, requests.exceptions.ProxyError):
        return "el proxy rechazó la conexión"
    if isinstance(exc, requests.exceptions.Timeout):
        return "el servidor no respondió a tiempo"
    if isinstance(exc, requests.exceptions.ConnectionError):
        return "no hay conexión con el servidor (¿sin internet?)"
    return str(exc)


def _host(url: str) -> str:
    return url.split("/")[2] if "://" in url else url


class Fetcher:
    def __init__(self, cache_dir: str | os.PathLike | None = None, timeout: float = 60.0, offline: bool = False):
        self.cache_dir = Path(cache_dir) if cache_dir else None
        if self.cache_dir:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.timeout = timeout
        self.offline = offline
        self.session = requests.Session()
        self.session.headers["User-Agent"] = USER_AGENT
        self.stats = {"from_cache": 0, "downloaded": 0, "retries": 0, "failed": 0}
        self._lock = threading.Lock()
        self.sleep = time.sleep  # las pruebas lo reemplazan

    def _count(self, key: str) -> None:
        with self._lock:
            self.stats[key] += 1

    def _backoff(self, attempt: int, resp=None) -> None:
        """Espera creciente con algo de azar; si el servidor dice cuánto esperar, se le hace caso (con tope)."""
        wait = min(20.0, 1.5 * 2**attempt) * (0.7 + 0.6 * random.random())
        if resp is not None and resp.headers.get("Retry-After"):
            try:
                wait = min(30.0, max(1.0, float(resp.headers["Retry-After"])))
            except ValueError:
                pass
        self._count("retries")
        self.sleep(wait)

    def _cache_path(self, key: str) -> Path | None:
        if not self.cache_dir:
            return None
        digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
        return self.cache_dir / digest[:2] / digest

    def _read_cache(self, key: str, check: Callable[[bytes], bool] | None = None) -> bytes | None:
        path = self._cache_path(key)
        if path and path.exists():
            data = path.read_bytes()
            if data and (check is None or check(data)):
                return data
            # Un archivo vacío o dañado (corte de luz, disco lleno) no debe arruinar cada generación futura.
            try:
                path.unlink()
            except OSError:
                pass
        return None

    def _write_cache(self, key: str, data: bytes) -> None:
        path = self._cache_path(key)
        if not path:
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            # Nombre único por proceso e hilo: dos descargas de la misma dirección no se pisan.
            tmp = path.with_suffix(f".tmp{os.getpid()}_{threading.get_ident()}")
            tmp.write_bytes(data)
            tmp.replace(path)
        except OSError:
            pass  # sin espacio o sin permiso: se sigue sin caché

    def get(self, url: str, *, retries: int = 4, allow_404: bool = False, headers: dict | None = None,
            check: Callable[[bytes], bool] | None = None) -> bytes | None:  # fmt: skip
        """GET con caché. Devuelve ``None`` en un 404 si ``allow_404``.

        ``check`` valida el contenido (por ejemplo, que la imagen esté completa): lo que no pasa se
        vuelve a pedir. Las cabeceras (donde va el token, si hay) no forman parte de la clave de caché."""
        cached = self._read_cache(url, check)
        if cached is not None:
            self._count("from_cache")
            return cached
        if self.offline:
            self._count("failed")
            raise FetchError(f"Modo sin conexión: {_host(url)} no está en la caché")
        last = "sin respuesta"
        for attempt in range(retries):
            resp = None
            try:
                resp = self.session.get(url, timeout=(10.0, self.timeout), headers=headers)
                if resp.status_code == 404 and allow_404:
                    return None
                if resp.status_code == 200:
                    if check is None or check(resp.content):
                        self._write_cache(url, resp.content)
                        self._count("downloaded")
                        return resp.content
                    last = "la descarga llegó incompleta"
                else:
                    last = f"HTTP {resp.status_code}"
                    if resp.status_code in (400, 401, 403, 404, 410):
                        break
            except requests.RequestException as exc:
                last = _why(exc)
            if attempt + 1 < retries:
                self._backoff(attempt, resp)
        self._count("failed")
        raise FetchError(f"No se pudo descargar desde {_host(url)}: {last} ({url})")

    def get_many(
        self, urls: list[str], *, workers: int = 8, allow_404: bool = False, skip_errors: bool = False, retries: int = 4,
        check: Callable[[bytes], bool] | None = None,
    ) -> list[bytes | None]:  # fmt: skip
        """Varias descargas en paralelo. Con ``skip_errors`` una falla deja ``None`` en su lugar."""

        def one(url: str) -> bytes | None:
            try:
                return self.get(url, allow_404=allow_404, retries=retries, check=check)
            except FetchError:
                if skip_errors:
                    return None
                raise

        unique = list(dict.fromkeys(urls))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = dict(zip(unique, pool.map(one, unique)))
        return [results[url] for url in urls]

    def post_form(self, urls: list[str], data: dict, *, cache_key: str, timeout: float = 100.0, rounds: int = 4,
                  check: Callable[[bytes], bool] | None = None) -> bytes:  # fmt: skip
        """POST probando cada URL en orden (espejos). La respuesta se guarda en caché."""
        cached = self._read_cache(cache_key, check)
        if cached is not None:
            self._count("from_cache")
            return cached
        if self.offline:
            self._count("failed")
            raise FetchError(f"Modo sin conexión: la consulta a {_host(urls[0])} no está en la caché")
        errors = []
        # El último espejo que respondió va primero; uno caído no debe frenar cada consulta.
        ordered = sorted(urls, key=lambda u: u != _LAST_GOOD.get(urls[0]))
        for attempt in range(rounds):  # los espejos públicos fallan a ratos: se da más de una vuelta
            errors = []
            for url in ordered:
                try:
                    resp = self.session.post(url, data=data, timeout=(8.0, timeout))
                    if resp.status_code == 200 and resp.content.lstrip().startswith(b"{") and (check is None or check(resp.content)):
                        _LAST_GOOD[urls[0]] = url
                        self._write_cache(cache_key, resp.content)
                        self._count("downloaded")
                        return resp.content
                    errors.append(f"{_host(url)}: " + (f"HTTP {resp.status_code}" if resp.status_code != 200 else "respuesta incompleta o con error"))
                except requests.RequestException as exc:
                    errors.append(f"{_host(url)}: {_why(exc)}")
            if attempt + 1 < rounds:
                self._backoff(attempt + 1)
        self._count("failed")
        raise FetchError("Ningún servidor respondió. " + "; ".join(errors))
