# SPDX-License-Identifier: Apache-2.0
"""`scripts/capture_demo.py`: the banner, a held policy ending the clip, one tiny clip."""

import json
import signal
import sys
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import NamedTuple
from unittest.mock import MagicMock

import numpy as np
import pytest

from waymark_sim import runners
from waymark_sim.env.waymark_env import WaymarkEnv
from waymark_sim.oracle.base import BasePolicy
from waymark_sim.policy.vlm_nav import policy as vlm_policy
from waymark_sim.policy.vlm_nav.clients import TokenUsage, VLMReply
from waymark_sim.policy.vlm_nav.policy import StopReason
from waymark_sim.policy.vlm_nav.settings import (
    MapCondition,
    Thinking,
    VLMBackend,
    VLMNavOptions,
)
from waymark_sim.render.config import RenderConfig

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import capture_demo
import run_sim

HOLD_AT_CALL = 3
MAX_STEPS = 6


@pytest.mark.parametrize(
    ("success", "collision", "banner"),
    [
        (True, False, "SUCCESS"),
        (True, True, "SUCCESS"),
        (False, True, "COLLISION"),
        (False, False, ""),
    ],
)
def test_the_outcome_banner(success, collision, banner):
    assert capture_demo.outcome_status({"success": success, "collision": collision}, None) == banner


PLAIN = {"success": False, "collision": False, "distance_to_goal": 1.0}
BUMPED = {**PLAIN, "collision": True}
ARRIVED = {**PLAIN, "success": True}


def ignore_cancel() -> None: ...


class FakePolicy(NamedTuple):
    """Drives nowhere; carries what the capture loop checks after each action."""

    failure: str | None = None
    cancel: Callable[[], None] = ignore_cancel
    hold_reason: str | None = None

    def __call__(self, _obs: dict, _info: dict) -> np.ndarray:
        return np.zeros(2)


def drive_through(infos: list[dict], policy: FakePolicy, nav2=None) -> capture_demo.DriveParts:
    """A drive whose env reports `infos` in turn; running past them is an error."""
    remaining = iter(infos)
    env = SimpleNamespace(
        true_pose=np.zeros(3),
        step=lambda _action: ({}, 0.0, False, False, next(remaining)),
        sim_config=SimpleNamespace(control_dt=0.0),
    )
    return capture_demo.DriveParts(env, policy, None, nav2, "astar")


def frames_logged(monkeypatch) -> list[tuple[int, str]]:
    """Swap frame drawing for a log of (step, banner), one entry per frame."""
    frames: list[tuple[int, str]] = []

    def logged_frame(_shot, _drive, state, status):
        frames.append((state.steps, status))
        return state._replace(frames=state.frames + 1)

    monkeypatch.setattr(capture_demo, "capture_frame", logged_frame)
    return frames


def recorded(drive, stride: int, max_steps: int) -> capture_demo.CaptureState:
    schedule = capture_demo.CaptureSchedule(stride, max_steps, control_dt=0.0)
    start = capture_demo.CaptureState({}, PLAIN, ())
    return capture_demo.record_drive(None, drive, start, schedule)


def test_every_stride_becomes_a_frame_with_its_banner(monkeypatch):
    frames = frames_logged(monkeypatch)
    drive = drive_through([PLAIN, BUMPED, PLAIN, PLAIN], FakePolicy())
    final = recorded(drive, stride=2, max_steps=4)
    assert frames == [(0, ""), (2, "COLLISION"), (4, "")]
    assert final.steps == 4


def test_success_ends_the_drive_on_a_last_frame(monkeypatch):
    frames = frames_logged(monkeypatch)
    drive = drive_through([PLAIN, PLAIN, ARRIVED], FakePolicy())
    final = recorded(drive, stride=2, max_steps=10)
    assert frames == [(0, ""), (2, ""), (3, "SUCCESS")]
    assert final.steps == 3


@pytest.mark.parametrize(
    ("reason", "banner"),
    [(StopReason.GOAL_REACHED, "SUCCESS"), (StopReason.ARRIVED, "stopped at 1.00 m")],
)
def test_a_hold_ends_the_drive_on_a_last_frame_with_its_banner(monkeypatch, reason, banner):
    frames = frames_logged(monkeypatch)
    recorded(drive_through([PLAIN], FakePolicy(hold_reason=reason)), stride=100, max_steps=5)
    assert frames == [(0, ""), (1, banner)]


def test_a_drive_without_a_bridge_never_sleeps(monkeypatch):
    slept: list[float] = []
    frames_logged(monkeypatch)
    monkeypatch.setattr(capture_demo.time, "sleep", slept.append)
    schedule = capture_demo.CaptureSchedule(1, 2, control_dt=0.5)
    drive = drive_through([PLAIN, PLAIN], FakePolicy())
    capture_demo.record_drive(None, drive, capture_demo.CaptureState({}, PLAIN, ()), schedule)
    assert slept == []


def test_main_schedules_the_drive_from_its_flags(monkeypatch):
    class DriveStarted(Exception):
        """Ends `main` at the point it hands over the schedule."""

    record_drive = MagicMock(side_effect=DriveStarted)
    env = SimpleNamespace(sim_config=SimpleNamespace(control_dt=0.2))
    drive = capture_demo.DriveParts(env, FakePolicy(), None, None, "astar")
    start = capture_demo.CaptureState({}, PLAIN, ())
    shot = SimpleNamespace(renderer=SimpleNamespace(close=lambda: None))
    monkeypatch.setattr(capture_demo, "assemble_drive", lambda _args: (drive, start))
    monkeypatch.setattr(capture_demo, "compose_shot", lambda *_a: shot)
    monkeypatch.setattr(capture_demo, "record_drive", record_drive)
    argv = ["capture_demo.py", "--stride", "3", "--max-steps", "7", "--speed", "4"]
    monkeypatch.setattr(sys, "argv", argv)
    with pytest.raises(DriveStarted):
        capture_demo.main()
    assert record_drive.call_args.args[3] == (3, 7, pytest.approx(0.05))


@pytest.mark.parametrize(
    ("policy", "camera"),
    [("vlm", True), ("omnivla", True), ("astar", False), ("nav2-closed", False)],
)
def test_only_the_camera_policies_ask_the_env_for_a_camera(monkeypatch, policy, camera):
    class EnvRequested(Exception):
        """Ends the assembly at the point it asks for its env."""

    def recording_make_env(_recipe: str, **given) -> None:
        requested.update(given)
        raise EnvRequested

    requested: dict = {}
    monkeypatch.setattr(capture_demo.runners, "make_env", recording_make_env)
    with pytest.raises(EnvRequested):
        capture_demo.assemble_drive(capture_demo.parse_args(["--policy", policy]))
    assert requested == {"camera": camera, "policy": policy}


def install_assembled_run(monkeypatch, drive, shot) -> None:
    """Point `capture_demo.main()` at this drive and shot, with frame drawing logged away."""
    frames_logged(monkeypatch)
    start = capture_demo.CaptureState({}, PLAIN, ())
    schedule = capture_demo.CaptureSchedule(1, 4, 0.0)
    monkeypatch.setattr(capture_demo, "assemble_drive", lambda _args: (drive, start))
    monkeypatch.setattr(capture_demo, "compose_shot", lambda *_a: shot)
    monkeypatch.setattr(capture_demo, "capture_schedule", lambda *_a: schedule)
    monkeypatch.setattr(sys, "argv", ["capture_demo.py"])


def test_a_failed_policy_releases_everything_on_its_way_out(monkeypatch):
    killed: list[tuple[int, int]] = []
    closed: list[bool] = []
    cancelled: list[bool] = []
    policy = FakePolicy("boom", lambda: cancelled.append(True))
    drive = drive_through([], policy, nav2=SimpleNamespace(pid=7))
    shot = SimpleNamespace(renderer=SimpleNamespace(close=lambda: closed.append(True)))
    install_assembled_run(monkeypatch, drive, shot)
    monkeypatch.setattr(capture_demo.os, "getpgid", lambda pid: pid + 100)
    monkeypatch.setattr(capture_demo.os, "killpg", lambda *group: killed.append(group))
    with pytest.raises(SystemExit) as ended:
        capture_demo.main()
    assert ended.value.code == "astar failed: boom"
    assert (cancelled, closed, killed) == ([True], [True], [(107, signal.SIGKILL)])


def test_a_redraw_takes_out_the_routes_of_the_last_frame(monkeypatch):
    removed: list[str] = []
    monkeypatch.setattr(capture_demo, "planned_route", lambda _drive: None)
    monkeypatch.setattr(capture_demo, "add_route", lambda _scene, _points, style: style)
    routes = capture_demo.RouteNodes(planned="last planned", trail="last trail")
    state = capture_demo.CaptureState({}, PLAIN, (), routes=routes)
    scene = SimpleNamespace(remove_node=removed.append)
    drawn = capture_demo.redraw_routes(scene, None, state)
    assert removed == ["last planned", "last trail"]
    assert drawn == (capture_demo.PLANNED_ROUTE, capture_demo.TRAIL_ROUTE)


def shot_of_a_blank_frame(frame_dir: Path) -> capture_demo.DemoShot:
    blank = np.zeros((2, 2, 3), dtype=np.uint8)
    renderer = SimpleNamespace(
        scene=None, set_robot_pose=lambda _pose: None, render=lambda *_a: blank
    )
    return capture_demo.DemoShot(renderer, None, None, frame_dir, "astar", "Go to the door.")


@pytest.mark.parametrize(("info", "succeeded"), [(ARRIVED, True), (BUMPED, False), (PLAIN, False)])
def test_a_frame_caption_names_its_step(monkeypatch, tmp_path, info, succeeded):
    captions: list[tuple] = []

    def noting_caption(rgb, *caption):
        captions.append(caption)
        return rgb

    monkeypatch.setattr(capture_demo, "redraw_routes", lambda *_a: capture_demo.RouteNodes())
    monkeypatch.setattr(capture_demo, "add_caption", noting_caption)
    state = capture_demo.CaptureState({}, info, (), steps=3, frames=1)
    status = capture_demo.outcome_status(info, None)
    drive = drive_through([], FakePolicy())
    drawn = capture_demo.capture_frame(shot_of_a_blank_frame(tmp_path), drive, state, status)
    subtitle = "astar   ·   step 3   ·   1.00 m to goal"
    assert captions == [("Go to the door.", subtitle, status, succeeded)]
    assert (tmp_path / "f00001.png").exists()
    assert drawn.frames == 2


def test_the_policy_flags_reach_the_policy(monkeypatch):
    class PolicyRequested(Exception):
        """Ends the assembly at the point it asks for its policy."""

    def recording_make_policy(name: str, **given) -> None:
        requested.update(given, name=name)
        raise PolicyRequested

    requested: dict = {}
    env = SimpleNamespace(reset=lambda seed: ({}, {}), true_pose=np.zeros(3))
    monkeypatch.setattr(capture_demo.runners, "make_env", lambda *_a, **_k: env)
    monkeypatch.setattr(capture_demo.runners, "make_policy", recording_make_policy)
    flags = ["--policy", "omnivla", "--checkpoint", "ckpt"]
    args = capture_demo.parse_args([*flags, "--goal-modality", "image", "--replan-every", "5"])
    with pytest.raises(PolicyRequested):
        capture_demo.assemble_drive(args)
    options = requested["options"]
    assert (options.checkpoint, options.goal_modality, options.replan_every) == ("ckpt", "image", 5)


def test_the_output_directory_exists_before_its_first_use(monkeypatch, tmp_path):
    out_dir = tmp_path / "new" / "clips"
    seen: list[tuple[str, bool]] = []
    shot = SimpleNamespace(frame_dir=tmp_path, renderer=SimpleNamespace(close=lambda: None))
    install_assembled_run(monkeypatch, drive_through([ARRIVED], FakePolicy()), shot)
    monkeypatch.setattr(sys, "argv", ["capture_demo.py", "--out", str(out_dir)])
    monkeypatch.setattr(capture_demo, "hold_final_frame", lambda *_a: 2)
    monkeypatch.setattr(
        capture_demo, "report_outcome", lambda *_a: seen.append(("summary", out_dir.is_dir()))
    )
    monkeypatch.setattr(
        capture_demo, "encode", lambda *_a: seen.append(("encode", out_dir.is_dir()))
    )
    capture_demo.main()
    assert seen == [("summary", True), ("encode", True)]


@pytest.mark.parametrize(
    ("info", "expected"),
    [
        (PLAIN, ["spin", "step", 0.5, "spin", "step", 0.5]),
        (ARRIVED, ["spin", "step"]),
    ],
)
def test_a_bridged_drive_paces_each_step_through_the_bridge(monkeypatch, info, expected):
    calls: list = []

    def bridge_step(_action) -> tuple:
        calls.append("step")
        return {}, 0.0, False, False, info

    bridge = SimpleNamespace(spin_some=lambda _timeout: calls.append("spin"), step=bridge_step)
    drive = capture_demo.DriveParts(
        SimpleNamespace(true_pose=np.zeros(3)), FakePolicy(), bridge, None, "nav2-closed"
    )
    frames_logged(monkeypatch)
    monkeypatch.setattr(capture_demo.time, "sleep", calls.append)
    schedule = capture_demo.CaptureSchedule(1, 2, control_dt=0.5)
    capture_demo.record_drive(None, drive, capture_demo.CaptureState({}, PLAIN, ()), schedule)
    assert calls == expected


@pytest.mark.parametrize(("preset", "expected"), [(None, "42"), ("7", "7")])
def test_nav2_has_its_domain_before_the_bridge_starts(monkeypatch, preset, expected):
    domains: list[str] = []

    def noting_bridge(_env, _map_dir) -> str:
        domains.append(capture_demo.os.environ["ROS_DOMAIN_ID"])
        return "bridge"

    # Set first even when unset is wanted, so monkeypatch restores what the code under test adds.
    monkeypatch.setenv("ROS_DOMAIN_ID", preset or "replaced")
    if preset is None:
        monkeypatch.delenv("ROS_DOMAIN_ID")
    monkeypatch.setattr(capture_demo.runners, "setup_ros_bridge", noting_bridge)
    monkeypatch.setattr(capture_demo, "launch_nav2", lambda *_a: "nav2")
    assert capture_demo.start_nav2_stack(None, 0.0) == ("bridge", "nav2")
    assert domains == [expected]


@pytest.mark.parametrize(
    ("policy", "label"), [("omnivla", "omnivla (image goal)"), ("astar", "astar")]
)
def test_only_omnivla_names_its_goal_modality(policy, label):
    assert capture_demo.demo_label(policy, "image") == label


@pytest.mark.parametrize(("stem", "name"), [(None, "demo_nav2_closed"), ("clip", "clip")])
def test_the_clip_stem_defaults_to_the_policy_name(tmp_path, stem, name):
    out_dir = tmp_path / "new"
    assert capture_demo.prepare_clip_stem(out_dir, stem, "nav2-closed") == out_dir / name
    assert out_dir.is_dir()


@pytest.mark.parametrize(("planned", "drawn"), [("policy plan", "policy plan"), (None, "env path")])
def test_the_planned_route_falls_back_to_the_env_path(planned, drawn):
    drive = SimpleNamespace(
        policy=SimpleNamespace(planned_path=planned), env=SimpleNamespace(active_path="env path")
    )
    assert capture_demo.planned_route(drive) == drawn


@pytest.mark.parametrize(("speed", "control_dt"), [(2.0, 0.1), (0.0, 200.0)])
def test_the_speed_flag_scales_the_control_period(speed, control_dt):
    schedule = capture_demo.capture_schedule(2, 9, speed, 0.2)
    assert schedule == (2, 9, pytest.approx(control_dt))


def test_the_final_frame_is_held_for_the_tail(tmp_path):
    capture_demo.Image.new("RGB", (2, 2)).save(capture_demo.frame_path(tmp_path, 0))
    assert capture_demo.hold_final_frame(tmp_path, 1, 2) == 3
    assert sorted(path.name for path in tmp_path.glob("*.png")) == [
        "f00000.png",
        "f00001.png",
        "f00002.png",
    ]


def test_a_negative_tail_only_lowers_the_reported_count(tmp_path):
    capture_demo.Image.new("RGB", (2, 2)).save(capture_demo.frame_path(tmp_path, 0))
    assert capture_demo.hold_final_frame(tmp_path, 1, -1) == 0
    assert [path.name for path in tmp_path.glob("*.png")] == ["f00000.png"]


@pytest.mark.render
def test_a_tiny_clip_produces_its_full_output(monkeypatch, tmp_path):
    monkeypatch.setattr(capture_demo, "REPO_ROOT", tmp_path)
    argv = ["capture_demo.py", "--recipe", "restaurant", "--quality", "fast"]
    argv += ["--width", "64", "--height", "36", "--gif-width", "32"]
    argv += ["--max-steps", "4", "--stride", "2", "--tail", "1"]
    monkeypatch.setattr(sys, "argv", [*argv, "--out", str(tmp_path), "--stem", "clip"])
    capture_demo.main()
    frames = sorted((tmp_path / "out" / "_demo_frames" / "astar").glob("f*.png"))
    # The first frame, steps 2 and 4, and the one held at the end.
    assert [frame.name for frame in frames] == [f"f{index:05d}.png" for index in range(4)]
    assert (tmp_path / "clip.mp4").stat().st_size > 0
    assert (tmp_path / "clip.gif").stat().st_size > 0


def making(policy: BasePolicy) -> Callable[..., BasePolicy]:
    return lambda *_args, **_kwargs: policy


class HoldingPolicy(BasePolicy):
    """Stands still and, from its `HOLD_AT_CALL`th call on, holds for `reason`."""

    def __init__(self, reason: str | None, failure: str | None = None):
        self.reason = reason
        self.failure_text = failure
        self.calls = 0

    def reset(self, obs: dict, info: dict) -> None:
        self.calls = 0

    def __call__(self, obs: dict, info: dict) -> np.ndarray:
        self.calls += 1
        return np.zeros(2, dtype=np.float32)

    @property
    def hold_reason(self) -> str | None:
        return self.reason if self.calls >= HOLD_AT_CALL else None

    @property
    def failure(self) -> str | None:
        return self.failure_text if self.calls >= HOLD_AT_CALL else None


def stub_renderer(*_args: object) -> MagicMock:
    renderer = MagicMock()
    renderer.render.return_value = np.zeros((36, 64, 3), dtype=np.uint8)
    return renderer


@pytest.fixture
def run_capture(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture):
    """Run `main` on a real env, nothing rendered or encoded; returns its stdout."""

    def run(make_policy: Callable[..., BasePolicy], *extra_args: str) -> str:
        make_env = lambda recipe, **_kwargs: WaymarkEnv(recipe=recipe)  # noqa: E731
        monkeypatch.setattr(runners, "make_env", make_env)
        monkeypatch.setattr(runners, "make_policy", make_policy)
        monkeypatch.setattr(capture_demo, "Renderer", stub_renderer)
        monkeypatch.setattr(capture_demo, "REPO_ROOT", tmp_path)
        monkeypatch.setattr(capture_demo, "encode", lambda *_args: None)
        argv = ["capture_demo.py", "--policy", "vlm", "--out", str(tmp_path)]
        argv += ["--max-steps", str(MAX_STEPS), "--tail", "0", "--stride", "100", *extra_args]
        monkeypatch.setattr(sys, "argv", argv)
        capture_demo.main()
        return capsys.readouterr().out

    return run


@pytest.mark.parametrize(
    ("success", "hold_reason", "reached"),
    [
        (True, None, True),
        (False, str(StopReason.GOAL_REACHED), True),
        (False, str(StopReason.ARRIVED), False),
        (False, str(StopReason.REQUEST_CAP), False),
        (False, None, False),
    ],
)
def test_only_a_checked_goal_counts_as_reaching(
    success: bool, hold_reason: str | None, reached: bool
) -> None:
    assert capture_demo.reached_goal(success, hold_reason) is reached


def test_a_hold_on_the_goal_ends_the_clip_as_success(run_capture) -> None:
    out = run_capture(making(HoldingPolicy(StopReason.GOAL_REACHED)))
    assert f"{HOLD_AT_CALL} steps, SUCCESS" in out


@pytest.mark.parametrize("reason", [StopReason.ARRIVED, StopReason.REQUEST_CAP])
def test_a_hold_short_of_the_goal_ends_the_clip_without_success(
    run_capture, reason: StopReason
) -> None:
    out = run_capture(making(HoldingPolicy(reason)))
    assert f"{HOLD_AT_CALL} steps, stopped at" in out
    assert "SUCCESS" not in out


def test_a_policy_that_never_holds_runs_to_the_step_limit(run_capture) -> None:
    out = run_capture(making(HoldingPolicy(None)))
    assert f"{MAX_STEPS} steps, stopped at" in out


def test_a_failure_exits_before_any_hold_can_end_the_clip(run_capture) -> None:
    failed = HoldingPolicy(StopReason.VLM_FAILED, failure="the endpoint is down")
    with pytest.raises(SystemExit, match="the endpoint is down"):
        run_capture(making(failed))


def test_the_stopped_banner_only_shows_on_a_hold() -> None:
    info = {"success": False, "collision": False, "distance_to_goal": 1.5}
    assert capture_demo.outcome_status(info, None) == ""
    assert capture_demo.outcome_status(info, StopReason.ARRIVED) == "stopped at 1.50 m"


def test_the_vlm_flags_reach_the_policy(run_capture, monkeypatch: pytest.MonkeyPatch) -> None:
    built = {}

    def recording_make_policy(_name: str, **kwargs: object) -> BasePolicy:
        built.update(kwargs)
        return HoldingPolicy(StopReason.ARRIVED)

    run_capture(
        recording_make_policy,
        "--vlm-backend", "openai", "--vlm-map", "none", "--vlm-thinking", "on",
    )  # fmt: skip
    expected = VLMNavOptions(VLMBackend.OPENAI, MapCondition.NONE, Thinking.ON)
    assert built["options"].vlm_options == expected


def test_recorded_vlm_replies_reproduce_capture_and_sim(monkeypatch, tmp_path, toy_world, capsys):
    transcript = tmp_path / "replies.jsonl"
    usage = TokenUsage(100, 5, 20, 10)
    requested_sends = []

    def live_ask(_parts, _schema, _name, max_sends):
        requested_sends.append(max_sends)
        arrived = len(requested_sends) == 2
        answer = {"x": 1.23456789, "y": 0, "theta": 0, "rationale": "ahead", "arrived": arrived}
        return VLMReply(answer, None, usage, 0.25, sends=2)

    def toy_env(_recipe, *, camera, **_kwargs):
        return WaymarkEnv(
            recipe=toy_world.recipe,
            world=toy_world,
            render_config=RenderConfig() if camera else None,
        )

    def camera_frame(_env, *_args, **_kwargs):
        return np.zeros((16, 16, 3), dtype=np.uint8)

    def unexpected_live_call(*_args):
        pytest.fail("replay tried to configure a live backend")

    monkeypatch.setattr(runners, "make_env", toy_env)
    monkeypatch.setattr(WaymarkEnv, "camera_frame", camera_frame)
    monkeypatch.setattr(vlm_policy, "load_vlm_settings", lambda _backend: None)
    monkeypatch.setattr(vlm_policy, "build_client", lambda *_args: SimpleNamespace(ask=live_ask))
    monkeypatch.setattr(capture_demo, "Renderer", stub_renderer)
    monkeypatch.setattr(capture_demo, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(capture_demo, "encode", lambda *_args: None)
    outcomes = []
    monkeypatch.setattr(
        capture_demo,
        "report_outcome",
        lambda _, final, reason: outcomes.append((np.array(final.trail), reason)),
    )
    capture_args = [
        "capture_demo.py",
        "--policy",
        "vlm",
        "--vlm-map",
        "none",
        "--out",
        str(tmp_path),
        "--max-steps",
        "60",
        "--tail",
        "0",
        "--stride",
        "100",
    ]
    monkeypatch.setattr(sys, "argv", [*capture_args, "--vlm-record", str(transcript)])
    capture_demo.main()
    assert requested_sends == [40, 38]
    entries = [json.loads(line) for line in transcript.read_text().splitlines()]
    assert entries[0]["answer"]["x"] == 1.23456789
    assert entries[0]["usage"] == usage._asdict()
    assert [entry["sends"] for entry in entries] == [2, 2]

    monkeypatch.setattr(vlm_policy, "load_vlm_settings", unexpected_live_call)
    monkeypatch.setattr(vlm_policy, "build_client", unexpected_live_call)
    monkeypatch.setattr(WaymarkEnv, "camera_frame", unexpected_live_call)
    monkeypatch.setattr(sys, "argv", [*capture_args, "--vlm-replay", str(transcript)])
    capture_demo.main()
    original, replayed = outcomes
    assert original[1] == replayed[1] == StopReason.ARRIVED
    assert not np.array_equal(original[0][0], original[0][-1])
    np.testing.assert_array_equal(original[0], replayed[0])

    trajectory = tmp_path / "replay.npz"
    sim_args = [
        "run_sim.py",
        "--headless",
        "--speed",
        "1000",
        "--policy",
        "vlm",
        "--vlm-map",
        "none",
        "--max-steps",
        str(len(original[0]) - 1),
        "--record",
        str(trajectory),
        "--vlm-replay",
        str(transcript),
    ]
    monkeypatch.setattr(sys, "argv", sim_args)
    capsys.readouterr()
    run_sim.main()
    assert f"holding: {StopReason.ARRIVED}" in capsys.readouterr().out
    with np.load(trajectory) as saved:
        np.testing.assert_array_equal(saved["poses"][:, :2], original[0][1:])
