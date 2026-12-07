"""Árboles: láminas que sobreviven al LOD, orden de los triángulos, formas de copa, tamaños y hileras."""

import numpy as np
from shapely.geometry import LineString

from mapgen import props, trees
from mapgen.gltf import MeshBuilder


def _outward_ok(mesh: MeshBuilder) -> float:
    """Fracción de triángulos cuyo orden (antihorario) apunta igual que su normal de vértice."""
    pos, nrm, _, _, idx = mesh.arrays()
    tri = idx.reshape(-1, 3)
    face = np.cross(pos[tri[:, 1]] - pos[tri[:, 0]], pos[tri[:, 2]] - pos[tri[:, 0]])
    mean_n = nrm[tri].mean(axis=1)
    big = np.linalg.norm(face, axis=1) > 1e-9
    return float(np.mean(np.einsum("ij,ij->i", face[big], mean_n[big]) > 0))


def test_tube_winding_matches_outward_normal():
    m = MeshBuilder()
    props.tube(m, [[0, 0, 0], [0, 0, 2], [0.5, 0, 4]], [0.3, 0.25, 0.2], 6, cap=True)
    assert _outward_ok(m) == 1.0
    m = MeshBuilder()
    props.tube(m, [[0, 0, 0], [3, 1, 0]], 0.1, 5)  # horizontal
    assert _outward_ok(m) == 1.0


def test_other_tree_primitives_wind_outward():
    for build in (lambda m: props.blob(m, [0, 0, 2], [1, 1, 1.5], np.random.default_rng(1), (1, 1, 1), lump=0.0),
                  lambda m: props.box_mesh(m, (0, 0, 0), (1, 2, 3), (1, 1, 1))):
        m = MeshBuilder()
        build(m)
        assert _outward_ok(m) == 1.0
    # El tronco de cada árbol de la casa.
    for name, (build, _, _) in props.TREE_SPECIES.items():
        bark = build(1).get("bark")
        if bark is not None and not bark.empty:
            assert _outward_ok(bark) > 0.97, name


def _shared_two_sided(mesh: MeshBuilder) -> int:
    """Triángulos que usan los mismos tres vértices que otro, en orden inverso (cara de atrás pegada)."""
    _, _, _, _, idx = mesh.arrays()
    seen = {tuple(sorted(t)) for t in idx.reshape(-1, 3)}
    return len(idx) // 3 - len(seen)


def test_cards_have_their_own_back_face():
    """Si las dos caras de una lámina comparten vértices, el LOD de Godot la borra sin "error" (troncos sin copa)."""
    for name, (build, _, _) in props.TREE_SPECIES.items():
        model = build(1)
        for key in ("cards",):
            if key in model and not model[key].empty:
                assert _shared_two_sided(model[key]) == 0, name
    grass = props.grass_tuft("lawn", (0.5, 0.7, 0.3))["grass"]
    assert _shared_two_sided(grass) == 0
    pos = grass.arrays()[0]
    assert len(np.unique(np.round(pos, 5), axis=0)) == len(pos)  # tampoco se juntan al unir vértices repetidos


def test_broadleaf_forms_and_branches_inside_crown():
    widths = {}
    for form in trees.FORMS:
        m = props.tree_broadleaf(2, 10.0, form=form)
        pts = np.vstack([m["cards"].arrays()[0]])
        widths[form] = np.ptp(pts[:, 0]) / np.ptp(pts[:, 2])
        # Ninguna rama sale por fuera de las hojas.
        bark = m["bark"].arrays()[0]
        high = bark[bark[:, 2] > 3.0]
        leaves = m["cards"].arrays()[0]
        assert np.abs(high[:, :2]).max() <= np.abs(leaves[:, :2]).max()
    assert widths["spreading"] > widths["round"] > widths["oval"]


def test_genus_gives_form_and_tone():
    assert trees.look("broadleaf", {"genus": "Platanus"}, 1, "temperate") == ("spreading", "light")
    assert trees.look("broadleaf", {"species": "Tilia cordata"}, 1, "temperate") == ("oval", "mid")
    form, tone = trees.look("broadleaf", {}, 5, "tropical_wet")
    assert form in trees.FORMS and tone in ("dark", "mid")
    assert trees.look("broadleaf", {"leaf_cycle": "evergreen"}, 5, "temperate")[1] in ("dark", "mid")
    assert trees.look("palm", {}, 3, "mediterranean")[0] == "palm"


def test_size_from_osm_tags_and_seed():
    h, w, crown = trees.size("broadleaf", {"height": "14 m", "diameter_crown": "9"}, 6, 12, None, 1)
    assert h == 14.0 and crown == 9.0
    small, _, _ = trees.size("broadleaf", {"circumference": "40 cm"}, 6, 12, None, 1)
    big, _, _ = trees.size("broadleaf", {"circumference": "2.5"}, 6, 12, None, 1)
    assert small < big
    heights = [trees.size("broadleaf", {}, 6, 12, None, k)[0] for k in range(200)]
    assert 6 <= min(heights) and max(heights) <= 12 and np.std(heights) > 1.0
    row = [trees.size("broadleaf", {}, 6, 12, 77, k)[0] for k in range(30)]
    assert np.ptp(row) < np.ptp(heights) / 3  # una hilera tiene casi la misma edad
    assert trees.size("broadleaf", {}, 6, 12, None, 5) == trees.size("broadleaf", {}, 6, 12, None, 5)
    # El diámetro de copa de OSM manda, dentro de un margen razonable.
    assert trees.crown_scale(1.0, 1.0, 8.0, 8.0) == 1.0
    assert trees.crown_scale(1.0, 1.0, 80.0, 8.0) == 1.7


def test_rows_are_regular_and_centred():
    pts = np.array(trees.row_points(LineString([(0, 0), (50, 0)]), 8.0))
    gaps = np.diff(pts[:, 0])
    assert np.allclose(gaps, gaps[0]) and gaps[0] <= 8.0 * 1.15
    assert np.isclose(pts[0, 0], 50 - pts[-1, 0])


def test_tint_changes_leaves_only():
    model = props.tree_broadleaf(1)
    dark = trees.tinted(model, "dark")
    assert dark["bark"] is model["bark"]
    assert dark["cards"].arrays()[3].mean() < model["cards"].arrays()[3].mean()
    assert trees.tinted(model, "mid") is model
