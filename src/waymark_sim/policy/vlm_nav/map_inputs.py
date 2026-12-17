# SPDX-License-Identifier: Apache-2.0
"""The map material each map condition shows the VLM.

``raw-yaml`` is the world file and ``summary-image`` is a condensed YAML plus a
top-down map with a 1 m grid. Both omit the spawn, goals, generated instruction,
and ground-truth route (``meta.route``). The raw YAML also omits the configured
goal ID (``config.instruction_target``). The map image omits spawn and goal markers.
"""

from __future__ import annotations

import copy
from typing import Any, NamedTuple

import matplotlib

matplotlib.use("Agg", force=False)
import matplotlib.pyplot as plt
import numpy as np
import yaml
from matplotlib.axes import Axes
from shapely.geometry import Polygon

from waymark_sim.core.serialization import world_to_dict
from waymark_sim.core.types import Entity, Region, World
from waymark_sim.core.world_index import entity_world_polygon
from waymark_sim.maps.floorplan import FloorMapRenderer
from waymark_sim.policy.vlm_nav.clients import png_bytes
from waymark_sim.policy.vlm_nav.prompts import MapContext
from waymark_sim.policy.vlm_nav.settings import MapCondition

ANSWER_KEYS = ("spawn", "goals", "instruction")
ANSWER_META_KEYS = ("route",)
# Walls are listed in the raw file but carry no name the goal text could refer
# to; the summary leaves them to the map image and the bounds.
SUMMARY_SKIPPED_CATEGORIES = frozenset({"wall"})
SUMMARY_DECIMALS = 2
SUMMARY_FRAME_NOTE = "map frame, metres; x right, y up in the map image; yaw counter-clockwise"

GRID_SPACING_METERS = 1.0
LABELLED_TICK_SPACING_METERS = 5.0
PIXELS_PER_METER = 25
MAP_DPI = 100
MAP_MARGIN_INCHES = 0.6
# np.arange excludes its stop; this keeps the last grid line at the bound itself.
ARANGE_INCLUSIVE_EPSILON = 1e-9


class EntitySummary(NamedTuple):
    name: str
    category: str
    center: list[float]
    size: list[float]
    yaw: float


class RegionSummary(NamedTuple):
    name: str
    bbox: list[float]


def strip_answer_keys(world_dict: dict[str, Any]) -> dict[str, Any]:
    """A copy of the serialized world without the keys that give the answer away."""
    stripped = copy.deepcopy(world_dict)
    for key in ANSWER_KEYS:
        stripped.pop(key, None)
    meta = stripped.get("meta") or {}
    for key in ANSWER_META_KEYS:
        meta.pop(key, None)
    config = stripped.get("config") or {}
    config.pop("instruction_target", None)
    return stripped


def raw_world_yaml(world: World) -> str:
    """The serialized world, minus the answer keys."""
    return yaml.safe_dump(strip_answer_keys(world_to_dict(world)), sort_keys=False)


def entity_summary(entity: Entity) -> EntitySummary:
    """Name, category, centre, size and yaw of one entity, rounded to cm."""
    polygon = entity_world_polygon(entity, "collision")
    local = np.asarray(entity.footprint, dtype=np.float64)
    size = local.max(axis=0) - local.min(axis=0)
    centroid = polygon.centroid
    return EntitySummary(
        name=entity.name("en"),
        category=entity.category,
        center=[round(centroid.x, SUMMARY_DECIMALS), round(centroid.y, SUMMARY_DECIMALS)],
        size=[round(float(size[0]), SUMMARY_DECIMALS), round(float(size[1]), SUMMARY_DECIMALS)],
        yaw=round(float(entity.pose[2]), SUMMARY_DECIMALS),
    )


def region_summary(region: Region) -> RegionSummary:
    """Name and bounding box of one region."""
    xmin, ymin, xmax, ymax = Polygon(region.polygon).bounds
    return RegionSummary(
        name=region.name("en"),
        bbox=[round(value, SUMMARY_DECIMALS) for value in (xmin, ymin, xmax, ymax)],
    )


def summary_world_yaml(world: World) -> str:
    """Bounds, regions and every named entity -- the condensed map text."""
    summary = {
        "frame": SUMMARY_FRAME_NOTE,
        "bounds": [round(float(value), SUMMARY_DECIMALS) for value in world.bounds],
        "regions": [region_summary(region)._asdict() for region in world.regions],
        "entities": [
            entity_summary(entity)._asdict()
            for entity in world.entities
            if entity.category not in SUMMARY_SKIPPED_CATEGORIES
        ],
    }
    return yaml.safe_dump(summary, sort_keys=False)


def floor_plan_rgb(world: World) -> np.ndarray:
    """The labelled floor plan with no spawn or goal marker."""
    renderer = FloorMapRenderer(world, draw_labels=True, draw_markers=False)
    return renderer.render().rgb


def draw_metre_grid(axes: Axes, bounds: tuple[float, float, float, float]) -> None:
    """A 1 m grid, numbered ticks every 5 m, and axis labels in metres."""
    xmin, ymin, xmax, ymax = bounds
    stop = ARANGE_INCLUSIVE_EPSILON
    axes.set_xticks(np.arange(xmin, xmax + stop, GRID_SPACING_METERS), minor=True)
    axes.set_yticks(np.arange(ymin, ymax + stop, GRID_SPACING_METERS), minor=True)
    axes.set_xticks(np.arange(xmin, xmax + stop, LABELLED_TICK_SPACING_METERS))
    axes.set_yticks(np.arange(ymin, ymax + stop, LABELLED_TICK_SPACING_METERS))
    axes.grid(which="minor", color="black", alpha=0.15, linewidth=0.5)
    axes.grid(which="major", color="black", alpha=0.35, linewidth=0.8)
    axes.set_xlabel("x [m]")
    axes.set_ylabel("y [m]")


def gridded_map_rgb(world: World, floor_plan: np.ndarray) -> np.ndarray:
    """`floor_plan` in map coordinates, with a 1 m grid and axis ticks every 5 m."""
    xmin, ymin, xmax, ymax = world.bounds
    width_inches = (xmax - xmin) * PIXELS_PER_METER / MAP_DPI + 2 * MAP_MARGIN_INCHES
    height_inches = (ymax - ymin) * PIXELS_PER_METER / MAP_DPI + 2 * MAP_MARGIN_INCHES
    figure, axes = plt.subplots(figsize=(width_inches, height_inches), dpi=MAP_DPI)
    axes.imshow(floor_plan, extent=(xmin, xmax, ymin, ymax), origin="upper")
    draw_metre_grid(axes, world.bounds)
    figure.tight_layout()
    figure.canvas.draw()
    rgb = np.asarray(figure.canvas.buffer_rgba())[:, :, :3].copy()
    plt.close(figure)
    return rgb


def map_context(condition: MapCondition, world: World) -> MapContext:
    """The map material `condition` shows for `world`; fixed for a whole episode."""
    if condition == MapCondition.RAW_YAML:
        return MapContext(condition, raw_world_yaml(world), None)
    if condition == MapCondition.SUMMARY_IMAGE:
        map_rgb = gridded_map_rgb(world, floor_plan_rgb(world))
        return MapContext(condition, summary_world_yaml(world), png_bytes(map_rgb))
    return MapContext(condition, None, None)
