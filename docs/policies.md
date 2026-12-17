# Policies

For an executable connection example with explicitly limited policy inputs, see
[Connect a policy](user-guide.md#connect-a-policy).

All policies share a structural contract. `run_sim.py` uses the optional hooks
for path display, cleanup, goal handling and hold status.

```text
class Policy(Protocol):
    def reset(self, obs, info) -> None: ...
    def __call__(self, obs, info):        # -> (v, omega) or {"mode": "waypoints", ...}

class BasePolicy:                          # optional viz / lifecycle hooks
    planned_path -> np.ndarray | None      # path to draw; None => use env.active_path
    cancel()                               # release external resources (Nav2 goals)
    ignores_env_goal -> bool               # let the policy handle goal input and stopping
    hold_reason -> str | None              # reason to display while holding
    failure -> str | None                  # failure that ends an unattended run
```

For the environment side of this contract, see the [Env API task index](env-api.md#find-an-api-by-task)
and its [minimal reset/step loop](env-api.md#minimal-episode-loop). Choose permitted
observations explicitly; the `info` argument also contains privileged diagnostics.

## The runners factory

`runners.py` is the single place env / policy / bridge get wired, kept torch- and
ROS-free at import time (heavy imports are deferred to call time).

| symbol | role |
|---|---|
| `POLICIES` | `("astar", "omnivla", "vlm", "nav2-plan", "nav2-closed")` |
| `make_env(recipe, *, camera, policy, max_lin_vel, lang, quality)` | builds the env. `camera=True` attaches a `RenderConfig` and enables the instruction observation. OmniVLA gets `front_rgb/goal_rgb` observations each step, and VLM renders its own front frame when it asks the model. The viewer can request frames via `env.camera_frame`. The default `max_lin_vel` is 0.5 for OmniVLA and 1.0 for other policies. `quality` defaults to `"high"`. |
| `setup_ros_bridge(env, export_map)` | exports the occupancy grid for Nav2, inits rclpy, wraps the env in a `SimBridge` (lazy ROS import). |
| `make_policy(name, *, env, bridge, options)` | constructs a policy by name, deferring torch / openai / rclpy imports. `options` is a `PolicyOptions(checkpoint, goal_modality, replan_every, vlm_options)`; each policy reads only its own fields. |

## The five policies

| policy | env | how it drives |
|---|---|---|
| `astar` | default | Privileged pure-Python oracle: A* on the inflated GT grid + line-of-sight smoothing + pure pursuit, with stuck/collision recovery. A dependency-free performance upper bound. Exposes `planned_path`. |
| `nav2-plan` | ros / full | **Phase A**: requests a global path from Nav2's `planner_server` (`ComputePathToPose`), tracked in-sim by pure pursuit. |
| `nav2-closed` | ros / full | **Phase B**: Nav2's `controller_server` (RegulatedPurePursuit, `FollowPath`) publishes `/cmd_vel`, which the bridge feeds back into the sim — the full closed loop. The controller's collision check stops the robot short of a shelf corner its arc would clip; when it aborts, the policy backs off and replans. |
| `omnivla` | omnivla / full | The 7B OpenVLA-OFT model; emits waypoint chunks tracked by the env's pursuit (see below). |
| `vlm` | vlm / full | A vision-language model behind an API names one pose at a time; A\* and pure pursuit drive there (see [VLM navigation](#vlm-navigation)). |

When the robot starts inside the extra A* inflation margin, `astar` and `vlm`
search from the nearest free cell and keep the actual robot position at the
start of the returned path. The VLM feasibility check uses the same search start.

## Demos — each policy driving to its goal {#demos}

To capture another recipe or seed and save output outside the published demos,
see [Recording and sharing](recording.md).

Short headless captures of each policy reaching a goal in the `supermarket`
recipe, with the robot mesh, goal beacon, planned route (orange) and driven trail (teal)
drawn into the 3D scene. Reproduce with `pixi run capture-astar` /
`pixi run -e omnivla capture-omnivla` / `pixi run -e full capture-nav2` /
`pixi run -e vlm capture-vlm`.

<div class="demo-grid" markdown>
<figure class="demo" markdown>
  <video autoplay loop muted playsinline>
    <source src="img/demo_astar.mp4" type="video/mp4">
    <img src="img/demo_astar.gif" alt="A* oracle demo">
  </video>
  <figcaption><b>A* oracle</b> — A* on the inflated grid + pure pursuit. Seed 0.</figcaption>
</figure>
<figure class="demo" markdown>
  <video autoplay loop muted playsinline>
    <source src="img/demo_omnivla.mp4" type="video/mp4">
    <img src="img/demo_omnivla.gif" alt="OmniVLA demo">
  </video>
  <figcaption><b>OmniVLA</b> (pose goal) — 7B model, reactive waypoint chunks. Seed 2.</figcaption>
</figure>
<figure class="demo" markdown>
  <video autoplay loop muted playsinline>
    <source src="img/demo_nav2.mp4" type="video/mp4">
    <img src="img/demo_nav2.gif" alt="Nav2 closed-loop demo">
  </video>
  <figcaption><b>Nav2</b> closed loop — Nav2's controller drives via <code>/cmd_vel</code>. Seed 1.</figcaption>
</figure>
<figure class="demo" markdown>
  <video autoplay loop muted playsinline>
    <source src="img/demo_vlm.mp4" type="video/mp4">
    <img src="img/demo_vlm.gif" alt="VLM navigation demo">
  </video>
  <figcaption><b>VLM</b> — the model names poses, A* and pure pursuit drive there. OpenAI backend. Seed 1.</figcaption>
</figure>
</div>

!!! note
    The captions show the episode's language instruction, but OmniVLA here is
    conditioned on the **pose** goal: its language modality is limited by the sim-to-real
    appearance gap (see [OmniVLA](https://github.com/NHirose/OmniVLA)), while pose
    reaches the goal reliably in this environment. The VLM is not sent the caption's
    sentence either: it gets `Go to {ref}.`, built from the goal landmark
    (see [VLM navigation](#vlm-navigation)). A model's answers can differ between runs,
    so a rerun of the same seed may end elsewhere.

## OmniVLA deep dive

OmniVLA runs as a drop-in policy with the same protocol. It consumes `front_rgb`
(+ `goal_rgb` / `instruction` / `goal_local` depending on the
goal modality) and returns `waypoints` actions.

<!-- not executed: requires a configured camera env, GPU and checkpoint -->
<!-- pytest.mark.skip -->
```python
from waymark_sim.policy import OmniVLAPolicy

policy = OmniVLAPolicy(goal_modality="language", replan_every=4)
obs, info = env.reset(seed=0)
policy.reset(obs, info)
action = policy(obs, info)     # {"mode": "waypoints", "waypoints": (8, 3)}
```

### Loading prismatic without the training stack

The submodule is used unmodified and **never pip-installed**. Importing any
`prismatic.*` module normally runs package `__init__`s that pull
tensorflow / dlimp / wandb / lerobot. `_prismatic_loader.install_prismatic()` puts
the submodule on `sys.path` and pre-registers *path-only stub modules* for
the eight offending packages, so only the inference-path leaf modules
(torch / timm / tokenizers / transformers) actually import.

### Goal modalities

`goal_modality ∈ {language, image, pose, language+pose, image+pose}`, each mapping
to an OmniVLA integer id (`language→7, image→6, pose→4, language+pose→8, image+pose→5`).
Clicked goals update `goal_local`/`goal_rgb` live, so pose/image
modalities follow them; language is set via the instruction.

### Goal-pose encoding

The env's `goal_local = [x_forward, y_left, Δyaw]` is converted to OmniVLA's 4-vector
(matching the model's x-forward / y-left waypoint convention), after clipping the distance to
30&nbsp;m:

```text
# waymark_sim.policy.omnivla_adapters.to_omnivla_goal_pose — s = 0.1 m
[ forward / s,  left / s,  cos(Δyaw),  sin(Δyaw) ]
```

!!! note
    This follows the **shipped code**. An early design-doc snippet wrote the
    first two components as `[left/s, -forward/s, …]` — that is rotated 90° from the
    implementation; the code above is authoritative.

### Waypoint output

The model emits an `(8, 4)` chunk of `[dx, dy, cos, sin]` in 0.1&nbsp;m
units; the adapter scales `xy` by 0.1 and takes `yaw = atan2(sin, cos)`
to produce the env's `waypoints` action. A forward pass runs every
`replan_every` steps; between replans the env's pursuit keeps following the last
chunk. On collision the policy backs up for `recovery_steps` before replanning.

## VLM navigation {#vlm-navigation}

The `vlm` policy asks a vision-language model where to go: it sends the front camera
frame, the goal, the odometry since the start of the episode and its own earlier
answers, and the model answers with one pose in the robot's current body frame. A\* and
pure pursuit then drive to that pose (the same planning and tracking as `astar`), and the
robot turns on the spot to the requested heading. The method is ported from
the internal `mapless-vlm-nav` project, with its prompts unchanged. The port covers
the driving policy. The package is `src/waymark_sim/policy/vlm_nav/`.

Each backend reads its endpoint, key and model only from its own git-ignored env file.
Exported `VLM_*` variables are ignored, so a key cannot reach another backend's endpoint.

```bash
pixi install -e vlm
cp configs/env/openai.env.example configs/env/openai.env   # then fill it in
pixi run -e vlm sim-vlm -- --vlm-backend openai --vlm-map summary-image
```

Requests go to the endpoint you configure and may cost money. Each request prints its
pose, verdict, tokens, latency and rationale.

| option | values | meaning |
|---|---|---|
| `--vlm-backend` | `qwen` (default), `openai` | self-hosted vLLM Chat Completions / OpenAI Responses API, with `configs/env/<backend>.env` |
| `--vlm-map` | `summary-image` (default), `raw-yaml`, `none` | a condensed YAML plus a gridded top-down map / the world file / no map. Maps omit spawn, goals, instruction and route. The `raw-yaml` option also strips the configured goal ID (`config.instruction_target`). Expect much worse results with `none` |
| `--vlm-thinking` | `off` (default), `on` | Qwen's `enable_thinking`; for OpenAI, reasoning effort `low` / `medium` with the summary |
| `--vlm-record` / `--vlm-replay` | JSONL file path | Record live replies or replay them locally. See [Record and replay VLM replies](recording.md#record-and-replay-vlm-replies). |

**What it is told.** The env's instruction is a randomly worded sentence and may qualify
the goal further, so the model gets the goal landmark's bare reference instead, as
`Go to {ref}.` (for example `Go to the frozen food shelf.`). When the goal has no landmark
or the landmark has no unambiguous reference, it gets the env's sentence. An instruction
typed into the **Language** folder is sent as typed, even if it matches the generated
sentence. Send an empty instruction to restore the generated one.

**When it asks.** On the first step, when the robot has reached the last pose and its
heading, after 25 steps without progress, and on the step after every pose of a decision
was refused. A pose the planner refuses goes back to the model with the reason, up to three
times; it is never moved to a nearby free point.

**When it stops.** The robot holds still and no more requests are made once the model
answers `arrived: true`, the generated goal is reached, or the current instruction has spent
40 requests. Each send to the endpoint counts, including retries. Connection errors, timeouts,
rate limits and server errors can be retried up to twice. For a generated instruction, the goal
is reached when `info["success"]` is true or the robot is within 1&nbsp;m of the goal landmark's
footprint with some of it inside the 100° camera view. For manually entered instructions,
normal holds occur on `arrived` or the cap. In the viewer the mode stays `vlm`
while it holds, with the reason under the status line; `SUCCESS` is not shown for this policy.
Resetting the episode or changing the instruction text or source starts a fresh 40-request budget.
In `run_sim.py --headless`, a normal hold ends the run with exit code 0 and saves any
trajectory requested with `--record`.

**When it fails.** If the endpoint fails or the model answers outside the schema, the robot
holds still and the viewer says why under the status line; the full error is in the terminal. Reset
the episode or send a new instruction to try again. Failures are not re-sent unless they are
transient, and a run with no viewer (`--headless`, `capture_demo.py`) exits non-zero instead
of holding.

!!! warning "Limits"
    - Each request blocks the control loop, so the viewer stops updating and taking input
      until the answer arrives. Sim time waits too, so a slow model does not change the
      control period.
    - Clicking the floor does nothing with this policy: its goal is the instruction, so a
      click moves no goal, changes no mode and starts no request. Use the **Language** folder
      to change the goal.
    - The policy plans on the ground-truth occupancy grid, although the model is never told
      its map-frame position.
    - The prompt says "indoors", which does not describe the `plaza` recipe.
    - Results are not directly comparable with `mapless-vlm-nav`'s tables. That evaluation
      runs fixed episodes and does not stop on `arrived`, and `info["success"]` here remains
      the env's 0.5&nbsp;m goal test.
