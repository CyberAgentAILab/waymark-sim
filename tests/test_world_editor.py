# SPDX-License-Identifier: Apache-2.0
"""Pure helpers of the browser world editor: grid snapping and the floor click."""

from __future__ import annotations

import math
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from waymark_sim.core.types import Entity
from waymark_sim.gen.generate import generate_world
from waymark_sim.gen.world_document import build_document_world, world_to_document
from waymark_sim.gen.world_document_edit import (
    EditHistory,
    delete_entity,
    move_entity,
    rename_entity,
    set_entity_attributes,
)
from waymark_sim.viz.world_editor import (
    WorldEditor,
    floor_point,
    footprint_box_position,
    footprint_size,
    snap,
)


@pytest.mark.parametrize(
    ("value", "step", "expected"),
    [(0.31, 0.1, 0.3), (-0.26, 0.5, -0.5), (1.234, 0.0, 1.234), (1.234, -1.0, 1.234)],
)
def test_snap_rounds_to_the_grid_and_a_non_positive_step_disables_it(
    value: float, step: float, expected: float
):
    assert snap(value, step) == expected


def test_snap_writes_no_float_noise_or_negative_zero():
    assert repr(snap(0.30000001, 0.1)) == "0.3"
    assert repr(snap(-0.01, 0.1)) == "0.0"


def _click(origin, direction) -> SimpleNamespace:
    return SimpleNamespace(ray_origin=origin, ray_direction=direction)


def test_floor_point_is_where_a_downward_ray_meets_the_floor():
    assert floor_point(_click((1.0, 2.0, 10.0), (0.1, 0.0, -1.0))) == pytest.approx((2.0, 2.0))


@pytest.mark.parametrize(
    "click",
    [
        _click(None, None),
        _click((0.0, 0.0, 10.0), (1.0, 0.0, 0.0)),  # parallel to the floor
        _click((0.0, 0.0, 10.0), (0.0, 0.0, 1.0)),  # pointing away from it
    ],
)
def test_floor_point_is_none_for_a_ray_that_never_meets_the_floor(click: SimpleNamespace):
    assert floor_point(click) is None


@pytest.mark.parametrize(
    "yaw, expected",
    [
        (0.0, (13.0, 25.0, 1.0)),
        (math.pi / 2, (5.0, 23.0, 1.0)),
        (math.pi, (7.0, 15.0, 1.0)),
    ],
)
def test_offset_polygon_preview_box_keeps_its_rotated_local_centre(yaw, expected):
    entity = Entity(
        id="offset",
        category="wall",
        pose=(10.0, 20.0, yaw),
        height=2.0,
        footprint=((2.0, 3.0), (4.0, 3.0), (2.0, 7.0)),
    )
    assert footprint_size(entity) == (2.0, 4.0)
    assert footprint_box_position(entity) == pytest.approx(expected)


@pytest.fixture
def pinned_editor():
    document = world_to_document(generate_world("restaurant", 0))
    document["instruction_target"] = "kitchen_prep_1"
    editor = object.__new__(WorldEditor)
    editor.seed, editor.selected = 0, "kitchen_prep_1"
    editor.history = EditHistory(document, (document,), (document,))
    editor._world = build_document_world(document)
    editor._lock = threading.RLock()
    editor._checker, editor._redraw = Mock(), Mock()
    editor._refresh_count = 0
    editor.widgets = SimpleNamespace(
        notice=SimpleNamespace(content=""),
        status=SimpleNamespace(content="valid previous status"),
        panel=SimpleNamespace(selector=SimpleNamespace(options=())),
    )
    return editor


def _target_invalidating_edit(document, mode):
    if mode == "delete":
        return delete_entity(document, "kitchen_prep_1")
    if mode == "rename":
        return rename_entity(document, "kitchen_prep_1", "renamed_prep", {"en": "renamed"})
    return set_entity_attributes(document, "kitchen_prep_1", False, None, {})


@pytest.mark.parametrize("mode", ["delete", "rename", "remove_landmark"])
def test_invalid_target_edit_leaves_editor_unchanged(pinned_editor, mode):
    previous_history, previous_world = pinned_editor.history, pinned_editor._world
    pinned_editor.apply(
        lambda document: _target_invalidating_edit(document, mode), select="changed"
    )
    assert pinned_editor.history is previous_history
    assert pinned_editor._world is previous_world
    assert pinned_editor.selected == "kitchen_prep_1"
    assert pinned_editor.widgets.status.content == "valid previous status"
    assert "**refused:** instruction_target" in pinned_editor.widgets.notice.content
    pinned_editor._redraw.assert_not_called()
    pinned_editor._checker.submit.assert_not_called()


def test_valid_target_edit_refreshes_editor(pinned_editor):
    previous = pinned_editor.history
    pinned_editor.apply(lambda document: move_entity(document, "kitchen_prep_1", 12.3, 18.1))
    assert pinned_editor.history.undo_stack[-1] == previous.current
    assert pinned_editor.history.current["instruction_target"] == "kitchen_prep_1"
    assert pinned_editor.widgets.status.content == "*checking…*"
    assert pinned_editor.widgets.notice.content == ""
    pinned_editor._redraw.assert_called_once_with()
    pinned_editor._checker.submit.assert_called_once()
