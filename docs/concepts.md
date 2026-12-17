# Concepts

Read this page to understand what you generate, what changes during a run and
what a policy can observe. Then follow the [Quick start](quick-start.md) to run
an example, or the [Env API](env-api.md) for arguments and data formats.

## From recipe to episode

| Concept | What it represents |
|---|---|
| **Recipe** | Python code that describes a family of environments, such as a supermarket or restaurant. Configuration controls its dimensions and other choices; a seed selects an instance. |
| **World** | One generated instance: bounds, entities, navigable regions, a starting pose, candidate goals and the selected language instruction. An entity is a placed object with a footprint, height, category and attributes. |
| **Episode** | One navigation run in a world, from the starting pose toward the selected goal. The robot pose, step count and collision count change as the run advances. |

The environment object, `WaymarkEnv`, owns the world and runs the episode.
`reset(seed=…)` initializes the episode; for a recipe-backed environment, it
generates or reuses the world for that seed. You can also supply a fixed world.
`step(action)` advances the robot and returns observations, reward, termination
flags and diagnostic information. Reaching the goal sets `terminated`; reaching
the episode step limit sets `truncated`. Release rendering resources with
`close()` when finished. See the [environment lifecycle](env-api.md#methods-properties).

## The control loop

An **observation** is the selected sensor, map or task data returned by the
environment. A **policy** uses that data to choose an **action**, the command
that moves the robot. The policy interface receives both observations (`obs`)
and diagnostic information (`info`); decide explicitly which inputs your
experiment permits.

```mermaid
flowchart TD
  recipe["Recipe + configuration + seed"] --> world["World"]
  world --> episode["Episode in WaymarkEnv"]
  episode --> observation["Observation + info"]
  observation --> policy["Policy"]
  policy --> action["Action"]
  action -- "step" --> episode
```

`ObsConfig` selects observation keys; it does not change their formats. For
example, `lidar` contains ranges and `front_rgb` contains a robot-view image.
Camera observations require a renderer and working offscreen GL. Generation,
LiDAR and map-based evaluation can run without rendering.

**Available data is not necessarily a robot measurement.** The default `pose`
is ground truth, `goal_local` is the true goal relative to the robot, and floor
maps come from the generated world. Disabling those observation keys does not
remove privileged data from `info` or environment accessors: `info` includes
`true_pose` and distance/path diagnostics, and reset also supplies a navigation
graph. The A* oracle uses ground-truth pose, goal and occupancy grid. Its
success does not establish image perception or language understanding.

Choose the permitted observations and auxiliary inputs before comparing
policies. The [observation schema](env-api.md#observation-schema),
[info dictionary](env-api.md#info-dict) and [policy contract](policies.md)
describe the exact interfaces; [Evaluation results](results.md) explains the
recorded oracle evaluation and its limits.

## Coordinates, units and actions

| Quantity | Convention |
|---|---|
| Position and size | Metres. World/map coordinates are fixed; robot-local coordinates use x forward and y left, with z up. |
| Pose | `[x, y, yaw]`; yaw is in radians, positive counter-clockwise about z. |
| Velocity action | `[v, omega]`: forward speed in m/s and yaw rate in rad/s. The environment clamps them to the configured limits. |
| Waypoint action | Robot-relative `[x_forward, y_left, yaw]` points; the built-in controller tracks the path. |
| Time | Seconds. The default physics substep is `0.05 s`; four substeps make one `step`, or `0.2 s` of simulated time. |

See [Actions](env-api.md#actions) for payloads and
[configuration dataclasses](env-api.md#configuration-dataclasses) for limits
and timing. Policy inference time does not change the configured simulation
time advanced by a step.

## Footprints and rendered appearance

The simulator is **2.5D**: entities have 2D polygon footprints plus height and
semantic attributes. Collision, LiDAR, navigation maps and camera geometry are
derived for their respective purposes, using entity flags and any geometry
overrides. They need not contain the same visible detail. For example, a
camera-only sign or decorative mesh does not become a collision obstacle.

The rendered 3D scene adds appearance to this spatial model. A floor map helps
inspect layout and connectivity; it cannot prove what the robot camera can see.
Use the intended views and sensors to check visual cues and occlusion. See
[Architecture](architecture.md#one-geometry-many-derivations) for the derivations
and [Rendering](rendering.md) for camera and quality settings.

## Intent, editable layouts and snapshots

These artifacts serve different purposes even when all are written as YAML:

| Artifact | Use it for | How it becomes a world |
|---|---|---|
| **Design spec** (`specs/<name>.yaml`) | Record intended layout, navigation task, fixed conditions and allowed variation across configurations and seeds. | The [world interview](world-interview.md) uses it to write a Python recipe. The spec is not a runtime world format or a compiled input. |
| **World document** | Hand-edit one fixed, catalog-relative layout. The document itself holds no seed. | The [document loader](world-document.md#document-or-full-dump) validates the layout through the generation gate and derives goals and an instruction. Loading still takes a seed for that generation. |
| **Full world dump** (`core.serialization`) | Save and reload the complete generated `World`, including its selected instruction and goals. | `world_from_yaml` restores the saved world exactly, without generation checks. |

The world-interview skill is included in the repository for Claude Code. Its
output recipe must be generated and registered before recipe-based commands can
use it; a local interview example is not automatically a shipped recipe. See
[Outputs and verification](world-interview.md#outputs-and-verification) and
[world documents](world-document.md) for the detailed workflows.

## Seeds and repeatable comparisons

With the same recipe, configuration, seed and code, generation is deterministic.
A seeded reset restarts the same episode; changing a seed may change the
starting pose, goal, objects or appearance according to that recipe. It does not
promise that every structural feature changes.

**A seed alone does not guarantee reproducibility across versions.** Record the
code revision, `pixi.lock`, recipe, configuration, seeds and policy settings.
For camera comparisons, also record asset manifests/downloads, render settings
and the GL/hardware environment. A full dump preserves a world snapshot, not
the behavior of future simulator versions or the complete rendering setup.
See the [Quick start's comparison checklist](quick-start.md#4-evaluate-three-episodes)
and [recorded reproduction conditions](results.md#reproduce-the-run).
