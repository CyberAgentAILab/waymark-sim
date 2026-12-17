# SPDX-License-Identifier: Apache-2.0
"""Pure edit operations on a YAML world document, and the per-edit status."""

from __future__ import annotations

import copy
import math
from pathlib import Path

import pytest

from waymark_sim.gen.catalog import default_catalog
from waymark_sim.gen.generate import GenerationError, generate_world
from waymark_sim.gen.world_document import (
    build_document_world,
    document_from_yaml,
    document_to_yaml,
    generate_from_document,
    world_to_document,
)
from waymark_sim.gen.world_document_edit import (
    DEFAULT_ADDED_SIZE,
    Document,
    EditHistory,
    EntityRecord,
    add_entity,
    check_document,
    delete_entity,
    document_errors,
    duplicate_entity,
    entity_ids,
    move_entity,
    rename_entity,
    resize_entity,
    rotate_entity,
    save_document,
    set_entity_attributes,
    set_spawn,
    turned_yaw,
    unique_entity_id,
)

SEED = 0
TABLE_CATEGORY = "dining_table"


@pytest.fixture(scope="module")
def pristine() -> Document:
    return world_to_document(generate_world("restaurant", SEED))


@pytest.fixture
def document(pristine: Document) -> Document:
    return copy.deepcopy(pristine)


def _record(document: Document, entity_id: str) -> EntityRecord:
    return next(record for record in document["entities"] if record["id"] == entity_id)


def _table_id(document: Document) -> str:
    return next(r["id"] for r in document["entities"] if r["category"] == TABLE_CATEGORY)


@pytest.mark.parametrize("recipe", ["supermarket", "restaurant", "mall"])
def test_an_unedited_document_saves_to_the_yaml_it_was_loaded_from(recipe: str):
    text = document_to_yaml(world_to_document(generate_world(recipe, SEED)))
    assert document_to_yaml(EditHistory(document_from_yaml(text)).current) == text


def test_move_keeps_the_yaw(document: Document):
    table_id = _table_id(document)
    yaw = _record(document, table_id)["at"][2]

    moved = move_entity(document, table_id, 5.0, 6.5)

    assert _record(moved, table_id)["at"] == [5.0, 6.5, yaw]


def test_an_edit_never_mutates_its_input(document: Document, pristine: Document):
    move_entity(document, _table_id(document), 5.0, 6.5)

    assert document == pristine


def test_a_quarter_turn_adds_ninety_degrees(document: Document):
    table_id = _table_id(document)
    yaw = _record(document, table_id)["at"][2]

    turned = rotate_entity(document, table_id)

    assert _record(turned, table_id)["at"][2] == pytest.approx(
        math.remainder(yaw + math.pi / 2, 2 * math.pi)
    )


def test_four_quarter_turns_give_back_the_written_document(document: Document):
    table_id = _table_id(document)

    full_circle = document
    for _ in range(4):
        full_circle = rotate_entity(full_circle, table_id)

    assert _record(full_circle, table_id)["at"] == _record(document, table_id)["at"]
    assert document_to_yaml(full_circle) == document_to_yaml(document)


@pytest.mark.parametrize(
    ("yaw", "quarter_turns", "expected"),
    [
        (0.3, 4, 0.3),
        (0.3, -8, 0.3),
        (math.pi, 1, -math.pi / 2),
        (0.0, -1, -math.pi / 2),
        (0.3, 1, 0.3 + math.pi / 2),
        (3.0, 1, 3.0 + math.pi / 2 - 2 * math.pi),
    ],
)
def test_turned_yaw_wraps_on_and_off_the_axes(yaw: float, quarter_turns: int, expected: float):
    assert turned_yaw(yaw, quarter_turns) == pytest.approx(expected)


def test_resize_writes_the_height_only_when_it_leaves_the_catalog(document: Document):
    wall = _record(document, "wall_n")

    catalog_height = default_catalog().spec("wall").height

    taller = resize_entity(document, "wall_n", (26.0, 0.3), catalog_height + 1.0)
    back = resize_entity(taller, "wall_n", (wall["size"][0], wall["size"][1]), catalog_height)

    assert _record(taller, "wall_n")["size"] == [26.0, 0.3]
    assert _record(taller, "wall_n")["height"] == catalog_height + 1.0
    assert _record(back, "wall_n") == wall
    with pytest.raises(ValueError, match="positive"):
        resize_entity(document, "wall_n", (0.0, 1.0), 3.0)


def test_rename_moves_the_record_to_the_new_id_with_its_display_names(document: Document):
    table_id, new_id = _table_id(document), "window_table"

    renamed = rename_entity(document, table_id, new_id, {"en": "window table", "ja": ""})

    assert new_id in entity_ids(renamed)
    assert table_id not in entity_ids(renamed)
    assert _record(renamed, new_id)["names"] == {"en": "window table"}


def test_rename_refuses_an_id_already_used(document: Document):
    with pytest.raises(ValueError, match="already used"):
        rename_entity(document, _table_id(document), "wall_n", {})


def test_rename_refuses_an_empty_id(document: Document):
    with pytest.raises(ValueError, match="empty"):
        rename_entity(document, _table_id(document), "", {})


@pytest.fixture
def with_machine(document: Document) -> Document:
    return add_entity(document, "vending_machine", 5.0, 5.0)


def test_a_colour_choice_sets_the_rgb_with_the_semantic_colour(with_machine: Document):
    machine_id = entity_ids(with_machine)[-1]

    edited = set_entity_attributes(with_machine, machine_id, True, "blue", {})

    record = _record(edited, machine_id)
    assert record["semantics"] == {"color": "blue"}
    assert record["color_rgb"] == [0.15, 0.35, 0.80]
    kept = set_entity_attributes(edited, machine_id, True, None, {})
    assert _record(kept, machine_id)["semantics"] == {"color": "blue"}
    with pytest.raises(ValueError, match="no colour choice"):
        set_entity_attributes(with_machine, machine_id, True, "teal", {})


def test_attributes_store_only_what_differs_from_the_catalog(with_machine: Document):
    machine_id = entity_ids(with_machine)[-1]
    flags = {"collidable": True, "lidar_visible": False}

    edited = set_entity_attributes(with_machine, machine_id, False, None, flags)

    assert _record(edited, machine_id)["landmark"] is False
    assert _record(edited, machine_id)["flags"] == {"lidar_visible": False}
    restored = set_entity_attributes(edited, machine_id, True, None, {})
    assert "landmark" not in _record(restored, machine_id)
    with pytest.raises(ValueError, match="unknown flag"):
        set_entity_attributes(with_machine, machine_id, True, None, {"colidable": False})


def test_add_places_a_fresh_id_at_the_point(document: Document):
    added = add_entity(document, TABLE_CATEGORY, 3.0, 4.0)["entities"][-1]

    assert added["id"] not in entity_ids(document)
    assert added["at"] == [3.0, 4.0, 0.0]
    with pytest.raises(KeyError):
        add_entity(document, "spaceship", 3.0, 4.0)


def test_add_sizes_an_entity_like_the_first_of_its_category(document: Document):
    table = _record(document, _table_id(document))

    with_table = add_entity(document, TABLE_CATEGORY, 3.0, 4.0)
    with_machine = add_entity(document, "vending_machine", 3.0, 4.0)

    assert with_table["entities"][-1]["size"] == table["size"]
    assert with_machine["entities"][-1]["size"] == list(DEFAULT_ADDED_SIZE)


def test_duplicate_copies_every_field_but_its_id_or_position(document: Document):
    table_id = _table_id(document)
    original = _record(document, table_id)

    duplicated = duplicate_entity(document, table_id, (0.0, 2.0))

    copy_record = duplicated["entities"][-1]
    assert copy_record["id"] == f"{table_id}_1"
    assert copy_record["at"] == [original["at"][0], original["at"][1] + 2.0, original["at"][2]]
    assert {k: v for k, v in copy_record.items() if k not in ("id", "at")} == {
        k: v for k, v in original.items() if k not in ("id", "at")
    }


def test_delete_removes_exactly_one_entity(document: Document):
    table_id = _table_id(document)

    remaining = delete_entity(document, table_id)

    assert entity_ids(remaining) == [i for i in entity_ids(document) if i != table_id]
    with pytest.raises(KeyError):
        delete_entity(document, "no_such_entity")


def test_set_spawn_replaces_the_pose(document: Document):
    assert set_spawn(document, 2.0, 3.0, 1.5)["spawn"] == [2.0, 3.0, 1.5]


def test_unique_id_skips_the_ones_already_used(document: Document):
    first = unique_entity_id(document, "trash_bin")
    with_first = add_entity(document, "trash_bin", 1.0, 1.0)

    assert first not in entity_ids(document)
    assert with_first["entities"][-1]["id"] == first
    assert unique_entity_id(with_first, "trash_bin") not in entity_ids(with_first)


def test_duplicate_ids_block_the_status_with_an_error(document: Document):
    document["entities"].append(copy.deepcopy(document["entities"][0]))

    status = check_document(document, SEED)

    assert document_errors(document) == [f"duplicate entity id {document['entities'][0]['id']!r}"]
    assert status.errors == document_errors(document)


def test_a_non_positive_size_blocks_the_status_with_an_error(document: Document):
    table_id = _table_id(document)
    _record(document, table_id)["size"] = [0.0, 1.0]

    assert document_errors(document) == [f"entity {table_id!r}: size must be positive"]
    assert check_document(document, SEED).errors == document_errors(document)


def test_status_of_the_exported_document_is_clean_with_an_instruction(pristine: Document):
    status = check_document(pristine, SEED)

    assert status.errors == [] and status.pruned_entity_ids == []
    assert status.instruction == generate_from_document(pristine, SEED).instruction.text


def test_status_reports_the_goal_a_new_block_walls_off(document: Document):
    walled_off = build_document_world(document, SEED).goals[0]
    goal_x, goal_y, _ = walled_off.pose
    with_wall = add_entity(document, "wall", goal_x, goal_y)
    block_id = with_wall["entities"][-1]["id"]
    with_block = resize_entity(with_wall, block_id, (0.8, 0.8), 3.0)

    status = check_document(with_block, SEED)

    assert status.errors == []
    assert status.pruned_entity_ids == [walled_off.entity_id]


def test_status_reports_a_blocked_spawn(document: Document):
    status = check_document(set_spawn(document, *_record(document, "wall_n")["at"]), SEED)

    assert len(status.errors) == 1 and "not in free space" in status.errors[0]
    assert status.instruction == ""
    landmark_ids = [goal.entity_id for goal in build_document_world(document, SEED).goals]
    assert status.pruned_entity_ids == landmark_ids


def test_a_rejected_layout_is_reported_with_the_error_the_api_raises(document: Document):
    blocked = set_spawn(document, *_record(document, "wall_n")["at"])

    with pytest.raises(GenerationError) as raised:
        generate_from_document(blocked, SEED)

    assert check_document(blocked, SEED).errors == [str(raised.value)]


def test_status_reports_a_document_the_loader_refuses(document: Document):
    misspelled_key = "heigth"
    document["entities"][0][misspelled_key] = 1.0

    assert misspelled_key in check_document(document, SEED).errors[0]


def test_status_reports_an_unknown_category_instead_of_raising(document: Document):
    document["entities"][0]["category"] = "spaceship"

    status = check_document(document, SEED)

    assert status.errors == [
        f"invalid document: entity {document['entities'][0]['id']!r}: unknown category 'spaceship'"
    ]


@pytest.mark.parametrize(
    ("missing_key", "expected_error"),
    [
        ("size", "entity {entity_id!r}: exactly one of size or footprint is required"),
        ("id", "entity #0: missing required key(s) ['id']"),
    ],
)
def test_status_reports_an_entity_missing_a_required_key_instead_of_raising(
    document: Document, missing_key: str, expected_error: str
):
    entity_id = document["entities"][0]["id"]
    del document["entities"][0][missing_key]

    status = check_document(document, SEED)

    assert status.errors == [f"invalid document: {expected_error.format(entity_id=entity_id)}"]


@pytest.mark.parametrize("size", [[0], [0, 1, 1], "12", 1, [1, None], ["wide", 1]])
def test_status_reports_a_size_without_two_lengths_instead_of_raising(
    document: Document, size: object
):
    entity_id = document["entities"][0]["id"]
    document["entities"][0]["size"] = size

    status = check_document(document, SEED)

    assert status.errors == [f"invalid document: entity {entity_id!r}: size must be [width, depth]"]


def test_status_reports_a_value_of_the_wrong_type_instead_of_raising(document: Document):
    # Duplicate ids alongside the bad value: the loader's error is the one reported.
    document["entities"].append(copy.deepcopy(document["entities"][0]))
    document["entities"][0]["at"] = None

    status = check_document(document, SEED)

    assert len(status.errors) == 1 and status.errors[0].startswith("invalid document: ")


def test_save_refuses_a_value_of_the_wrong_type_instead_of_raising(
    document: Document, tmp_path: Path
):
    document["entities"][0]["size"] = [None, 1.0]
    path = tmp_path / "document.yaml"

    status = save_document(document, path, SEED)

    assert status.errors[0].startswith("invalid document: ") and not path.exists()


def test_status_reports_a_document_without_entities_instead_of_raising(document: Document):
    del document["entities"]

    status = check_document(document, SEED)

    assert len(status.errors) == 1
    assert status.errors[0].startswith("invalid document: document: missing required key(s)")
    assert "'entities'" in status.errors[0]


def test_save_refuses_a_document_missing_a_required_key(document: Document, tmp_path: Path):
    path = tmp_path / "world.yaml"
    path.write_text("untouched")
    del document["entities"][0]["size"]

    status = save_document(document, path, SEED)

    assert status.errors
    assert path.read_text() == "untouched"


def test_save_writes_a_document_the_gate_accepts(pristine: Document, tmp_path: Path):
    path = tmp_path / "world.yaml"

    status = save_document(pristine, path, SEED)

    assert status.errors == []
    assert path.read_text() == document_to_yaml(pristine)


def test_save_refuses_a_document_the_gate_rejects(document: Document, tmp_path: Path):
    path = tmp_path / "world.yaml"
    path.write_text("untouched")
    blocked = set_spawn(document, *_record(document, "wall_n")["at"])

    status = save_document(blocked, path, SEED)

    assert status.errors
    assert path.read_text() == "untouched"


def test_history_steps_through_the_snapshots_in_both_directions():
    history = EditHistory({"step": 0}).push({"step": 1}).push({"step": 2})

    undone = history.undo()
    assert undone.current == {"step": 1}
    assert undone.redo().current == {"step": 2}
    assert undone.undo().current == {"step": 0}
    assert history.current == {"step": 2}  # every step is a new history


def test_a_step_with_nothing_to_undo_or_redo_returns_the_same_history():
    history = EditHistory({"step": 0})

    assert history.undo() is history
    assert history.redo() is history


def test_a_new_edit_discards_what_could_be_redone():
    history = EditHistory({"step": 0}).push({"step": 1}).undo()

    edited = history.push({"step": 2})

    assert edited.redo() is edited
    assert edited.current == {"step": 2}
