"""Regression fixtures for world-space crown clearance."""

import numpy as np
import pytest

from mapgen import regional_trees as regional
from mapgen.gltf import Material, MeshBuilder, Node


def make(points):
    mesh = MeshBuilder()
    mesh.add(points, [0, 1, 0], [0, 1, 2])
    return mesh


def crown():
    return [
        (make([[0, 0, 6], [5, 0, 7], [0, 1, 10]]), 0),
        (make([[0, 0, 0], [0.15, 0, 5], [0, 0.1, 7]]), 1),
    ]


@pytest.mark.parametrize(
    "name",
    [
        "Buildings_0-col",
        "Details_1",
        "HouseFront_1",
        "Barriers-col",
        "PlatformRoofs-col",
    ],
)
def test_building_corner_passes_through_crown(name):
    # Vertical window/wall cuts through the interior of a triangle at x=2.
    wall = make([[2, -1, 5], [2, 1, 5], [2, 0, 10]])
    surface = Node(name, [(wall, 0)])
    inst = np.array([[0.0, 0.0, 0.0, 0.0, 1.0, 1.0], [0.0, 0.0, 15.0, 0.0, 1.0, 1.0]])
    assert (
        regional.protect_structures([surface, Node("Trees_broadleaf_1", crown(), inst)])
        == 1
    )
    assert inst[0, 4] * 5 < 2
    assert inst[1, 4] == 1 and np.all(inst[:, 5] == 1)
    far = regional.distant_grove(
        [Node("Trees_broadleaf_1", crown(), inst)], [Material("Leaves")]
    )
    xyz = far[0].primitives[0][0].arrays()[0]
    assert xyz[:12, 0].max() < 2


def test_low_wall_and_high_overhang_do_not_shrink_a_safe_tree():
    wall = make([[0.8, -1, 0], [0.8, 1, 0], [0.8, 0, 1]])
    roof = make([[-1, 0, 12], [1, 0, 12], [1, 1, 12]])
    surface = Node("Buildings_0", [(wall, 0), (roof, 0)])
    inst = np.array([[0.0, 0.0, 0.0, 0.0, 1.0, 1.0]])
    regional.protect_structures(
        [surface, Node("Trees_broadleaf_1", crown(), inst)], directional=True
    )
    assert inst[0, 4] == 1


@pytest.mark.parametrize("name", ["Paths", "Sidewalks-col", "Platforms-col"])
def test_walk_does_not_shift_a_registered_stem(name):
    surface = make([[1, -1, 0], [2, 1, 0], [1, 1, 0]])
    mats = [Material("Leaves"), Material("Bark"), Material("Sidewalks")]
    idx = regional.walk_index([Node(name, [(surface, 2)])])
    prims = [(make([[0, 0, 1], [3, 0, 2], [0, 1, 6]]), 0), crown()[1]]
    inst = np.array([[0.0, 0.0, 0.0, 0.0, 1.0, 1.0]])
    [(label, raised, actual)] = regional.walk_batches(
        idx, [("Trees_broadleaf_1", prims, inst)], mats, {}
    )
    assert np.array_equal(actual, inst)
    assert raised[0][0].arrays()[0][:, 2].min() >= 2.59
    far = regional.distant_grove([Node(label, raised, actual)], mats)
    assert far[0].primitives[0][0].arrays()[0][:6, 2].min() >= 2.59


def test_orient_pruned_variant_to_preserve_open_half_of_crown():
    # Wall to the north, opposite limb should retain the full 5 m spread.
    wall = make([[-5, 1, 0], [5, 1, 0], [0, 1, 20]])
    surface = Node("Buildings_0", [(wall, 0)])
    leaves = make([[-5, 0, 7], [5, 0, 7], [0, 3, 10]])
    inst = np.array([[0.0, 0.0, 0.0, 0.0, 1.0, 1.0]])
    tree = Node("Trees_broadleaf_1", [(leaves, 0)], inst)
    regional.protect_structures([surface, tree], directional=True)
    name, geom, batch = tree.name, tree.primitives, tree.instances
    assert name.endswith("_pruned")
    from mapgen.gltf import bake_instances

    pos = bake_instances(geom[0][0], batch).arrays()[0]
    assert pos[:, 1].min() == pytest.approx(-5)
    assert pos[:, 1].max() < 1
    far = regional.distant_grove([Node(name, geom, batch)], [Material("Leaves")])
    assert far[0].primitives[0][0].arrays()[0][:, 1].max() < 1
