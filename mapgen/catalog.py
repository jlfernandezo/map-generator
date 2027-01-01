"""Catálogo de materiales: texturas reales, con relieve, de uso libre.

Cada material del modelo (pasto, asfalto, tejas…) se busca en este orden:

1. La carpeta del usuario (``--textures``): ``grass.jpg``, ``grass_normal.jpg``, ``grass_orm.jpg``.
2. Poly Haven (polyhaven.com) y ambientCG (ambientcg.com), cuyas texturas son CC0: se pueden
   redistribuir sin condiciones. Se bajan una vez y quedan en la caché.
3. Si no hay red, la textura generada por código que trae la herramienta.

``orm`` es una sola imagen con oclusión (rojo), rugosidad (verde) y metal (azul), como pide glTF.
"""

from __future__ import annotations

import io
import json
import zipfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

from .fetch import Fetcher

FILES_API = "https://api.polyhaven.com/files/{id}"
ZIP_URL = "https://ambientcg.com/get?file={id}_1K-JPG.zip"
ATTRIBUTION = "Texturas de materiales: Poly Haven y ambientCG (CC0)"
# material -> (identificador, metros que cubre la textura). Los de ambientCG empiezan con mayúscula.
SOURCES = {
    "grass": ("Grass004", 2.0), "forest": ("forest_ground_04", 3.2), "scrub": ("withered_grass", 2.0),
    "farmland": ("farm_soil", 2.0), "dirt": ("dirt", 2.0), "sand": ("dense_sand", 1.8), "rock": ("aerial_ground_rock", 20.0),
    "gravel": ("gravel_floor_02", 2.0), "paved": ("concrete_pavement", 1.8), "concrete": ("brushed_concrete", 2.5),
    "snow": ("snow_02", 2.0), "asphalt": ("clean_asphalt", 2.1), "sidewalk": ("concrete_pavement_02", 1.8),
    "roof_tiles": ("clay_roof_tiles_02", 2.5), "roof_slate": ("roof_slates_02", 3.0), "roof_metal": ("corrugated_iron", 1.1),
    "roof_flat": ("gravel_concrete", 2.1), "container_steel": ("CorrugatedSteel005", 2.8), "ship_paint": ("PaintedMetal012", 2.5),
}  # fmt: skip
# Algunas texturas vienen oscuras para lo que representan: se aclaran hasta este brillo medio (0..255).
BRIGHTNESS = {"snow": 236.0, "concrete": 168.0, "paved": 158.0, "sidewalk": 166.0, "sand": 186.0, "roof_metal": 190.0, "roof_flat": 160.0, "asphalt": 74.0}
_EXTENSIONS = (".jpg", ".jpeg", ".png")


MIN_ROUGHNESS = 0.6


@dataclass
class Texture:
    color: bytes  # JPEG
    normal: bytes | None
    orm: bytes | None
    size_m: float  # metros que cubre una repetición
    mean: np.ndarray  # color medio (RGB, 0..255), para ajustar el tinte
    source: str  # "user", "polyhaven", "ambientcg"


def _jpeg(image: Image.Image, size: int, quality: int) -> bytes:
    image = image.convert("RGB")
    if max(image.size) > size:
        image = image.resize((size, size), Image.LANCZOS)
    out = io.BytesIO()
    image.save(out, format="JPEG", quality=quality, optimize=True)
    return out.getvalue()


def normal_from_height(height: np.ndarray, strength: float = 2.0, quality: int = 88) -> bytes:
    """Mapa de normales (JPEG) a partir de un relieve en gris: lo claro sobresale. La imagen se repite sin costuras."""
    h = np.asarray(Image.fromarray(np.clip(height, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.8)), dtype=np.float32) / 255.0
    dx = (np.roll(h, -1, axis=1) - np.roll(h, 1, axis=1)) * strength
    dy = (np.roll(h, -1, axis=0) - np.roll(h, 1, axis=0)) * strength  # la imagen crece hacia abajo
    normal = np.stack([-dx, dy, np.full_like(h, 0.25)], axis=-1)
    normal /= np.linalg.norm(normal, axis=-1, keepdims=True)
    out = io.BytesIO()
    Image.fromarray(((normal * 0.5 + 0.5) * 255).astype(np.uint8), mode="RGB").save(out, format="JPEG", quality=quality)
    return out.getvalue()


class Catalog:
    def __init__(self, fetcher: Fetcher | None, folder: str | None = None, size: int = 1024, online: bool = True):
        self.fetcher, self.folder, self.size, self.online = fetcher, Path(folder) if folder else None, size, online
        self._cache: dict[str, Texture | None] = {}
        self.failed = False  # la descarga falló una vez: no se insiste en esta corrida
        self.used_online = False

    def get(self, slot: str) -> Texture | None:
        if slot not in self._cache:
            self._cache[slot] = self._from_folder(slot) or self._from_polyhaven(slot)
        return self._cache[slot]

    def _from_folder(self, slot: str) -> Texture | None:
        if not self.folder:
            return None

        def find(suffix: str) -> Image.Image | None:
            for ext in _EXTENSIONS:
                path = self.folder / f"{slot}{suffix}{ext}"
                if path.exists():
                    return Image.open(path)
            return None

        color = find("")
        if color is None:
            return None
        normal, orm = find("_normal"), find("_orm")
        if orm is None:
            parts = [find(suffix) for suffix in ("_ao", "_roughness", "_metallic")]
            if any(part is not None for part in parts):
                size = max((part.size for part in parts if part is not None), key=lambda wh: wh[0] * wh[1])
                channels = [part.convert("L").resize(size, Image.Resampling.BILINEAR) if part is not None
                            else Image.new("L", size, value) for part, value in zip(parts, (255, 230, 0))]
                orm = Image.merge("RGB", channels)
        size_m = SOURCES.get(slot, ("", 2.0))[1]
        meta = self.folder / "sizes.json"  # opcional: {"grass": 3.0, ...} en metros
        if meta.exists():
            try:
                size_m = float(json.loads(meta.read_text()).get(slot, size_m))
            except (ValueError, TypeError):
                pass
        return self._pack(color, normal, orm, size_m, "user")

    def _from_polyhaven(self, slot: str) -> Texture | None:
        if not self.online or self.failed or self.fetcher is None or slot not in SOURCES:
            return None
        asset, size_m = SOURCES[slot]
        try:
            if asset[0].isupper():
                return self._from_ambientcg(asset, size_m, slot)
            files = json.loads(self.fetcher.get(FILES_API.format(id=asset), retries=2))
            images = {}
            for key, name in (("Diffuse", "color"), ("nor_gl", "normal"), ("arm", "orm")):
                url = files.get(key, {}).get("1k", {}).get("jpg", {}).get("url")
                if url:
                    images[name] = Image.open(io.BytesIO(self.fetcher.get(url, retries=2)))
            if "color" not in images:
                return None
            self.used_online = True
            return self._pack(images["color"], images.get("normal"), images.get("orm"), size_m, "polyhaven", slot)
        except Exception:
            # An offline cache miss says nothing about other cached slots.
            self.failed = not getattr(self.fetcher, "offline", False)
            return None

    def _from_ambientcg(self, asset: str, size_m: float, slot: str) -> Texture | None:
        archive = zipfile.ZipFile(io.BytesIO(self.fetcher.get(ZIP_URL.format(id=asset), retries=2)))

        def read(kind: str) -> Image.Image | None:
            for name in archive.namelist():
                if name.endswith(f"_{kind}.jpg"):
                    return Image.open(io.BytesIO(archive.read(name)))
            return None

        color = read("Color")
        if color is None:
            return None
        rough, occlusion = read("Roughness"), read("AmbientOcclusion")
        orm = None
        if rough is not None:
            rough = rough.convert("L")
            white = Image.new("L", rough.size, 255)
            orm = Image.merge("RGB", [occlusion.convert("L").resize(rough.size) if occlusion is not None else white, rough, Image.new("L", rough.size, 0)])
        self.used_online = True
        return self._pack(color, read("NormalGL"), orm, size_m, "ambientcg", slot)

    def _pack(self, color, normal, orm, size_m: float, source: str, slot: str = "") -> Texture:
        color = color.convert("RGB")
        if source != "user" and slot in BRIGHTNESS:
            level = float(np.asarray(color.resize((32, 32), Image.BILINEAR), dtype=np.float32).mean())
            color = Image.eval(color, lambda v, k=BRIGHTNESS[slot] / max(1.0, level): min(255, int(v * k)))
        if orm is not None and source != "user":
            # Suelos, calles y techos son mates. Algunos materiales del catálogo traen una rugosidad
            # muy baja y el terreno entero termina brillando como metal: se lleva a un rango creíble.
            occlusion, rough, metal = orm.convert("RGB").split()
            if float(np.asarray(rough.resize((32, 32), Image.BILINEAR), dtype=np.float32).mean()) < MIN_ROUGHNESS * 255:
                rough = Image.eval(rough, lambda v: int(MIN_ROUGHNESS * 255 + v * (1.0 - MIN_ROUGHNESS)))
                orm = Image.merge("RGB", [occlusion, rough, metal])
        mean = np.asarray(color.convert("RGB").resize((32, 32), Image.BILINEAR), dtype=np.float32).reshape(-1, 3).mean(axis=0)
        def data_map(image, quality):
            if image is None:
                return None
            if source != "user":
                return _jpeg(image, self.size, quality)
            # Canales lineales independientes: evitar que la compresión JPEG mezcle los valores.
            image = image.convert("RGB")
            image.thumbnail((self.size, self.size), Image.Resampling.LANCZOS)
            out = io.BytesIO()
            image.save(out, "PNG")
            return out.getvalue()

        return Texture(
            _jpeg(color, self.size, 84),
            data_map(normal, 88),
            data_map(orm, 80),
            size_m, mean, source,
        )  # fmt: skip


def tint_towards(target_rgb, texture_mean: np.ndarray, strength: float = 1.0) -> np.ndarray:
    """Color por vértice (lineal, ≤ 1) que lleva la textura hacia el color pedido. Solo puede oscurecer o virar el tono."""
    def linear(rgb):
        srgb = np.clip(np.asarray(rgb, dtype=np.float32), 1, 255) / 255.0
        return np.where(srgb <= 0.04045, srgb / 12.92, ((srgb + 0.055) / 1.055) ** 2.4)

    ratio = linear(target_rgb) / np.maximum(linear(texture_mean), 1e-3)
    ratio = ratio / max(1.0, float(ratio.max()))  # se conserva el tono aunque no se pueda aclarar
    return (1.0 + (np.clip(ratio, 0.25, 1.0) - 1.0) * strength).astype(np.float32)


def complete_surface(spec: dict, limit: int) -> dict:
    """Completa solo mapas ausentes de una superficie mate repetible, sin cambiar sus UV.

    El contraste local aproxima poros y juntas. Se descartan los cambios de color
    a gran escala y se limita la pendiente. El ORM lineal va a media resolución.
    """
    normal = spec.get("normal_image")
    orm = spec.get("orm_image")
    if normal is not None and orm is not None:
        return spec
    grey = Image.open(io.BytesIO(spec["image"])).convert("L")
    side = min(512, limit)
    grey.thumbnail((side, side), Image.Resampling.LANCZOS)
    h = np.asarray(grey, dtype=np.float32)
    # Vecindad periódica: no sombrear los bordes de la baldosa.
    mean = sum(np.roll(h, shift, axis) for axis in (0, 1) for shift in (-4, -2, 2, 4)) / 8
    detail = np.clip(h - mean, -32, 32)
    if normal is None:
        normal = normal_from_height(128 + detail, strength=0.65)
    if orm is None:
        small = Image.fromarray(detail).resize(tuple(max(1, n // 2) for n in grey.size), Image.Resampling.BOX)
        relief = np.round(np.asarray(small) / 2) * 2
        ao = 255 + np.minimum(relief, 0) * 1.5
        rough = np.clip(spec.get("roughness", .9) - relief * .003, .04, 1)
        metal = np.full_like(ao, spec.get("metallic", 0))
        channels = np.stack((ao, rough * 255, metal * 255), axis=-1)
        out = io.BytesIO()
        Image.fromarray(np.rint(channels).astype(np.uint8)).save(out, "PNG")
        orm = out.getvalue()
    return dict(spec, normal_image=normal, orm_image=orm)
