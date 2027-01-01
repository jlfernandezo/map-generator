"""Acabados para geometría local en metros. El albedo sigue en el color de vértice."""

import io

import numpy as np
from PIL import Image

from .gltf import MeshBuilder

MINERAL = "MineralDetail"
CLOTH = "Awnings"
BENCH = "BenchWoodSteel"


def project(mesh: MeshBuilder, metres: float = 1.0) -> MeshBuilder:
    """Despliega caras de obra y lona sin estirar pendientes ni proyectar paredes sobre el suelo.

    Las discontinuidades en aristas quedan en UV. La compactación reúne las esquinas
    coplanares. Solo para lotes generados sin atlas previo ni atributos de modelos.
    """
    pos, nrm, _, col, idx = mesh.arrays()
    faces = pos[idx].reshape(-1, 3, 3).astype(np.float64)
    a, b, c = faces.transpose(1, 0, 2)
    normal = np.cross(b - a, c - a)
    normal /= np.maximum(1e-12, np.linalg.norm(normal, axis=1, keepdims=True))
    # Horizontal en muros, eje X en tapas. El eje V desciende en fachadas.
    u = np.cross([0, 0, 1], normal)
    u[np.linalg.norm(u, axis=1) < 1e-7] = [1, 0, 0]
    u /= np.linalg.norm(u, axis=1, keepdims=True)
    axes = np.stack((u, np.cross(u, normal)), axis=-1)
    uv = faces @ axes / metres
    result = MeshBuilder()
    result.add(pos[idx], nrm[idx], np.arange(len(idx)), uv, col[idx])
    return result


def _png(channels):
    out = io.BytesIO()
    Image.fromarray(np.rint(np.clip(channels, 0, 1) * 255).astype(np.uint8)).save(out, "PNG")
    return out.getvalue()


def finish(kind: str, limit: int) -> dict:
    """Microaltura en metros, normal +Y y ORM lineales. Una sola pareja por acabado."""
    size = min(128, limit)
    y, x = np.indices((size, size)) * (2 * np.pi / size)
    noise = np.random.default_rng(479).standard_normal(x.shape)
    metal = np.zeros_like(x)
    width = 1.
    if kind == MINERAL:
        grain = np.clip(noise, -2, 2)
        height = grain * .0008
        rough = .84 - .035 * grain
    elif kind == CLOTH:
        # Trama a escala de una baldosa de 10 cm.
        width = .1
        grain = np.sin(24 * x) * np.cos(24 * y)
        height = grain * .000065
        rough = .91 - .025 * grain
    elif kind == BENCH:
        # Atlas de 2 × 2 m. La mitad superior corresponde a los listones.
        width = 2.
        grain = np.sin(32 * y + 1.4 * np.sin(2 * x + y)) + .3 * noise
        height = grain * .00065
        rough = .64 - .045 * grain
        metal[size // 2:] = 1.
        rough[size // 2:] = .46
        height[size // 2:] = 0
    else:
        raise ValueError(kind)
    slope = [(np.roll(height, -1, axis) - np.roll(height, 1, axis)) * size / (2 * width) for axis in (1, 0)]
    normal = np.stack((-slope[0], slope[1], np.ones_like(height)), axis=-1)
    normal /= np.linalg.norm(normal, axis=-1, keepdims=True)
    ao = 1 + np.minimum(height, 0) * 25
    return dict(normal_image=_png(normal * .5 + .5), orm_image=_png(np.stack((ao, rough, metal), axis=-1)),
                repeat=kind != BENCH, double_sided=kind == CLOTH)


def extract_masonry(mesh, mat, masonry, swatches):
    """Agrupa solo los triángulos de fachada que usan el parche liso de layers.add_parapet.

    También lo usan zócalos y caras inferiores. Se conserva el albedo del parche en
    color lineal por vértice. Los paños con ventanas mantienen sus UV y emisión.
    """
    pos, nrm, uv, col, idx = mesh.arrays()
    triangles = idx.reshape(-1, 3)
    plain = np.all(np.abs(uv - .004) < 1e-6, axis=1)[triangles].all(axis=1)
    if not plain.any():
        return mesh
    if mat.name not in swatches:
        with Image.open(io.BytesIO(mat.image)) as image:
            pixel = image.getpixel((int(.004 * image.width), int(.004 * image.height)))
        rgb = np.array(pixel[:3], dtype=np.float32) / 255
        swatches[mat.name] = np.where(rgb <= .04045, rgb / 12.92, ((rgb + .055) / 1.055) ** 2.4)
    selected, local = np.unique(triangles[plain], return_inverse=True)
    masonry.add(pos[selected], nrm[selected], local, colors=col[selected] * swatches[mat.name])
    remaining = MeshBuilder()
    selected, local = np.unique(triangles[~plain], return_inverse=True)
    remaining.add(pos[selected], nrm[selected], local, uv[selected], col[selected])
    return remaining
