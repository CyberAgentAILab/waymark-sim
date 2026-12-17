# SPDX-License-Identifier: Apache-2.0
"""Poses, the planner's verdicts, and the drive AStarOracle is the reference for.

The planner and controller must drive what the oracle drives, pose for pose, up
to the step the robot first comes within the arrival tolerance of the goal: from
there the controller turns to the goal heading, which the oracle does not do.
"""

import dataclasses

import numpy as np
import pytest

from waymark_sim.config import ObsConfig
from waymark_sim.core.types import GoalSpec
from waymark_sim.env.waymark_env import WaymarkEnv
from waymark_sim.gen.generate import generate_world
from waymark_sim.maps.occupancy import FREE, OCCUPIED, OccupancyGrid
from waymark_sim.oracle.astar_oracle import AStarOracle
from waymark_sim.policy.vlm_nav.controller import (
    ControlInput,
    PurePursuitController,
    PursuitState,
    is_at_position,
)
from waymark_sim.policy.vlm_nav.geometry import (
    Pose2D,
    as_pose,
    body_pose_to_world,
    odometry_since_start,
    world_pose_to_body,
)
from waymark_sim.policy.vlm_nav.planner import (
    AStarPlanner,
    Infeasibility,
    astar_planner,
)

HALF_PI = np.pi / 2
RESOLUTION = 0.1
ROBOT = Pose2D(1.0, 1.0, 0.0)
MAX_STEPS = 1500
TOY_STEPS = 300
TOY_GOAL = Pose2D(5.0, 5.0, 0.0)


@pytest.mark.parametrize(
    ("robot", "body", "expected"),
    [
        # Facing +x: forward is +x, left is +y.
        (Pose2D(0.0, 0.0, 0.0), Pose2D(2.0, 1.0, 0.0), (2.0, 1.0, 0.0)),
        # Facing +y: forward is +y, left is -x.
        (Pose2D(1.0, 1.0, HALF_PI), Pose2D(2.0, 0.0, 0.0), (1.0, 3.0, HALF_PI)),
        (Pose2D(1.0, 1.0, HALF_PI), Pose2D(0.0, 1.0, HALF_PI), (0.0, 1.0, np.pi)),
    ],
)
def test_body_pose_to_world_worked_cases(robot, body, expected):
    assert tuple(body_pose_to_world(robot, body)) == pytest.approx(expected)


@pytest.mark.parametrize("seed", range(20))
def test_world_to_body_undoes_body_to_world(seed):
    rng = np.random.default_rng(seed)
    robot = Pose2D(*rng.uniform(-20, 20, 2), rng.uniform(-np.pi, np.pi))
    body = Pose2D(*rng.uniform(-10, 10, 2), rng.uniform(-3.0, 3.0))
    back = world_pose_to_body(robot, body_pose_to_world(robot, body))
    assert back.x == pytest.approx(body.x)
    assert back.y == pytest.approx(body.y)
    assert np.cos(back.theta - body.theta) == pytest.approx(1.0)


def test_odometry_reads_in_the_start_frame():
    start = Pose2D(5.0, 5.0, HALF_PI)
    assert tuple(odometry_since_start(start, start)) == pytest.approx((0.0, 0.0, 0.0))
    # Two metres "up" the map is two metres forward for a robot that started facing +y.
    moved = odometry_since_start(start, Pose2D(5.0, 7.0, HALF_PI))
    assert tuple(moved) == pytest.approx((2.0, 0.0, 0.0))


@pytest.fixture
def planner() -> AStarPlanner:
    """10 m x 10 m; a wall at x in [3, 4) above y = 6 m; a closed 2 m box around (8, 8)."""
    cells = round(10.0 / RESOLUTION)
    data = np.full((cells, cells), FREE, dtype=np.uint8)
    data[60:, 30:40] = OCCUPIED
    data[70:90, 70:90] = OCCUPIED
    data[75:85, 75:85] = FREE  # the enclosed pocket
    grid = OccupancyGrid(data=data, resolution=RESOLUTION, origin=(0.0, 0.0, 0.0))
    return AStarPlanner(grid, (0.0, 0.0, 10.0, 10.0))


@pytest.mark.parametrize(
    ("target", "expected"),
    [
        (Pose2D(2.0, 2.0, 0.0), None),
        (Pose2D(6.0, 8.0, 0.0), None),  # right half, reached below the wall
        (Pose2D(11.0, 2.0, 0.0), Infeasibility.OUT_OF_MAP),
        (Pose2D(2.0, -0.5, 0.0), Infeasibility.OUT_OF_MAP),
        (Pose2D(3.5, 8.0, 0.0), Infeasibility.OBSTACLE),
        (Pose2D(8.0, 8.0, 0.0), Infeasibility.NO_PATH),  # free, but walled in
        (Pose2D(1.1, 1.1, 2.0), None),  # on the spot: a turn, always feasible
    ],
)
def test_check_target_decision_table(planner, target, expected):
    result = planner.check_target(ROBOT, target)
    assert result.feasible == (expected is None)
    assert result.reason == expected


def test_a_pose_on_the_spot_is_feasible_even_inside_an_obstacle(planner):
    assert planner.check_target(Pose2D(3.4, 8.0, 0.0), Pose2D(3.5, 8.0, 0.0)).feasible


def test_the_plan_ends_exactly_at_the_target(planner):
    path = planner.plan(ROBOT, Pose2D(6.0, 8.0, 0.0))
    assert path is not None
    assert tuple(path[-1]) == (6.0, 8.0)


def test_feasible_target_can_be_planned_from_the_inflation_margin(planner):
    robot = Pose2D(3.05, 8.0, 0.0)
    target = Pose2D(1.0, 8.0, 0.0)
    assert not planner.grid.is_free_world(robot[:2])
    assert planner.check_target(robot, target).feasible
    path = planner.plan(robot, target)
    assert path is not None
    assert tuple(path[0]) == robot[:2]
    assert planner.grid.is_free_world(path[1])
    assert tuple(path[-1]) == target[:2]


def test_no_path_is_no_plan_rather_than_a_nearby_one(planner):
    assert planner.plan(ROBOT, Pose2D(8.0, 8.0, 0.0)) is None


def test_nearest_free_point_leaves_the_obstacle_but_not_a_free_point(planner):
    assert tuple(planner.grid.nearest_free_point(np.asarray(ROBOT[:2]))) == (1.0, 1.0)
    point = planner.grid.nearest_free_point(np.array([3.05, 8.0]))
    assert planner.grid.is_free_world(point)
    assert np.hypot(point[0] - 3.05, point[1] - 8.0) <= RESOLUTION * 1.5


def oracle_trajectory(env: WaymarkEnv, goal: Pose2D, max_steps: int) -> list[Pose2D]:
    obs, info = env.reset()
    oracle = AStarOracle(env)
    oracle.reset(obs, info)
    poses = [as_pose(env.true_pose)]
    while len(poses) <= max_steps and not is_at_position(poses[-1], goal):
        obs, _reward, _terminated, _truncated, info = env.step(oracle(obs, info))
        poses.append(as_pose(env.true_pose))
    return poses


def controller_trajectory(env: WaymarkEnv, goal: Pose2D, max_steps: int) -> list[Pose2D]:
    _obs, info = env.reset()
    sim = env.sim_config
    controller = PurePursuitController(astar_planner(env), sim.max_lin_vel, sim.max_ang_vel)
    state = PursuitState()
    poses = [as_pose(env.true_pose)]
    while len(poses) <= max_steps and not is_at_position(poses[-1], goal):
        control_input = ControlInput(poses[-1], goal, bool(info["collision"]))
        command, state = controller.command(state, control_input)
        _obs, _reward, _terminated, _truncated, info = env.step(command)
        poses.append(as_pose(env.true_pose))
    return poses


@pytest.mark.parametrize(("recipe", "seed"), [("supermarket", 0), ("mall", 0), ("supermarket", 1)])
def test_controller_matches_the_oracle_pose_for_pose(recipe, seed):
    world = generate_world(recipe, seed)
    env = WaymarkEnv(recipe=recipe, world=world, obs_config=ObsConfig(lidar=False))
    env.reset()
    goal = as_pose(env.goal.pose)
    grid = astar_planner(env).grid
    # Off a free cell the oracle nudges its target and this planner refuses it by
    # design, so the two are only comparable on a goal the planner can reach.
    assert grid.is_free_world(np.array(goal[:2])), "choose a seed whose goal cell is free"
    expected = oracle_trajectory(env, goal, MAX_STEPS)
    actual = controller_trajectory(env, goal, MAX_STEPS)
    env.close()
    assert is_at_position(expected[-1], goal), "the reference itself must arrive"
    assert len(actual) == len(expected)
    np.testing.assert_array_equal(np.array(actual), np.array(expected))


# Starts inside the planner margin next to the west wall (x = 0.2 m), so A* finds
# no path at first: the robot stands still until the stuck test fires, then backs
# off. Facing the wall it backs into free space and replans; facing away it backs
# into the wall, which exercises the collision back-off too.
@pytest.mark.parametrize(
    "start",
    [Pose2D(0.6, 5.0, np.pi), Pose2D(0.6, 5.0, 0.0)],
    ids=["backs-off-and-replans", "backs-into-the-wall"],
)
def test_controller_matches_the_oracle_through_back_offs(toy_world, start):
    world = dataclasses.replace(
        toy_world, spawn=tuple(start), goals=[GoalSpec(pose=tuple(TOY_GOAL), radius=0.5)]
    )
    env = WaymarkEnv(recipe=world.recipe, world=world, obs_config=ObsConfig(lidar=False))
    expected = oracle_trajectory(env, TOY_GOAL, TOY_STEPS)
    actual = controller_trajectory(env, TOY_GOAL, TOY_STEPS)
    env.close()
    np.testing.assert_array_equal(np.array(actual), np.array(expected))
