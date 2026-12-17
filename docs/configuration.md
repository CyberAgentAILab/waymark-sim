# Configuration reference

Choose the setting by what you want to change. A recipe's `config` describes the
world; the configuration dataclasses passed to `WaymarkEnv` describe how to run
and observe it. CLI flags expose a smaller set of choices for each command.

## Where to configure

| Change | Set it here | Details |
|---|---|---|
| Layout, object counts, generation clearance | Recipe `config` dictionary | [Recipe settings](#recipe-settings) |
| Physics timing, velocity limits, episode length | `sim_config=SimConfig(...)` | [Simulation](#simulation) |
| Keys returned in the observation dictionary | `obs_config=ObsConfig(...)` | [Observations](#observations) |
| Scan angles, beam count, range | `lidar_config=LidarConfig(...)` | [LiDAR](#lidar) |
| Camera geometry, resolution, rendering quality | `render_config=RenderConfig(...)` | [Rendering](#rendering) |
| Seed, viewer, policy and run limits | Command-specific flags | [CLI overrides](#cli-overrides) |
| One fixed editable layout | World document YAML | [World document boundary](#world-document-boundary) |

The [Env API constructor](env-api.md#constructor) also accepts
`floor_map_resolution=0.05` (metres per floor-map pixel), `lang=None` (use the
world's language), and `world_cache_size=16` (cached generated worlds; `0` disables
the per-environment cache). `floor_map_resolution` is independent of the recipe's
`map_resolution`, which controls the occupancy/planning grid.

## Python overrides

This example disables floor clutter, uses a 0.1-second control period, selects
only LiDAR and instruction observations, and overrides the LiDAR range. Run it in
the default pixi environment. It needs neither GL nor optional assets.

```python
from waymark_sim.config import LidarConfig, ObsConfig, SimConfig
from waymark_sim.env import WaymarkEnv

simulation = SimConfig(frame_skip=2, max_episode_steps=10)
observations = ObsConfig(pose=False, goal_local=False, instruction=True)
env = WaymarkEnv(
    recipe="supermarket",
    config={"n_clutter": 0},
    sim_config=simulation,
    obs_config=observations,
    lidar_config=LidarConfig(num_beams=180, range_max=8.0),
)
try:
    observation, info = env.reset(seed=0)
    assert set(observation) == {"lidar", "instruction"}
    assert observation["lidar"].shape == (180,)
    assert simulation.control_dt == 0.1
    assert env.get_world().config["n_clutter"] == 0
finally:
    env.close()
```

Pass new dataclass instances when constructing the environment; these dataclasses
are frozen. They are Python arguments, not keys to put inside the recipe's `config`.
Observation selection does not remove privileged data from `info`; see
[observations and privileged information](concepts.md#the-control-loop)
before connecting an image- or language-conditioned policy.

## Recipe settings

`generate_world(recipe, seed, config)` and `WaymarkEnv(recipe=..., config=...)`
merge the supplied dictionary over that recipe's defaults. Unspecified keys keep
their defaults; this is a shallow merge. The seed is a separate argument to
generation or `reset`, not a recipe-config key. Fix the code, config, seed and
asset inputs for [reproduction](concepts.md#seeds-and-repeatable-comparisons).

The table covers common settings and useful entry points. Recipes have additional
layout-specific keys, listed in each module's `DEFAULTS` below.

| Key | Type / unit | Default | Effect and conditions |
|---|---|---|---|
| `width`, `depth` | `float`, m | supermarket `30 × 20`; mall `60 × 40`; plaza `80 × 60`; hospital `40 × 25`; restaurant `26 × 21` | World bounds; changing dimensions must still satisfy the recipe's layout constraints. |
| `robot_radius` | `float`, m | `0.30` for all five recipes | Robot clearance used when generating goals and validating the layout. |
| `map_resolution` | `float`, m/cell | `0.05`; plaza `0.1` | Occupancy grid used for validation, navigation and planning; not floor-map image resolution. |
| `n_clutter` | `int`, count | supermarket `5`; mall `8`; plaza `10`; hospital `6`; restaurant `6` | Requested floor-clutter count; `0` disables it. Placement can admit fewer objects. Clutter is real geometry at every rendering quality. |
| `lang` | `str` | `"en"` | Primary generated instruction language (`"en"` or `"ja"`). `WaymarkEnv(lang=...)` separately selects the episode's displayed language. |
| `lidar_range_max` | `float`, m | plaza `30.0`; absent elsewhere (env fallback `12.0`) | Used only when no explicit `lidar_config` is supplied. |
| `outdoor` | `bool` | plaza `True`; absent elsewhere (lighting fallback `False`) | Selects the outdoor lighting profile; does not make walls passable. |
| `instruction_target` | `str`, entity id | Absent (seed-based selection) | Pins a reachable landmark for instruction generation; no fallback to a different target. See [target selection](world-document.md#top-level-keys). |

For recipe-specific settings, read the defaults together with the builder's
constraints. A dictionary is not a validated configuration schema: arbitrary keys
are not uniformly rejected, and an impossible layout can fail generation.

| Recipe | Examples of additional settings | Defaults and constraints |
|---|---|---|
| supermarket | `n_shelf_rows`, `shelf_depth`, `min_aisle_width`, `n_checkouts` | [supermarket.py](https://github.com/CyberAgentAILab/waymark-sim/blob/main/src/waymark_sim/gen/recipes/supermarket.py) |
| mall | `store_depth`, `n_north_stores`, `n_furniture` | [mall.py](https://github.com/CyberAgentAILab/waymark-sim/blob/main/src/waymark_sim/gen/recipes/mall.py) |
| plaza | `n_trees`, `n_benches` | [plaza.py](https://github.com/CyberAgentAILab/waymark-sim/blob/main/src/waymark_sim/gen/recipes/plaza.py) |
| hospital | `corridor_width`, `n_north_rooms`, `n_sw_rooms`, `n_se_rooms` | [hospital.py](https://github.com/CyberAgentAILab/waymark-sim/blob/main/src/waymark_sim/gen/recipes/hospital.py) |
| restaurant | `n_table_cols`, `boh_depth`, `kitchen_width`, aisle minima | [restaurant.py](https://github.com/CyberAgentAILab/waymark-sim/blob/main/src/waymark_sim/gen/recipes/restaurant.py); `n_table_rows` must match the three-row seat plan. |

## Simulation

Import `SimConfig` from `waymark_sim.config` and pass it as `sim_config`.
Values below are constructor defaults, before a runner applies its own choices.

| Field | Type | Default | Unit / effect |
|---|---|---|---|
| `dt` | `float` | `0.05` | Seconds per physics substep; use a positive value. |
| `frame_skip` | `int` | `4` | Substeps per action; use a positive count. `control_dt = dt * frame_skip`, normally `0.2 s`. |
| `robot_radius` | `float` or `None` | `None` | Collision radius in metres; `None` uses `World.robot_radius`. An override does not regenerate the world's goals. |
| `max_lin_vel` | `float` | `1.0` | Linear action clamp, m/s. |
| `max_ang_vel` | `float` | `2.0` | Angular action clamp, rad/s. |
| `max_episode_steps` | `int` | `1000` | Number of `step` calls before truncation. |

The shared `make_env` runner uses `max_lin_vel=0.5` for OmniVLA and `1.0` for
other policies unless explicitly overridden. Runner defaults need not equal the
bare dataclass defaults. See the [policy setup](policies.md).

## Observations

Import `ObsConfig` from `waymark_sim.config` and pass it as `obs_config`.
Every field is a `bool`; `True` includes that key in the observation dictionary.
Shapes and meanings are defined in the [observation schema](env-api.md#observation-schema).

| Field | Default | Condition |
|---|---|---|
| `lidar` | `True` | Uses `LidarConfig`. |
| `pose` | `True` | Ground-truth world pose. |
| `goal_local` | `True` | Ground-truth goal in the robot frame. |
| `front_rgb` | `False` | Requires a renderer. |
| `goal_rgb` | `False` | Requires a renderer; image at the goal pose. |
| `third_rgb` | `False` | Requires a renderer. |
| `topdown_rgb` | `False` | Requires a renderer. |
| `floor_map_rgb` | `False` | Static floor-map image; no GL renderer needed. |
| `floor_map_semantic` | `False` | Static per-category raster; no GL renderer needed. |
| `instruction` | `False` | Generated instruction. Japanese values are available, but the declared text space accepts printable ASCII only. |
| `collision` | `False` | Collision indicator for the current step. |

Camera keys require `render_config=RenderConfig(...)`; requesting them without
one raises `ValueError`. Rendering requires a working GL backend even in a
headless process. `RenderConfig` alone enables a renderer, not camera observation
keys. The shared runner chooses observation keys for its policy; it does not
simply use the bare defaults above.

## LiDAR

Import `LidarConfig` from `waymark_sim.config` and pass it as `lidar_config`.
An explicit instance takes precedence over the world's `lidar_range_max`.

| Field | Type | Default | Unit / effect |
|---|---|---|---|
| `num_beams` | `int` | `360` | Beam count. Values below 2 raise `ValueError`. |
| `angle_min` | `float` | `-π` | First beam angle, rad. |
| `angle_max` | `float` or `None` | `None` | Last beam angle, rad. `None` computes a full sweep whose last beam is one increment short of `angle_min + 2π`. |
| `range_min` | `float` | `0.05` | Minimum returned range, m. |
| `range_max` | `float` | `12.0` | Maximum returned range, m; also used when there is no hit. Keep it greater than `range_min`. |
| `frame_id` | `str` | `"laser"` | Frame id emitted by `to_laserscan_meta()`. |

`angle_increment = (angle_max - angle_min) / (num_beams - 1)` after resolving
`None`; angles are `angle_min + i * angle_increment` for `0 <= i < num_beams`.
The class does not validate every numeric combination for you.

## Rendering

Import `RenderConfig` from `waymark_sim.render.config` and pass it as
`render_config`. These settings affect rendering, not collision or the serialized
world. The [quality preset table](rendering.md#quality-presets) describes the
rendering layers and cost; the table here lists the configurable fields.

| Field | Type | Default | Unit / effect |
|---|---|---|---|
| `width`, `height` | `int` | `320`, `240` | Output pixels; use positive dimensions. |
| `front_fov_x_deg` | `float` | `100.0` | Front perspective camera's horizontal FOV, degrees. |
| `front_model` | `str` | `"pinhole"` | `"pinhole"` or `"fisheye"`; fisheye uses a post-processed wide perspective image. |
| `camera_height` | `float` | `0.40` | Front camera height, m. |
| `camera_forward` | `float` | `0.10` | Front camera's forward offset, m. |
| `third_back` | `float` | `2.2` | Third-person camera's backward offset, m. |
| `third_up` | `float` | `1.6` | Third-person camera height, m. |
| `third_pitch` | `float` | `0.35` | Downward camera pitch, rad. |
| `topdown_margin` | `float` | `1.0` | Extra top-down extent on each side, m; aspect-ratio fitting can add more space. |
| `quality` | `str` | `"high"` | `"fast"` or `"high"`. |
| `ambient` | `float` or `None` | `None` | Scalar ambient-light override; `None` uses the recipe's lighting rig. |
| `sun_intensity` | `float` or `None` | `None` | Key shadow-casting light intensity override; `None` uses the lighting rig. |

Constructing a config does not open GL, so this small example is also runnable
without a display:

```python
from waymark_sim.render.config import RenderConfig

rendering = RenderConfig(width=160, height=120, quality="fast")
assert rendering.front_camera().width == 160
assert rendering.effective_supersample() == 1
```

Use that instance with `render_config=rendering` and select camera observations
separately. See [platform requirements](getting-started.md#quirks) before rendering.

## CLI overrides

Flags belong to a specific command; there is no generic CLI `--config` flag for
all Python settings. The [interactive-play argument table](interactive-play.md#run_simpy-arguments)
is the reference for `pixi run sim`. Pass arguments after `--`:

```bash
pixi run sim -- --recipe supermarket --seed 0 --policy astar --headless --no-camera --max-steps 3 --speed 100
```

This exits after three loop steps without a viewer or camera rendering.
`--max-steps` limits the CLI loop; it does not set `SimConfig.max_episode_steps`.
`--speed` changes wall-clock pacing, not the simulated control period.
`--headless` disables the browser viewer but does not disable cameras;
`--no-camera` does that. Use `pixi run sim -- --help` or the corresponding command's
help to see its supported flags. `gen-world` exposes recipe, seed, language and
output directory; it does not expose arbitrary recipe-config overrides.

## World document boundary

A world document holds one fixed layout, not a general serialization of
`WaymarkEnv` constructor arguments. Its accepted keys and validation belong to
the [world document format](world-document.md#top-level-keys).

It carries geometry, spawn, `robot_radius`, and optional `map_resolution`,
`lang`, `outdoor`, `lidar_range_max` and `instruction_target`. It does not carry
`SimConfig`, `ObsConfig`, `LidarConfig`, `RenderConfig` or a seed; pass those
runtime choices separately. Recipe parameters such as `n_shelf_rows` cannot be
used to regenerate a document's fixed layout. A full world dump has a different
purpose, described in [document or full dump](world-document.md#document-or-full-dump).
