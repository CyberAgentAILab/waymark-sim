# SPDX-License-Identifier: Apache-2.0
"""World-document schema contracts from the documented YAML format and catalog."""

import copy
import json
from dataclasses import fields
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from waymark_sim.core.types import EntityFlags
from waymark_sim.gen.catalog import default_catalog
from waymark_sim.gen.generate import generate_world
from waymark_sim.gen.recipes import available_recipes
from waymark_sim.gen.world_document import (
    DOCUMENT_KEYS,
    DOCUMENT_RECIPE,
    ENTITY_KEYS,
    REGION_KEYS,
    build_document_world,
    document_from_yaml,
    document_json_schema,
    document_to_yaml,
    generate_from_document,
    world_to_document,
)

SCHEMA_PATH = Path(__file__).resolve().parents[1] / "docs/schema/world_document.schema.json"
MINIMAL_DOCUMENT = {
    "bounds": [0, 0, 10, 10],
    "spawn": [1, 1, 0],
    "robot_radius": 0.3,
    "entities": [{"id": "wall", "category": "wall", "at": [5, 5, 0], "size": [1, 2]}],
    "regions": [{"id": "room", "polygon": [[0, 0], [10, 0], [10, 10]]}],
}


@pytest.fixture(scope="module")
def validator() -> Draft202012Validator:
    schema = document_json_schema()
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


@pytest.mark.docs
def test_published_schema_matches_generator():
    assert json.loads(SCHEMA_PATH.read_text(encoding="utf-8")) == document_json_schema()


def test_schema_covers_loader_keys(validator):
    schema = validator.schema
    assert set(schema["properties"]) == DOCUMENT_KEYS
    assert set(schema["$defs"]["entity"]["properties"]) == ENTITY_KEYS
    assert set(schema["$defs"]["region"]["properties"]) == REGION_KEYS
    assert set(schema["$defs"]["flags"]["properties"]) == {
        field.name for field in fields(EntityFlags)
    }


@pytest.mark.parametrize(
    "recipe", [name for name in available_recipes() if name != DOCUMENT_RECIPE]
)
def test_every_shipped_recipe_export_validates(validator, recipe):
    validator.validate(world_to_document(generate_world(recipe, 0)))


@pytest.mark.parametrize("path", [(), ("entities", 0), ("regions", 0), ("entities", 0, "flags")])
def test_unknown_keys_are_rejected(validator, path):
    document = copy.deepcopy(MINIMAL_DOCUMENT)
    document["entities"][0]["flags"] = {}
    record = document
    for key in path:
        record = record[key]
    record["typo"] = True
    assert not validator.is_valid(document)


@pytest.mark.parametrize("category", ["not_a_category", 42, None])
def test_unknown_categories_are_rejected(validator, category):
    document = copy.deepcopy(MINIMAL_DOCUMENT)
    document["entities"][0]["category"] = category
    assert not validator.is_valid(document)


@pytest.mark.parametrize("at", [[], [0, 0], [0, 0, 0, 0], [0, "x", 0]])
def test_entity_pose_requires_three_numbers(validator, at):
    document = copy.deepcopy(MINIMAL_DOCUMENT)
    document["entities"][0]["at"] = at
    assert not validator.is_valid(document)


@pytest.mark.parametrize(
    "path,key",
    [
        ((), "bounds"),
        ((), "spawn"),
        ((), "robot_radius"),
        ((), "entities"),
        (("entities", 0), "id"),
        (("entities", 0), "category"),
        (("entities", 0), "at"),
        (("entities", 0), "size"),
        (("regions", 0), "id"),
        (("regions", 0), "polygon"),
    ],
)
def test_required_document_fields(validator, path, key):
    document = copy.deepcopy(MINIMAL_DOCUMENT)
    record = document
    for component in path:
        record = record[component]
    del record[key]
    assert not validator.is_valid(document)


def test_catalog_categories_have_defaults_in_descriptions(validator):
    category = validator.schema["$defs"]["entity"]["properties"]["category"]
    assert set(category["enum"]) == set(default_catalog().categories)
    descriptions = {choice["const"]: choice["description"] for choice in category["oneOf"]}
    for key, spec in default_catalog().categories.items():
        assert str(spec.names) in descriptions[key]
        assert f"height={spec.height}" in descriptions[key]
        assert f"landmark={spec.landmark}" in descriptions[key]


def test_optional_entity_fields_validate(validator):
    document = copy.deepcopy(MINIMAL_DOCUMENT)
    document["entities"][0].update(
        {
            "color_rgb": None,
            "texture": None,
            "names": {"ja": "壁"},
            "semantics": {"seats": 2, "metadata": {"custom": [True, None]}},
            "flags": {"collidable": False},
            "landmark": True,
        }
    )
    validator.validate(document)


@pytest.mark.parametrize("mode", ["both", "neither", "polygon"])
def test_schema_geometry_exclusivity(validator, mode):
    document = copy.deepcopy(MINIMAL_DOCUMENT)
    record = document["entities"][0]
    if mode != "neither":
        record["footprint"] = [[0, 0], [1, 0], [0, 1]]
    if mode != "both":
        del record["size"]
    assert validator.is_valid(document) == (mode == "polygon")


@pytest.mark.parametrize("seed", range(5))
def test_polygon_instruction_target_round_trip(validator, seed):
    document = world_to_document(generate_world("plaza", 0))
    document["instruction_target"] = "fountain_0"
    validator.validate(document)
    loaded = document_from_yaml(document_to_yaml(document))
    raw = build_document_world(loaded)
    generated = generate_from_document(loaded, seed)
    exported = world_to_document(generated)
    validator.validate(exported)
    assert raw.config["instruction_target"] == "fountain_0"
    assert generated.goal.entity_id == "fountain_0"
    assert generated.entity("fountain_0").footprint == raw.entity("fountain_0").footprint
    assert generate_from_document(exported, seed).goal.entity_id == "fountain_0"


@pytest.mark.parametrize("target", [None, 42, ["fountain_0"]])
def test_schema_target_requires_entity_id_string(validator, target):
    document = copy.deepcopy(MINIMAL_DOCUMENT)
    document["instruction_target"] = target
    assert not validator.is_valid(document)


def test_polygon_target_changes_have_distinct_document_cache_entries(validator):
    from waymark_sim.gen.world_document import generate_from_document

    document = world_to_document(generate_world("plaza", 0))
    document["instruction_target"] = "fountain_0"
    first = generate_from_document(document)
    document["instruction_target"] = "kiosk_0"
    validator.validate(document)
    second = generate_from_document(document)
    document["instruction_target"] = "fountain_0"
    again = generate_from_document(document)
    assert first.goal.entity_id == again.goal.entity_id == "fountain_0"
    assert second.goal.entity_id == "kiosk_0"
    assert first.world_id != second.world_id
    assert first.goals == second.goals


def test_schema_valid_polygon_document_rejects_an_unreachable_target(validator):
    from waymark_sim.gen.generate import GenerationError
    from waymark_sim.gen.world_document import build_document_world, generate_from_document

    document = world_to_document(generate_world("plaza", 0))
    document["instruction_target"] = "fountain_0"
    target_goal = next(
        goal for goal in build_document_world(document).goals if goal.entity_id == "fountain_0"
    )
    x, y, _ = target_goal.pose
    document["entities"].append(
        {"id": "block_fountain_goal", "category": "wall", "at": [x, y, 0], "size": [1, 1]}
    )
    validator.validate(document)
    with pytest.raises(GenerationError, match="instruction target fountain_0 not reachable"):
        generate_from_document(document)
