# SPDX-License-Identifier: Apache-2.0
"""Validate and scale the local, hole-free CCW polygons used by world documents."""

from __future__ import annotations

import math
from numbers import Real
from typing import Any

from shapely.geometry import Polygon

from waymark_sim.core.types import Vec2


def document_footprint(values: Any, where: str) -> tuple[Vec2, ...]:
    """Validate a simple CCW exterior, preserving its vertex order and coordinates."""
    if not isinstance(values, (list, tuple)) or len(values) < 3:
        raise ValueError(f"{where}: footprint needs at least three [x, y] vertices")
    vertices = tuple(_vertex(value, where) for value in values)
    if len(set(vertices)) != len(vertices):
        raise ValueError(f"{where}: footprint has duplicate vertices (do not repeat the first)")
    polygon = Polygon(vertices)
    if not polygon.is_valid or polygon.area <= 0 or not math.isfinite(polygon.area):
        raise ValueError(f"{where}: footprint must be a simple, nondegenerate polygon")
    if not polygon.exterior.is_ccw:
        raise ValueError(f"{where}: footprint vertices must be counterclockwise (CCW)")
    return vertices


def _vertex(value: Any, where: str) -> tuple[float, float]:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError(f"{where}: each footprint vertex must be [x, y]")
    if any(
        isinstance(coordinate, bool) or not isinstance(coordinate, Real) for coordinate in value
    ):
        raise ValueError(f"{where}: footprint coordinates must be finite numbers")
    if not all(math.isfinite(coordinate) for coordinate in value):
        raise ValueError(f"{where}: footprint coordinates must be finite numbers")
    return (float(value[0]), float(value[1]))


def footprint_extent(vertices: tuple[Vec2, ...]) -> tuple[float, float]:
    x_coordinates, y_coordinates = zip(*vertices, strict=True)
    return (max(x_coordinates) - min(x_coordinates), max(y_coordinates) - min(y_coordinates))


def scaled_footprint(vertices: tuple[Vec2, ...], size: tuple[float, float]) -> tuple[Vec2, ...]:
    """Scale each local axis about the unchanged origin; equal extents preserve bits."""
    width, depth = footprint_extent(vertices)
    scale_x, scale_y = size[0] / width, size[1] / depth
    return tuple((x * scale_x, y * scale_y) for x, y in vertices)
