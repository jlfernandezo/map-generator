"""Descargas HTTP con caché en disco y reintentos."""

from __future__ import annotations

import hashlib
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

USER_AGENT = "mapgen/0.1 (generador de mapas 3D)"


_LAST_GOOD: dict[str, str] = {}


class FetchError(RuntimeError):
    pass


class Fetcher:
    def __init__(self, cache_dir: str | os.PathLike | None = None, timeout: float = 60.0):
        self.cache_dir = Path(cache_dir) if cache_dir else None
        if self.cache_dir:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers["User-Agent"] = USER_AGENT

    def _cache_path(self, key: str) -> Path | None:
        if not self.cache_dir:
            return None
        digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
        return self.cache_dir / digest[:2] / digest

    def _read_cache(self, key: str) -> bytes | None:
        path = self._cache_path(key)
        if path and path.exists():
            return path.read_bytes()
        return None

    def _write_cache(self, key: str, data: bytes) -> None:
        path = self._cache_path(key)
        if not path:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".tmp{os.getpid()}")
        tmp.write_bytes(data)
        tmp.replace(path)

    def get(self, url: str, *, retries: int = 3, allow_404: bool = False, headers: dict | None = None) -> bytes | None:
        """GET con caché. Devuelve ``None`` en un 404 si ``allow_404``.

        Las cabeceras (donde va el token, si hay) no forman parte de la clave de caché."""
        cached = self._read_cache(url)
        if cached is not None:
            return cached
        last: Exception | None = None
        for attempt in range(retries):
            try:
                resp = self.session.get(url, timeout=self.timeout, headers=headers)
                if resp.status_code == 404 and allow_404:
                    return None
                if resp.status_code == 200:
                    self._write_cache(url, resp.content)
                    return resp.content
                last = FetchError(f"HTTP {resp.status_code} en {url}")
                if resp.status_code in (400, 401, 403, 404):
                    break
            except requests.RequestException as exc:
                last = exc
            time.sleep(1.5 * (attempt + 1))
        raise FetchError(f"No se pudo descargar {url}: {last}")

    def get_many(self, urls: list[str], *, workers: int = 8, allow_404: bool = False, skip_errors: bool = False) -> list[bytes | None]:
        """Varias descargas en paralelo. Con ``skip_errors`` una falla deja ``None`` en su lugar."""

        def one(url: str) -> bytes | None:
            try:
                return self.get(url, allow_404=allow_404)
            except FetchError:
                if skip_errors:
                    return None
                raise

        with ThreadPoolExecutor(max_workers=workers) as pool:
            return list(pool.map(one, urls))

    def post_form(self, urls: list[str], data: dict, *, cache_key: str, timeout: float = 100.0) -> bytes:
        """POST probando cada URL en orden (espejos). La respuesta se guarda en caché."""
        cached = self._read_cache(cache_key)
        if cached is not None:
            return cached
        errors = []
        # El último espejo que respondió va primero; uno caído no debe frenar cada consulta.
        ordered = sorted(urls, key=lambda u: u != _LAST_GOOD.get(urls[0]))
        for attempt in range(4):  # los espejos públicos fallan a ratos: se da más de una vuelta
            errors = []
            for url in ordered:
                try:
                    resp = self.session.post(url, data=data, timeout=(8.0, timeout))
                    if resp.status_code == 200 and resp.content.lstrip().startswith(b"{"):
                        _LAST_GOOD[urls[0]] = url
                        self._write_cache(cache_key, resp.content)
                        return resp.content
                    errors.append(f"{url}: HTTP {resp.status_code}")
                except requests.RequestException as exc:
                    errors.append(f"{url}: {type(exc).__name__}")
            time.sleep(4.0 * (attempt + 1))
        raise FetchError("Ningún servidor respondió: " + "; ".join(errors))
