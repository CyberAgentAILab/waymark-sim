# SPDX-License-Identifier: Apache-2.0
"""A* on the inflated occupancy grid, with the path shaping AStarOracle uses.

One thing is left out on purpose: when A* finds no path the oracle retries
toward a free cell near the target (``_nudge_free``). Here no path is an answer,
which the feasibility check reports to the VLM instead. A refused target is
never moved to a nearby feasible point.
"""

from __future__ import annotations

from enum import StrEnum
from typing import NamedTuple

import numpy as np

from waymark_sim.env.waymark_env import WaymarkEnv
from waymark_sim.maps.occupancy import OccupancyGrid
from waymark_sim.oracle.astar_oracle import shortcut_path
from waymark_sim.policy.vlm_nav.constants import ARRIVAL_TOLERANCE_METERS, PLANNER_MARGIN_METERS
from waymark_sim.policy.vlm_nav.geometry import Pose2D, planar_distance

Bounds = tuple[float, float, float, float]


class Infeasibility(StrEnum):
    """Why a target was refused. The value is what the VLM is told."""

    OUT_OF_MAP = "outside the map bounds"
    OBSTACLE = "inside an obstacle or too close to one for the robot to stand there"
    NO_PATH = "not reachable: no collision-free path leads there"


class FeasibilityResult(NamedTuple):
    feasible: bool
    reason: Infeasibility | None


FEASIBLE = FeasibilityResult(feasible=True, reason=None)


def is_inside_bounds(bounds: Bounds, target: Pose2D) -> bool:
    """Is `target` inside the world's (xmin, ymin, xmax, ymax) rectangle?"""
    xmin, ymin, xmax, ymax = bounds
    return xmin <= target.x <= xmax and ymin <= target.y <= ymax


class AStarPlanner:
    """A* over one world's inflated grid, fixed for an episode."""

    def __init__(self, grid: OccupancyGrid, bounds: Bounds):
        self.grid = grid
        self.bounds = bounds

    def check_target(self, robot_pose: Pose2D, target: Pose2D) -> FeasibilityResult:
        """Classify a world-frame target; a pose on the spot is always feasible (turn only)."""
        if planar_distance(robot_pose, target) <= ARRIVAL_TOLERANCE_METERS:
            return FEASIBLE
        if not is_inside_bounds(self.bounds, target):
            return FeasibilityResult(False, Infeasibility.OUT_OF_MAP)
        target_xy = np.array([target.x, target.y], dtype=np.float64)
        if not self.grid.is_free_world(target_xy):
            return FeasibilityResult(False, Infeasibility.OBSTACLE)
        robot_xy = np.asarray(robot_pose[:2], dtype=np.float64)
        start_xy = self.grid.nearest_free_point(robot_xy)
        if self.grid.astar(start_xy, target_xy) is None:
            return FeasibilityResult(False, Infeasibility.NO_PATH)
        return FEASIBLE

    def plan(self, robot_pose: Pose2D, target: Pose2D) -> np.ndarray | None:
        """Shortcut A* path from the robot to the target, ending exactly at the target."""
        target_xy = np.array([target.x, target.y], dtype=np.float64)
        robot_xy = np.asarray(robot_pose[:2], dtype=np.float64)
        start_xy = self.grid.nearest_free_point(robot_xy)
        path = self.grid.astar(start_xy, target_xy)
        if path is None:
            return None
        path = shortcut_path(self.grid, path)
        if not np.array_equal(start_xy, robot_xy):
            path = np.vstack([robot_xy, path])
        return np.vstack([path, target_xy])


def astar_planner(env: WaymarkEnv) -> AStarPlanner:
    """The A* planner for the world `env` currently holds."""
    grid = env.get_occupancy_grid().inflated(env.robot_radius + PLANNER_MARGIN_METERS)
    return AStarPlanner(grid, tuple(env.get_world().bounds))
