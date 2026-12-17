# SPDX-License-Identifier: Apache-2.0
"""Capture a short 3D demo clip of a policy driving to its goal (GIF + MP4).

Renders the textured scene with the robot mesh, goal marker, and path drawn in
(the "viser look"), mirroring scripts/run_sim.py's headless loop, and encodes
the frames with ffmpeg. Used to produce the docs/README demo media.

    pixi run capture-astar                      # A* oracle,   default env
    pixi run -e omnivla capture-omnivla         # OmniVLA,     omnivla env (GPU)
    pixi run -e full capture-nav2               # Nav2 closed loop, full env
    pixi run -e vlm capture-vlm                 # VLM navigation, vlm env (needs an endpoint)

The Renderer owns the robot (`set_robot_visible` / `set_robot_pose`) but not the
goal beacon or the routes, so this script injects those per frame into a
dedicated high-res Renderer and views the whole world from a fixed oblique
bird's-eye camera.
"""

from __future__ import annotations

import argparse
import itertools
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, NamedTuple

import numpy as np
import trimesh
from PIL import Image, ImageDraw, ImageFont

from waymark_sim import runners
from waymark_sim.policy.vlm_nav.cli import add_vlm_arguments, vlm_options
from waymark_sim.policy.vlm_nav.policy import StopReason
from waymark_sim.policy.vlm_nav.settings import VLMConfigError
from waymark_sim.render._gl import pyrender
from waymark_sim.render.config import QUALITY_LEVELS, CameraModel, RenderConfig
from waymark_sim.render.renderer import Renderer

REPO_ROOT = Path(__file__).resolve().parents[1]
NAV2_LAUNCH = REPO_ROOT / "scripts" / "ros" / "nav2_min.launch.py"
NAV2_POLICIES = ("nav2-plan", "nav2-closed")
OMNIVLA_POLICY = "omnivla"
# Policies that read the camera; the others capture without paying for a renderer on the env.
CAMERA_POLICIES = (OMNIVLA_POLICY, "vlm")

PLANNED_COLOR = (245, 158, 66)  # orange, planned/global path
TRAIL_COLOR = (80, 210, 170)  # teal, driven trajectory
GOAL_COLOR = (230, 60, 60, 75)  # translucent red beacon, goal marker
SUCCESS_STATUS = "SUCCESS"
COLLISION_STATUS = "COLLISION"
# pixi forwards a literal "--" separator into the script args.
PIXI_ARG_SEPARATOR = "--"
# Floors the --speed realtime factor, since --speed 0 would otherwise divide by zero.
MIN_REALTIME_FACTOR = 1e-3


class RouteStyle(NamedTuple):
    """How one route is drawn."""

    height: float
    radius: float
    color: tuple[int, int, int]


PLANNED_ROUTE = RouteStyle(0.06, 0.055, PLANNED_COLOR)
TRAIL_ROUTE = RouteStyle(0.10, 0.05, TRAIL_COLOR)


class RouteNodes(NamedTuple):
    """The scene nodes of the routes in the last frame, to take out before the next."""

    planned: Any = None
    trail: Any = None


class DriveParts(NamedTuple):
    """What drives the robot; fixed for the whole run."""

    env: Any
    policy: Any
    bridge: Any
    nav2: subprocess.Popen | None
    policy_name: str


class DemoShot(NamedTuple):
    """How frames are drawn and where they land; fixed for the whole run."""

    renderer: Renderer
    camera: CameraModel
    camera_pose: np.ndarray
    frame_dir: Path
    label: str
    instruction: str


class CaptureSchedule(NamedTuple):
    """Which steps become frames, how long the drive may last and how fast it ticks."""

    stride: int
    max_steps: int
    control_dt: float


class CaptureState(NamedTuple):
    """What one step hands the next; each stage returns a new value."""

    obs: dict
    info: dict
    trail: tuple[np.ndarray, ...]
    steps: int = 0
    frames: int = 0
    routes: RouteNodes = RouteNodes()


# -- geometry helpers ----------------------------------------------------------


def look_at_gl(eye: np.ndarray, target: np.ndarray, up=(0.0, 0.0, 1.0)) -> np.ndarray:
    """World-frame OpenGL camera pose (camera looks down its -Z at `target`)."""
    eye = np.asarray(eye, dtype=np.float64)
    target = np.asarray(target, dtype=np.float64)
    z = eye - target
    z /= np.linalg.norm(z)
    x = np.cross(np.asarray(up, dtype=np.float64), z)
    x = x / np.linalg.norm(x) if np.linalg.norm(x) > 1e-9 else np.array([1.0, 0.0, 0.0])
    y = np.cross(z, x)
    m = np.eye(4)
    m[:3, 0], m[:3, 1], m[:3, 2], m[:3, 3] = x, y, z, eye
    return m


def overview_camera(bounds, cam: CameraModel, elev_deg: float, azim_deg: float) -> np.ndarray:
    """Oblique bird's-eye pose framing the whole world (bounds + margin)."""
    xmin, ymin, xmax, ymax = bounds
    cx, cy = (xmin + xmax) / 2, (ymin + ymax) / 2
    ext = max(xmax - xmin, ymax - ymin)
    dist = ext / (2.0 * np.tan(cam.yfov / 2.0)) * 1.18 + ext * 0.08
    el, az = np.radians(elev_deg), np.radians(azim_deg)
    eye = np.array(
        [
            cx + dist * np.cos(el) * np.sin(az),
            cy - dist * np.cos(el) * np.cos(az),
            dist * np.sin(el),
        ]
    )
    return look_at_gl(eye, np.array([cx, cy, 0.0]))


def polyline_mesh(points, z: float, radius: float, color) -> trimesh.Trimesh | None:
    """A tube (cylinders + joint spheres) following a world-frame polyline."""
    pts = np.asarray(points, dtype=np.float64)
    if pts.ndim != 2 or len(pts) < 2:
        return None
    xy = pts[:, :2]
    kept = [xy[0]]
    for p in xy[1:]:
        if np.linalg.norm(p - kept[-1]) >= 0.15:
            kept.append(p)
    if np.linalg.norm(xy[-1] - kept[-1]) > 1e-6:
        kept.append(xy[-1])
    if len(kept) < 2:
        return None
    parts = []
    for a, b in itertools.pairwise(kept):
        p0, p1 = [*a, z], [*b, z]
        if np.linalg.norm(np.asarray(p1) - np.asarray(p0)) < 1e-6:
            continue
        parts.append(trimesh.creation.cylinder(radius=radius, segment=(p0, p1)))
    for p in kept:
        sph = trimesh.creation.uv_sphere(radius=radius, count=(8, 8))
        sph.apply_translation([p[0], p[1], z])
        parts.append(sph)
    if not parts:
        return None
    mesh = trimesh.util.concatenate(parts)
    mesh.visual.face_colors = np.tile(np.array([*color, 255], dtype=np.uint8), (len(mesh.faces), 1))
    return mesh


def goal_marker(goal, radius: float) -> pyrender.Mesh:
    """A translucent beacon (robot shows through) over an opaque floor ring."""
    gx, gy = float(goal.pose[0]), float(goal.pose[1])
    beam = trimesh.creation.cylinder(radius=radius * 0.9, height=1.4)
    beam.apply_translation([gx, gy, 0.7])
    beam.visual.face_colors = np.tile(np.array(GOAL_COLOR, dtype=np.uint8), (len(beam.faces), 1))
    ring = trimesh.creation.annulus(r_min=radius * 0.72, r_max=radius, height=0.05)
    ring.apply_translation([gx, gy, 0.03])
    ring.visual.face_colors = np.tile(np.array([235, 70, 70, 255], np.uint8), (len(ring.faces), 1))
    mesh = pyrender.Mesh.from_trimesh(trimesh.util.concatenate([beam, ring]), smooth=False)
    mesh.primitives[0].material.alphaMode = "BLEND"
    return mesh


# -- caption -------------------------------------------------------------------


def _font(size: int) -> ImageFont.FreeTypeFont:
    try:
        import matplotlib

        path = Path(matplotlib.get_data_path()) / "fonts" / "ttf" / "DejaVuSans.ttf"
        return ImageFont.truetype(str(path), size)
    except Exception:
        return ImageFont.load_default()


def add_caption(rgb: np.ndarray, title: str, subtitle: str, status: str, ok: bool) -> np.ndarray:
    img = Image.fromarray(rgb).convert("RGB")
    w, h = img.size
    bar = int(h * 0.135)
    draw = ImageDraw.Draw(img, "RGBA")
    draw.rectangle([0, h - bar, w, h], fill=(14, 16, 21, 205))
    big, small = _font(int(bar * 0.33)), _font(int(bar * 0.27))
    draw.text((18, h - bar + int(bar * 0.12)), title, font=big, fill=(238, 240, 243))
    draw.text((18, h - bar + int(bar * 0.56)), subtitle, font=small, fill=(165, 172, 182))
    if status:
        color = (90, 210, 140) if ok else (240, 170, 90)
        sw = draw.textlength(status, font=small)
        draw.text((w - sw - 18, h - bar + int(bar * 0.56)), status, font=small, fill=color)
    return np.asarray(img)


# -- ffmpeg encode -------------------------------------------------------------


def _run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def encode(frame_dir: Path, out_stem: Path, fps: int, gif_width: int) -> None:
    mp4, gif, pal = f"{out_stem}.mp4", f"{out_stem}.gif", str(frame_dir / "palette.png")
    _run(
        ["ffmpeg", "-y", "-framerate", str(fps), "-i", str(frame_dir / "f%05d.png"),
         "-c:v", "libx264", "-pix_fmt", "yuv420p",
         "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2", "-movflags", "+faststart", mp4]
    )  # fmt: skip
    scale = f"fps={fps},scale={gif_width}:-1:flags=lanczos"
    _run(["ffmpeg", "-y", "-i", mp4, "-vf", f"{scale},palettegen", pal])
    _run(["ffmpeg", "-y", "-i", mp4, "-i", pal, "-lavfi",
          f"{scale}[x];[x][1:v]paletteuse", gif])  # fmt: skip
    print(f"  wrote {mp4} ({os.path.getsize(mp4) // 1024} KB) and "
          f"{gif} ({os.path.getsize(gif) // 1024} KB)")  # fmt: skip


# -- nav2 stack ----------------------------------------------------------------


def launch_nav2(map_dir: Path, bringup_s: float) -> subprocess.Popen:
    log = (map_dir / "nav2.log").open("w")
    proc = subprocess.Popen(
        ["ros2", "launch", str(NAV2_LAUNCH), f"map_yaml:={map_dir / 'map.yaml'}"],
        stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
    )  # fmt: skip
    print(f"  launched Nav2 stack (pid {proc.pid}); waiting {bringup_s:.0f}s for bringup")
    time.sleep(bringup_s)
    return proc


# -- main ----------------------------------------------------------------------


def reached_goal(success: bool, hold_reason: str | None) -> bool:
    """Whether the run got there; a VLM's `arrived` and its request cap only stop it."""
    return success or hold_reason == StopReason.GOAL_REACHED


def stopped_text(distance_to_goal: float) -> str:
    return f"stopped at {distance_to_goal:.2f} m"


def outcome_status(info: dict, hold_reason: str | None) -> str:
    """The banner for this step's outcome, empty while the run is still going."""
    if reached_goal(bool(info["success"]), hold_reason):
        return SUCCESS_STATUS
    if info["collision"]:
        return COLLISION_STATUS
    if hold_reason is None:
        return ""
    return stopped_text(info["distance_to_goal"])


def add_output_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--policy", default="astar", choices=runners.POLICIES)
    parser.add_argument("--recipe", default="supermarket")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", type=Path, default=REPO_ROOT / "docs" / "img")
    parser.add_argument("--stem", default=None, help="output basename (default demo_<policy>)")
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=720)


def add_clip_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--fov", type=float, default=50.0)
    parser.add_argument("--quality", default="high", choices=QUALITY_LEVELS)
    parser.add_argument("--elev", type=float, default=52.0, help="camera elevation angle [deg]")
    parser.add_argument("--azim", type=float, default=32.0, help="camera azimuth [deg]")
    parser.add_argument("--fps", type=int, default=12)
    parser.add_argument("--gif-width", type=int, default=720)
    parser.add_argument("--stride", type=int, default=2, help="capture every Nth sim step")
    parser.add_argument("--max-steps", type=int, default=800)
    parser.add_argument("--tail", type=int, default=8, help="extra frames held on the last pose")


def add_policy_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--speed", type=float, default=1.0, help="realtime factor (nav2 needs ~1)")
    parser.add_argument("--goal-modality", default="pose")
    parser.add_argument("--replan-every", type=int, default=2)
    parser.add_argument("--checkpoint", default=None)
    parser.add_argument("--bringup", type=float, default=10.0, help="nav2 lifecycle wait [s]")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    add_output_arguments(parser)
    add_clip_arguments(parser)
    add_policy_arguments(parser)
    add_vlm_arguments(parser)
    args = parser.parse_args([arg for arg in argv if arg != PIXI_ARG_SEPARATOR])
    args.vlm_options = vlm_options(parser, args)
    return args


def start_nav2_stack(env, bringup_s: float) -> tuple[Any, subprocess.Popen]:
    os.environ.setdefault("ROS_DOMAIN_ID", "42")
    map_dir = REPO_ROOT / "out" / "ros_demo"
    bridge = runners.setup_ros_bridge(env, str(map_dir))
    return bridge, launch_nav2(map_dir, bringup_s)


def assemble_drive(args: argparse.Namespace) -> tuple[DriveParts, CaptureState]:
    need_bridge = args.policy in NAV2_POLICIES
    camera = args.policy in CAMERA_POLICIES and args.vlm_options.replay is None
    env = runners.make_env(args.recipe, camera=camera, policy=args.policy)
    obs, info = env.reset(seed=args.seed)
    bridge, nav2 = start_nav2_stack(env, args.bringup) if need_bridge else (None, None)
    options = runners.PolicyOptions(
        checkpoint=args.checkpoint,
        goal_modality=args.goal_modality,
        replan_every=args.replan_every,
        vlm_options=args.vlm_options,
    )
    policy = runners.make_policy(args.policy, env=env, bridge=bridge, options=options)
    policy.reset(obs, info)
    return DriveParts(env, policy, bridge, nav2, args.policy), CaptureState(
        obs, info, (env.true_pose[:2].copy(),)
    )


def capture_schedule(
    stride: int, max_steps: int, speed: float, control_dt: float
) -> CaptureSchedule:
    return CaptureSchedule(stride, max_steps, control_dt / max(speed, MIN_REALTIME_FACTOR))


def prepare_frame_dir(policy_name: str) -> Path:
    frame_dir = REPO_ROOT / "out" / "_demo_frames" / policy_name
    frame_dir.mkdir(parents=True, exist_ok=True)
    for old in frame_dir.glob("*.png"):
        old.unlink()
    return frame_dir


def demo_label(policy_name: str, goal_modality: str) -> str:
    if policy_name == OMNIVLA_POLICY:
        return f"omnivla ({goal_modality} goal)"
    return policy_name


def compose_shot(args: argparse.Namespace, env, instruction: str) -> DemoShot:
    world = env.get_world()
    config = RenderConfig(width=args.width, height=args.height, quality=args.quality)
    renderer = Renderer(world, config)
    # The clip is shot from a bird's-eye view, which an indoor ceiling would fill.
    renderer.set_ceiling_visible(False)
    # Sticky for the whole run: this viewpoint never goes through `camera_obs`,
    # which is the only other thing that touches the flag.
    renderer.set_robot_visible(True)
    camera = CameraModel(width=args.width, height=args.height, fov_x_deg=args.fov)
    camera_pose = overview_camera(world.bounds, camera, args.elev, args.azim)
    renderer.scene.add(goal_marker(env.goal, env.goal.radius), name="goal")
    frame_dir = prepare_frame_dir(args.policy)
    label = demo_label(args.policy, args.goal_modality)
    return DemoShot(renderer, camera, camera_pose, frame_dir, label, instruction)


def planned_route(drive: DriveParts) -> np.ndarray | None:
    if drive.policy.planned_path is not None:
        return drive.policy.planned_path
    return drive.env.active_path


def add_route(scene: pyrender.Scene, points: np.ndarray | None, style: RouteStyle):
    """The route's scene node, or None when there is nothing long enough to draw."""
    if points is None:
        return None
    tube = polyline_mesh(points, style.height, style.radius, style.color)
    if tube is None:
        return None
    return scene.add(pyrender.Mesh.from_trimesh(tube, smooth=False))


def redraw_routes(scene: pyrender.Scene, drive: DriveParts, state: CaptureState) -> RouteNodes:
    for node in state.routes:
        if node is not None:
            scene.remove_node(node)
    planned = add_route(scene, planned_route(drive), PLANNED_ROUTE)
    trail = add_route(scene, np.asarray(state.trail), TRAIL_ROUTE)
    return RouteNodes(planned, trail)


def frame_path(frame_dir: Path, index: int) -> Path:
    return frame_dir / f"f{index:05d}.png"


def capture_frame(
    shot: DemoShot, drive: DriveParts, state: CaptureState, status: str
) -> CaptureState:
    """Draw and save one frame; returns the state holding the new route nodes."""
    shot.renderer.set_robot_pose(drive.env.true_pose)
    routes = redraw_routes(shot.renderer.scene, drive, state)
    rgb = shot.renderer.render(shot.camera_pose, shot.camera)
    distance = state.info["distance_to_goal"]
    subtitle = f"{shot.label}   ·   step {state.steps}   ·   {distance:.2f} m to goal"
    captioned = add_caption(rgb, shot.instruction, subtitle, status, status == SUCCESS_STATUS)
    Image.fromarray(captioned).save(frame_path(shot.frame_dir, state.frames))
    return state._replace(routes=routes, frames=state.frames + 1)


def advance_one_step(drive: DriveParts, state: CaptureState) -> CaptureState:
    if drive.bridge is not None:
        drive.bridge.spin_some(0.0)
    action = drive.policy(state.obs, state.info)
    if drive.policy.failure is not None:
        sys.exit(f"{drive.policy_name} failed: {drive.policy.failure}")
    stepper = drive.bridge.step if drive.bridge is not None else drive.env.step
    obs, _, _term, _trunc, info = stepper(action)
    trail = (*state.trail, drive.env.true_pose[:2].copy())
    return state._replace(obs=obs, info=info, trail=trail, steps=state.steps + 1)


def record_drive(
    shot: DemoShot, drive: DriveParts, start: CaptureState, schedule: CaptureSchedule
) -> CaptureState:
    state = capture_frame(shot, drive, start, "")
    while state.steps < schedule.max_steps:
        state = advance_one_step(drive, state)
        hold_reason = drive.policy.hold_reason
        finished = reached_goal(bool(state.info["success"]), hold_reason) or hold_reason is not None
        if state.steps % schedule.stride == 0 or finished:
            state = capture_frame(shot, drive, state, outcome_status(state.info, hold_reason))
        if finished:
            break
        if drive.bridge is not None:
            time.sleep(schedule.control_dt)
    return state


def release_capture(drive: DriveParts, renderer: Renderer) -> None:
    drive.policy.cancel()
    if drive.nav2 is not None:
        os.killpg(os.getpgid(drive.nav2.pid), signal.SIGKILL)
    renderer.close()


def hold_final_frame(frame_dir: Path, frames: int, tail: int) -> int:
    """Repeat the final frame so the loop reads clearly; returns the new frame count."""
    last_frame = Image.open(frame_path(frame_dir, frames - 1))
    for index in range(frames, frames + tail):
        last_frame.save(frame_path(frame_dir, index))
    return frames + tail


def prepare_clip_stem(out_dir: Path, stem: str | None, policy_name: str) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir / (stem or f"demo_{policy_name.replace('-', '_')}")


def report_outcome(frames: int, final: CaptureState, hold_reason: str | None) -> None:
    info = final.info
    reached = reached_goal(bool(info["success"]), hold_reason)
    outcome = SUCCESS_STATUS if reached else stopped_text(info["distance_to_goal"])
    print(f"  {frames} frames, {final.steps} steps, {outcome}")


def main() -> None:
    args = parse_args(sys.argv[1:])
    try:
        drive, start = assemble_drive(args)
    except VLMConfigError as error:
        sys.exit(str(error))
    shot = compose_shot(args, drive.env, start.info.get("instruction", "") or "")
    schedule = capture_schedule(
        args.stride, args.max_steps, args.speed, drive.env.sim_config.control_dt
    )
    print(f"capturing {args.policy} on {args.recipe} seed {args.seed} ...")
    try:
        final = record_drive(shot, drive, start, schedule)
    finally:
        release_capture(drive, shot.renderer)
    frames = hold_final_frame(shot.frame_dir, final.frames, args.tail)
    clip_stem = prepare_clip_stem(args.out, args.stem, args.policy)
    report_outcome(frames, final, drive.policy.hold_reason)
    encode(shot.frame_dir, clip_stem, args.fps, args.gif_width)


if __name__ == "__main__":
    main()
