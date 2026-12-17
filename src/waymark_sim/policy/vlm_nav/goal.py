# SPDX-License-Identifier: Apache-2.0
"""What the VLM is told the goal is, and when that goal counts as reached.

An env instruction wraps the goal's reference in a randomly chosen sentence, and
may qualify it further ("... next to the produce shelf"). The VLM gets the bare
reference in one fixed template instead, so that wording cannot steer it.

Reaching is about the landmark itself: close to its footprint, and in view. A VLM
that reads a map picks its own approach, so a test against one goal point placed
in front of the landmark would miss a robot standing beside it, looking at it.
"""

from __future__ import annotations

import numpy as np
from shapely.geometry import Point, Polygon

from waymark_sim.core.types import GoalSpec, World
from waymark_sim.core.world_index import entity_world_polygon
from waymark_sim.gen.instructions import InstructionGenerator
from waymark_sim.policy.vlm_nav.constants import (
    CAMERA_HORIZONTAL_FOV_DEGREES,
    LANDMARK_REACHED_METERS,
)
from waymark_sim.policy.vlm_nav.geometry import Pose2D

GOAL_TEXT_TEMPLATE = "Go to {ref}."
GOAL_TEXT_LANGUAGE = "en"
# The view wedge only has to reach past anything the distance test admits; the
# radius just has to be finite for shapely.
WEDGE_RADIUS_METERS = 50.0
WEDGE_ARC_POINTS = 32


def goal_text(world: World, goal: GoalSpec, instruction: str) -> str:
    """ "Go to {ref}." for a goal landmark that can be named; else `instruction` as it is."""
    if goal.entity_id is None:
        return instruction
    reference = InstructionGenerator().reference(
        world.entity(goal.entity_id), world, GOAL_TEXT_LANGUAGE
    )
    if reference is None:
        return instruction
    return GOAL_TEXT_TEMPLATE.format(ref=reference)


def landmark_footprint(world: World, goal: GoalSpec) -> Polygon | None:
    """The goal landmark's collision footprint in the world frame, if the goal has one."""
    if goal.entity_id is None:
        return None
    return entity_world_polygon(world.entity(goal.entity_id), "collision")


def view_wedge(robot_pose: Pose2D) -> Polygon:
    """The horizontal field of view as a polygon in the world frame."""
    half_angle = np.deg2rad(CAMERA_HORIZONTAL_FOV_DEGREES) / 2.0
    angles = robot_pose.theta + np.linspace(-half_angle, half_angle, WEDGE_ARC_POINTS)
    arc = np.stack([np.cos(angles), np.sin(angles)], axis=1) * WEDGE_RADIUS_METERS
    apex = np.array([robot_pose.x, robot_pose.y])
    return Polygon(np.vstack([apex, apex + arc]))


def is_landmark_reached(robot_pose: Pose2D, footprint: Polygon) -> bool:
    """Within 1 m of the footprint, with some of it inside the FOV.

    Occlusion is not modelled: within 1 m of the footprint there is rarely anything
    in between.
    """
    if footprint.distance(Point(robot_pose.x, robot_pose.y)) > LANDMARK_REACHED_METERS:
        return False
    return bool(view_wedge(robot_pose).intersects(footprint))
