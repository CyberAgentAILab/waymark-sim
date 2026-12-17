# SPDX-License-Identifier: Apache-2.0
"""Polygon document contracts: exact geometry, rejects, editing, and generation."""

import copy
from dataclasses import replace

import numpy as np
import pytest

from waymark_sim.gen.document_footprint import document_footprint, footprint_extent
from waymark_sim.gen.generate import generate_world
from waymark_sim.gen.world_document import (
    build_document_world,
    document_from_yaml,
    document_to_yaml,
    generate_from_document,
    world_to_document,
)
from waymark_sim.gen.world_document_edit import (
    add_entity,
    check_document,
    duplicate_entity,
    move_entity,
    resize_entity,
    rotate_entity,
    save_document,
)
from waymark_sim.maps.occupancy import OccupancyGrid

POLYGONS = [
    ((0.0, 0.0), (2.0, 0.0), (0.0, 3.0)),
    ((-2.0, -1.0), (1.0, -1.0), (1.0, 1.0), (0.0, 0.0), (-2.0, 1.0)),
    ((2.0, 3.0), (4.0, 3.0), (4.0, 7.0), (2.0, 7.0)),
]
SHIPPED_RECIPES = ("hospital", "mall", "plaza", "restaurant", "supermarket")


@pytest.fixture(scope="module")
def plaza_document():
    return world_to_document(generate_world("plaza", 0))


@pytest.mark.parametrize("vertices", POLYGONS)
def test_polygon_geometry_round_trip(vertices):
    world = generate_world("restaurant", 0)
    entity = replace(world.entities[0], footprint=vertices)
    document = world_to_document(replace(world, entities=[entity]))
    reloaded = build_document_world(document_from_yaml(document_to_yaml(document)))
    assert reloaded.entities[0].footprint == vertices
    assert reloaded.entities[0].pose == entity.pose
    assert "size" not in document["entities"][0]


@pytest.mark.parametrize("recipe", SHIPPED_RECIPES)
def test_seed_zero_world_round_trip(recipe):
    original = generate_world(recipe, 0)
    document = document_from_yaml(document_to_yaml(world_to_document(original)))
    raw = build_document_world(document)
    regenerated = generate_from_document(document)
    for reloaded in (raw, regenerated):
        assert [(entity.footprint, entity.pose) for entity in reloaded.entities] == [
            (entity.footprint, entity.pose) for entity in original.entities
        ]
        np.testing.assert_array_equal(
            OccupancyGrid.from_world(reloaded, 0.05).data,
            OccupancyGrid.from_world(original, 0.05).data,
        )


@pytest.mark.parametrize(
    "vertices",
    [
        None,
        [],
        [[0, 0], [1, 1]],
        [[0, 0], [1, 0], [0, 1, 2]],
        [[0, 0], [1, 0], [0, 1], [0, 0]],
        [[0, 0], [1, 0], [2, 0]],
        [[0, 0], [1, 1], [0, 1], [1, 0]],
        [[0, 0], [0, 1], [1, 0]],
        [[0, 0], [True, 0], [0, 1]],
        [[0, 0], ["1", 0], [0, 1]],
        [[0, 0], [float("nan"), 0], [0, 1]],
        [[0, 0], [float("inf"), 0], [0, 1]],
    ],
)
def test_invalid_polygon_has_a_specific_loader_error(plaza_document, vertices):
    document = copy.deepcopy(plaza_document)
    record = next(record for record in document["entities"] if "footprint" in record)
    record["footprint"] = vertices
    with pytest.raises(ValueError, match="footprint"):
        build_document_world(document)
    assert "footprint" in check_document(document).errors[0]


@pytest.mark.parametrize("mode", ["both", "neither"])
def test_loader_requires_exactly_one_geometry(plaza_document, mode):
    document = copy.deepcopy(plaza_document)
    record = document["entities"][0]
    if mode == "both":
        record["footprint"] = POLYGONS[0]
    else:
        record.pop("size")
    with pytest.raises(ValueError, match="exactly one of size or footprint"):
        build_document_world(document)


def test_polygon_edit_persistence(plaza_document, tmp_path):
    original = copy.deepcopy(plaza_document)
    fountain = next(record for record in original["entities"] if record["id"] == "fountain_0")
    vertices = copy.deepcopy(fountain["footprint"])
    edited = move_entity(original, "fountain_0", 40.1, 30.1)
    edited = rotate_entity(edited, "fountain_0")
    edited = duplicate_entity(edited, "fountain_0", (10, 0))
    for record in edited["entities"]:
        if record["id"].startswith("fountain_0"):
            assert record["footprint"] == vertices
            assert "size" not in record
    path = tmp_path / "polygon.yaml"
    assert not save_document(edited, path).errors
    assert document_from_yaml(path.read_text()) == edited
    assert original == plaza_document


@pytest.mark.parametrize("vertices", POLYGONS)
@pytest.mark.parametrize("scale", [(1.0, 1.0), (2.0, 0.5), (0.5, 3.0)])
def test_resize_scales_vertices_about_local_origin(plaza_document, vertices, scale):
    document = copy.deepcopy(plaza_document)
    record = next(record for record in document["entities"] if record["id"] == "fountain_0")
    record["footprint"] = [list(point) for point in vertices]
    width, depth = footprint_extent(vertices)
    resized = resize_entity(document, "fountain_0", (width * scale[0], depth * scale[1]), 2.0)
    result = next(record for record in resized["entities"] if record["id"] == "fountain_0")
    assert result["footprint"] == [[x * scale[0], y * scale[1]] for x, y in vertices]
    assert result["at"] == record["at"]
    assert document_footprint(result["footprint"], "fountain")
    assert "size" not in result


def test_new_category_entity_uses_polygon_extents(plaza_document):
    edited = add_entity(plaza_document, "fountain", 10, 10)
    assert edited["entities"][-1]["size"] == [6.0, 6.0]
    assert "footprint" not in edited["entities"][-1]
