# waymark-sim

A deterministic 2.5D simulator for Vision-Language Navigation (VLN) research.

## Choose a starting point

- **[Run your first simulation](quick-start.md).** Generate a world, watch the
  robot in your browser and run a small A* evaluation in pixi's `default` environment.
- **Create a world.** Use Claude Code to [describe a recipe](world-interview.md#start-an-interview),
  or [edit a fixed layout](world-document.md#usage) in the browser.
  See the [generated environment examples](#generated-environments) below.
- **[Connect your policy](policies.md).** Follow the shared policy contract and
  use the [Env API](env-api.md) to choose observations and send actions.
- **[Evaluate navigation](quick-start.md#4-evaluate-three-episodes).** Run the
  A* oracle smoke check, then see [Evaluation results](results.md) for the metrics,
  recorded results and reproduction conditions.

For project-maintained examples and the research reference, see
[Examples and research](showcase.md).

<figure class="hero-demo" markdown>
  <video autoplay loop muted playsinline controls width="1280" height="720">
    <source src="img/demo_astar.mp4" type="video/mp4">
    <img src="img/demo_astar.gif" alt="A* oracle navigating the supermarket">
  </video>
  <figcaption>The A* oracle navigates a supermarket using the ground-truth map and goal position.
    The video shows the robot (blue), its planned route (orange) and the path it followed (teal).
    <a href="policies.md#demos">See the other policy demos</a></figcaption>
</figure>

**Project authors** — Kohei Honda (Nagoya University and CyberAgent AI Lab),
Masafumi Endo and Yasuhiro Yoshimura (CyberAgent AI Lab).

This work was carried out at CyberAgent AI Lab.

**Paper authors** — Masafumi Endo (CyberAgent Inc.), Kohei Honda (CyberAgent Inc.
and Nagoya University), and Ryo Yonetani (CyberAgent Inc.).
[Commonsense-Grounded Path Planning from Abstract Instructions (arXiv)](https://arxiv.org/abs/2609.22813)

The author lists differ because they credit contributions to the simulator project
and to the path-planning study that used it, respectively.

- **Generate worlds and tasks together.** Use a bundled recipe or write your own
  to generate 2.5D layouts, objects, goals and language instructions for navigation
  experiments.
- **Work from one spatial model.** Collision, LiDAR, maps and rendering derive
  geometry for their respective purposes from the same 2D footprints.
- **Connect policies through a common interface.** Use your own policy or the
  included A* oracle, ROS 2 / Nav2 and OmniVLA integrations in the same control loop.

## Overview

### Abstract

waymark-sim provides a procedural 2.5D environment for evaluating Vision-Language
Navigation (VLN) policies. It ships with five recipes — supermarket, mall, plaza,
hospital and restaurant. You can define new 2.5D environments with your own recipes
and use them to generate navigation episodes with spatial goals and language
instructions. A Gymnasium environment connects observations and actions to a common
policy interface, supporting a ground-truth A* oracle, ROS 2 / Nav2 and OmniVLA.
{ .lead }

### Method

The world model stores **2D footprints** with height and semantics. Collision,
LiDAR, occupancy grids, floor maps and rendering derive their representations from
this model. Geometry is purpose-specific: visibility and collision flags select
entities for each use, and visual-only signage and dressing do not become obstacles.
See [Architecture](architecture.md) for these distinctions.

With the same code and dependencies, the recipe, configuration and seed determine
the layout, objects, spawn, goals and instructions. Comparisons of rendered
observations also require matching assets, render settings and runtime environments.

A synchronous `policy(obs, info) -> action` loop advances the simulation with a
fixed control period, independent of policy computation time. The
[Env API](env-api.md) describes observations, actions and episode termination;
[Policies](policies.md) describes the shared interface and its implementations.

### Result

The privileged A* oracle reached the goal in **100/100 episodes**, using seeds 0–19
for each recipe on 2026-12-09. These are measurements of ground-truth map
planning and closed-loop control, not image or language understanding.

| Recipe | Successes / episodes | Success rate | Mean SPL |
|---|---:|---:|---:|
| Hospital | 20 / 20 | 100% | 1.0000 |
| Mall | 20 / 20 | 100% | 1.0000 |
| Plaza | 20 / 20 | 100% | 0.9960 |
| Restaurant | 20 / 20 | 100% | 1.0000 |
| Supermarket | 20 / 20 | 100% | 1.0000 |

Mean SPL includes every episode, assigning zero to failures; no failures or
collisions were observed in this run. See [Evaluation results](results.md) for
the saved report, exact metric, settings and reproduction command. This small
oracle evaluation does not establish learned-policy performance or real-world
transfer. [Nav2, OmniVLA and VLM demos](policies.md#demos) are separate examples and
are not part of this quantitative evaluation.

### Generated environments

Compare [recipe examples](recipes.md) with matched floor maps, robot views,
generated instructions and reproduction commands.

<figure>
  <img src="img/floormaps.png" alt="Generated floor maps for the supermarket, mall, plaza, hospital and restaurant recipes">
  <figcaption>Floor maps generated deterministically from seeds — supermarket, mall, plaza,
    hospital, restaurant.</figcaption>
</figure>

### Five environments, five policy families

Installation is entirely [pixi](getting-started.md)-managed. The five pixi environments map
cleanly onto the interchangeable policies — every policy satisfies the same
`policy(obs, info) -> action` contract, so they drop into the same loop.

| pixi env | features | policy family | what it adds |
|---|---|---|---|
| `default` | render · viz · dev | **A\* oracle** | sim core + cameras + viser; no torch, no ROS |
| `ros` | ros · dev | **Nav2** (standalone) | ROS 2 Jazzy + Nav2 + RViz for the bridge/nav2/rviz tasks |
| `omnivla` | render · viz · omnivla · dev | **OmniVLA** | PyTorch 2.6 + OpenVLA-OFT transformers fork |
| `vlm` | render · viz · vlm · dev | **VLM navigation** | the `openai` client for a VLM behind an API |
| `full` | render · viz · omnivla · vlm · ros · dev | **everything** | viser + render + torch + ROS 2 in one process (numpy 2.x) |

!!! note
    The **sim core is intentionally torch-, ROS- and GL-free** at import
    time. The default env never pulls PyTorch; `rclpy` loads only for the Nav2
    policies, torch only for OmniVLA. This is what keeps the base install small and fast.

## License

waymark-sim's source code is licensed under Apache License 2.0 (Apache-2.0).
See [LICENSE](https://github.com/CyberAgentAILab/waymark-sim/blob/main/LICENSE)
for the full text and [NOTICE](https://github.com/CyberAgentAILab/waymark-sim/blob/main/NOTICE)
for the licenses and copyright notices of bundled third-party code.

Licenses for downloaded dependencies and assets are listed in
[Third-party software and assets](https://github.com/CyberAgentAILab/waymark-sim#third-party-software-and-assets).
