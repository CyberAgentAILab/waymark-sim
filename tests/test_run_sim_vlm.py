# SPDX-License-Identifier: Apache-2.0
"""`scripts/run_sim.py`'s loop around the vlm policy, with a stand-in for the browser."""

import dataclasses
import math
import queue
import sys
import time
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any, NamedTuple

import numpy as np
import pytest

from waymark_sim import runners
from waymark_sim.config import ObsConfig
from waymark_sim.core.types import GoalSpec, Instruction
from waymark_sim.env.waymark_env import WaymarkEnv
from waymark_sim.oracle.astar_oracle import AStarOracle
from waymark_sim.policy.vlm_nav.clients import (
    ContentPart,
    JsonObject,
    TokenUsage,
    VLMError,
    VLMReply,
)
from waymark_sim.policy.vlm_nav.policy import StopReason, VLMNavPolicy, build_policy
from waymark_sim.policy.vlm_nav.settings import (
    MapCondition,
    Thinking,
    VLMBackend,
    VLMNavOptions,
)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import run_sim

# The robot spawns at (2, 2) facing +x.
SPAWN_GOAL = (2.0, 2.0, 0.0)
FAR_GOAL = (9.0, 9.0, 0.0)
ONE_METRE_AHEAD = {"x": 1.0, "y": 0.0, "theta": 0.0}
TYPED = "Go to the door."
ON_THE_WAY_CLICK = {"type": "set_goal", "pose": [3.0, 2.0, 0.0]}
USAGE = TokenUsage(input=1, cached=0, output=1, reasoning=None)
GENERATED_INSTRUCTION = "Go to the box."
Answer = Callable[[int], JsonObject]
# Commands the browser sends, by the loop step they arrive before.
Script = dict[int, dict[str, Any]]


class ViewerLog(NamedTuple):
    """What the viewer would have shown, step by step."""

    statuses: list[str]
    modes: list[str]
    holds: list[str | None]


def status_recorder(log: ViewerLog, script: Script, viz: "FakeViz") -> Callable[[str], None]:
    """A `set_status` logging each step and sending the browser's scripted command for it."""

    def set_status(text: str) -> None:
        log.statuses.append(text)
        log.modes.append(viz.mode)
        command = script.get(len(log.statuses))
        if command is not None:
            viz.commands.put(command)

    return set_status


class FakeViz:
    """What `run_sim` touches of `VizServer`, writing what it shows to a `ViewerLog`."""

    def __init__(self, log: ViewerLog, script: Script, policy_label: str):
        self.policy_label = policy_label
        self.commands: queue.Queue = queue.Queue()
        self.mode_dropdown = SimpleNamespace(value="idle")
        self.seed_input = SimpleNamespace(value=0)
        self.instruction_md = SimpleNamespace(content="")
        self.set_hold_reason = log.holds.append
        self.set_status = status_recorder(log, script, self)

    def load_world(self) -> None: ...
    def update_goal(self) -> None: ...
    def update_robot(self, pose) -> None: ...
    def update_path(self, path) -> None: ...
    def update_scan(self, points) -> None: ...
    def set_camera_image(self, image) -> None: ...

    def has_clients(self) -> bool:
        return False

    @property
    def mode(self) -> str:
        return self.mode_dropdown.value

    @property
    def policy_active(self) -> bool:
        return self.mode == self.policy_label

    def teleop_action(self) -> np.ndarray:
        return np.zeros(2, dtype=np.float32)


class Loop(NamedTuple):
    """Everything a finished `run_sim.main()` leaves behind to assert on."""

    env: WaymarkEnv
    log: ViewerLog
    asked: list[str]


def env_heading_to(toy_world, goal) -> WaymarkEnv:
    instruction = Instruction(text=GENERATED_INSTRUCTION, texts={"en": GENERATED_INSTRUCTION})
    world = dataclasses.replace(
        toy_world, instruction=instruction, goals=[GoalSpec(pose=goal, radius=0.5)]
    )
    return WaymarkEnv(recipe=world.recipe, world=world, obs_config=ObsConfig(lidar=False))


def scripted_vlm(answer: Answer, asked: list[str]) -> SimpleNamespace:
    """A VLM answering with `answer(call index)`, recording each prompt."""

    def ask(parts: list[ContentPart], schema: Any, schema_name: str, max_sends: int) -> VLMReply:
        call = len(asked)
        asked.append("\n".join(part.text for part in parts if part.text))
        reply = {"rationale": "scripted", "arrived": False, **answer(call)}
        return VLMReply(reply, None, USAGE, 0.1)

    return SimpleNamespace(model="scripted", ask=ask)


def install_fakes(monkeypatch, env: WaymarkEnv, vlm: SimpleNamespace, viz_factory) -> None:
    """Point `run_sim`'s env, policy and viewer at the stand-ins."""
    built = {
        "vlm": lambda: VLMNavPolicy(env, vlm, MapCondition.NONE, camera=lambda: b"png"),
        "astar": lambda: AStarOracle(env),
    }
    monkeypatch.setattr(runners, "make_env", lambda *_a, **_k: env)
    monkeypatch.setattr(runners, "make_policy", lambda name, **_k: built[name]())
    monkeypatch.setattr("waymark_sim.viz.viser_app.VizServer", viz_factory)
    monkeypatch.setattr(env, "close", lambda: None)


@pytest.fixture
def sim_main(monkeypatch, toy_world) -> Callable[..., Loop]:
    """`run_sim.main()` for `--max-steps` steps; with no `script` commands, unattended."""

    def finished_loop(answer: Answer, goal=FAR_GOAL, script=None, args=("--autopilot",)) -> Loop:
        env = env_heading_to(toy_world, goal)
        asked: list[str] = []
        log = ViewerLog([], [], [])

        def viz_factory(_env, policy_label: str, **_options) -> FakeViz:
            return FakeViz(log, script or {}, policy_label)

        install_fakes(monkeypatch, env, scripted_vlm(answer, asked), viz_factory)
        argv = ["run_sim.py", "--no-camera", "--speed", "1000", *args]
        monkeypatch.setattr(sys, "argv", argv)
        run_sim.main()
        return Loop(env, log, asked)

    return finished_loop


def failing_once(call: int) -> JsonObject:
    if call == 0:
        raise VLMError("Qwen failed: APIConnectionError")
    return ONE_METRE_AHEAD


def test_a_failed_vlm_leaves_the_viewer_running_with_the_reason(sim_main):
    args = ("--autopilot", "--policy", "vlm", "--max-steps", "5")
    loop = sim_main(failing_once, args=args)
    assert len(loop.log.statuses) == 5
    assert len(loop.asked) == 1
    assert "the VLM request failed: Qwen failed" in loop.log.holds[-1]


def test_a_new_instruction_resumes_after_a_failure(sim_main):
    script = {2: {"type": "set_instruction", "text": TYPED}}
    args = ("--autopilot", "--policy", "vlm", "--max-steps", "5")
    loop = sim_main(failing_once, script=script, args=args)
    assert len(loop.asked) == 2
    assert loop.log.holds[-1] is None


def test_the_next_request_uses_the_instruction_just_sent_from_the_viewer(sim_main):
    script = {1: {"type": "set_instruction", "text": TYPED}}
    args = ("--autopilot", "--policy", "vlm", "--max-steps", "2")
    loop = sim_main(lambda _: {**ONE_METRE_AHEAD, "arrived": True}, script=script, args=args)

    assert len(loop.asked) == 2
    assert f"Goal: {GENERATED_INSTRUCTION}\n" in loop.asked[0]
    assert f"Goal: {TYPED}\n" in loop.asked[1]


def test_typing_the_generated_instruction_disables_env_goal_stop_until_cleared(sim_main):
    script = {
        1: {"type": "set_instruction", "text": GENERATED_INSTRUCTION},
        2: {"type": "set_instruction", "text": " "},
    }
    args = ("--autopilot", "--policy", "vlm", "--max-steps", "3")
    loop = sim_main(
        lambda _: {**ONE_METRE_AHEAD, "arrived": True}, goal=SPAWN_GOAL, script=script, args=args
    )

    assert len(loop.asked) == 1
    assert f"Goal: {GENERATED_INSTRUCTION}\n" in loop.asked[0]
    assert loop.log.holds == [
        "the goal is reached",
        "the VLM declared it has arrived",
        "the goal is reached",
    ]


def test_a_failed_vlm_ends_a_headless_run_non_zero(sim_main, tmp_path):
    record = tmp_path / "trajectory.npz"
    args = ("--headless", "--policy", "vlm", "--max-steps", "5", "--record", str(record))
    with pytest.raises(SystemExit) as ended:
        sim_main(failing_once, args=args)
    assert "vlm failed: Qwen failed" in str(ended.value.code)
    assert record.exists()


@pytest.mark.parametrize(
    ("reason", "goal", "arrived", "steps", "requests"),
    [
        (StopReason.GOAL_REACHED, SPAWN_GOAL, False, 1, 0),
        (StopReason.ARRIVED, FAR_GOAL, True, 1, 1),
        (StopReason.REQUEST_CAP, FAR_GOAL, False, 41, 40),
    ],
)
def test_a_normal_vlm_hold_ends_headless_and_saves_the_trajectory(
    sim_main, monkeypatch, tmp_path, capsys, reason, goal, arrived, steps, requests
):
    record = tmp_path / "trajectory.npz"
    drive_ticks = iter(range(steps - 1))

    def wait_for_drive_tick(deadline, _control_dt):
        assert next(drive_ticks, None) is not None, "the loop kept ticking after hold"
        return deadline, 0.0

    monkeypatch.setattr(run_sim, "wait_for_next_tick", wait_for_drive_tick)
    args = ("--headless", "--policy", "vlm", "--record", str(record))
    answer = {"x": 0.0, "y": 0.0, "theta": 0.0, "arrived": arrived}
    loop = sim_main(lambda _: answer, goal=goal, args=args)

    assert len(loop.asked) == requests
    assert f"holding: {reason}" in capsys.readouterr().out
    with np.load(record) as saved:
        assert saved["poses"].shape == (steps, 3)
        assert saved["actions"].shape == (steps, 2)
        np.testing.assert_array_equal(saved["actions"][-1], [0.0, 0.0])


def test_passing_the_env_goal_on_a_typed_instruction_keeps_driving(sim_main):
    script = {1: {"type": "set_instruction", "text": TYPED}}
    args = ("--autopilot", "--policy", "vlm", "--max-steps", "60")
    goal_on_the_way = (4.0, 2.0, 0.0)
    answer = lambda _: ONE_METRE_AHEAD  # noqa: E731
    loop = sim_main(answer, goal_on_the_way, script, args)
    assert loop.env.true_pose[0] > goal_on_the_way[0] + 0.5  # right through it
    assert set(loop.log.modes) == {"vlm"}
    assert not any("SUCCESS" in status for status in loop.log.statuses)


def test_a_new_instruction_resumes_after_stopping_at_the_env_goal(sim_main):
    script = {3: {"type": "set_instruction", "text": TYPED}}
    args = ("--autopilot", "--policy", "vlm", "--max-steps", "15")
    answer = lambda _: ONE_METRE_AHEAD  # noqa: E731
    loop = sim_main(answer, SPAWN_GOAL, script, args)
    assert loop.log.holds[1] == "the goal is reached"
    assert set(loop.log.modes) == {"vlm"}
    assert len(loop.asked) >= 1
    assert loop.env.true_pose[0] > SPAWN_GOAL[0] + 0.5


def test_arrived_holds_in_the_vlm_mode(sim_main):
    args = ("--autopilot", "--policy", "vlm", "--max-steps", "4")
    answer = lambda _: {**ONE_METRE_AHEAD, "arrived": True}  # noqa: E731
    loop = sim_main(answer, args=args)
    assert len(loop.asked) == 1
    assert set(loop.log.modes) == {"vlm"}
    assert loop.log.holds[-1] == "the VLM declared it has arrived"


def test_astar_still_returns_to_idle_on_success(sim_main):
    args = ("--autopilot", "--policy", "astar", "--max-steps", "3")
    loop = sim_main(lambda _: {}, SPAWN_GOAL, args=args)
    assert loop.log.modes[0] == "idle"
    assert "SUCCESS" in loop.log.statuses[0]


def test_a_click_while_idle_starts_no_request(sim_main):
    args = ("--policy", "vlm", "--max-steps", "4")
    loop = sim_main(lambda _: ONE_METRE_AHEAD, FAR_GOAL, {1: ON_THE_WAY_CLICK}, args)
    assert loop.asked == []
    assert set(loop.log.modes) == {"idle"}
    assert tuple(loop.env.goal.pose) == FAR_GOAL


def test_passing_a_clicked_point_does_not_stop_the_drive(sim_main):
    args = ("--autopilot", "--policy", "vlm", "--max-steps", "60")
    loop = sim_main(lambda _: ONE_METRE_AHEAD, FAR_GOAL, {1: ON_THE_WAY_CLICK}, args)
    assert loop.env.true_pose[0] > 3.5
    assert tuple(loop.env.goal.pose) == FAR_GOAL
    assert "the goal is reached" not in loop.log.holds


def test_a_click_starts_astar_toward_the_clicked_goal(sim_main):
    args = ("--policy", "astar", "--max-steps", "4")
    loop = sim_main(lambda _: {}, FAR_GOAL, {1: ON_THE_WAY_CLICK}, args)
    assert loop.log.modes[-1] == "astar"
    assert tuple(loop.env.goal.pose)[:2] == (3.0, 2.0)


def test_a_click_with_no_heading_faces_the_way_the_robot_approaches(sim_main):
    click = {"type": "set_goal", "pose": [3.0, 4.0, run_sim.UNSET_CLICK_YAW]}
    args = ("--policy", "astar", "--max-steps", "3")
    loop = sim_main(lambda _: {}, FAR_GOAL, {1: click}, args)
    # Idle until the click, so the robot is still at the spawn when it lands.
    expected_yaw = math.atan2(4.0 - SPAWN_GOAL[1], 3.0 - SPAWN_GOAL[0])
    assert loop.env.goal.pose == pytest.approx((3.0, 4.0, expected_yaw))


def test_a_click_with_a_heading_keeps_it(sim_main):
    click = {"type": "set_goal", "pose": [3.0, 4.0, 1.0]}
    args = ("--policy", "astar", "--max-steps", "3")
    loop = sim_main(lambda _: {}, FAR_GOAL, {1: click}, args)
    assert loop.env.goal.pose == pytest.approx((3.0, 4.0, 1.0))


def test_a_reset_goes_idle_without_restarting_the_step_count(sim_main):
    args = ("--autopilot", "--policy", "astar", "--max-steps", "4")
    loop = sim_main(lambda _: {}, FAR_GOAL, {1: {"type": "reset", "seed": 0}}, args)
    assert loop.log.modes == ["astar", "idle", "idle", "idle"]


def test_a_reset_rebuilds_everything_but_the_pip_clock():
    calls: list[str] = []
    env = SimpleNamespace(
        reset=lambda seed: ({"seed": seed}, {}), goal=SimpleNamespace(pose=FAR_GOAL)
    )
    policy = SimpleNamespace(reset=lambda obs, _info: calls.append(f"policy {obs['seed']}"))
    viz = SimpleNamespace(
        load_world=lambda: calls.append("world"), mode_dropdown=SimpleNamespace(value="astar")
    )
    sim = SimpleNamespace(env=env, policy=policy, viz=viz, bridge=None)
    before = run_sim.LoopState({}, {}, SPAWN_GOAL, steps=3, last_pip_time=5.0)
    after = run_sim.apply_viewer_command(sim, before, {"type": "reset", "seed": 7})
    assert calls == ["policy 7", "world"]
    assert (after.steps, after.last_pip_time, after.last_goal) == (3, 5.0, FAR_GOAL)
    assert after.obs == {"seed": 7}


def test_the_loop_tracks_a_goal_set_outside_the_viewer():
    updates: list[str] = []
    viz = viewer_watching_goals(updates)
    viz.commands = queue.Queue()
    env = SimpleNamespace(goal=SimpleNamespace(pose=FAR_GOAL))
    sim = SimpleNamespace(env=env, viz=viz, bridge=None, policy_name="nav2-closed")
    synced = run_sim.sync_external_inputs(sim, run_sim.LoopState({}, {}, SPAWN_GOAL))
    assert synced.last_goal == FAR_GOAL
    assert updates == ["goal"]


def test_the_loop_remembers_when_the_pip_frame_last_refreshed(monkeypatch):
    monkeypatch.setattr(run_sim, "update_viewer", lambda *_a: None)
    monkeypatch.setattr(run_sim, "refresh_pip_frame", lambda *_a: 42.0)
    state = run_sim.LoopState({}, {}, SPAWN_GOAL)
    mode = run_sim.ControlMode(False, run_sim.IDLE_MODE)
    shown, _phases = run_sim.show_step(SimpleNamespace(), mode, state, None, 1.0)
    assert shown.last_pip_time == 42.0


def stub_stages_before_showing(monkeypatch) -> None:
    """Reduce the loop's stages ahead of `show_step` to counting the step."""
    monkeypatch.setattr(run_sim, "sync_external_inputs", lambda _sim, state: state)
    monkeypatch.setattr(run_sim, "read_control_mode", lambda *_a: None)
    monkeypatch.setattr(
        run_sim,
        "drive_one_step",
        lambda _sim, _mode, state, _t: (state._replace(steps=state.steps + 1), []),
    )


def test_the_next_step_sees_the_pip_clock_of_the_last_one(monkeypatch):
    clocks_seen: list[float] = []

    def showing_step(_sim, _mode, state, _fps, _period):
        clocks_seen.append(state.last_pip_time)
        return state._replace(last_pip_time=state.steps * 10.0), []

    stub_stages_before_showing(monkeypatch)
    monkeypatch.setattr(run_sim, "show_step", showing_step)
    schedule = run_sim.LoopSchedule(control_dt=0.0, pip_period=1.0, max_steps=3, timer=None)
    sim = SimpleNamespace(viz=None, policy_name="astar", policy=SimpleNamespace(hold_reason=None))
    run_sim.drive_until_stopped(sim, schedule, run_sim.LoopState({}, {}, SPAWN_GOAL), None)
    assert clocks_seen == [0.0, 10.0, 20.0]


def viewer_watching_goals(updates: list[str]) -> SimpleNamespace:
    return SimpleNamespace(
        update_goal=lambda: updates.append("goal"), mode_dropdown=SimpleNamespace(value="idle")
    )


def test_a_goal_set_outside_the_viewer_starts_the_policy():
    updates: list[str] = []
    viz = viewer_watching_goals(updates)
    env = SimpleNamespace(goal=SimpleNamespace(pose=FAR_GOAL))
    sim = SimpleNamespace(env=env, viz=viz, policy_name="nav2-closed")
    assert run_sim.mirror_external_goal(sim, SPAWN_GOAL) == FAR_GOAL
    assert updates == ["goal"]
    assert viz.mode_dropdown.value == "nav2-closed"


def test_an_unchanged_goal_leaves_the_viewer_alone():
    updates: list[str] = []
    viz = viewer_watching_goals(updates)
    env = SimpleNamespace(goal=SimpleNamespace(pose=FAR_GOAL))
    sim = SimpleNamespace(env=env, viz=viz, policy_name="nav2-closed")
    assert run_sim.mirror_external_goal(sim, FAR_GOAL) == FAR_GOAL
    assert updates == []
    assert viz.mode_dropdown.value == "idle"


def test_a_goal_set_outside_a_headless_run_is_still_tracked():
    env = SimpleNamespace(goal=SimpleNamespace(pose=FAR_GOAL))
    sim = SimpleNamespace(env=env, viz=None, policy_name="nav2-closed")
    assert run_sim.mirror_external_goal(sim, SPAWN_GOAL) == FAR_GOAL


def test_teleop_drives_with_what_the_viewer_sends():
    command = np.array([0.5, -0.2])
    sim = SimpleNamespace(viz=SimpleNamespace(teleop_action=lambda: command))
    mode = run_sim.ControlMode(False, run_sim.TELEOP_MODE)
    assert run_sim.select_action(sim, mode, {}, {}) is command


def test_idle_stands_still():
    mode = run_sim.ControlMode(False, run_sim.IDLE_MODE)
    action = run_sim.select_action(SimpleNamespace(), mode, {}, {})
    np.testing.assert_array_equal(action, np.zeros(2))


CAMERA_OBS = {run_sim.FRONT_CAMERA_KEY: "frame"}


@pytest.mark.parametrize(
    ("clients", "obs", "period", "elapsed", "refreshes"),
    [
        (True, {}, 1.0, 2.0, True),
        (True, {}, 1.0, 0.0, False),
        (False, {}, 1.0, 2.0, False),
        (True, CAMERA_OBS, 1.0, 2.0, False),
        (True, {}, None, 2.0, False),
    ],
)
def test_the_pip_frame_refreshes_only_when_it_is_wanted(clients, obs, period, elapsed, refreshes):
    shown: list[str] = []
    viz = SimpleNamespace(has_clients=lambda: clients, set_camera_image=shown.append)
    env = SimpleNamespace(render_config=object(), camera_frame=lambda *_a, **_k: "pip")
    last_refresh = time.monotonic() - elapsed
    refreshed_at = run_sim.refresh_pip_frame(
        SimpleNamespace(viz=viz, env=env), obs, period, last_refresh
    )
    assert shown == (["pip"] if refreshes else [])
    assert (refreshed_at > last_refresh) == refreshes


def test_closing_releases_the_bridge_before_the_env(monkeypatch):
    calls: list[str] = []

    def noting(name: str) -> Callable[[], None]:
        return lambda: calls.append(name)

    monkeypatch.setitem(sys.modules, "rclpy", SimpleNamespace(shutdown=noting("shutdown")))
    sim = SimpleNamespace(
        policy=SimpleNamespace(cancel=noting("cancel")),
        bridge=SimpleNamespace(destroy_node=noting("destroy_node")),
        env=SimpleNamespace(close=noting("close")),
    )
    run_sim.close_sim(sim)
    assert calls == ["cancel", "destroy_node", "shutdown", "close"]


ON_THE_WAY = {"distance_to_goal": 1.234, "success": False, "collision": False}
ARRIVED = {**ON_THE_WAY, "success": True}
BUMPED = {**ON_THE_WAY, "collision": True}


@pytest.mark.parametrize(
    ("info", "fps", "ignores_goal", "status"),
    [
        (ON_THE_WAY, None, False, "astar | d_goal=1.23 m"),
        (ON_THE_WAY, 5.0, False, "astar | d_goal=1.23 m | 5.0 Hz"),
        (ARRIVED, None, False, "astar | d_goal=1.23 m  SUCCESS"),
        (ARRIVED, None, True, "astar | d_goal=1.23 m"),
        (BUMPED, None, False, "astar | d_goal=1.23 m  COLLISION"),
    ],
)
def test_the_status_line(info, fps, ignores_goal, status):
    assert run_sim.status_line("astar", info, fps, ignores_goal) == status


def viewer_after_one_update(mode: run_sim.ControlMode, ignores_goal: bool) -> SimpleNamespace:
    """A viewer in the policy's mode, after one `update_viewer` on an arrived step."""
    viz = SimpleNamespace(
        mode_dropdown=SimpleNamespace(value="astar"),
        update_robot=lambda _pose: None,
        update_path=lambda _path: None,
        update_scan=lambda _points: None,
        set_status=lambda _text: None,
        set_hold_reason=lambda reason: setattr(viz, "hold_shown", reason),
    )
    policy = SimpleNamespace(planned_path=None, ignores_env_goal=ignores_goal, hold_reason="held")
    env = SimpleNamespace(true_pose=np.zeros(3), active_path=None)
    sim = SimpleNamespace(viz=viz, policy=policy, env=env)
    run_sim.update_viewer(sim, mode, run_sim.LoopState({}, ARRIVED, SPAWN_GOAL), None)
    return viz


@pytest.mark.parametrize(
    ("active", "ignores_goal", "mode_after", "hold_shown"),
    [
        (True, False, "idle", "held"),
        (True, True, "astar", "held"),
        (False, False, "astar", None),
    ],
)
def test_success_idles_only_a_driving_policy_that_tracks_the_env_goal(
    active, ignores_goal, mode_after, hold_shown
):
    viz = viewer_after_one_update(run_sim.ControlMode(active, "astar"), ignores_goal)
    assert viz.mode_dropdown.value == mode_after
    assert viz.hold_shown == hold_shown


def test_a_timing_run_reports_every_phase_in_order(sim_main, capfd):
    args = ("--policy", "astar", "--max-steps", "26", "--timing")
    sim_main(lambda _: {}, FAR_GOAL, None, args)
    report = next(line for line in capfd.readouterr().err.splitlines() if "[timing]" in line)
    phases = [part.split()[0] for part in report.split("mean/max ms: ")[1].split(" | ")]
    assert phases == ["policy", "step", "viz", "pip", "sleep"]


@pytest.mark.parametrize(
    ("t_next", "deadline", "slack"),
    [
        (100.0, 100.2, 0.2),  # on time: one period ahead
        (99.7, 99.9, 0.0),  # behind by under a period: catches up with no sleep
        (99.0, 100.0, 0.0),  # more than a period behind: no burst, restarts from now
    ],
)
def test_the_tick_deadline(monkeypatch, t_next, deadline, slack):
    slept: list[float] = []
    monkeypatch.setattr(run_sim.time, "monotonic", lambda: 100.0)
    monkeypatch.setattr(run_sim.time, "sleep", slept.append)
    assert run_sim.wait_for_next_tick(t_next, 0.2) == pytest.approx((deadline, slack))
    assert slept == pytest.approx([slack])


@pytest.mark.parametrize(
    ("speed", "pip_hz", "control_dt", "pip_period"),
    [(2.0, 4.0, 0.1, 0.25), (1.0, 0.5, 0.2, 2.0), (0.0, 0.0, 200.0, None)],
)
def test_the_loop_schedule_follows_its_flags(speed, pip_hz, control_dt, pip_period):
    schedule = run_sim.loop_schedule(0.2, speed, pip_hz, 9, False)
    assert schedule == (pytest.approx(control_dt), pip_period, 9, None)


def test_a_timing_run_gets_a_timer():
    assert isinstance(run_sim.loop_schedule(0.2, 1.0, 0.0, 9, True).timer, run_sim.LoopTimer)


def test_main_schedules_the_loop_from_its_flags(monkeypatch):
    schedules: list[run_sim.LoopSchedule] = []
    sim = SimpleNamespace(env=SimpleNamespace(sim_config=SimpleNamespace(control_dt=0.2)))
    monkeypatch.setattr(run_sim, "assemble_sim", lambda _args: (sim, None))
    monkeypatch.setattr(
        run_sim, "drive_until_stopped", lambda _sim, schedule, *_a: schedules.append(schedule)
    )
    monkeypatch.setattr(run_sim, "close_sim", lambda _sim: None)
    argv = ["run_sim.py", "--speed", "4", "--pip-hz", "10", "--max-steps", "7"]
    monkeypatch.setattr(sys, "argv", argv)
    run_sim.main()
    assert schedules == [(pytest.approx(0.05), pytest.approx(0.1), 7, None)]


def test_a_nav2_policy_outside_the_ros_env_says_which_env_it_needs(monkeypatch):
    def no_rclpy(_env, _export_map) -> None:
        raise ModuleNotFoundError("No module named 'rclpy'")

    monkeypatch.setattr(runners, "setup_ros_bridge", no_rclpy)
    with pytest.raises(SystemExit) as ended:
        run_sim.attach_bridge(None, "nav2-closed", "out")
    assert "--policy nav2-closed needs the ros/full pixi env" in ended.value.code
    assert run_sim.attach_bridge(None, "astar", "out") is None


def test_a_reset_republishes_the_map_on_the_bridge():
    published: list[bool] = []
    env = SimpleNamespace(reset=lambda seed: ({}, {}), goal=SimpleNamespace(pose=FAR_GOAL))
    sim = SimpleNamespace(
        env=env,
        policy=SimpleNamespace(reset=lambda _obs, _info: None),
        viz=SimpleNamespace(load_world=lambda: None, mode_dropdown=SimpleNamespace(value="astar")),
        bridge=SimpleNamespace(publish_map=lambda: published.append(True)),
    )
    run_sim.apply_reset_command(sim, 0)
    assert published == [True]


def test_a_bridged_step_spins_before_stepping_through_the_bridge():
    calls: list[str] = []

    def bridge_step(_action) -> tuple:
        calls.append("step")
        return {}, 0.0, False, False, {}

    bridge = SimpleNamespace(spin_some=lambda _timeout: calls.append("spin"), step=bridge_step)
    env = SimpleNamespace(goal=SimpleNamespace(pose=FAR_GOAL), true_pose=np.zeros(3))
    sim = SimpleNamespace(env=env, viz=None, bridge=bridge)
    state = run_sim.sync_external_inputs(sim, run_sim.LoopState({}, {}, FAR_GOAL))
    idle = run_sim.ControlMode(False, run_sim.IDLE_MODE)
    stepped, _phases = run_sim.drive_one_step(sim, idle, state, None)
    assert calls == ["spin", "step"]
    assert stepped.steps == 1


VLM_FLAGS = ("--vlm-backend", "openai", "--vlm-map", "raw-yaml", "--vlm-thinking", "on")


class PolicyRequested(Exception):
    """Ends `run_sim.main()` at the point it asks for its policy."""


class PolicyRequest(NamedTuple):
    """What `run_sim.main()` hands `make_policy`."""

    name: str
    options: runners.PolicyOptions


def policy_request(monkeypatch, toy_world, flags: tuple[str, ...]) -> PolicyRequest:
    requested: list[PolicyRequest] = []

    def recording_make_policy(name: str, *, options: runners.PolicyOptions, **_parts) -> None:
        requested.append(PolicyRequest(name, options))
        raise PolicyRequested

    env = env_heading_to(toy_world, FAR_GOAL)
    monkeypatch.setattr(runners, "make_env", lambda *_a, **_k: env)
    monkeypatch.setattr(runners, "make_policy", recording_make_policy)
    monkeypatch.setattr(sys, "argv", ["run_sim.py", "--no-camera", "--headless", *flags])
    with pytest.raises(PolicyRequested):
        run_sim.main()
    return requested[0]


def test_the_vlm_flags_reach_the_policy(monkeypatch, toy_world):
    requested = policy_request(monkeypatch, toy_world, ("--policy", "vlm", *VLM_FLAGS))
    assert requested.name == "vlm"
    assert requested.options.vlm_options == VLMNavOptions(
        VLMBackend.OPENAI, MapCondition.RAW_YAML, Thinking.ON
    )


def test_the_vlm_record_path_reaches_the_policy(monkeypatch, toy_world, tmp_path):
    transcript = tmp_path / "replies.jsonl"
    args = ("--policy", "vlm", "--vlm-record", str(transcript))
    assert policy_request(monkeypatch, toy_world, args).options.vlm_options.record == transcript


def test_an_exhausted_transcript_uses_the_headless_vlm_failure(tmp_path, monkeypatch, toy_world):
    transcript = tmp_path / "empty.jsonl"
    transcript.touch()
    env = env_heading_to(toy_world, FAR_GOAL)
    monkeypatch.setattr(runners, "make_env", lambda *_a, **_k: env)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run_sim.py",
            "--headless",
            "--policy",
            "vlm",
            "--vlm-map",
            "none",
            "--vlm-replay",
            str(transcript),
        ],
    )
    with pytest.raises(SystemExit, match="vlm failed: VLM replay transcript is exhausted"):
        run_sim.main()


def test_the_omnivla_flags_reach_the_policy(monkeypatch, toy_world):
    flags = ("--policy", "omnivla", "--checkpoint", "ckpt")
    flags += ("--goal-modality", "image", "--replan-every", "5")
    options = policy_request(monkeypatch, toy_world, flags).options
    assert options.checkpoint == "ckpt"
    assert options.goal_modality == "image"
    assert options.replan_every == 5


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (None, VLMNavOptions()),
        (VLMNavOptions(VLMBackend.OPENAI), VLMNavOptions(VLMBackend.OPENAI)),
    ],
)
def test_make_policy_builds_the_vlm_policy_from_its_options(monkeypatch, given, expected):
    env = object()
    monkeypatch.setattr(
        "waymark_sim.policy.vlm_nav.policy.build_policy", lambda *built_with: built_with
    )
    options = runners.PolicyOptions(vlm_options=given)
    assert runners.make_policy("vlm", env=env, options=options) == (env, expected)


def test_build_policy_configures_the_backend_it_is_told(monkeypatch):
    def fake_client(*built_with) -> SimpleNamespace:
        return SimpleNamespace(model="scripted", built_with=built_with)

    policy_module = "waymark_sim.policy.vlm_nav.policy"
    monkeypatch.setattr(f"{policy_module}.load_vlm_settings", lambda backend: ("env of", backend))
    monkeypatch.setattr(f"{policy_module}.build_client", fake_client)
    options = VLMNavOptions(VLMBackend.OPENAI, MapCondition.NONE, Thinking.ON)
    policy = build_policy(SimpleNamespace(render_config=object()), options)
    assert policy.vlm.built_with == (
        VLMBackend.OPENAI,
        ("env of", VLMBackend.OPENAI),
        Thinking.ON,
    )
    assert policy.map_condition == MapCondition.NONE
