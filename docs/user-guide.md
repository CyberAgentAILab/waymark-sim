# User guide

Choose an experiment below, then follow the linked reference for the full contract.
Start with the [Quick start](quick-start.md) and install the default pixi environment.
Run shell commands from the repository root; save each Python example to a file
and run it with `pixi run python path/to/example.py`.

| I want to… | Start here |
|---|---|
| Use the robot's camera image | [Image observations](#image-observations) |
| Keep the instruction's destination fixed | [Pin a destination](#pin-a-destination) |
| Compare episodes across seeds | [Compare seeds](#compare-seeds) |
| Edit one fixed layout | [Edit a layout](#edit-a-layout) |
| Drive the environment with my own policy | [Connect a policy](#connect-a-policy) |

## Image observations

**Requires:** a working GL backend, even without a viewer. Select camera keys with
`ObsConfig` and pass a `RenderConfig` for the camera geometry. This example uses
only the front image and language instruction; it excludes ground-truth pose,
relative goal and maps from the observation dictionary.

<!-- not executed: requires a working GL backend; verified separately -->
<!-- pytest.mark.skip -->
```python
from waymark_sim.config import ObsConfig
from waymark_sim.env import WaymarkEnv
from waymark_sim.render.config import RenderConfig

observations = ObsConfig(
    lidar=False, pose=False, goal_local=False,
    front_rgb=True, instruction=True,
)
env = WaymarkEnv(
    recipe="supermarket",
    obs_config=observations,
    render_config=RenderConfig(width=160, height=120, quality="fast"),
)
try:
    observation, info = env.reset(seed=0)
    assert set(observation) == {"front_rgb", "instruction"}
    assert observation["front_rgb"].shape == (120, 160, 3)
    assert observation["front_rgb"].dtype.name == "uint8"
    observation, reward, terminated, truncated, info = env.step([0.0, 0.0])
finally:
    env.close()
```

Expect a `120 × 160` RGB array of unsigned bytes and an instruction string.
The zero action advances one control period without requesting motion; it does
not navigate to the goal. `info` still contains privileged diagnostics, so pass
only the inputs allowed by your experiment to a learned policy.

See [platform requirements](getting-started.md#quirks) for backend setup.
On the verified WSLg setup, run the script inside the configured
[pixi shell](recipes.md#wslg-reproduction) using `python path/to/example.py`:
clean-env tasks discard inherited variables.
The [observation schema](env-api.md#observation-schema) lists other camera keys;
[rendering settings](configuration.md#rendering) cover resolution and quality.

## Pin a destination

**Requires:** the default environment; no GL or downloaded assets.
`instruction_target` names a landmark entity in a recipe or world document.
The restaurant's `kitchen_prep_1` is the plating counter. Pinning it keeps that
entity as the instruction target while the seed can still change the layout and wording.

```python
from waymark_sim.config import ObsConfig
from waymark_sim.env import WaymarkEnv

env = WaymarkEnv(
    recipe="restaurant",
    config={"instruction_target": "kitchen_prep_1"},
    obs_config=ObsConfig(pose=False, goal_local=False, instruction=True),
)
try:
    for seed in (0, 1):
        observation, info = env.reset(seed=seed)
        assert env.goal.entity_id == "kitchen_prep_1"
        print(seed, observation["instruction"])
finally:
    env.close()
```

Both episodes target the plating counter; the printed instructions may differ.
The `env.goal` assertion is a diagnostic, not a policy input. An absent,
unreachable or ambiguously described target fails generation instead of falling
back to another landmark. See [world document keys](world-document.md#top-level-keys).

To change an already-running episode, use
[`apply_command`](env-api.md#interactive-commands-apply_commandcmd) with `set_goal`.
It changes the numeric goal but does not rewrite the language instruction;
use `set_instruction` separately when the task requires it. A subsequent reset
restores the world's generated goal and instruction.

## Compare seeds

**Requires:** the default environment. This camera-free A* evaluation needs
no GL or optional policy environment.

```bash
pixi run oracle-eval -- --recipes supermarket --seeds 3 --out out/user-guide/eval --save-all
```

This runs seeds **0, 1 and 2**, writes aggregate metrics to
`out/user-guide/eval/report.json`, and saves one trajectory PNG per seed under
`out/user-guide/eval/supermarket/`. The console identifies each seed with success,
step count, SPL and collisions. Compare the per-seed runs as well as the aggregate;
`--seeds 3` is a count, not seed number 3.

This is a **privileged A* oracle** using ground-truth pose, goal and occupancy.
It is a smoke check, not evidence for image/language policy performance.
Fix the code revision, recipe config, policy settings, seed list and asset inputs
when comparing runs; seed alone does not promise reproduction across versions.
See [metrics and the recorded run](results.md) and
[repeatable comparisons](concepts.md#seeds-and-repeatable-comparisons).

## Edit a layout

**Requires:** the default environment and a browser for the editor; the floor-map
preview and editor do not require the camera renderer.
Export the restaurant layout, then open that file in the existing editor:

```bash
pixi run world-document -- --recipe restaurant --seed 0
pixi run world-editor -- out/world_document/world_document.yaml
```

Open <http://127.0.0.1:8080>, move a fixture, and save after validation succeeds.
Stop the editor with Ctrl+C, then validate the saved file:

```bash
pixi run world-document -- --document out/world_document/world_document.yaml --json
```

Expect `ok: true` and `stage: "ok"`; the JSON also identifies the preview file.
A rejected edit reports errors and must be corrected before use.
Load the validated file with `generate_from_document`, then pass the fixed world
rather than a recipe to `WaymarkEnv`:

<!-- not executed: requires the world document saved by the preceding shell commands; verified separately -->
<!-- pytest.mark.skip -->
```python
from pathlib import Path

from waymark_sim.env import WaymarkEnv
from waymark_sim.gen.world_document import document_from_yaml, generate_from_document

document = document_from_yaml(Path("out/world_document/world_document.yaml").read_text())
world = generate_from_document(document, seed=0)
env = WaymarkEnv(world=world)
try:
    observation, info = env.reset(seed=0)
    assert env.get_world() is world
finally:
    env.close()
```

The reset uses the loaded layout. The generation seed above selects derived
instruction details; it is not stored inside the YAML file. This is a
catalog-relative world document, not a full `World` snapshot.
See the [editor controls](env-api.md#world-editor) and [format and limits](world-document.md).

## Connect a policy

**Requires:** the default environment; this minimal integration example uses
LiDAR and instruction only and needs no GL. A policy implements `reset` and
`__call__`, returning a velocity action or waypoints. This stationary policy is
an executable wiring check; replace its action computation with your own algorithm.

```python
from waymark_sim.config import ObsConfig, SimConfig
from waymark_sim.env import WaymarkEnv


class StationaryPolicy:
    def reset(self, observation, info) -> None:
        return None

    def __call__(self, observation, info) -> list[float]:
        return [0.0, 0.0]


env = WaymarkEnv(
    obs_config=ObsConfig(pose=False, goal_local=False, instruction=True),
    sim_config=SimConfig(max_episode_steps=3),
)
try:
    observation, info = env.reset(seed=0)
    policy = StationaryPolicy()
    policy.reset(observation, {})
    terminated = truncated = False
    while not (terminated or truncated):
        action = policy(observation, {})
        observation, reward, terminated, truncated, info = env.step(action)
    assert truncated
finally:
    env.close()
```

The loop ends by truncation after three steps without navigation. Empty dictionaries
are deliberately passed to the policy: the environment's `info` includes true pose,
reference path length and reset-time navigation data even when those observations
are disabled. Choose permitted observations explicitly and keep diagnostic `info`
out of an image/language policy's inputs unless your experiment allows it.

For velocity units and waypoint actions see [Actions](env-api.md#actions).
For the policy contract, optional resource hooks and built-in integrations see
[Policies](policies.md). Check both `terminated` and `truncated`, and always close
the environment when finished.
