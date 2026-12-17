# Env API reference

`WaymarkEnv` is the Gymnasium environment used to reset an episode, read
observations and apply actions. Start with the task index below; the detailed
reference follows the runnable examples.

## Find an API by task

| Task | API entry point | Example or details |
|---|---|---|
| Generate or reload a world | `generate_world`, `save_world`, `load_world`; pass `world=` to `WaymarkEnv` | [Fixed-world example](#generate-or-load-a-fixed-world); [editable world documents](world-document.md#world-document) |
| Start or repeat an episode | `env.reset(seed=...)` → `(obs, info)` | [Minimal loop](#minimal-episode-loop); [reset and constructor](#environment-reference) |
| Advance the simulation | `env.step(action)` → `(obs, reward, terminated, truncated, info)` | [Minimal loop](#minimal-episode-loop); [action formats and units](#actions) |
| Select policy observations | `ObsConfig` passed as `obs_config=` | [Minimal loop](#minimal-episode-loop); [observation schema](#observation-schema); [configuration](configuration.md#observations) |
| Read a camera image | `env.camera_frame(...)`; camera keys selected by `ObsConfig` | [Camera example](#read-a-camera-frame); [rendering](rendering.md) |
| Release rendering resources | `env.close()` in `finally` | [Minimal loop](#minimal-episode-loop) |
| Connect a policy | `policy.reset(obs, info)`, then `policy(obs, info)` produces the next action | [Policy contract](policies.md#policies) |

Use the documented imports and methods on this page as application entry points.
The [Architecture](architecture.md) and [recipe-development guide](development/adding-a-recipe.md)
explain internal generation, geometry and rendering modules; an importable internal
helper or an underscore-prefixed env attribute is not an additional application API.
`info` includes privileged diagnostics such as ground-truth pose and the reset-time
navigation graph. Pass a policy only the inputs permitted by your experiment;
selecting `obs` keys does not remove privileged data from `info`.

## Minimal episode loop

Run this self-contained example with Python in the pixi `default` environment.
It needs no camera or GL context. It selects LiDAR and the English instruction,
sends a zero-velocity action, and stops after three steps at the configured limit.
Replace the action with your policy's output when integrating a policy, and stop
on either `terminated` or `truncated` before starting another episode.

```python
from waymark_sim.config import ObsConfig, SimConfig
from waymark_sim.env import WaymarkEnv

env = WaymarkEnv(
    recipe="supermarket",
    sim_config=SimConfig(max_episode_steps=3),
    obs_config=ObsConfig(pose=False, goal_local=False, instruction=True),
    lang="en",
)
try:
    obs, info = env.reset(seed=0)
    assert set(obs) == {"lidar", "instruction"}
    print(obs["instruction"])
    terminated = truncated = False
    while not (terminated or truncated):
        obs, reward, terminated, truncated, info = env.step([0.0, 0.0])
    assert truncated
finally:
    env.close()
```

`reset(seed=0)` fixes generation and restarts the episode for the same code and
configuration; see [reproduction conditions](concepts.md#seeds-and-repeatable-comparisons).
`reward` is 1 on success and 0 otherwise. The zero action demonstrates the API,
not a navigation policy. `finally` also closes rendering resources when a later
version of the example enables cameras or raises an exception.

## Generate or load a fixed world

Recipe configuration `lang` selects the primary instruction language (`en` or
`ja` for the shipped templates). An unsupported value raises `GenerationError`.

`generate_world` returns a `World`. The serialization helpers save and load its
full YAML snapshot; this example uses a temporary file and removes it afterward.
Passing that world to `WaymarkEnv(world=...)` fixes the layout, so changing the
reset seed does not generate another layout.

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from waymark_sim.core.serialization import load_world, save_world
from waymark_sim.env import WaymarkEnv
from waymark_sim.gen.generate import generate_world

world = generate_world("supermarket", seed=0)
with TemporaryDirectory() as directory:
    path = Path(directory) / "world.yaml"
    save_world(world, path)
    restored_world = load_world(path)
    env = WaymarkEnv(world=restored_world)
    try:
        obs, info = env.reset(seed=0)
        assert info["world_id"] == world.world_id
    finally:
        env.close()
```

For an existing full snapshot, call `load_world(Path("path/to/world.yaml"))` and
pass the returned world in the same way. A [world document](world-document.md#world-document)
is a different, editable format: load it through `generate_from_document` as shown
there, rather than through `load_world`.

## Read a camera frame

This example requires the `default` environment and working [OpenGL](getting-started.md#quirks).
It renders a `(height, width, 3)` RGB `uint8` array on demand without adding a
camera key to every observation. To receive `obs["front_rgb"]` on reset and each
step instead, enable `ObsConfig(front_rgb=True, ...)` and pass a `RenderConfig`.
The remaining observation flags keep their own configured values.

<!-- not executed: requires a working OpenGL context; run separately from camera-free examples -->
<!-- pytest.mark.skip -->
```python
from waymark_sim.config import ObsConfig
from waymark_sim.env import WaymarkEnv
from waymark_sim.render.config import RenderConfig

env = WaymarkEnv(
    obs_config=ObsConfig(pose=False, goal_local=False),
    render_config=RenderConfig(width=160, height=120, quality="fast"),
)
try:
    obs, info = env.reset(seed=0)
    frame = env.camera_frame("front_rgb", supersample=1, shadows=False)
    assert frame.shape == (120, 160, 3)
    assert frame.dtype.name == "uint8"
    assert "front_rgb" not in obs
finally:
    env.close()
```

## Environment reference

### Constructor

<!-- not executed: constructor overview; defaults are instantiated internally -->
<!-- pytest.mark.skip -->
```python
WaymarkEnv(
    recipe="supermarket", config=None, world=None,
    sim_config=None, obs_config=None, lidar_config=None,
    render_config=None,            # RenderConfig() enables camera keys
    floor_map_resolution=0.05, lang=None,
    world_cache_size=16,            # per-instance cache of world_id -> derived data
)
```

Pass `config=…` to override recipe defaults, `world=…` for a fixed
custom world, or nothing for seed-driven generation. `sim_config=None` and
`obs_config=None` instantiate `SimConfig()` and `ObsConfig()` internally. Requesting any camera key without a
`render_config` raises immediately.

Repeated `reset(seed=…)` calls reuse two caches: `generate_world` caches layouts
by recipe, seed and config, and each env caches derived collision, grid, graph
and floor-map data by `world_id`. Generated worlds are returned as independent
deep copies; mesh selection still reads the live manifest on every call.
Custom worlds passed through `world=` or `options={"world": …}` are always
rebuilt, since edits may retain the original `world_id`.
If the env was created for seed-driven generation, the next reset without a
world override restores seed-driven generation, even when it repeats the seed
used before the override.

Neither cache helps when seeds are never revisited. Size `world_cache_size`
to the seed pool (`0` disables the per-env cache); derived grids and images
cost a few MB per cached world.

### Methods & properties

| member | description |
|---|---|
| `reset(*, seed, options)` | Seed drives generation; a seeded reset restarts the identical episode. `options={"world": …}` swaps in a custom world. |
| `step(action)` | Returns the gym 5-tuple. `terminated` = within `goal.radius`; `truncated` = `max_episode_steps`. |
| `close()` | Releases rendering resources; use `finally` so it also runs on exceptions. |
| `apply_command(cmd)` | Interactive commands (below) — how the viewer / ROS goals mutate the episode. |
| `get_nav_graph()` | The live episode's `networkx` nav graph, also available as `info["nav_graph"]` after reset. World initialization copies the graph and its edge polylines so edits to either leave the cached graph intact. |
| `camera_frame(key, *, supersample, shadows)` | On-demand camera render, outside the observation dict — for viewers attached to image-blind policies, so a step never pays for a frame nobody consumes. `supersample=1, shadows=False` renders a cheap preview; `None` follows the quality preset. Requires `render_config`. |
| `get_world()` / `get_occupancy_grid()` | The current `World` / its `OccupancyGrid`. |
| `true_pose` · `goal` · `robot_radius` · `active_path` | Ground-truth pose, current `GoalSpec`, robot radius, the path the built-in pursuit is tracking (for viz). |

### Interactive commands — `apply_command(cmd)`

| `cmd["type"]` | payload | effect |
|---|---|---|
| `set_goal` | `pose: [x, y, yaw?]` | New `GoalSpec` (radius 0.5). yaw optional. |
| `teleport` | `pose: [x, y, yaw]` | Move the robot. |
| `set_instruction` | `text: str` | Override the generated instruction for the rest of the episode; empty restores the original. |

## Configuration dataclasses

The [Configuration reference](configuration.md) lists the types, defaults, units
and conditions for `SimConfig`, `ObsConfig`, `LidarConfig` and `RenderConfig`,
with [Python override examples](configuration.md#python-overrides).
See [observation selection](configuration.md#observations) before enabling camera
keys or choosing a policy's permitted inputs.

## Observation schema

Fixed names &amp; formats; select the subset with `ObsConfig`. Camera keys need a
`RenderConfig`. Floor maps are generated when a layout is initialized. Each
observation gets its own copies of the enabled RGB and semantic map arrays, so
in-place edits leave the cached maps intact.

| key | shape / type | meaning |
|---|---|---|
| `lidar` | `(N,) f32` | ranges [m] |
| `pose` | `(3,) f32` | world `x, y, yaw` |
| `goal_local` | `(3,) f32` | robot frame `x_forward, y_left, Δyaw` — the **pose** goal modality |
| `front_rgb` | `(H,W,3) u8` | first-person camera (wide/fisheye configurable) |
| `goal_rgb` | `(H,W,3) u8` | image rendered at the goal — the **image** goal modality |
| `third_rgb` / `topdown_rgb` | `(H,W,3) u8` | third-person / top-down cameras — the only two views that **contain the robot**; the ego cameras sit inside its shell, so `front_rgb` / `goal_rgb` hide it (see [Photorealism](rendering.md#photorealism)) |
| `floor_map_rgb` | `(Hm,Wm,3) u8` | human-facing floor map |
| `floor_map_semantic` | `(C,Hm,Wm) u8` | per-category semantic raster |
| `instruction` | `str` | language goal (the **language** modality) |
| `collision` | `{0,1}` | did a collision occur this step |

## Actions

<!-- not executed: action fragments require v, omega, wp and numpy -->
<!-- pytest.mark.skip -->
```python
# cmd_vel mode (default) — clamped to max_lin_vel / max_ang_vel
action = np.array([v, omega], dtype=np.float32)

# waypoints mode — relative path tracked by the built-in pure pursuit
action = {"mode": "waypoints",
          "waypoints": wp}          # (K, 3) robot frame [x_forward, y_left, yaw]
```

Waypoint mode is what separates *policy quality* from *tracking quality* — OmniVLA
emits chunked waypoints that the env's pursuit follows.

## Info dict

**Every step** carries: `world_id`, `episode_id`,
`instruction`, `instruction_overridden` (bool), `collision` (bool), `collision_count`,
`true_pose`, `success`, `distance_to_goal`,
`shortest_path_length` (the SPL reference). **Reset additionally** carries the
static per-episode data: `instruction_texts` (en/ja), `floor_map_meta`
(`origin`, `resolution`, `height_px` — world↔pixel), the
`nav_graph` (networkx) and `nav_graph_json`.

`instruction_overridden` is true while a manual instruction is active, even if
its text matches the generated instruction. After a `set_instruction` command,
`env.instruction_info()` reads the current text and flag before the next step.

## Customizing worlds

1. **Override recipe config:** `WaymarkEnv(recipe="mall", config={...})`.
2. **Edit the World in Python:** generate, then add/remove entities before use.
3. **YAML round-trip:** serialize with `core.serialization`, hand-edit, load,
   and pass via `world=…` — round-trip is exact (a tested invariant).
4. **World document:** write or export a catalog-relative, seed-free YAML layout and load it
   through the `generate_world` gate with `generate_from_document` — see
   [World document format](world-document.md#world-document) for the format and how it
   differs from the full dump in 3.

### Editing a world document in the browser {#world-editor}

A YAML world document ([format](world-document.md#world-document), exported with
`pixi run world-document`) can be edited in a viser editor instead of by hand:

```bash
pixi run world-document -- --recipe restaurant --seed 0
pixi run world-editor -- out/world_document/world_document.yaml
```

[![Real restaurant world editor: 1 save and history, 2 add or move spawn, 3 entity selection, 4 position and rotation, 5 layout preview](img/editor-guide.svg)](img/editor-guide.svg)

Restaurant document exported at seed 0; software WebGL. Boxes approximate
footprints; no entity is selected in this capture. Select the image to inspect the controls at full size.

| Number | Operation |
|---|---|
| 1 · Document | **save**, **undo**, **redo**, and **grid snap**. Check the instruction/errors above before saving. |
| 2 · Place on the floor | Select a category, then add at the next floor click; use **spawn** to move the start. |
| 3 · Selected entity | Select a box or use **entity**; then edit its fields. |
| 4 · Transform | Enter position or **rotate 90°**. Size, height and attributes continue below. |
| 5 · Layout | Inspect the top-down layout; outlined regions are read-only. |

Open <http://localhost:8080>. The top-down view draws each entity as a box in its catalog
colour (a bounding-box approximation for polygon footprints); regions are outlines and are not editable. Click a box or select it in the **entity**
dropdown, then move it by dragging the xy gizmo or typing a position, rotate it 90°, change its
size and height, edit its `id` and en/ja names, landmark bit, category colour, or flags, and
duplicate or delete it. Resizing a polygon scales its local vertices about the existing origin;
changing only height preserves its footprint. There is no vertex-editing UI. The gizmo stays a fixed on-screen size, and drops snap to **grid snap**.

**Add** places a new entity of the chosen category at the next floor click, sized like the first
entity of that category in the document (a polygon contributes its local width/depth extents); **spawn** moves the spawn at the next floor click.
**Undo** and **redo** walk a stack of document snapshots.

Edits appear immediately; background validation uses the same `generate_world`
gate as recipes and shows only the latest result. Check the status for errors
and the generated instruction. A landmark turns red when its goal is pruned as
unreachable. Rejected layouts are reported without repeating `MAX_ATTEMPTS`
identical attempts.

**Save** writes back to the file that was opened and refuses a document the gate rejects, so a
saved file always loads and generates. Fields set back to their catalog defaults are omitted,
keeping an unchanged exported document byte-identical; hand-written files are rewritten in the
exporter's layout.

!!! warning
    The editor listens on `127.0.0.1`. Anyone who can reach the port can edit and overwrite the
    document, so `--host 0.0.0.0` is for a trusted network only; over SSH, forward the port instead.
