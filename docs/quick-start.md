# Quick start

Generate a supermarket, watch the A* oracle in your browser, then run a small
closed-loop evaluation. Use the default pixi environment throughout; no ROS,
model checkpoint or optional asset download is needed.

## 1. Install and open the repository

Install [pixi](https://pixi.sh/latest/installation/) 0.85.0 or newer and Git first. The default
environment supports **Linux x86_64** and **macOS Apple Silicon**. Windows users
can use Linux through WSL2. The browser example needs working offscreen OpenGL:
Linux uses the host's EGL driver; macOS includes software OSMesa, which can be
slow. See [Rendering & system quirks](getting-started.md#quirks) for driver and
macOS native-GL details. World generation and the evaluation below do not need GL.

On Ubuntu or Debian without a GPU, install Mesa's software EGL driver to enable
3D rendering.

```bash
sudo apt install libegl1 libegl-mesa0
```

```bash
git clone https://github.com/CyberAgentAILab/waymark-sim.git
cd waymark-sim
pixi install --locked
```

Keep this repository root as the working directory for every command below.
Installation creates the local `.pixi/` environment. The shipped procedural
geometry and textures work without `fetch-assets` or `fetch-textures`.
See [Setup & environments](getting-started.md) for optional environments.

## 2. Generate one world

```bash
pixi run gen-world -- --recipe supermarket --seed 0 --out out/quick-start/worlds
```

The command prints the artifact directory and the generated English/Japanese
instruction texts. Under `out/quick-start/worlds/<world_id>/`, open
`floor_map.png` to inspect the layout. The same directory contains the world
YAML/JSON, occupancy map and navigation graph; `<world_id>` is the actual name
printed by the command, not a directory to type literally.

## 3. Watch the robot

```bash
pixi run sim -- --recipe supermarket --seed 0 --policy astar --quality fast --autopilot
```

Leave the command running and open **<http://localhost:8080>** in your browser.
The robot starts driving toward the generated goal. The scene shows the goal,
planned path and robot; a front-camera inset shows its view. `fast` reduces
rendering cost by omitting shadows, supersampling and architecture. It does not
remove the OpenGL requirement.

Click a free floor point to set another goal, or use **Control → stop** to pause
the policy. Stop the terminal process with **Ctrl+C** when finished. See
[Interactive play](interactive-play.md) for viewer controls and other policies.
For a remote host, forward port 8080 and open it on your local browser.

If OpenGL is unavailable, run 100 A* control steps without the viewer or camera
rendering, then continue to the evaluation.

```bash
pixi run sim -- --headless --no-camera --autopilot --max-steps 100
```

## 4. Evaluate three episodes

```bash
pixi run oracle-eval -- --recipes supermarket --seeds 3 --out out/quick-start/eval --save-all
```

This runs seeds **0, 1 and 2**, without the viewer or camera rendering. The command
prints each episode's status, steps, success weighted by path length (SPL) and
collisions, then a summary. Inspect
`out/quick-start/eval/report.json` for `success_rate`, `mean_spl`,
`total_collisions` and `failed_seeds`. With `--save-all`, trajectory PNGs are
saved at `out/quick-start/eval/supermarket/seed0000.png` through `seed0002.png`.
Use a fresh output directory for a new run so older files are not mistaken for
current results.

The A* oracle receives **ground-truth pose, goal and occupancy grid**. This is a
check of map-based planning and closed-loop control, not image perception or
language understanding. A successful three-episode run is a smoke check, not a
benchmark result. See [Evaluation results](results.md) for metric definitions,
a larger recorded run and its exact reproduction conditions.

For repeatable comparisons, record the code revision (`git rev-parse HEAD`),
`pixi.lock`, recipe, configuration and seeds; rendering comparisons also need
the asset manifests/downloads and render setup. A seed alone does not guarantee
identical results across versions.

## Next steps

- [World documents](world-document.md): export and edit a fixed layout, including
  the [browser editor](env-api.md#world-editor).
- [Env API](env-api.md): choose observations and drive the environment from Python.
- [Policies](policies.md): connect a policy, or set up Nav2 and OmniVLA.
- [Setup & environments](getting-started.md): optional assets, environments and
  platform troubleshooting.
