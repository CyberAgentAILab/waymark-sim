# SPDX-License-Identifier: Apache-2.0
"""Planar poses, the body <-> world transforms, and the odometry the VLM is shown.

REP-103 throughout: x forward, y left, theta counter-clockwise, metres and
radians. The VLM answers in the body frame of the robot *at the moment of the
call*; everything the planner and the controller hold is in the world frame.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import NamedTuple

import numpy as np

from waymark_sim.core.frames import body_to_world, world_to_body
from waymark_sim.core.kinematics import wrap_angle


class Pose2D(NamedTuple):
    """A planar pose: (x, y, theta)."""

    x: float
    y: float
    theta: float


def as_pose(values: Sequence[float] | np.ndarray) -> Pose2D:
    """The first three values of an env pose array (or any sequence) as a ``Pose2D``."""
    return Pose2D(float(values[0]), float(values[1]), float(values[2]))


def body_pose_to_world(robot_pose: Pose2D, body_pose: Pose2D) -> Pose2D:
    """A pose given in the robot's body frame, expressed in the world frame."""
    position = body_to_world(np.asarray(robot_pose), np.array([body_pose.x, body_pose.y]))
    heading = wrap_angle(robot_pose.theta + body_pose.theta)
    return Pose2D(float(position[0]), float(position[1]), float(heading))


def world_pose_to_body(robot_pose: Pose2D, world_pose: Pose2D) -> Pose2D:
    """A world pose expressed in the body frame of `robot_pose`."""
    position = world_to_body(np.asarray(robot_pose), np.array([world_pose.x, world_pose.y]))
    heading = wrap_angle(world_pose.theta - robot_pose.theta)
    return Pose2D(float(position[0]), float(position[1]), float(heading))


def odometry_since_start(start_pose: Pose2D, current_pose: Pose2D) -> Pose2D:
    """Where the robot is now, in the body frame it had when the episode began.

    This is what a wheel odometer reports, and it carries no map-frame
    information: the start pose itself is never shown to the VLM.
    """
    return world_pose_to_body(start_pose, current_pose)


def planar_distance(first: Pose2D, second: Pose2D) -> float:
    """Metres between the positions of two poses; headings are ignored."""
    return float(np.hypot(second.x - first.x, second.y - first.y))


def heading_error(robot_pose: Pose2D, heading: float) -> float:
    """Signed turn from the robot's heading to `heading`, wrapped to (-pi, pi]."""
    return float(wrap_angle(heading - robot_pose.theta))
