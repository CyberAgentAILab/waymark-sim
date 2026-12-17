# SPDX-License-Identifier: Apache-2.0
"""The one fixed prompt per map condition, and the message each call sends.

The wording is carried over unchanged from mapless-vlm-nav, so it lives here as
constants. What changes from call to call is data: the camera frame, the
odometry, the model's own earlier answers, and the reasons a pose it just named
was refused.
"""

from __future__ import annotations

from typing import NamedTuple

from waymark_sim.policy.vlm_nav.clients import ContentPart
from waymark_sim.policy.vlm_nav.geometry import Pose2D
from waymark_sim.policy.vlm_nav.settings import MapCondition

TASK_TEXT = """\
You control a wheeled robot indoors. Your job is to bring it to the goal \
described below. Each time you are asked, choose ONE pose for the robot to drive \
to next; a planner will drive there collision-free and then turn to your heading.

Answer in the robot's CURRENT body frame (the frame of the camera image below):
- rationale: first, one or two sentences on where the goal is and where you \
will send the robot next.
- x: metres forward (negative = behind)
- y: metres to the left (negative = right)
- theta: how far to turn at the end, radians, counter-clockwise positive
- arrived: true only if the robot is at the goal RIGHT NOW (within about 1 m of \
it, with it in view). The episode ends by itself once the robot is there.
x=0, y=0 keeps the robot where it is, so use it only to turn on the spot.

You do NOT know where the robot is on the map. Work it out from the camera \
image, the odometry and your own earlier answers. The camera faces forward with \
a 100 degree horizontal field of view."""

MAP_TEXT = {
    MapCondition.NONE: "No map is available.",
    MapCondition.RAW_YAML: (
        "The world file of this building follows (YAML, map frame, metres, yaw "
        "counter-clockwise). Entity poses are [x, y, yaw]; footprints are in the "
        "entity's own frame."
    ),
    MapCondition.SUMMARY_IMAGE: (
        "A summary of this building follows (YAML, map frame, metres), and after "
        "it a top-down map of the same building with a 1 m grid and axes in metres."
    ),
}


class HistoryEntry(NamedTuple):
    """One earlier answer, with the odometry at the time it was given."""

    odometry: Pose2D
    pose: Pose2D
    arrived: bool
    rationale: str


class MapContext(NamedTuple):
    """The map material one condition shows; fixed for a whole episode."""

    condition: MapCondition
    text: str | None
    image_png: bytes | None


def format_pose(pose: Pose2D) -> str:
    return f"x={pose.x:+.2f} m, y={pose.y:+.2f} m, theta={pose.theta:+.2f} rad"


def history_text(history: list[HistoryEntry]) -> str:
    """Earlier answers, oldest first, each tagged with the odometry it was given at."""
    if not history:
        return "Your earlier answers this episode: none yet."
    lines = [
        f"{index + 1}. at odometry ({format_pose(entry.odometry)}) you chose "
        f"({format_pose(entry.pose)}), arrived={str(entry.arrived).lower()}: {entry.rationale}"
        for index, entry in enumerate(history)
    ]
    return "Your earlier answers this episode (each pose was in the body frame at that time):\n" + (
        "\n".join(lines)
    )


def rejection_text(rejections: list[tuple[Pose2D, str]]) -> str | None:
    """Why the poses just named were refused, or None when none were."""
    if not rejections:
        return None
    lines = [f"- ({format_pose(pose)}): {reason}" for pose, reason in rejections]
    return "The planner refused these poses you just named; choose a different one:\n" + "\n".join(
        lines
    )


def map_parts(context: MapContext) -> list[ContentPart]:
    parts = [ContentPart(text=MAP_TEXT[context.condition])]
    if context.text is not None:
        parts.append(ContentPart(text=context.text))
    if context.image_png is not None:
        parts.append(ContentPart(image_png=context.image_png))
    return parts


def situation_parts(
    goal_text: str, odometry: Pose2D, history: list[HistoryEntry], camera_png: bytes
) -> list[ContentPart]:
    """Goal, odometry, earlier answers and the current frame."""
    return [
        ContentPart(text=f"Goal: {goal_text}"),
        ContentPart(
            text="Odometry since the episode started, in the body frame the robot "
            f"had at the start: {format_pose(odometry)}"
        ),
        ContentPart(text=history_text(history)),
        ContentPart(text="Current front camera image:"),
        ContentPart(image_png=camera_png),
    ]


def pose_request_parts(
    context: MapContext,
    situation: list[ContentPart],
    rejections: list[tuple[Pose2D, str]],
) -> list[ContentPart]:
    """The full user message for one pose request."""
    request = [ContentPart(text=TASK_TEXT), *map_parts(context), *situation]
    refused = rejection_text(rejections)
    if refused is None:
        return request
    return [*request, ContentPart(text=refused)]
