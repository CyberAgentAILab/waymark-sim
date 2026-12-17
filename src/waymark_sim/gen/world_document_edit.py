# SPDX-License-Identifier: Apache-2.0
"""Edit operations on a YAML world document: each takes a document and returns a new one.

The input is never mutated, so an undo history is simply a stack of documents
(:class:`EditHistory`). Every operation keeps the document *relative to the catalog*, the
way :func:`~waymark_sim.gen.world_document.world_to_document` writes it: a field set back to
its catalog default is removed rather than written out, so an exported document that has
been edited and edited back saves byte-identical to the original.

:func:`check_document` is the per-edit status the editor shows: structural errors (duplicate
ids, a bad size), the ``generate_world`` gate's reasons, the goals it prunes and the
instruction it generates. :func:`save_document` writes a document only when that status is
clean.
"""

from __future__ import annotations

import copy
import math
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, NamedTuple

from waymark_sim.core.types import EntityFlags, World
from waymark_sim.gen.catalog import default_catalog
from waymark_sim.gen.document_footprint import (
    document_footprint,
    footprint_extent,
    scaled_footprint,
)
from waymark_sim.gen.generate import GenerationError
from waymark_sim.gen.validate import validate_world
from waymark_sim.gen.world_document import (
    build_document_world,
    document_to_yaml,
    generate_from_document,
)
from waymark_sim.gen.world_document import (
    document_errors as document_errors,
)

type Document = dict[str, Any]
type EntityRecord = dict[str, Any]

QUARTER_TURN = math.pi / 2
# The yaw of quarter turn n (mod 4), written exactly as recipes write them.
AXIS_YAWS = (0.0, math.pi / 2, math.pi, -math.pi / 2)
AXIS_TOLERANCE = 1e-9
# Size of an added entity whose category the document has no example of yet [m].
DEFAULT_ADDED_SIZE = (1.0, 1.0)
DEFAULT_DUPLICATE_OFFSET = (1.0, 0.0)
_DEFAULT_FLAGS = asdict(EntityFlags())


# -- entity edits ----------------------------------------------------------------------------


def move_entity(document: Mapping[str, Any], entity_id: str, x: float, y: float) -> Document:
    """``entity_id`` placed at ``(x, y)``, keeping its yaw."""

    def place(record: EntityRecord) -> None:
        record["at"] = [float(x), float(y), float(record["at"][2])]

    return _edit_entity(document, entity_id, place)


def rotate_entity(document: Mapping[str, Any], entity_id: str, quarter_turns: int = 1) -> Document:
    """``entity_id`` turned by ``quarter_turns`` x 90 degrees about its centre (ccw positive)."""

    def turn(record: EntityRecord) -> None:
        x, y, yaw = record["at"]
        record["at"] = [x, y, turned_yaw(float(yaw), quarter_turns)]

    return _edit_entity(document, entity_id, turn)


def turned_yaw(yaw: float, quarter_turns: int) -> float:
    """``yaw`` plus ``quarter_turns`` x 90 degrees, wrapped to [-pi, pi].

    A yaw already on a quarter turn lands exactly on one of :data:`AXIS_YAWS`, so repeated
    turns never accumulate float error and four of them give back the written value.
    """
    if quarter_turns % 4 == 0:
        return yaw
    nearest_quarter = round(yaw / QUARTER_TURN)
    if math.isclose(yaw, nearest_quarter * QUARTER_TURN, abs_tol=AXIS_TOLERANCE):
        return AXIS_YAWS[(nearest_quarter + quarter_turns) % 4]
    return math.remainder(yaw + quarter_turns * QUARTER_TURN, 2 * math.pi)


def resize_entity(
    document: Mapping[str, Any], entity_id: str, size: tuple[float, float], height: float
) -> Document:
    """Set positive extents/height; polygons scale about their unchanged local origin."""
    if not all(math.isfinite(value) and value > 0 for value in (*size, height)):
        raise ValueError(f"{entity_id}: size and height must be positive, got {size}, {height}")

    def reshape(record: EntityRecord) -> None:
        if "footprint" in record:
            vertices = document_footprint(record["footprint"], entity_id)
            scaled = scaled_footprint(vertices, size)
            record["footprint"] = [list(point) for point in document_footprint(scaled, entity_id)]
        else:
            record["size"] = [float(length) for length in size]
        _set_override(record, "height", float(height), _catalog_spec(record).height)

    return _edit_entity(document, entity_id, reshape)


def rename_entity(
    document: Mapping[str, Any], entity_id: str, new_id: str, names: Mapping[str, str]
) -> Document:
    """``entity_id`` renamed to ``new_id`` with display ``names`` (``{"en": ..., "ja": ...}``)."""
    if not new_id:
        raise ValueError("an entity id cannot be empty")
    if new_id != entity_id and new_id in entity_ids(document):
        raise ValueError(f"entity id {new_id!r} is already used")

    def rename(record: EntityRecord) -> None:
        record["id"] = new_id
        displayed = {language: text for language, text in names.items() if text}
        _set_override(record, "names", displayed, _catalog_spec(record).names)

    return _edit_entity(document, entity_id, rename)


def set_entity_attributes(
    document: Mapping[str, Any],
    entity_id: str,
    landmark: bool,
    color_key: str | None,
    flags: Mapping[str, bool],
) -> Document:
    """``entity_id`` with its landmark bit, colour and flags set.

    ``color_key`` is a key of the category's ``color_choices``, or ``None`` to keep the
    current colour (which may be a recipe palette colour no choice reproduces). A choice sets
    ``color_rgb`` and ``semantics["color"]`` together, which is what the instruction generator
    names the entity by.
    """
    _reject_unknown_flags(flags)

    def assign(record: EntityRecord) -> None:
        _set_override(record, "landmark", bool(landmark), _catalog_spec(record).landmark)
        _apply_colour(record, color_key)
        changed = {
            name: bool(value) for name, value in flags.items() if value != _DEFAULT_FLAGS[name]
        }
        _set_override(record, "flags", changed, {})

    return _edit_entity(document, entity_id, assign)


def add_entity(document: Mapping[str, Any], category: str, x: float, y: float) -> Document:
    """A new ``category`` entity at ``(x, y)`` with a fresh id.

    It takes the extents of the first entity of that category already in the document
    (a polygon contributes its bounding width and depth), else :data:`DEFAULT_ADDED_SIZE`.
    """
    default_catalog().spec(category)  # an unknown category is a KeyError here, not at save
    record: EntityRecord = {
        "id": unique_entity_id(document, category),
        "category": category,
        "at": [float(x), float(y), 0.0],
        "size": list(_example_size(document, category)),
    }
    edited = copy.deepcopy(dict(document))
    edited["entities"].append(record)
    return edited


def duplicate_entity(
    document: Mapping[str, Any],
    entity_id: str,
    offset: tuple[float, float] = DEFAULT_DUPLICATE_OFFSET,
) -> Document:
    """A copy of ``entity_id`` shifted by ``offset``, with a fresh id derived from the original."""
    original = entity_record(document, entity_id)
    duplicate = copy.deepcopy(original)
    duplicate["id"] = unique_entity_id(document, entity_id)
    x, y, yaw = original["at"]
    duplicate["at"] = [float(x) + offset[0], float(y) + offset[1], yaw]
    edited = copy.deepcopy(dict(document))
    edited["entities"].append(duplicate)
    return edited


def delete_entity(document: Mapping[str, Any], entity_id: str) -> Document:
    entity_record(document, entity_id)  # a KeyError for an id that is not there
    edited = copy.deepcopy(dict(document))
    edited["entities"] = [record for record in edited["entities"] if record["id"] != entity_id]
    return edited


def set_spawn(document: Mapping[str, Any], x: float, y: float, yaw: float) -> Document:
    edited = copy.deepcopy(dict(document))
    edited["spawn"] = [float(x), float(y), float(yaw)]
    return edited


# -- queries ---------------------------------------------------------------------------------


def entity_ids(document: Mapping[str, Any]) -> list[str]:
    return [record["id"] for record in document["entities"]]


def unique_entity_id(document: Mapping[str, Any], stem: str) -> str:
    """``<stem>_<n>`` for the smallest ``n >= 1`` the document does not use yet."""
    used = set(entity_ids(document))
    return next(
        f"{stem}_{number}" for number in range(1, len(used) + 2) if f"{stem}_{number}" not in used
    )


class DocumentStatus(NamedTuple):
    """The editor's status line: ``errors`` empty means the document generates and may be saved."""

    errors: list[str]
    pruned_entity_ids: list[str]
    instruction: str


def check_document(document: Mapping[str, Any], seed: int = 0) -> DocumentStatus:
    """Run the document through the same gate a recipe meets and report what it decided.

    A rejected layout is reported with the ``GenerationError`` ``generate_from_document``
    raises, so the editor reports the same error the CLI and the Python API raise.
    """
    # The loader goes first: it is what reports a missing required key, which
    # document_errors would otherwise trip over as a KeyError. A value of the wrong type
    # (``at: null``) is a TypeError from the conversion, and is the user's error all the same.
    try:
        raw_world = build_document_world(document, seed)
    except (TypeError, ValueError) as error:
        return DocumentStatus([f"invalid document: {error}"], [], "")
    errors = document_errors(document)
    if errors:
        return DocumentStatus(errors, [], "")
    # The gate prunes unreachable goals without saying which; this validation is what names
    # them, on a rejected layout as well as an accepted one.
    resolution = float(raw_world.config.get("map_resolution", 0.05))
    reachable = set(validate_world(raw_world, resolution).reachable_goal_indices)
    pruned = [
        goal.entity_id or "?"
        for index, goal in enumerate(raw_world.goals)
        if index not in reachable
    ]
    try:
        world = generate_from_document(document, seed)
    except GenerationError as error:
        return DocumentStatus([str(error)], pruned, "")
    return DocumentStatus([], pruned, _instruction_text(world))


def save_document(document: Mapping[str, Any], path: Path, seed: int = 0) -> DocumentStatus:
    """Write ``document`` to ``path`` unless :func:`check_document` reports an error.

    The returned status says which happened: no errors means the file was written.
    """
    status = check_document(document, seed)
    if not status.errors:
        path.write_text(document_to_yaml(document))
    return status


def _instruction_text(world: World) -> str:
    if world.instruction is None:
        return ""
    return world.instruction.text


# -- history ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class EditHistory:
    """Undo / redo as two stacks of document snapshots around the current one.

    Immutable: every step returns a new history, and a step with nothing to undo or redo
    returns the history itself.
    """

    current: Document
    undo_stack: tuple[Document, ...] = ()
    redo_stack: tuple[Document, ...] = ()

    def push(self, document: Document) -> EditHistory:
        """``document`` made current; a new edit discards whatever could be redone."""
        return EditHistory(document, (*self.undo_stack, self.current))

    def undo(self) -> EditHistory:
        if not self.undo_stack:
            return self
        return EditHistory(
            self.undo_stack[-1], self.undo_stack[:-1], (*self.redo_stack, self.current)
        )

    def redo(self) -> EditHistory:
        if not self.redo_stack:
            return self
        return EditHistory(
            self.redo_stack[-1], (*self.undo_stack, self.current), self.redo_stack[:-1]
        )


# -- helpers ---------------------------------------------------------------------------------


def _edit_entity(
    document: Mapping[str, Any], entity_id: str, edit: Callable[[EntityRecord], None]
) -> Document:
    """A deep copy of ``document`` with ``edit`` applied in place to the copy of ``entity_id``."""
    entity_record(document, entity_id)
    edited = copy.deepcopy(dict(document))
    edit(next(record for record in edited["entities"] if record["id"] == entity_id))
    return edited


def entity_record(document: Mapping[str, Any], entity_id: str) -> EntityRecord:
    for record in document["entities"]:
        if record["id"] == entity_id:
            return record
    raise KeyError(f"no entity {entity_id!r} in the document")


def _catalog_spec(record: Mapping[str, Any]):
    return default_catalog().spec(record["category"])


def _set_override(record: EntityRecord, key: str, value: Any, default: Any) -> None:
    """Write ``key`` only when it differs from the catalog default, as the exporter does."""
    if value == default:
        record.pop(key, None)
        return
    record[key] = value


def _apply_colour(record: EntityRecord, color_key: str | None) -> None:
    """Paint ``record`` with a ``color_choices`` entry; ``None`` leaves its colour alone."""
    if color_key is None:
        return
    record["color_rgb"] = _choice_rgb(record, color_key)
    record["semantics"] = {**record.get("semantics", {}), "color": color_key}


def _choice_rgb(record: Mapping[str, Any], color_key: str) -> list[float]:
    choices = {choice.key: choice for choice in _catalog_spec(record).color_choices}
    if color_key not in choices:
        raise ValueError(f"{record['category']} has no colour choice {color_key!r}")
    return [float(channel) for channel in choices[color_key].rgb]


def _reject_unknown_flags(flags: Mapping[str, bool]) -> None:
    unknown = sorted(set(flags) - set(_DEFAULT_FLAGS))
    if unknown:
        raise ValueError(
            f"unknown flag(s) {unknown}; expected a subset of {sorted(_DEFAULT_FLAGS)}"
        )


def _example_size(document: Mapping[str, Any], category: str) -> tuple[float, float]:
    sizes = (
        _record_extent(record) for record in document["entities"] if record["category"] == category
    )
    width, depth = next(sizes, DEFAULT_ADDED_SIZE)
    return (float(width), float(depth))


def _record_extent(record: Mapping[str, Any]) -> tuple[float, float]:
    if "footprint" in record:
        return footprint_extent(document_footprint(record["footprint"], record["id"]))
    width, depth = record["size"]
    return (float(width), float(depth))
