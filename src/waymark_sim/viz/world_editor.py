# SPDX-License-Identifier: Apache-2.0
"""Browser editor (viser) for a YAML world document.

Every edit is one of the pure functions in :mod:`waymark_sim.gen.world_document_edit`,
applied to the current document and pushed onto an :class:`EditHistory`; the scene is then
redrawn from the result at once, and the document is run through the ``generate_world`` gate
(:func:`check_document`) on a background worker, so a slow check never holds up the next
edit. Only the latest document's result is shown: the goal of an unreachable (pruned)
landmark is drawn red, and the gate's reasons and the generated instruction go to the status
line. Saving writes back to the file that was opened and refuses a document the gate
rejects, so whatever is written loads and generates.

The server listens on localhost unless told otherwise: anyone who reaches the port can edit
and overwrite the document.

The view is top-down, every entity a box in its catalog colour; regions are drawn as
outlines and are not editable.
"""

from __future__ import annotations

import colorsys
import threading
import zlib
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import fields
from pathlib import Path
from typing import NamedTuple

import numpy as np
import viser

from waymark_sim.core.types import Entity, EntityFlags, World
from waymark_sim.gen.catalog import default_catalog
from waymark_sim.gen.world_document import build_document_world, document_from_yaml
from waymark_sim.gen.world_document_edit import (
    Document,
    DocumentStatus,
    EditHistory,
    add_entity,
    check_document,
    delete_entity,
    duplicate_entity,
    move_entity,
    rename_entity,
    resize_entity,
    rotate_entity,
    save_document,
    set_entity_attributes,
    set_spawn,
)

DEFAULT_HOST = "127.0.0.1"
DEFAULT_GRID_SNAP = 0.1
PRUNED_RGB = (220, 40, 40)
SPAWN_RGB = (40, 110, 230)
REGION_RGB = (120, 120, 120)
NO_SELECTION = "(none)"
KEEP_COLOUR = "(keep)"
FLAG_NAMES = tuple(flag.name for flag in fields(EntityFlags))
# Top-down camera height as a multiple of the world's longer side.
CAMERA_HEIGHT_PER_SIDE = 1.1
# Drag gizmo size in screen pixels, constant at any zoom: a 1 m gizmo is ~20 px in the
# whole-world view, and its plane handle too small to grab.
GIZMO_PIXELS = 100.0
# A camera exactly above its target makes the z-up orbit degenerate; tilt it by this much.
CAMERA_TILT = 1e-3
# A click ray whose z component is below this never meets the floor within the view.
PARALLEL_RAY_TOLERANCE = 1e-6
# Snapped coordinates are rounded so a 0.1 grid writes 0.3, not 0.30000000000000004.
SNAP_DECIMALS = 6
type Edit = Callable[[Document], Document]


def snap(value: float, step: float) -> float:
    """``value`` on the nearest multiple of ``step``; a non-positive step disables snapping."""
    if step <= 0:
        return float(value)
    return round(round(value / step) * step, SNAP_DECIMALS) + 0.0


def floor_point(event: viser.ScenePointerEvent) -> tuple[float, float] | None:
    """Where the click ray meets the floor ``z = 0``, or ``None`` when it never does."""
    if event.ray_origin is None or event.ray_direction is None:
        return None
    origin, direction = np.asarray(event.ray_origin), np.asarray(event.ray_direction)
    if abs(direction[2]) < PARALLEL_RAY_TOLERANCE or -origin[2] / direction[2] <= 0:
        return None
    point = origin - origin[2] / direction[2] * direction
    return (float(point[0]), float(point[1]))


def yaw_wxyz(yaw: float) -> tuple[float, float, float, float]:
    return (float(np.cos(yaw / 2)), 0.0, 0.0, float(np.sin(yaw / 2)))


def entity_rgb(entity: Entity, pruned_ids: set[str]) -> tuple[int, int, int]:
    """Red for a pruned goal's landmark, else its colour, else a fixed hue per category."""
    if entity.id in pruned_ids:
        return PRUNED_RGB
    if entity.color_rgb is not None:
        return _rgb255(entity.color_rgb)
    hue = zlib.crc32(entity.category.encode()) % 360 / 360
    return _rgb255(colorsys.hsv_to_rgb(hue, 0.35, 0.8))


def footprint_size(entity: Entity) -> tuple[float, float]:
    x_coordinates = [x for x, _ in entity.footprint]
    y_coordinates = [y for _, y in entity.footprint]
    return (max(x_coordinates) - min(x_coordinates), max(y_coordinates) - min(y_coordinates))


def footprint_box_position(entity: Entity) -> tuple[float, float, float]:
    """World centre of the local bounding box, including an off-centre polygon's offset."""
    x_coordinates, y_coordinates = zip(*entity.footprint, strict=True)
    local_x = (min(x_coordinates) + max(x_coordinates)) / 2
    local_y = (min(y_coordinates) + max(y_coordinates)) / 2
    x, y, yaw = entity.pose
    centre_x = x + np.cos(yaw) * local_x - np.sin(yaw) * local_y
    centre_y = y + np.sin(yaw) * local_x + np.cos(yaw) * local_y
    return (float(centre_x), float(centre_y), entity.height / 2)


def status_markdown(status: DocumentStatus) -> str:
    lines = [f"**instruction:** {status.instruction or '-'}"]
    lines += [f"**unreachable goal:** `{entity_id}`" for entity_id in status.pruned_entity_ids]
    lines += [f"**error:** {error}" for error in status.errors]
    return "  \n".join(lines)


def _rgb255(colour: tuple[float, float, float]) -> tuple[int, int, int]:
    red, green, blue = (round(255 * min(max(float(c), 0.0), 1.0)) for c in colour)
    return (red, green, blue)


class EntityPanel:
    """The GUI folder that shows the selected entity and turns its fields into edits."""

    def __init__(self, gui: viser.GuiApi) -> None:
        with gui.add_folder("Selected entity"):
            self.selector = gui.add_dropdown("entity", (NO_SELECTION,))
            self.entity_id = gui.add_text("id", "")
            self.name_en = gui.add_text("name (en)", "")
            self.name_ja = gui.add_text("name (ja)", "")
            self.rename_button = gui.add_button("apply id / names")
            self.position = gui.add_vector2("position [m]", (0.0, 0.0), step=0.01)
            self.move_button = gui.add_button("apply position")
            self.rotate_button = gui.add_button("rotate 90°")
            self.size = gui.add_vector2("local extents (w, d) [m]", (1.0, 1.0), step=0.01)
            self.height = gui.add_number("height [m]", 1.0, min=0.01, step=0.01)
            self.resize_button = gui.add_button("apply size / height")
            self.attributes = AttributeWidgets(gui)
            self.duplicate_button = gui.add_button("duplicate")
            self.delete_button = gui.add_button("delete")

    def show(self, entity: Entity) -> None:
        self.entity_id.value = entity.id
        self.name_en.value = entity.names.get("en", "")
        self.name_ja.value = entity.names.get("ja", "")
        self.position.value = (entity.pose[0], entity.pose[1])
        self.size.value = footprint_size(entity)
        self.height.value = entity.height
        self.attributes.show(entity)

    def names(self) -> dict[str, str]:
        return {"en": self.name_en.value, "ja": self.name_ja.value}


class AttributeWidgets:
    """Landmark bit, colour (from the category's ``color_choices``) and flags."""

    def __init__(self, gui: viser.GuiApi) -> None:
        self.landmark = gui.add_checkbox("landmark", False)
        self.colour = gui.add_dropdown("colour", (KEEP_COLOUR,))
        self.flags = {name: gui.add_checkbox(name, True) for name in FLAG_NAMES}
        self.apply_button = gui.add_button("apply attributes")

    def show(self, entity: Entity) -> None:
        self.landmark.value = entity.is_landmark
        choices = default_catalog().spec(entity.category).color_choices
        self.colour.options = (KEEP_COLOUR, *(choice.key for choice in choices))
        self.colour.value = KEEP_COLOUR
        for name, checkbox in self.flags.items():
            checkbox.value = bool(getattr(entity.flags, name))

    def colour_key(self) -> str | None:
        return None if self.colour.value == KEEP_COLOUR else str(self.colour.value)

    def flag_values(self) -> dict[str, bool]:
        return {name: bool(checkbox.value) for name, checkbox in self.flags.items()}


class EditorWidgets(NamedTuple):
    """The editor's GUI handles, created once at construction."""

    status: viser.GuiMarkdownHandle
    notice: viser.GuiMarkdownHandle
    grid_snap: viser.GuiNumberHandle
    add_category: viser.GuiDropdownHandle
    spawn_yaw: viser.GuiNumberHandle
    panel: EntityPanel


class EditorScene:
    """Draws a document's raw world: entity boxes, the spawn, region outlines, the drag gizmo."""

    def __init__(self, scene: viser.SceneApi) -> None:
        self.scene = scene
        self.controls: viser.TransformControlsHandle | None = None

    def draw(self, world: World, pruned_ids: set[str], on_click: Callable[[str], None]) -> None:
        self.scene.reset()
        self.controls = None
        for index, entity in enumerate(world.entities):
            self._draw_entity(
                f"/entities/{index}", entity, entity_rgb(entity, pruned_ids), on_click
            )
        self._draw_spawn(world.spawn)
        self._draw_regions(world)

    def place_controls(self, entity: Entity, on_drop: Callable[[float, float], None]) -> None:
        """An xy-only translation gizmo on ``entity``; ``on_drop`` gets the released position."""
        x, y = entity.pose[0], entity.pose[1]
        self.controls = self.scene.add_transform_controls(
            "/selection",
            scale=GIZMO_PIXELS,
            fixed=True,
            active_axes=(True, True, False),
            disable_rotations=True,
            position=(x, y, entity.height),
        )
        controls = self.controls

        @controls.on_drag_end
        def _drop(_event: viser.TransformControlsEvent) -> None:
            on_drop(float(controls.position[0]), float(controls.position[1]))

    def _draw_entity(
        self, name: str, entity: Entity, rgb: tuple[int, int, int], on_click: Callable[[str], None]
    ) -> None:
        box = self.scene.add_box(
            name,
            rgb,
            (*footprint_size(entity), entity.height),
            position=footprint_box_position(entity),
            wxyz=yaw_wxyz(entity.pose[2]),
        )
        box.on_click(lambda _event: on_click(entity.id))

    def _draw_spawn(self, spawn: tuple[float, float, float]) -> None:
        x, y, yaw = spawn
        self.scene.add_icosphere("/spawn", 0.25, SPAWN_RGB, position=(x, y, 0.25))
        self.scene.add_box(
            "/spawn/heading",
            SPAWN_RGB,
            (0.5, 0.08, 0.08),
            position=(x, y, 0.25),
            wxyz=yaw_wxyz(yaw),
        )

    def _draw_regions(self, world: World) -> None:
        for region in world.regions:
            corners = np.asarray(region.polygon, dtype=np.float32)
            starts, ends = corners, np.roll(corners, -1, axis=0)
            segments = np.stack([starts, ends], axis=1)
            points = np.concatenate([segments, np.full((*segments.shape[:2], 1), 0.02)], axis=2)
            self.scene.add_line_segments(
                f"/regions/{region.id}", points.astype(np.float32), REGION_RGB
            )


class WorldEditor:
    """Owns the edit history and wires the panel's buttons and the scene's clicks to edits."""

    def __init__(
        self, document_path: Path, *, host: str = DEFAULT_HOST, port: int = 8080, seed: int = 0
    ) -> None:
        self.server = viser.ViserServer(host=host, port=port)
        self.document_path = document_path
        self.seed = seed
        self.history = EditHistory(document_from_yaml(document_path.read_text()))
        self.selected: str | None = None
        self._lock = threading.RLock()
        # One worker, so checks never compete; each knows its refresh number and a stale one
        # (an edit arrived after it was queued) is skipped or its result dropped.
        self._checker = ThreadPoolExecutor(max_workers=1)
        self._refresh_count = 0
        self._pruned_ids: set[str] = set()
        self.widgets = self._build_gui()
        self.editor_scene = EditorScene(self.server.scene)
        self._wire_panel()
        self._world = build_document_world(self.history.current, seed)
        self.server.on_client_connect(self._aim_top_down)
        self.refresh()

    # -- edits -------------------------------------------------------------------------------

    def apply(self, edit: Edit, select: str | None = None) -> None:
        """Push ``edit(current)``; a refused edit leaves the document alone and says why."""
        with self._lock:
            try:
                edited = edit(self.history.current)
                build_document_world(edited, self.seed)
            except (KeyError, ValueError) as error:
                self.widgets.notice.content = f"**refused:** {error}"
                return
            self.history = self.history.push(edited)
            self.selected = select if select is not None else self.selected
            self.refresh()

    def undo(self) -> None:
        with self._lock:
            if self.history.undo_stack:
                self.history = self.history.undo()
                self.refresh()

    def redo(self) -> None:
        with self._lock:
            if self.history.redo_stack:
                self.history = self.history.redo()
                self.refresh()

    def save(self) -> None:
        """Write the document back to its file, unless the ``generate_world`` gate rejects it."""
        with self._lock:
            status = save_document(self.history.current, self.document_path, self.seed)
            if status.errors:
                self.widgets.notice.content = "**not saved:** " + "; ".join(status.errors)
                return
            self.widgets.notice.content = f"saved `{self.document_path}`"

    # -- view --------------------------------------------------------------------------------

    def refresh(self) -> None:
        """Redraw the scene and the panel from the current document, and queue the gate.

        Until the check reports, the scene keeps the previous document's pruned goals in red.
        """
        self._world = build_document_world(self.history.current, self.seed)
        ids = [entity.id for entity in self._world.entities]
        self.selected = self.selected if self.selected in ids else None
        self.widgets.status.content = "*checking…*"
        self.widgets.notice.content = ""
        self.widgets.panel.selector.options = (NO_SELECTION, *ids)
        self._redraw()
        self._refresh_count += 1
        self._checker.submit(self._check, self._refresh_count, self.history.current)

    def _check(self, refresh_number: int, document: Document) -> None:
        """Worker side of :meth:`refresh`: report ``document``'s status if it is still current."""
        if refresh_number != self._refresh_count:
            return
        status = check_document(document, self.seed)
        with self._lock:
            if refresh_number != self._refresh_count:
                return
            self.widgets.status.content = status_markdown(status)
            pruned_ids = set(status.pruned_entity_ids)
            if pruned_ids != self._pruned_ids:
                self._pruned_ids = pruned_ids
                self._redraw()

    def _redraw(self) -> None:
        self.editor_scene.draw(self._world, self._pruned_ids, self.select)
        self.select(self.selected)

    def select(self, entity_id: str | None) -> None:
        self.selected = entity_id
        self.widgets.panel.selector.value = entity_id or NO_SELECTION
        if self.editor_scene.controls is not None:
            self.editor_scene.controls.remove()
            self.editor_scene.controls = None
        if entity_id is None:
            return
        entity = self._world.entity(entity_id)
        self.widgets.panel.show(entity)
        self.editor_scene.place_controls(entity, self._drop_selected)

    def _drop_selected(self, x: float, y: float) -> None:
        step = float(self.widgets.grid_snap.value)
        entity_id = self.selected
        if entity_id is not None:
            self.apply(
                lambda document: move_entity(document, entity_id, snap(x, step), snap(y, step))
            )

    def _aim_top_down(self, client: viser.ClientHandle) -> None:
        xmin, ymin, xmax, ymax = self._world.bounds
        centre_x, centre_y = (xmin + xmax) / 2, (ymin + ymax) / 2
        height = CAMERA_HEIGHT_PER_SIDE * max(xmax - xmin, ymax - ymin)
        with client.atomic():
            client.camera.up_direction = (0.0, 0.0, 1.0)
            client.camera.position = (centre_x, centre_y - CAMERA_TILT * height, height)
            client.camera.look_at = (centre_x, centre_y, 0.0)

    # -- gui ---------------------------------------------------------------------------------

    def _build_gui(self) -> EditorWidgets:
        gui = self.server.gui
        status = gui.add_markdown("")
        notice = gui.add_markdown("")
        grid_snap = self._build_file_folder(gui)
        add_category, spawn_yaw = self._build_place_folder(gui)
        panel = EntityPanel(gui)
        return EditorWidgets(status, notice, grid_snap, add_category, spawn_yaw, panel)

    def _build_file_folder(self, gui: viser.GuiApi) -> viser.GuiNumberHandle:
        """The save / undo / redo buttons and the grid snap."""
        with gui.add_folder("Document"):
            gui.add_markdown(f"file: `{self.document_path}`")
            gui.add_button("save").on_click(lambda _event: self.save())
            gui.add_button("undo").on_click(lambda _event: self.undo())
            gui.add_button("redo").on_click(lambda _event: self.redo())
            grid_snap = gui.add_number("grid snap [m]", DEFAULT_GRID_SNAP, min=0.0, step=0.05)
        return grid_snap

    def _build_place_folder(
        self, gui: viser.GuiApi
    ) -> tuple[viser.GuiDropdownHandle, viser.GuiNumberHandle]:
        """The category to add and the spawn yaw, each with its click-the-floor button."""
        with gui.add_folder("Place on the floor"):
            categories = tuple(sorted(default_catalog().categories))
            add_category = gui.add_dropdown("category", categories)
            gui.add_button("add: click the floor").on_click(
                lambda _event: self._on_next_floor_click(self._add_at)
            )
            spawn_yaw = gui.add_number("spawn yaw [rad]", 0.0, step=0.01)
            gui.add_button("spawn: click the floor").on_click(
                lambda _event: self._on_next_floor_click(self._spawn_at)
            )
        return add_category, spawn_yaw

    def _on_next_floor_click(self, place: Callable[[float, float], None]) -> None:
        """Hand the next floor click to ``place``, then give clicks back to the entities."""
        scene = self.server.scene
        self.widgets.notice.content = "click the floor…"

        @scene.on_pointer_event("click")
        def _(event: viser.ScenePointerEvent) -> None:
            scene.remove_pointer_callback()
            point = floor_point(event)
            if point is not None:
                step = float(self.widgets.grid_snap.value)
                place(snap(point[0], step), snap(point[1], step))

    def _add_at(self, x: float, y: float) -> None:
        category = str(self.widgets.add_category.value)
        with self._lock:
            new_document = add_entity(self.history.current, category, x, y)
            self.apply(lambda _document: new_document, select=new_document["entities"][-1]["id"])

    def _spawn_at(self, x: float, y: float) -> None:
        yaw = float(self.widgets.spawn_yaw.value)
        self.apply(lambda document: set_spawn(document, x, y, yaw))

    def _wire_panel(self) -> None:
        panel = self.widgets.panel
        panel.selector.on_update(self._on_selector_change)
        panel.rename_button.on_click(lambda _event: self._rename_selected())
        panel.move_button.on_click(lambda _event: self._edit_selected(self._move))
        panel.rotate_button.on_click(lambda _event: self._edit_selected(rotate_entity))
        panel.resize_button.on_click(lambda _event: self._edit_selected(self._resize))
        panel.attributes.apply_button.on_click(lambda _event: self._edit_selected(self._assign))
        panel.duplicate_button.on_click(lambda _event: self._duplicate_selected())
        panel.delete_button.on_click(lambda _event: self._edit_selected(delete_entity))

    def _on_selector_change(self, event: viser.GuiEvent) -> None:
        if event.client is None:  # our own assignment from select(), not the user's pick
            return
        value = self.widgets.panel.selector.value
        entity_id = None if value == NO_SELECTION else str(value)
        if entity_id != self.selected:
            with self._lock:
                self.select(entity_id)

    def _edit_selected(self, edit: Callable[[Document, str], Document]) -> None:
        entity_id = self.selected
        if entity_id is not None:
            self.apply(lambda document: edit(document, entity_id))

    def _rename_selected(self) -> None:
        entity_id, new_id, names = (
            self.selected,
            self.widgets.panel.entity_id.value.strip(),
            self.widgets.panel.names(),
        )
        if entity_id is not None:
            self.apply(lambda document: rename_entity(document, entity_id, new_id, names), new_id)

    def _move(self, document: Document, entity_id: str) -> Document:
        x, y = self.widgets.panel.position.value
        return move_entity(document, entity_id, x, y)

    def _resize(self, document: Document, entity_id: str) -> Document:
        width, depth = self.widgets.panel.size.value
        return resize_entity(
            document, entity_id, (width, depth), float(self.widgets.panel.height.value)
        )

    def _assign(self, document: Document, entity_id: str) -> Document:
        attributes = self.widgets.panel.attributes
        landmark = bool(attributes.landmark.value)
        return set_entity_attributes(
            document, entity_id, landmark, attributes.colour_key(), attributes.flag_values()
        )

    def _duplicate_selected(self) -> None:
        entity_id = self.selected
        if entity_id is None:
            return
        with self._lock:
            new_document = duplicate_entity(self.history.current, entity_id)
            self.apply(lambda _document: new_document, select=new_document["entities"][-1]["id"])
