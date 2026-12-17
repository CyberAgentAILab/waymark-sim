# SPDX-License-Identifier: Apache-2.0
"""VLM navigation as a waymark-sim policy.

The VLM is asked for a pose when the robot has reached the last one (and turned
to its heading), when the drive has stopped making progress for 25 steps, or
when every pose of a decision was refused -- never on a control-step timer. The
call blocks the control loop: sim time waits while the VLM thinks.

The VLM is told the goal as "Go to {ref}.", named from the goal landmark, rather
than the env's instruction sentence; an instruction typed in over it is sent as
typed.

The policy holds still, asking nothing more, once the VLM declares it has
arrived, the goal is reached, or 40 requests have been spent, where a request is
one send to the endpoint, retries included. It holds the same way when the VLM
fails or answers outside the schema, saying why, and leaves it to the caller to
keep going or end the run. ``reset`` or a changed instruction starts over.

``Policy`` is stateful by contract (``reset`` / ``__call__``), so the episode's
whole state is one immutable value that ``_state`` is reassigned to; every
transition is computed from an explicit state and returns the next one.
"""

from __future__ import annotations

from collections.abc import Callable
from enum import StrEnum
from typing import NamedTuple

import numpy as np
from numpy.typing import NDArray
from shapely.geometry import Polygon

from waymark_sim.env.waymark_env import WaymarkEnv
from waymark_sim.oracle.base import BasePolicy
from waymark_sim.policy.vlm_nav.clients import PoseVLM, build_client, png_bytes
from waymark_sim.policy.vlm_nav.constants import (
    MAX_VLM_REQUESTS,
    STALL_PROGRESS_METERS,
    STALL_WINDOW_STEPS,
)
from waymark_sim.policy.vlm_nav.controller import (
    ControlInput,
    PurePursuitController,
    PursuitState,
    is_at_pose,
    is_at_position,
)
from waymark_sim.policy.vlm_nav.geometry import (
    Pose2D,
    as_pose,
    odometry_since_start,
    planar_distance,
)
from waymark_sim.policy.vlm_nav.goal import goal_text, is_landmark_reached, landmark_footprint
from waymark_sim.policy.vlm_nav.map_inputs import map_context
from waymark_sim.policy.vlm_nav.planner import astar_planner
from waymark_sim.policy.vlm_nav.prompts import HistoryEntry, MapContext, situation_parts
from waymark_sim.policy.vlm_nav.proposer import PoseAttempt, PoseProposer, PoseQuestion, Proposal
from waymark_sim.policy.vlm_nav.settings import (
    MapCondition,
    VLMConfigError,
    VLMNavOptions,
    load_vlm_settings,
)
from waymark_sim.policy.vlm_nav.transcript import RecordingVLM, ReplayVLM

FRONT_CAMERA = "front_rgb"
HOLD_COMMAND: NDArray[np.float32] = np.zeros(2, dtype=np.float32)


class StopReason(StrEnum):
    ARRIVED = "the VLM declared it has arrived"
    GOAL_REACHED = "the goal is reached"
    REQUEST_CAP = f"the {MAX_VLM_REQUESTS} request cap is spent"
    VLM_FAILED = "the VLM request failed"


class Drive(NamedTuple):
    """The pose being driven to, the closest approach so far and the steps commanded."""

    target: Pose2D
    last_pose: Pose2D
    best_distance: float
    best_step: int = 0
    steps_commanded: int = 0


class Episode(NamedTuple):
    """What stays fixed until the next ``reset``."""

    proposer: PoseProposer
    controller: PurePursuitController
    map_context: MapContext
    start_pose: Pose2D
    goal_footprint: Polygon | None


class NavState(NamedTuple):
    """What carries from one control step to the next."""

    episode: Episode
    instruction: str
    follows_env_goal: bool
    goal_text: str
    requests: int = 0
    history: tuple[HistoryEntry, ...] = ()
    drive: Drive | None = None
    controller_state: PursuitState = PursuitState()
    stop: StopReason | None = None
    failure: str | None = None


def is_goal_reached(state: NavState, robot_pose: Pose2D, env_success: bool) -> bool:
    """Has the env's goal been reached? It says nothing about a typed-in instruction,
    and may already be true where the robot stands when one arrives."""
    if not state.follows_env_goal:
        return False
    footprint = state.episode.goal_footprint
    return env_success or (footprint is not None and is_landmark_reached(robot_pose, footprint))


def started_drive(target: Pose2D, robot_pose: Pose2D) -> Drive:
    return Drive(target, robot_pose, planar_distance(robot_pose, target))


def tracked_drive(drive: Drive, robot_pose: Pose2D) -> Drive:
    """The drive after the last command; resets the stall clock on progress or while turning."""
    last_step = drive.steps_commanded - 1
    distance = planar_distance(robot_pose, drive.target)
    improved = distance < drive.best_distance - STALL_PROGRESS_METERS
    if last_step >= 0 and (improved or is_at_position(drive.last_pose, drive.target)):
        return drive._replace(best_distance=min(distance, drive.best_distance), best_step=last_step)
    return drive


def is_drive_over(drive: Drive, robot_pose: Pose2D) -> bool:
    """Has the drive reached its pose, or gone a full window without progress?"""
    stalled = drive.steps_commanded - 1 - drive.best_step >= STALL_WINDOW_STEPS
    return stalled or is_at_pose(robot_pose, drive.target)


def extended_history(
    history: tuple[HistoryEntry, ...], odometry: Pose2D, chosen: PoseAttempt | None
) -> tuple[HistoryEntry, ...]:
    """The history with the driven answer added; a refused decision adds nothing."""
    if chosen is None:
        return history
    declared = chosen.declaration
    return (*history, HistoryEntry(odometry, chosen.body, declared.arrived, declared.rationale))


def stop_after(proposal: Proposal) -> StopReason | None:
    if proposal.failure is not None:
        return StopReason.VLM_FAILED
    return StopReason.ARRIVED if proposal.arrived else None


def after_decision(
    state: NavState, proposal: Proposal, odometry: Pose2D, robot_pose: Pose2D
) -> NavState:
    """The state one VLM decision leads to: a new drive, a hold, or (refused) no drive."""
    chosen = proposal.chosen
    return state._replace(
        requests=state.requests + proposal.sends,
        history=extended_history(state.history, odometry, chosen),
        drive=started_drive(chosen.target, robot_pose) if chosen else None,
        stop=stop_after(proposal),
        failure=proposal.failure,
    )


def stop_text(state: NavState) -> str | None:
    """The state's reason for holding, with what failed when something did."""
    if state.stop is None:
        return None
    return f"{state.stop}: {state.failure}" if state.failure else str(state.stop)


def print_attempts(proposal: Proposal, first_request: int) -> None:
    """One line per answer, numbered by its last send: what the model said and what it used."""
    last_request = first_request - 1
    for attempt in proposal.attempts:
        last_request += attempt.reply.sends
        usage, verdict = attempt.reply.usage, attempt.feasibility.reason or "feasible"
        print(
            f"[vlm] request {last_request}/{MAX_VLM_REQUESTS} "
            f"x={attempt.body.x:+.2f} y={attempt.body.y:+.2f} theta={attempt.body.theta:+.2f} "
            f"arrived={attempt.declaration.arrived} ({verdict}) | "
            f"{usage.input}+{usage.output} tokens, {attempt.reply.latency_seconds:.1f} s | "
            f"{attempt.declaration.rationale!r}",
            flush=True,
        )


class VLMNavPolicy(BasePolicy):
    """`policy(obs, info) -> (v, omega)`: a VLM names poses, A* and pure pursuit drive there.

    `camera` returns the current front frame as PNG bytes; by default it renders
    `env`'s, on demand, so a step without a VLM request costs no render.
    """

    ignores_env_goal = True

    def __init__(
        self,
        env: WaymarkEnv,
        vlm: PoseVLM,
        map_condition: MapCondition,
        camera: Callable[[], bytes] | None = None,
    ):
        if camera is None and env.render_config is None:
            raise ValueError("the vlm policy needs a camera: run without --no-camera")
        self.env = env
        self.vlm = vlm
        self.map_condition = map_condition
        self.camera = camera or (lambda: png_bytes(env.camera_frame(FRONT_CAMERA)))
        self._state: NavState | None = None

    def fresh_state(self, instruction: str, follows_env_goal: bool) -> NavState:
        """Start navigation for an instruction from the env's current pose."""
        env, sim_config = self.env, self.env.sim_config
        world, planner = env.get_world(), astar_planner(env)
        episode = Episode(
            proposer=PoseProposer(self.vlm, planner),
            controller=PurePursuitController(
                planner, sim_config.max_lin_vel, sim_config.max_ang_vel
            ),
            map_context=map_context(self.map_condition, world),
            start_pose=as_pose(env.true_pose),
            goal_footprint=landmark_footprint(world, env.goal),
        )
        told = instruction
        if follows_env_goal:
            told = goal_text(world, env.goal, instruction)
        return NavState(episode, instruction, follows_env_goal, told)

    def reset(self, obs: dict, info: dict) -> None:
        self._state = self.fresh_state(info["instruction"], not info["instruction_overridden"])

    def __call__(self, obs: dict, info: dict) -> np.ndarray:
        state = self._state
        if state is None:
            raise RuntimeError("reset() must run before the first action")
        follows_env_goal = not info["instruction_overridden"]
        if (info["instruction"], follows_env_goal) != (state.instruction, state.follows_env_goal):
            state = self.fresh_state(info["instruction"], follows_env_goal)
        robot_pose = as_pose(self.env.true_pose)
        if state.stop is None and is_goal_reached(state, robot_pose, bool(info["success"])):
            state = self.stopped(state, StopReason.GOAL_REACHED)
        command, self._state = self.next_command(state, robot_pose, bool(info["collision"]))
        return command

    def stopped(self, state: NavState, reason: StopReason) -> NavState:
        held = state._replace(stop=reason, drive=None)
        print(f"[vlm] holding: {stop_text(held)}", flush=True)
        return held

    def decided(self, state: NavState, robot_pose: Pose2D) -> NavState:
        """Ask the VLM what to do from `robot_pose`; a spent cap asks nothing."""
        if state.requests >= MAX_VLM_REQUESTS:
            return self.stopped(state, StopReason.REQUEST_CAP)
        odometry = odometry_since_start(state.episode.start_pose, robot_pose)
        situation = situation_parts(state.goal_text, odometry, list(state.history), self.camera())
        question = PoseQuestion(state.episode.map_context, situation, robot_pose)
        proposal = state.episode.proposer.propose(question, MAX_VLM_REQUESTS - state.requests)
        print_attempts(proposal, state.requests + 1)
        decided = after_decision(state, proposal, odometry, robot_pose)
        if decided.stop is not None:
            return self.stopped(decided, decided.stop)
        return decided

    def next_command(
        self, state: NavState, robot_pose: Pose2D, env_collision: bool
    ) -> tuple[np.ndarray, NavState]:
        """This step's command and the state for the next one."""
        if state.stop is not None:
            return HOLD_COMMAND, state
        drive = None
        if state.drive is not None:
            drive = tracked_drive(state.drive, robot_pose)
        if drive is None or is_drive_over(drive, robot_pose):
            state = self.decided(state, robot_pose)
            drive = state.drive
        if drive is None:
            return HOLD_COMMAND, state
        collided = drive.steps_commanded > 0 and env_collision
        control_input = ControlInput(robot_pose, drive.target, collided)
        command, pursuit = state.episode.controller.command(state.controller_state, control_input)
        moved = drive._replace(last_pose=robot_pose, steps_commanded=drive.steps_commanded + 1)
        return command, state._replace(drive=moved, controller_state=pursuit)

    @property
    def hold_reason(self) -> str | None:
        if self._state is None:
            return None
        return stop_text(self._state)

    @property
    def failure(self) -> str | None:
        if self._state is None:
            return None
        return self._state.failure

    @property
    def planned_path(self) -> np.ndarray | None:
        state = self._state
        if state is None or state.drive is None or state.controller_state.pursuit is None:
            return None
        return state.controller_state.pursuit.path


def build_policy(env: WaymarkEnv, options: VLMNavOptions) -> VLMNavPolicy:
    """Build a live or replaying policy, optionally recording live calls."""
    if options.replay is not None:
        if options.record is not None:
            raise VLMConfigError("VLM recording and replay are mutually exclusive")
        return VLMNavPolicy(
            env, ReplayVLM(options.replay), options.map_condition, camera=lambda: b""
        )
    if options.record is not None and env.render_config is None:
        raise ValueError("the vlm policy needs a camera: run without --no-camera")
    settings = load_vlm_settings(options.backend)
    vlm: PoseVLM = build_client(options.backend, settings, options.thinking)
    if options.record is not None:
        vlm = RecordingVLM(vlm, options.record)
    return VLMNavPolicy(env, vlm, options.map_condition)
