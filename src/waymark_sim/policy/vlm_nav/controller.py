# SPDX-License-Identifier: Apache-2.0
"""Follow the planner's path with pure pursuit, then turn on the spot to the heading.

Path following reproduces ``AStarOracle`` step for step: the same pursuit gains,
the same back-off after a collision or when the robot has not moved for a while,
and a replan when the target changes or a back-off ends. Once the robot is at the
target's position it turns in place to the target heading, which the oracle does
not do. The state is an immutable value the caller threads through.
"""

from __future__ import annotations

from typing import NamedTuple

import numpy as np

from waymark_sim.env.actions import PurePursuit
from waymark_sim.oracle.astar_oracle import STUCK_DISPLACEMENT, STUCK_WINDOW
from waymark_sim.policy.vlm_nav.constants import (
    ARRIVAL_TOLERANCE_METERS,
    HEADING_TOLERANCE_RADIANS,
    PURSUIT_LOOKAHEAD_METERS,
    PURSUIT_SPEED_FRACTION,
    RECOVERY_LINEAR_SPEED,
    RECOVERY_STEPS,
    TURN_GAIN,
)
from waymark_sim.policy.vlm_nav.geometry import Pose2D, heading_error, planar_distance
from waymark_sim.policy.vlm_nav.planner import AStarPlanner

Position = tuple[float, float]

RECOVERY_COMMAND = np.array([RECOVERY_LINEAR_SPEED, 0.0], dtype=np.float32)


class ControlInput(NamedTuple):
    """What one control step is computed from."""

    robot_pose: Pose2D
    target: Pose2D
    collision: bool


class PursuitState(NamedTuple):
    """The path being tracked, the recent positions, and any back-off in progress."""

    pursuit: PurePursuit | None = None
    planned_target: Position | None = None
    recent_positions: tuple[Position, ...] = ()
    recovery_left: int = 0


class PositionWindow(NamedTuple):
    """The last positions, and whether the window has filled (the stuck test runs then)."""

    positions: tuple[Position, ...]
    full: bool


def is_at_position(robot_pose: Pose2D, target: Pose2D) -> bool:
    """Is the robot within the arrival tolerance of the target's position?"""
    return planar_distance(robot_pose, target) <= ARRIVAL_TOLERANCE_METERS


def is_at_pose(robot_pose: Pose2D, target: Pose2D) -> bool:
    """At the target's position and turned to its heading."""
    heading_reached = abs(heading_error(robot_pose, target.theta)) <= HEADING_TOLERANCE_RADIANS
    return is_at_position(robot_pose, target) and heading_reached


def target_position(target: Pose2D) -> Position:
    return (target.x, target.y)


def command_array(linear: float, angular: float) -> np.ndarray:
    return np.array([linear, angular], dtype=np.float32)


def turn_command(robot_pose: Pose2D, heading: float, max_angular_speed: float) -> np.ndarray:
    """Turn on the spot toward `heading`, proportionally, within the rate limit."""
    angular = TURN_GAIN * heading_error(robot_pose, heading)
    return command_array(0.0, float(np.clip(angular, -max_angular_speed, max_angular_speed)))


def recovery_started(state: PursuitState) -> PursuitState:
    """Back off for a few steps and forget the recent positions."""
    return state._replace(recent_positions=(), recovery_left=RECOVERY_STEPS)


def windowed_positions(state: PursuitState, robot_pose: Pose2D) -> PositionWindow:
    """The recent positions with this one added, trimmed to the stuck window.

    The oracle appends, and once it holds more than the window drops the oldest
    and runs the stuck test; ``full`` marks exactly those steps.
    """
    positions = (*state.recent_positions, (robot_pose.x, robot_pose.y))
    return PositionWindow(positions[-STUCK_WINDOW:], len(positions) > STUCK_WINDOW)


def is_stuck(window: PositionWindow) -> bool:
    """Has the robot moved less than the threshold across a full window?"""
    if not window.full:
        return False
    first, last = window.positions[0], window.positions[-1]
    moved = np.hypot(last[0] - first[0], last[1] - first[1])
    return float(moved) < STUCK_DISPLACEMENT


def pursuit_command(pursuit: PurePursuit | None, robot_pose: Pose2D) -> np.ndarray:
    """Pure pursuit's command; standing still when there is no path to follow."""
    if pursuit is None:
        return command_array(0.0, 0.0)
    linear, angular = pursuit.command(np.asarray(robot_pose))
    return command_array(linear, angular)


class PurePursuitController:
    """Drives to a target pose over an ``AStarPlanner``'s paths."""

    def __init__(self, planner: AStarPlanner, max_linear_speed: float, max_angular_speed: float):
        self.planner = planner
        self.max_linear_speed = max_linear_speed
        self.max_angular_speed = max_angular_speed

    def command(
        self, state: PursuitState, control_input: ControlInput
    ) -> tuple[np.ndarray, PursuitState]:
        """Turn when at the target's position; otherwise back off or follow the path."""
        robot_pose, target = control_input.robot_pose, control_input.target
        if is_at_position(robot_pose, target):
            return turn_command(robot_pose, target.theta, self.max_angular_speed), state
        if state.recovery_left > 0:
            return RECOVERY_COMMAND, self.recovery_continued(state, robot_pose, target)
        if control_input.collision:
            return RECOVERY_COMMAND, recovery_started(state)
        return self.follow_path(state, robot_pose, target)

    def pursuit_for(self, robot_pose: Pose2D, target: Pose2D) -> PurePursuit | None:
        """A pure-pursuit tracker on a fresh plan, or None when there is no path."""
        path = self.planner.plan(robot_pose, target)
        if path is None:
            return None
        pursuit = PurePursuit(
            lookahead=PURSUIT_LOOKAHEAD_METERS,
            v_max=self.max_linear_speed * PURSUIT_SPEED_FRACTION,
            w_max=self.max_angular_speed,
        )
        pursuit.set_path(path)
        return pursuit

    def replanned(self, state: PursuitState, robot_pose: Pose2D, target: Pose2D) -> PursuitState:
        pursuit = self.pursuit_for(robot_pose, target)
        return state._replace(pursuit=pursuit, planned_target=target_position(target))

    def recovery_continued(
        self, state: PursuitState, robot_pose: Pose2D, target: Pose2D
    ) -> PursuitState:
        """One back-off step done; replan from here once the last one is."""
        remaining = state._replace(recovery_left=state.recovery_left - 1)
        if remaining.recovery_left > 0:
            return remaining
        return self.replanned(remaining, robot_pose, target)

    def follow_path(
        self, state: PursuitState, robot_pose: Pose2D, target: Pose2D
    ) -> tuple[np.ndarray, PursuitState]:
        """Replan on a new target, back off when stuck, else pursue the path."""
        tracking = state
        if state.planned_target != target_position(target):
            tracking = self.replanned(state, robot_pose, target)
        window = windowed_positions(tracking, robot_pose)
        if is_stuck(window):
            return RECOVERY_COMMAND, recovery_started(tracking)
        command = pursuit_command(tracking.pursuit, robot_pose)
        return command, tracking._replace(recent_positions=window.positions)
