# SPDX-License-Identifier: Apache-2.0
"""Run the simulator with a chosen policy and viewer (composition root).

This wires the three decoupled concerns together: the simulator (WaymarkEnv),
a policy (astar / vlm / omnivla / nav2-*), and the viser browser viewer.

    pixi run sim                                     # A* oracle + viser (default env)
    pixi run -e omnivla sim-omnivla                  # OmniVLA drives + viser
    pixi run -e full sim-nav2                        # Nav2 controller + viser (start
                                                     #   `pixi run -e full nav2` first)
    pixi run sim -- --headless --record traj.npz     # no viser, batch capture

The viser browser viewer is on by default; --headless disables it (for
--record or unattended runs). The Nav2 policies additionally run an in-process
ROS bridge (publishes /clock /odom /scan /map /tf); to watch a Nav2 run in
RViz, launch it in another terminal: `pixi run -e ros rviz` (goals set from
either the viser floor click or RViz's 2D Goal Pose stay in sync).

viser modes (GUI dropdown): idle | <policy name> (drives to the goal) | teleop.
Clicking the floor sets a new goal (facing the approach direction) and
activates the policy. Policies replan on goal change; goals set from outside
(RViz's 2D Goal Pose via the bridge) are picked up too. The vlm policy takes its
goal from the instruction alone, so a click does nothing there, and the viewer
leaves stopping to it rather than returning to idle on the env's success. The
Language folder overrides the instruction for language-conditioned policies. A
policy that fails holds still and says why in the viewer; a headless run exits
non-zero.
"""

from __future__ import annotations

import argparse
import functools
import queue
import sys
import time
from collections import deque
from typing import Any, NamedTuple

import numpy as np

from waymark_sim import runners
from waymark_sim.env import WaymarkEnv
from waymark_sim.policy.vlm_nav.cli import add_vlm_arguments, vlm_options
from waymark_sim.policy.vlm_nav.settings import VLMConfigError
from waymark_sim.render.config import QUALITY_LEVELS

# Policies that steer via Nav2 need the in-process ROS bridge.
NAV2_POLICIES = ("nav2-plan", "nav2-closed")
FRONT_CAMERA_KEY = "front_rgb"
# pixi forwards a literal "--" separator into the script args; this parser has no
# positionals, so it carries no meaning here and is dropped.
PIXI_ARG_SEPARATOR = "--"
# Floors the --speed realtime factor, since --speed 0 would otherwise divide by zero.
MIN_REALTIME_FACTOR = 1e-3
IDLE_MODE = "idle"
TELEOP_MODE = "teleop"
RESET_COMMAND = "reset"
SET_GOAL_COMMAND = "set_goal"
SET_INSTRUCTION_COMMAND = "set_instruction"
# viser sends a floor click with this yaw, since a click carries no heading.
UNSET_CLICK_YAW = 0.0
# One (phase name, wall-clock seconds) pair per timed stage of a loop step.
PhaseSeconds = list[tuple[str, float]]


def policy_path(policy, env: WaymarkEnv, active: bool) -> np.ndarray | None:
    """Path to draw in the viewer for the active policy."""
    if not active:
        return None
    # Policies that own a plan expose it via planned_path; those that emit
    # waypoint actions (OmniVLA) leave it None and rely on the env's pursuit.
    path = policy.planned_path
    return path if path is not None else env.active_path


@functools.lru_cache(maxsize=4)
def _beam_dirs(num_beams: int, angle_min: float, angle_increment: float) -> np.ndarray:
    """Unit beam directions at yaw 0; beam angles are static across steps."""
    angles = angle_min + np.arange(num_beams) * angle_increment
    return np.stack([np.cos(angles), np.sin(angles)], axis=1)


def scan_points(obs: dict, env: WaymarkEnv) -> np.ndarray | None:
    """World-frame lidar hit points (z slightly above the floor)."""
    if "lidar" not in obs:
        return None
    ranges = np.asarray(obs["lidar"], dtype=np.float64)
    cfg = env.lidar_config
    hit = ranges < cfg.range_max * 0.999  # drop no-return beams
    yaw = env.true_pose[2]
    c, s = np.cos(yaw), np.sin(yaw)
    dirs = _beam_dirs(len(ranges), cfg.angle_min, cfg.angle_increment)[hit]
    xy = env.true_pose[:2] + ranges[hit, None] * (dirs @ np.array([[c, s], [-s, c]]))
    return np.column_stack([xy, np.full(len(xy), 0.15)])


class FpsMeter:
    """Rolling effective loop rate over the last `window` iterations.

    Measures full iteration periods (work + sleep), so under deadline pacing
    a healthy run reads the nominal control rate and dips only when saturated.
    """

    def __init__(self, window: int = 25):
        self._times: deque[float] = deque(maxlen=window)

    def tick(self) -> float | None:
        self._times.append(time.monotonic())
        if len(self._times) < 2:
            return None
        return (len(self._times) - 1) / (self._times[-1] - self._times[0])


class LoopTimer:
    """Per-phase wall-clock accounting; one summary line every `report_every` steps."""

    def __init__(self, report_every: int = 25):
        self.report_every = report_every
        self.totals: dict[str, float] = {}
        self.maxima: dict[str, float] = {}
        self._count = 0
        self._t_report = time.monotonic()

    def add(self, phase: str, seconds: float) -> None:
        self.totals[phase] = self.totals.get(phase, 0.0) + seconds
        self.maxima[phase] = max(self.maxima.get(phase, 0.0), seconds)

    def step_done(self) -> None:
        self._count += 1
        if self._count % self.report_every:
            return
        elapsed = time.monotonic() - self._t_report
        parts = " | ".join(
            f"{name} {1e3 * total / self.report_every:.1f}/{1e3 * self.maxima[name]:.0f}"
            for name, total in self.totals.items()
        )
        print(
            f"[timing] {self.report_every / elapsed:.2f} Hz | mean/max ms: {parts}",
            file=sys.stderr,
        )
        self.totals.clear()
        self.maxima.clear()
        self._t_report = time.monotonic()


class SimParts(NamedTuple):
    """What the loop drives; fixed for the whole run."""

    env: WaymarkEnv
    policy: Any
    bridge: Any
    viz: Any
    policy_name: str


class LoopState(NamedTuple):
    """What one step hands the next; each stage returns a new value."""

    obs: dict
    info: dict
    last_goal: tuple
    steps: int = 0
    last_pip_time: float = 0.0


class LoopSchedule(NamedTuple):
    """When the loop ticks, refreshes the viewer's camera and stops."""

    control_dt: float
    pip_period: float | None
    max_steps: int
    timer: LoopTimer | None


class ControlMode(NamedTuple):
    """Who drives this step: `active` means the policy, otherwise `name` decides."""

    active: bool
    name: str


def add_session_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--recipe", default="supermarket")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--policy", choices=runners.POLICIES, default="astar")
    parser.add_argument("--headless", action="store_true", help="disable the viser browser viewer")


def add_policy_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--goal-modality", default="pose", help="OmniVLA goal conditioning")
    parser.add_argument("--checkpoint", default=None, help="OmniVLA checkpoint dir")
    parser.add_argument("--replan-every", type=int, default=2, help="OmniVLA replan period")


def add_output_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--no-camera", action="store_true", help="disable the camera wipe")
    parser.add_argument(
        "--quality",
        default="high",
        choices=QUALITY_LEVELS,
        help="render quality preset (fast drops shadows/supersampling/architecture)",
    )
    parser.add_argument("--export-map", default="out/ros_demo", help="map dir for Nav2")
    parser.add_argument("--speed", type=float, default=1.0, help="realtime factor")
    parser.add_argument("--record", type=str, default=None)


def add_loop_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--timing",
        action="store_true",
        help="print per-phase loop timings every 25 steps (stderr)",
    )
    parser.add_argument(
        "--pip-hz",
        type=float,
        default=2.0,
        help="viewer front-camera refresh [Hz] when the policy takes no camera obs (0 disables)",
    )
    parser.add_argument("--max-steps", type=int, default=0, help="step limit (0 means no limit)")
    parser.add_argument("--autopilot", action="store_true", help="start with the policy active")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    add_session_arguments(parser)
    add_policy_arguments(parser)
    add_vlm_arguments(parser)
    add_output_arguments(parser)
    add_loop_arguments(parser)
    args = parser.parse_args([arg for arg in argv if arg != PIXI_ARG_SEPARATOR])
    args.vlm_options = vlm_options(parser, args)
    return args


def attach_bridge(env: WaymarkEnv, policy_name: str, export_map: str):
    """The in-process ROS bridge a Nav2 policy steers through; None for the others."""
    if policy_name not in NAV2_POLICIES:
        return None
    try:
        return runners.setup_ros_bridge(env, export_map)
    except ModuleNotFoundError as exc:
        sys.exit(
            f"--policy {policy_name} needs the ros/full pixi env (rclpy not importable: {exc})"
        )


def build_policy(args: argparse.Namespace, env: WaymarkEnv, bridge):
    options = runners.PolicyOptions(
        checkpoint=args.checkpoint,
        goal_modality=args.goal_modality,
        replan_every=args.replan_every,
        vlm_options=args.vlm_options,
    )
    return runners.make_policy(args.policy, env=env, bridge=bridge, options=options)


def start_viewer(args: argparse.Namespace, env: WaymarkEnv, bridge):
    """The viser server, or None for a headless run."""
    if args.headless:
        print(f"headless (policy: {args.policy})")
        if bridge is not None:
            print("bridge running; watch in RViz: pixi run -e ros rviz")
        return None
    from waymark_sim.viz.viser_app import VizServer

    viz = VizServer(env, port=args.port, policy_label=args.policy, quality=args.quality)
    viz.seed_input.value = args.seed
    viz.load_world()
    if args.autopilot:
        viz.mode_dropdown.value = args.policy
    print(f"viser running on http://localhost:{args.port} (policy: {args.policy})")
    if bridge is not None:
        print("RViz can attach too: pixi run -e ros rviz (2D Goal Pose to re-goal)")
    return viz


def assemble_sim(args: argparse.Namespace) -> tuple[SimParts, LoopState]:
    camera = not args.no_camera and not (args.headless and args.vlm_options.replay is not None)
    env = runners.make_env(args.recipe, camera=camera, policy=args.policy, quality=args.quality)
    obs, info = env.reset(seed=args.seed)
    if camera and args.pip_hz > 0 and FRONT_CAMERA_KEY not in obs:
        # Build the render scene now (seconds at high quality); the first
        # on-demand PiP frame would otherwise stall the loop mid-episode.
        env.camera_frame(FRONT_CAMERA_KEY, supersample=1, shadows=False)
    bridge = attach_bridge(env, args.policy, args.export_map)
    policy = build_policy(args, env, bridge)
    policy.reset(obs, info)
    viz = start_viewer(args, env, bridge)
    sim = SimParts(env, policy, bridge, viz, args.policy)
    return sim, LoopState(obs, info, tuple(env.goal.pose))


def loop_schedule(
    control_dt: float, speed: float, pip_hz: float, max_steps: int, timing: bool
) -> LoopSchedule:
    return LoopSchedule(
        control_dt=control_dt / max(speed, MIN_REALTIME_FACTOR),
        pip_period=1.0 / pip_hz if pip_hz > 0 else None,
        max_steps=max_steps,
        timer=LoopTimer() if timing else None,
    )


def with_approach_heading(pose: list[float], true_pose: np.ndarray) -> list[float]:
    """A click sets no heading: face the approach direction so goal_rgb / the goal yaw
    look into the scene naturally."""
    goal_x, goal_y, yaw = pose
    if yaw != UNSET_CLICK_YAW:
        return pose
    approach_yaw = float(np.arctan2(goal_y - true_pose[1], goal_x - true_pose[0]))
    return [goal_x, goal_y, approach_yaw]


def apply_reset_command(sim: SimParts, seed: int) -> LoopState:
    obs, info = sim.env.reset(seed=seed)
    sim.policy.reset(obs, info)
    sim.viz.load_world()
    sim.viz.mode_dropdown.value = IDLE_MODE
    if sim.bridge is not None:
        sim.bridge.publish_map()
    return LoopState(obs, info, tuple(sim.env.goal.pose))


def apply_goal_click(sim: SimParts, command: dict, last_goal: tuple) -> tuple:
    """Set the clicked goal and start the policy; returns the goal the loop now tracks."""
    if sim.policy.ignores_env_goal:
        print(f"[{sim.policy_name}] floor click ignored: use the Language folder", flush=True)
        return last_goal
    goal_pose = with_approach_heading(command["pose"], sim.env.true_pose)
    sim.env.apply_command({**command, "pose": goal_pose})
    sim.viz.update_goal()
    sim.viz.mode_dropdown.value = sim.policy_name
    return tuple(sim.env.goal.pose)


def apply_viewer_command(sim: SimParts, state: LoopState, command: dict) -> LoopState:
    kind = command["type"]
    if kind == RESET_COMMAND:
        reset = apply_reset_command(sim, command["seed"])
        return reset._replace(steps=state.steps, last_pip_time=state.last_pip_time)
    if kind == SET_GOAL_COMMAND:
        return state._replace(last_goal=apply_goal_click(sim, command, state.last_goal))
    sim.env.apply_command(command)
    if kind == SET_INSTRUCTION_COMMAND:
        instruction_info = sim.env.instruction_info()
        text = instruction_info["instruction"]
        sim.viz.instruction_md.content = f"**{text or '(none)'}**"
        obs = {**state.obs, "instruction": text} if "instruction" in state.obs else state.obs
        return state._replace(obs=obs, info={**state.info, **instruction_info})
    return state


def drain_viewer_commands(sim: SimParts, state: LoopState) -> LoopState:
    if sim.viz is None:
        return state
    while True:
        try:
            command = sim.viz.commands.get_nowait()
        except queue.Empty:
            return state
        state = apply_viewer_command(sim, state, command)


def mirror_external_goal(sim: SimParts, last_goal: tuple) -> tuple:
    """Goals can also change outside the viewer (RViz 2D Goal Pose -> bridge /goal_pose
    -> env); mirror them and activate the policy."""
    goal = tuple(sim.env.goal.pose)
    if goal == last_goal:
        return last_goal
    if sim.viz is not None:
        sim.viz.update_goal()
        sim.viz.mode_dropdown.value = sim.policy_name
    return goal


def sync_external_inputs(sim: SimParts, state: LoopState) -> LoopState:
    if sim.bridge is not None:
        sim.bridge.spin_some(0.0)
    synced = drain_viewer_commands(sim, state)
    return synced._replace(last_goal=mirror_external_goal(sim, synced.last_goal))


def read_control_mode(viz, policy_name: str) -> ControlMode:
    if viz is None:
        return ControlMode(True, policy_name)  # headless/rviz: always driving
    return ControlMode(viz.policy_active, viz.mode)


def select_action(sim: SimParts, mode: ControlMode, obs: dict, info: dict):
    if mode.active:
        action = sim.policy(obs, info)
        if sim.viz is None and sim.policy.failure is not None:
            sys.exit(f"{sim.policy_name} failed: {sim.policy.failure}")
        return action
    if mode.name == TELEOP_MODE:
        return sim.viz.teleop_action()
    return np.zeros(2, dtype=np.float32)


def record_step(trajectory: list | None, pose: np.ndarray, action) -> None:
    """Append one step when recording; a dict action has no array form, so it records None."""
    if trajectory is None:
        return
    if isinstance(action, dict):
        trajectory.append((pose, None))
        return
    trajectory.append((pose, np.asarray(action, dtype=np.float32)))


def drive_one_step(
    sim: SimParts, mode: ControlMode, state: LoopState, trajectory: list | None
) -> tuple[LoopState, PhaseSeconds]:
    policy_start = time.perf_counter()
    action = select_action(sim, mode, state.obs, state.info)
    step_start = time.perf_counter()
    stepper = sim.bridge.step if sim.bridge is not None else sim.env.step
    obs, _, _terminated, _truncated, info = stepper(action)
    record_step(trajectory, sim.env.true_pose, action)
    step_end = time.perf_counter()
    stepped = state._replace(obs=obs, info=info, steps=state.steps + 1)
    return stepped, [("policy", step_start - policy_start), ("step", step_end - step_start)]


def status_line(mode_name: str, info: dict, fps: float | None, ignores_env_goal: bool) -> str:
    status = f"{mode_name} | d_goal={info['distance_to_goal']:.2f} m"
    if fps is not None:
        status += f" | {fps:.1f} Hz"
    if info["success"] and not ignores_env_goal:
        status += "  SUCCESS"
    if info["collision"]:
        status += "  COLLISION"
    return status


def update_viewer(sim: SimParts, mode: ControlMode, state: LoopState, fps: float | None) -> None:
    viz, policy, env = sim.viz, sim.policy, sim.env
    if viz is None:
        return
    if mode.active and state.info["success"] and not policy.ignores_env_goal:
        viz.mode_dropdown.value = IDLE_MODE
    viz.update_robot(env.true_pose)
    viz.update_path(policy_path(policy, env, mode.active))
    viz.update_scan(scan_points(state.obs, env))
    if FRONT_CAMERA_KEY in state.obs:
        viz.set_camera_image(state.obs[FRONT_CAMERA_KEY])
    viz.set_status(status_line(mode.name, state.info, fps, policy.ignores_env_goal))
    viz.set_hold_reason(policy.hold_reason if mode.active else None)


def refresh_pip_frame(
    sim: SimParts, obs: dict, pip_period: float | None, last_pip_time: float
) -> float:
    """Image-blind policies carry no camera obs; render the viewer's picture-in-picture
    frame on demand instead -- throttled, only while a browser is attached, and without
    supersampling or shadows (it is a small preview, not an observation), which keeps
    the render inside the control period. Returns when the frame last refreshed."""
    if (
        sim.viz is None
        or FRONT_CAMERA_KEY in obs
        or pip_period is None
        or sim.env.render_config is None
        or not sim.viz.has_clients()
        or time.monotonic() - last_pip_time < pip_period
    ):
        return last_pip_time
    sim.viz.set_camera_image(sim.env.camera_frame(FRONT_CAMERA_KEY, supersample=1, shadows=False))
    return time.monotonic()


def show_step(
    sim: SimParts, mode: ControlMode, state: LoopState, fps: float | None, pip_period: float | None
) -> tuple[LoopState, PhaseSeconds]:
    viz_start = time.perf_counter()
    update_viewer(sim, mode, state, fps)
    pip_start = time.perf_counter()
    last_pip_time = refresh_pip_frame(sim, state.obs, pip_period, state.last_pip_time)
    pip_end = time.perf_counter()
    shown = state._replace(last_pip_time=last_pip_time)
    return shown, [("viz", pip_start - viz_start), ("pip", pip_end - pip_start)]


def add_phase_times(timer: LoopTimer | None, phases: PhaseSeconds) -> None:
    if timer is None:
        return
    for phase, seconds in phases:
        timer.add(phase, seconds)


def wait_for_next_tick(t_next: float, control_dt: float) -> tuple[float, float]:
    """Deadline pacing (cf. scripts/ros/run_bridge.py): sleep only up to the next control
    tick instead of adding a fixed delay on top of the work done this iteration. Returns
    the deadline it slept to and how long it slept."""
    deadline = t_next + control_dt
    now = time.monotonic()
    if deadline < now - control_dt:
        deadline = now  # more than a period behind: don't burst to catch up
    slack = max(0.0, deadline - now)
    time.sleep(slack)
    return deadline, slack


def finish_step_timing(timer: LoopTimer | None, slack: float) -> None:
    if timer is None:
        return
    timer.add("sleep", slack)
    timer.step_done()


def drive_until_stopped(
    sim: SimParts, schedule: LoopSchedule, start: LoopState, trajectory: list | None
) -> None:
    state, fps_meter = start, FpsMeter()
    t_next = time.monotonic()
    while True:
        state = sync_external_inputs(sim, state)
        mode = read_control_mode(sim.viz, sim.policy_name)
        state, drive_phases = drive_one_step(sim, mode, state, trajectory)
        state, show_phases = show_step(sim, mode, state, fps_meter.tick(), schedule.pip_period)
        add_phase_times(schedule.timer, [*drive_phases, *show_phases])
        if sim.viz is None and sim.policy.hold_reason is not None:
            return
        if schedule.max_steps and state.steps >= schedule.max_steps:
            return
        t_next, slack = wait_for_next_tick(t_next, schedule.control_dt)
        finish_step_timing(schedule.timer, slack)


def save_trajectory(path: str | None, trajectory: list | None) -> None:
    if not path or trajectory is None:
        return
    poses = [pose for pose, _ in trajectory]
    actions = [action for _, action in trajectory if action is not None]
    np.savez_compressed(path, poses=np.asarray(poses), actions=np.asarray(actions))
    print(f"saved {path} ({len(poses)} steps)")


def close_sim(sim: SimParts) -> None:
    sim.policy.cancel()
    if sim.bridge is not None:
        import rclpy

        sim.bridge.destroy_node()
        rclpy.shutdown()
    sim.env.close()


def main() -> None:
    args = parse_args(sys.argv[1:])
    try:
        sim, start = assemble_sim(args)
    except VLMConfigError as error:
        sys.exit(str(error))
    schedule = loop_schedule(
        sim.env.sim_config.control_dt, args.speed, args.pip_hz, args.max_steps, args.timing
    )
    trajectory: list | None = [] if args.record else None
    try:
        drive_until_stopped(sim, schedule, start, trajectory)
    except KeyboardInterrupt:
        pass
    finally:
        save_trajectory(args.record, trajectory)
        close_sim(sim)


if __name__ == "__main__":
    main()
