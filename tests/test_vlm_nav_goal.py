# SPDX-License-Identifier: Apache-2.0
"""When the goal landmark counts as reached: two laws, and hand-worked anchors."""

import numpy as np
import pytest
from shapely.affinity import rotate, translate
from shapely.geometry import Point, box

from waymark_sim.policy.vlm_nav.geometry import Pose2D
from waymark_sim.policy.vlm_nav.goal import is_landmark_reached

# A box to the robot's front at the origin: x 1.5..2.5, y -0.5..0.5.
LANDMARK = box(1.5, -0.5, 2.5, 0.5)


@pytest.mark.parametrize(
    ("pose", "reached"),
    [
        (Pose2D(0.6, 0.0, 0.0), True),  # 0.9 m away, facing it
        (Pose2D(0.4, 0.0, 0.0), False),  # 1.1 m away, facing it
        (Pose2D(0.6, 0.0, np.pi), False),  # 0.9 m away, facing away
        (
            Pose2D(0.6, 0.0, np.deg2rad(85)),
            False,
        ),  # the nearest corner is 29 deg off the axis, 56 from it
    ],
)
def test_worked_cases(pose, reached):
    assert is_landmark_reached(pose, LANDMARK) == reached


def random_pose(rng: np.random.Generator) -> Pose2D:
    return Pose2D(*rng.uniform(-1.0, 3.0, 2), rng.uniform(-np.pi, np.pi))


@pytest.mark.parametrize("seed", range(50))
def test_a_rigid_motion_of_the_whole_scene_changes_nothing(seed):
    rng = np.random.default_rng(seed)
    pose = random_pose(rng)
    angle, shift_x, shift_y = rng.uniform(-np.pi, np.pi), *rng.uniform(-20.0, 20.0, 2)
    cosine, sine = np.cos(angle), np.sin(angle)
    moved_pose = Pose2D(
        cosine * pose.x - sine * pose.y + shift_x,
        sine * pose.x + cosine * pose.y + shift_y,
        pose.theta + angle,
    )
    turned = rotate(LANDMARK, angle, origin=(0.0, 0.0), use_radians=True)
    moved_landmark = translate(turned, shift_x, shift_y)
    assert is_landmark_reached(moved_pose, moved_landmark) == is_landmark_reached(pose, LANDMARK)


@pytest.mark.parametrize("seed", range(50))
def test_a_landmark_over_1_m_away_is_never_reached(seed):
    pose = random_pose(np.random.default_rng(seed))
    if LANDMARK.distance(Point(pose.x, pose.y)) > 1.0:
        assert not is_landmark_reached(pose, LANDMARK)
