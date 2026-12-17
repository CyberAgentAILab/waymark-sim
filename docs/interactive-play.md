# Interactive play

Set goals interactively and watch any policy drive. `scripts/run_sim.py` is the
composition root; the viser browser viewer is on by default (port 8080).

For the relationship between CLI flags, Python settings and world layout, see the
[Configuration reference](configuration.md#cli-overrides).

For GIF/MP4 clips, numeric trajectories and reproducibility information, see
[Recording and sharing](recording.md).

## The viser viewer

[![Real supermarket viewer: 1 Episode, 2 Control, 3 Language, 4 Camera, 5 front-camera PiP, 6 robot and floor](img/viewer-guide.svg)](img/viewer-guide.svg)

Supermarket, seed 0, A* viewer; captured with software WebGL. The front-camera
PiP is a separate offscreen render. Select the image to inspect the controls at full size.

| Number | Start here |
|---|---|
| 1 · Episode | Change the seed, then **reset**. |
| 2 · Control | Choose `idle`, the current policy (`astar`, `omnivla`, `nav2-closed`…), or `teleop` for the v/ω sliders. **stop** returns to idle; **show lidar** toggles the red points. |
| 3 · Language | Enter text and select **send instruction** to override the instruction for language-conditioned policies. |
| 4 · Camera | Toggle **follow robot**, or adjust the chase view. |
| 5 · front camera | Read the robot's view without changing the main camera. |
| 6 · Scene | Click a free floor point to set a goal; red points show LiDAR. |

The scene includes ground, world prisms + GLB assets + render-time architecture, robot, a red
goal cylinder, an orange planned path, and a red LiDAR point cloud — lit by the same
[rig](rendering.md#photorealism) as the offscreen renderer (an HDRI environment map, matching
directional and point lights with cascaded shadows, and outdoor fog).

The default third-person camera follows behind the robot. Disable
`follow robot` for a free map view, or adjust its back distance, height, and
look-at height, and azimuth with the sliders. Mouse orbit/zoom changes are captured into
these settings, so the adjusted relative view continues following the robot.

The status line shows mode · distance-to-goal ·
effective loop rate [Hz] (a 25-step rolling mean that reads the nominal 5&nbsp;Hz when
healthy and dips only when a phase saturates the control period) · SUCCESS / COLLISION.
For policies without a `front_rgb` observation (astar / vlm / nav2-*), the front-camera PiP frame is rendered
on demand at `--pip-hz` (default 2&nbsp;Hz), only while a browser is attached,
and as a preview (no supersampling, no shadows) so it fits inside the 0.2&nbsp;s control
period; OmniVLA's PiP simply mirrors the `front_rgb` observation it already
pays for.

## Setting a goal

**Click the floor** — the click ray is cast to `z = 0`, the goal is placed
there facing the approach heading, and the policy activates and replans. Goals can also
arrive from **RViz's "2D Goal Pose"** (published on `/goal_pose`) when a Nav2
policy is running; the two viewers stay in sync because both share `env.goal`.

## Run scenarios

### A* oracle (default env)

```bash
pixi run sim                # open http://localhost:8080, click the floor
```

### OmniVLA (omnivla env — needs the checkpoint)

```bash
pixi run -e omnivla sim-omnivla                          # goal modality: pose
pixi run -e omnivla sim-omnivla --goal-modality language+pose
```

### VLM navigation (vlm env — needs an endpoint)

```bash
pixi run -e vlm sim-vlm -- --vlm-backend openai --vlm-map summary-image
```

Set up the endpoint first. The viewer starts in `idle` by default. To drive with a custom
instruction, enter it under **Language**, select **send instruction**, then set **Control → mode**
to `vlm`. Floor clicks are ignored. See [VLM navigation](policies.md#vlm-navigation).

### Nav2 in the browser (full env, two terminals)

```bash
pixi run -e full nav2                       # terminal 1: Nav2 stack
pixi run -e full sim-nav2                    # terminal 2: bridge + viser (closed loop)
pixi run -e full sim -- --policy nav2-plan   # lighter: global plan only, tracked in-sim
```

### Nav2 in RViz (ros env, three terminals)

```bash
pixi run -e ros bridge --interactive        # keeps the episode alive between goals
pixi run -e ros nav2
pixi run -e ros rviz                         # use the "2D Goal Pose" tool
```

RViz can also attach to a running `sim-nav2` session (same
`ROS_DOMAIN_ID=42`) to watch the same sim in both viewers at once.

## `run_sim.py` arguments

Under `pixi run sim`, pass script flags after a `--` separator, e.g.
`pixi run sim -- --recipe mall --seed 3 --autopilot`.

| flag | default | meaning |
|---|---|---|
| `--recipe` | `supermarket` | also `mall`, `plaza`, `hospital`, `restaurant` |
| `--seed` | `0` | world/episode seed |
| `--policy` | `astar` | `astar` \| `omnivla` \| `vlm` \| `nav2-plan` \| `nav2-closed` |
| `--port` | `8080` | viser port |
| `--headless` | `off` | disable the viewer (for `--record` / batch) |
| `--goal-modality` | `pose` | OmniVLA goal conditioning |
| `--checkpoint` | `None` | OmniVLA checkpoint dir override |
| `--replan-every` | `2` | OmniVLA forward-pass period |
| `--vlm-backend` | `qwen` | VLM endpoint: `qwen` \| `openai` |
| `--vlm-map` | `summary-image` | map shown to the VLM: `none` \| `raw-yaml` \| `summary-image` |
| `--vlm-thinking` | `off` | VLM reasoning: `off` \| `on` |
| `--no-camera` | `off` | disable camera rendering |
| `--quality` | `high` | `fast` drops shadows / supersampling / architecture (see [Photorealism](rendering.md#photorealism)) |
| `--export-map` | `out/ros_demo` | map dir exported for Nav2 |
| `--speed` | `1.0` | realtime factor |
| `--record` | `None` | save poses/actions to an `.npz` |
| `--timing` | `off` | print per-phase loop timings (policy · step · viz · pip · sleep) every 25 steps |
| `--pip-hz` | `2.0` | viewer front-camera refresh when the policy takes no camera obs (0 disables) |
| `--max-steps` | `0` | step limit (0 disables the limit). In headless VLM runs, [a normal hold](policies.md#vlm-navigation) also ends the run. |
| `--autopilot` | `off` | start with the policy active |

## The ROS bridge

`SimBridge` publishes `/clock /odom /tf /scan /map` (ground-truth TF,
no SLAM/amcl) and subscribes `/cmd_vel` and `/goal_pose`. It is created
in-process for the Nav2 policies. The Nav2 stack
(`scripts/ros/nav2_min.launch.py`) is `map_server` +
`planner_server` + `controller_server` + `lifecycle_manager`
— no amcl, no bt_navigator.
