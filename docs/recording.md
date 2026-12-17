# Recording and sharing

Use a rendered clip to show a run, or a numeric trajectory to inspect motion.
These are separate outputs: `capture-astar` produces GIF/MP4, while `sim --record`
produces an NPZ archive of poses and velocity actions. Neither output is an
evaluation report; use [Evaluation results](results.md) for metrics and conditions.

## Record an A* clip

Install the [default environment](getting-started.md) and have `ffmpeg` on `PATH`.
Clip capture needs working OpenGL even though it does not open the viser viewer.
Optional assets are not required: missing assets use procedural fallbacks, which
can change the appearance compared with a machine that has downloaded them.

Run this small example from the repository root:

```bash
pixi run capture-astar -- --recipe supermarket --seed 0 --quality fast --width 480 --height 270 --gif-width 480 --stride 4 --max-steps 100 --tail 2 --out out/recording --stem supermarket-astar-seed0
```

It writes `out/recording/supermarket-astar-seed0.mp4` (H.264) and
`out/recording/supermarket-astar-seed0.gif`. Open either in a player or browser to
inspect the run. The view is an oblique overview with the robot, goal, planned
route, driven trail and instruction caption; it is **not** the robot's image
observation. The A* oracle also uses privileged ground-truth pose, goal and map.

At revision `0486102ce238583ecf36df121ffe2423fd53ca24`, this example reached the goal after 74 steps and wrote
22 frames, including the final hold, in a 1.83-second clip. The run used WSLg
through the pyglet backend, `fast` quality and no downloaded optional assets.
Other revisions or environments can produce different output. The Nav2 and
OmniVLA capture variants below were not rerun for this guide.

### Change the recipe, seed or output

Replace `--recipe` with a [registered recipe](recipes.md), and set `--seed` to the
episode you want. Use a distinct `--stem` or `--out` for each result: the encoder
overwrites matching GIF/MP4 files. Temporary PNG frames are replaced in
`out/_demo_frames/<policy>/`, so run one capture at a time for each policy.
Omitting `--out` writes into `docs/img/`; keep experiments under `out/` to avoid
replacing the published demos.

| Option | Effect |
|---|---|
| `--quality fast` / `high` | Quality of the exported overview; `high` is the default. This does not set an image-conditioned policy's own camera configuration. |
| `--width`, `--height`, `--fov` | Exported overview size and horizontal field of view in degrees; defaults are 1280, 720 and 50. |
| `--elev`, `--azim` | Overview elevation and azimuth in degrees; defaults are 52 and 32. |
| `--stride` | Capture every Nth simulation step, plus the initial and final pose of a run that succeeds or holds; default 2. |
| `--fps` | Encoded playback frames per second; default 12. Together with stride, this changes playback speed relative to simulated time. |
| `--gif-width` | GIF width in pixels; default 720. The MP4 uses the export size rounded down to even dimensions. |
| `--max-steps`, `--tail` | Stop after at most this many steps (default 800), then hold the last frame for this many extra frames (default 8). Success, or a policy holding on its own, can stop capture earlier. |

Clip duration and wall-clock capture time do not measure policy throughput.
See the [configuration reference](configuration.md) for simulation and observation
settings, and [profiling](development/tasks.md#profiling) for loop timing.

### Select another supported policy

The existing tasks select their policy and required pixi environment:

| Policy | Task | Additional requirements |
|---|---|---|
| `astar` | `pixi run capture-astar` | Default environment, OpenGL and ffmpeg. |
| `omnivla` | `pixi run -e omnivla capture-omnivla` | GPU, checkpoint and the [OmniVLA setup](policies.md#omnivla-deep-dive); check its goal modality. |
| `nav2-closed` | `pixi run -e full capture-nav2` | Full environment and working ROS/Nav2; the task launches its own Nav2 stack. |
| `vlm` | `pixi run -e vlm capture-vlm` | The vlm environment and `configs/env/openai.env` for a live run. The task uses the OpenAI backend and allows 40 sends per instruction. You can also [replay saved replies](#record-and-replay-vlm-replies). Reaching the goal prints `SUCCESS`. A clip ended by `arrived` or the request cap prints `stopped at … m`. |

## Record and replay VLM replies {#record-and-replay-vlm-replies}

Use `--vlm-record FILE` with `sim-vlm` or `capture-vlm` to save the replies from a
live run. Choose a new file in an existing directory. `--vlm-replay FILE` returns
the same replies in order and works without an API key, the SDK, or an endpoint.
Replay in clip capture still needs OpenGL and ffmpeg. For example:

```bash
mkdir -p out/recording
pixi run -e vlm sim-vlm -- --headless --vlm-backend openai --recipe supermarket --seed 1 --max-steps 800 --vlm-record out/recording/vlm-seed1.jsonl
pixi run sim -- --policy vlm --headless --recipe supermarket --seed 1 --max-steps 800 --vlm-replay out/recording/vlm-seed1.jsonl
pixi run -e vlm capture-vlm -- --recipe supermarket --seed 1 --vlm-replay out/recording/vlm-seed1.jsonl --out out/recording
```

Use the same recipe, seed and simulation settings. For viewer runs, repeat the
same instructions and controls at the same simulation steps. The JSONL file
contains one entry per VLM call with the full structured answer, token usage
and send count (including retries), or the VLM error. The control loop still
runs its normal planner and controller during replay. If a call runs past the
end of the file, it goes through the policy's normal VLM failure path.

Append the same recipe, seed and output options after `--`. Use `--help` on the
task to inspect all supported options. The underlying script also accepts
`nav2-plan` through `--policy` in a ROS-capable environment. A new Python policy
needs integration with the [policy contract](policies.md); it cannot be selected
by an arbitrary name at the CLI. A caption containing a language instruction does
not prove that a policy used it: the published OmniVLA demo uses a pose goal.

### WSLg display setup

If EGL cannot open the render device, the existing pyglet backend can use a
working WSLg X11 display. The following was the checked path on this machine;
it requires WSLg and the X11 locale data, and is not a GL-free fallback.

```bash
pixi shell
unset WAYLAND_DISPLAY
export XDG_SESSION_TYPE=x11
export WAYMARK_GL=pyglet
export XLOCALEDIR=/usr/share/X11/locale
python scripts/capture_demo.py --policy astar --recipe supermarket --seed 0 --quality fast --width 480 --height 270 --gif-width 480 --stride 4 --max-steps 100 --tail 2 --out out/recording --stem supermarket-astar-seed0
exit
```

For other systems, see [rendering requirements](getting-started.md#quirks).

## Save a numeric trajectory

For the A* oracle, disabling both the viewer and camera lets this recording run
without OpenGL. Create the parent directory first:

```bash
mkdir -p out/recording
pixi run sim -- --recipe supermarket --seed 0 --policy astar --headless --no-camera --quality fast --max-steps 100 --speed 100 --record out/recording/supermarket-astar-seed0.npz
```

This writes 100 post-step poses and velocity actions. `--max-steps` bounds this
runner; it continues after reaching the goal. `--headless` only disables the
viewer, and `--no-camera` is unsuitable for policies that need images.

The compressed NumPy archive has `poses` (ground-truth x/y/yaw in metres and
radians) and `actions` (v/omega in m/s and rad/s). This A* example has shapes
`(100, 3)` and `(100, 2)`. Waypoint dictionaries are omitted from `actions`, so
other policies need not have one action row per pose. The archive contains no
images, timestamps, rewards, termination flags or configuration; it is not a
self-contained replay format, and there is no trajectory playback CLI.

## Share enough context

Attach the output and exact command, plus:

- Code revision (`git rev-parse HEAD`) and any uncommitted recipe or code changes.
- Recipe, seed, recipe configuration or edited world document, and any changed
  simulation, observation or rendering settings. State when defaults were used.
- Policy, goal modality and, when applicable, checkpoint revision and ROS setup.
- OS, pixi environment, GL backend/driver, export size, quality, stride and fps.
- Optional asset/texture state, logs, success or failure, and what you expected.

Keep the configuration or world artifact alongside the output; an MP4/GIF or
NPZ alone does not preserve it. A fixed seed alone does not guarantee identical
results across revisions, assets or policy execution. For a bug report, include
the smallest command that reproduces it and distinguish a recording failure from
a navigation failure. Existing examples are on the [policy demos page](policies.md#demos).
