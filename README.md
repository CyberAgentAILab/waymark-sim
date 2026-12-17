# waymark-sim

[![CI](https://github.com/CyberAgentAILab/waymark-sim/actions/workflows/ci.yml/badge.svg)](https://github.com/CyberAgentAILab/waymark-sim/actions/workflows/ci.yml) [![Docs](https://img.shields.io/badge/docs-zensical-blue)](docs/index.md) [![License](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)

Lightweight 2.5D simulator for Vision-Language Navigation (VLN) research.

The world's single source of truth is a set of 2D footprints
(polygon + height + semantics). Collision, 2D LiDAR, the occupancy grid
(Nav2), the floor map, and the 3D render are all derived from the same
geometry. With the same code and dependencies, `(recipe, config, seed)`
determines the layout, objects, spawn, goal and language instruction. Matching
rendered observations also requires the same assets, render settings and runtime.

![A* oracle navigation demo](docs/img/demo_astar.gif)

📖 **Full documentation: the Zensical site under [`docs/`](docs/index.md)** (architecture,
env API, policies, interactive play). Preview it locally with `pixi run docs-serve`.

| pixi environment | supported platforms | requirements |
| --- | --- | --- |
| `default` | `linux-64`, `osx-arm64` | Sim core, rendering and browser viewer |
| `ros` | `linux-64` | ROS 2 Jazzy and [Nav2](https://docs.nav2.org/) via [RoboStack](https://robostack.github.io/) |
| `omnivla` | `linux-64` | CUDA 12, ≥20 GB VRAM |
| `vlm` | `linux-64`, `osx-arm64` | A VLM endpoint (self-hosted [vLLM](https://docs.vllm.ai/) or OpenAI) |

For research use, see [Citation](#citation).

## Install

Requires [pixi](https://pixi.sh) 0.85.0 or newer. Pixi installs the simulator and
optional stacks such as ROS 2 Jazzy via RoboStack into project-local environments.

```bash
git clone https://github.com/CyberAgentAILab/waymark-sim.git
cd waymark-sim
pixi install            # sim environment (default): sim core + render + viser
pixi install -e ros     # ROS 2 Jazzy + Nav2 (optional)
pixi install -e omnivla # + PyTorch / OmniVLA (optional, needs a GPU)
pixi install -e vlm     # + openai client / VLM navigation (optional, needs an endpoint)
pixi install -e full    # everything in one env: viser + render + torch + ROS 2
pixi install -e docs    # Zensical only, for building the documentation site (optional)
```

On `linux-64`, 3D rendering uses the host's EGL driver. On Ubuntu or Debian
without a GPU, install Mesa's software EGL driver before running `pixi run sim`
with camera rendering or recording a demo with `pixi run capture-astar`.

```bash
sudo apt install libegl1 libegl-mesa0
```

Never `source /opt/ros/...` together with the ros env; Python sim, test and docs tasks use
`clean-env` to shield against a system ROS in the shell. The `rviz` task
keeps display variables and explicitly resets ROS paths; `docs-only-change`
runs host Bash and Git.

### OmniVLA (optional)

Needs **CUDA 12, ≥20 GB VRAM**, the unmodified OmniVLA submodule and a
~16 GB checkpoint. Follow [OmniVLA setup](docs/getting-started.md#omnivla)
for the pinned download, checkpoint selection and smoke test.

### VLM navigation (optional)

Needs a VLM endpoint: self-hosted vLLM or OpenAI. Each backend reads its endpoint,
key and model from a git-ignored env file, and requests may cost money:

```bash
pixi install -e vlm
cp configs/env/openai.env.example configs/env/openai.env   # then fill it in
```

See [VLM navigation](docs/policies.md#vlm-navigation) for the backends and map conditions.

### Visual assets (optional)

Fetch Poly Haven's CC0 meshes (about 59 MB by default) and ambientCG's CC0
photo textures (about 116 MB). The optional tree scans add about 1.29 GB and
require more than 8 GB of available memory for normalization. See [mesh assets](docs/getting-started.md#mesh-assets-optional).

```bash
pixi run fetch-all        # both; or fetch-assets / fetch-textures separately
pixi run fetch-assets -- --only tree   # optional large scans
```

Without them everything still works — entities fall back to procedural
textures. Collision/LiDAR/nav always use the 2D footprints; assets only change
visuals.

## Quickstart

```python
from waymark_sim.env import WaymarkEnv
from waymark_sim.config import ObsConfig

env = WaymarkEnv(recipe="supermarket")   # or "mall", "plaza", "hospital", "restaurant"
obs, info = env.reset(seed=42)
print(info["instruction"])               # "Go to the red vending machine ..."
obs, reward, terminated, truncated, info = env.step([0.5, 0.1])  # (v, omega)
```

See the [Env API](docs/env-api.md) for observation shapes, velocity and waypoint
actions, reset info and camera configuration. Camera keys require both selection
with `ObsConfig` and a `RenderConfig`.

To try the simulator on a Linux host without OpenGL, run 100 A* control steps
or a small evaluation without a viewer or camera rendering.

```bash
pixi run sim -- --headless --no-camera --autopilot --max-steps 100
pixi run oracle-eval -- --recipes supermarket --seeds 3 --out out/quick-start/eval
```

See the [Quick start guide](docs/quick-start.md) for the walkthrough and evaluation output.

## Demos

Each policy driving to its goal in the `supermarket` recipe — robot (blue), planned
route (orange), driven trail (teal), rendered headless into the 3D scene. Higher-quality
video and details in the [docs](docs/policies.md#demos).

| A* oracle | OmniVLA (pose goal) | Nav2 closed loop | VLM navigation |
| --- | --- | --- | --- |
| ![A* oracle demo](docs/img/demo_astar.gif) | ![OmniVLA demo](docs/img/demo_omnivla.gif) | ![Nav2 closed-loop demo](docs/img/demo_nav2.gif) | ![VLM navigation demo](docs/img/demo_vlm.gif) |

Reproduce: `pixi run capture-astar`, `pixi run -e omnivla capture-omnivla`,
`pixi run -e full capture-nav2`, `pixi run -e vlm capture-vlm`. (OmniVLA's language modality is limited by the
sim-to-real appearance gap, so the pose goal is shown.)

## Interactive play

```bash
pixi run sim                # open http://localhost:8080, click the floor
```

Click the floor to set a goal and start the A* policy. Use **Control** for
`idle` / `astar` / `teleop`, **Episode** to reset the seed, **Language** to
override the instruction, and **Camera** to adjust the chase view.

The viewer is on by default. Pass script flags after `--`, for example
`pixi run sim -- --recipe mall --seed 3`. Use `--headless` to disable the viewer
and `--no-camera` to disable camera rendering.
[Interactive play](docs/interactive-play.md) covers the front-camera PiP,
OmniVLA, VLM navigation, Nav2, RViz and every flag. Once the
[VLM endpoint](#vlm-navigation-optional) is set up, run
`pixi run -e vlm sim-vlm -- --vlm-backend openai`; the floor click does nothing with this
policy, so give it a new instruction under **Language**.

## Tasks

See [Tasks & quality](docs/development/tasks.md) for generation, evaluation,
assets, ROS, tests and profiling commands. Run `pixi run check-hooks` on a host
with working OpenGL. On a host without OpenGL, use `pixi run test-ci` for the
test suite that excludes rendering.

## Layout

The [Architecture module map](docs/architecture.md#module-map) describes the
[`src/waymark_sim/`](src/waymark_sim/) package. [Setup & environments](docs/getting-started.md) covers
dependencies and platform constraints. The core stays ROS-free; ROS tasks use
`ROS_DOMAIN_ID=42` to isolate their DDS traffic.

## Third-party software and assets

[`NOTICE`](NOTICE) lists the bundled third-party code and its license information,
including the forked [pyrender shaders](src/waymark_sim/render/shaders/), conventions
ported from OmniVLA's inference script, the [VLM navigation port](src/waymark_sim/policy/vlm_nav/)
and the [documentation theme override](overrides/partials/source.html).

The following are **downloaded**, not shipped; each is used under its own license:

| what | how it is obtained | license |
| --- | --- | --- |
| [OmniVLA](https://github.com/NHirose/OmniVLA) code | git submodule [`third_party/OmniVLA`](third_party/OmniVLA), used unmodified | MIT |
| [moojink/transformers-openvla-oft](https://github.com/moojink/transformers-openvla-oft) | Git dependency of the `omnivla` env (pinned in [`pixi.toml`](pixi.toml)) | Apache-2.0 |
| OmniVLA checkpoint [`NHirose/omnivla-original`](https://huggingface.co/NHirose/omnivla-original) | `pixi run -e omnivla omnivla-download`, from Hugging Face | MIT (HF tag) — see below |
| 3D models from [Poly Haven](https://polyhaven.com) | `pixi run fetch-assets` (sources in [`src/waymark_sim/assets/meshes/manifest.yaml`](src/waymark_sim/assets/meshes/manifest.yaml)) | CC0 |
| PBR texture sets from [ambientCG](https://ambientcg.com) | `pixi run fetch-textures` (sources in [`src/waymark_sim/assets/textures/manifest.yaml`](src/waymark_sim/assets/textures/manifest.yaml)) | CC0 |

**The OmniVLA checkpoint is built on Llama 2.** Its `config.json` names
`meta-llama/Llama-2-7b-hf` as the language backbone (via OpenVLA), so although the
Hugging Face repo is tagged MIT, the weights are derived from Llama 2. Check that your
use satisfies the [Llama 2 Community License](https://ai.meta.com/llama/license/) and
its Acceptable Use Policy before downloading or redistributing it. If you redistribute
the derived weights, include a copy of the Llama 2 agreement and the required
attribution in a Notice file as specified in section 1(b).

The CC0 assets carry no obligations; Poly Haven and ambientCG are credited here as
their source, and the per-asset authors are recorded in the manifests. The demo
clips under [`docs/img/`](docs/img/) show these assets.

## License

waymark-sim is licensed under the [Apache License 2.0](LICENSE). Code ported from
other projects keeps its original license as well; [`NOTICE`](NOTICE) records the
source and the copyright notice for each.

## Citation

If you use waymark-sim in your research, please cite the following paper:

> Masafumi Endo, Kohei Honda, and Ryo Yonetani.
> **Commonsense-Grounded Path Planning from Abstract Instructions.**
> arXiv preprint arXiv:2609.22813, 2026.
> [Paper](https://arxiv.org/abs/2609.22813)

```bibtex
@misc{endo2026commonsensegrounded,
  title         = {Commonsense-Grounded Path Planning from Abstract Instructions},
  author        = {Masafumi Endo and Kohei Honda and Ryo Yonetani},
  year          = {2026},
  eprint        = {2609.22813},
  archivePrefix = {arXiv},
  primaryClass  = {cs.RO},
  url           = {https://arxiv.org/abs/2609.22813}
}
```

## Contributing

See [`CONTRIBUTING.md`](CONTRIBUTING.md) for setting up the environment, running the
checks, and the branch, commit and pull request flow.

- **Adding a recipe**: the contract, the generation pipeline and a required / optional /
  auto-adapting checklist are in [docs → Adding a recipe](docs/development/adding-a-recipe.md).
