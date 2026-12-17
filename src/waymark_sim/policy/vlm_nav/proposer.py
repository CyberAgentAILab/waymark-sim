# SPDX-License-Identifier: Apache-2.0
"""Ask the VLM for a pose, check it can be driven, and ask again when it cannot.

A refused pose goes back to the VLM with the planner's reason, up to three
times; it is never moved to the nearest feasible point. A backend failure or an
answer outside the schema ends the decision instead: the proposal carries it.
"""

from __future__ import annotations

import math
from typing import Any, NamedTuple

from waymark_sim.policy.vlm_nav.clients import (
    ContentPart,
    PoseVLM,
    TokenUsage,
    VLMError,
    VLMReply,
)
from waymark_sim.policy.vlm_nav.constants import MAX_REGENERATIONS
from waymark_sim.policy.vlm_nav.geometry import Pose2D, body_pose_to_world
from waymark_sim.policy.vlm_nav.planner import AStarPlanner, FeasibilityResult
from waymark_sim.policy.vlm_nav.prompts import MapContext, pose_request_parts
from waymark_sim.policy.vlm_nav.schema import POSE_SCHEMA, POSE_SCHEMA_NAME

POSE_KEYS = ("x", "y", "theta")


class Declaration(NamedTuple):
    """The part of an answer that is not the pose: arrived, and why."""

    arrived: bool
    rationale: str


class PoseAttempt(NamedTuple):
    """One pose request: the body-frame answer, its world target and the verdict on it."""

    body: Pose2D
    target: Pose2D
    feasibility: FeasibilityResult
    declaration: Declaration
    reply: VLMReply


class PoseQuestion(NamedTuple):
    """What stays fixed across the regenerations of one decision."""

    map_context: MapContext
    situation: list[ContentPart]
    robot_pose: Pose2D


class Proposal(NamedTuple):
    """Every answer of one decision; the last one, or `failure`, decides what happens next."""

    attempts: tuple[PoseAttempt, ...]
    failure: str | None = None

    @property
    def sends(self) -> int:
        return sum(attempt.reply.sends for attempt in self.attempts)

    @property
    def arrived(self) -> bool:
        return bool(self.attempts) and self.attempts[-1].declaration.arrived

    @property
    def chosen(self) -> PoseAttempt | None:
        if not self.attempts or not self.attempts[-1].feasibility.feasible:
            return None
        return self.attempts[-1]


def schema_error(usage: TokenUsage, field: str) -> VLMError:
    """The error for a reply whose `field` is unusable; it never quotes the model's output."""
    return VLMError(f"reply has no usable {field} ({usage.input}+{usage.output} tokens)")


def parsed_declaration(reply: VLMReply) -> Declaration:
    arrived = reply.answer.get("arrived")
    if not isinstance(arrived, bool):
        raise schema_error(reply.usage, "arrived")
    return Declaration(arrived, str(reply.answer.get("rationale", "")))


def pose_component(reply: VLMReply, key: str) -> float:
    try:
        # Any JSON value may stand here: float() and these excepts are what check it.
        answered: Any = reply.answer[key]
        component = float(answered)
    except (KeyError, TypeError, ValueError, OverflowError) as error:
        raise schema_error(reply.usage, key) from error
    if not math.isfinite(component):
        raise schema_error(reply.usage, key)
    return component


def body_pose(reply: VLMReply) -> Pose2D:
    return Pose2D(*(pose_component(reply, key) for key in POSE_KEYS))


def rejections(attempts: tuple[PoseAttempt, ...]) -> list[tuple[Pose2D, str]]:
    """Each refused pose with the reason the VLM is told."""
    return [(attempt.body, str(attempt.feasibility.reason)) for attempt in attempts]


class PoseProposer:
    """Turns a VLM and a planner into pose decisions for one episode."""

    def __init__(self, vlm: PoseVLM, planner: AStarPlanner):
        self.vlm = vlm
        self.planner = planner

    def attempt(
        self, question: PoseQuestion, earlier: tuple[PoseAttempt, ...], max_sends: int
    ) -> PoseAttempt:
        """Ask once; place the answer in the world and judge whether it can be driven."""
        parts = pose_request_parts(question.map_context, question.situation, rejections(earlier))
        reply = self.vlm.ask(parts, POSE_SCHEMA, POSE_SCHEMA_NAME, max_sends)
        body, declaration = body_pose(reply), parsed_declaration(reply)
        target = body_pose_to_world(question.robot_pose, body)
        return PoseAttempt(
            body=body,
            target=target,
            feasibility=self.planner.check_target(question.robot_pose, target),
            declaration=declaration,
            reply=reply,
        )

    def propose(self, question: PoseQuestion, max_sends: int) -> Proposal:
        """Ask until a pose is drivable or the VLM says it has arrived.

        At most 1 + 3 regenerations, and never more than `max_sends` sends counting
        each one's retries, so the decision that meets the episode's request cap
        cannot overshoot it.
        """
        attempts: tuple[PoseAttempt, ...] = ()
        for _ in range(MAX_REGENERATIONS + 1):
            remaining = max_sends - Proposal(attempts).sends
            if remaining <= 0:
                break
            try:
                attempts = (*attempts, self.attempt(question, attempts, remaining))
            except VLMError as error:
                return Proposal(attempts, str(error))
            if attempts[-1].feasibility.feasible or attempts[-1].declaration.arrived:
                break
        return Proposal(attempts)
