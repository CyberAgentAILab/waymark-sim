# Recipe examples

Choose among the five bundled recipes using matched floor maps, robot views and
real generated instructions. Each pair below uses the recipe's default configuration
and the **seed listed in each section**. The front camera is at the initial robot pose; it does not necessarily
show the destination. The floor map includes layout and goal information, so it is
not equivalent to the robot's image observation. See [Concepts](concepts.md).

## Reproduce an example

The `default` environment needs working OpenGL for the front image; generating only
a floor map does not. No optional GLB assets or photo textures were downloaded for
these examples: their visual geometry and textures use the procedural fallbacks.
The images use `fast` quality, a 480 × 360 pinhole front camera, 100° horizontal
field of view and the other `RenderConfig` defaults. Floor maps use 0.05 m/pixel,
English labels and spawn/goal markers.

```bash
pixi run recipe-examples -- --recipe supermarket --seed 0 --quality fast --out out/recipe-examples
```

Replace `supermarket` and `0` with the recipe and seed listed below. The command writes
`<out>/<recipe>/floor.png`, `front.png` and `example.json`; the JSON records the
instruction, seed, world ID and render settings. The displayed instructions are
quoted from those records, not newly written examples. Use `pixi run gen-world`
from the [Quick start](quick-start.md#2-generate-one-world) if you also need
a serialized world, occupancy map and navigation graph.

### WSLg reproduction

These images were generated on WSL2 with WSLg, an NVIDIA RTX 4060 Laptop GPU and
Mesa 25.2.8 through D3D12, using the existing pyglet backend. On this machine EGL
could not open the render device. X11 rendering worked with the environment below;
use it only when the WSLg display and X11 locale data are available.

```bash
pixi shell
unset WAYLAND_DISPLAY
export XDG_SESSION_TYPE=x11
export WAYMARK_GL=pyglet
export XLOCALEDIR=/usr/share/X11/locale
python scripts/recipe_examples.py --recipe supermarket --seed 0 --quality fast --out out/recipe-examples
exit
```

Set these variables inside `pixi shell`: `clean-env` tasks discard inherited
variables. This is a verified WSLg path, not a guarantee for headless Linux or other
WSL installations. Hardware EGL, OSMesa and macOS were not verified for this gallery.

The examples were generated from the simulator code at `e9a353b` with the repository's
locked dependencies. To reproduce a particular result, also fix the code, configuration,
dependencies, assets and rendering environment; seed alone does not ensure matching
pixels across versions. See [Rendering](rendering.md) for the quality presets.

## Supermarket

Parallel shelves and named product areas: use this for aisle navigation and object-relative instructions.

- Recipe: `supermarket`; seed: `0`; world: `supermarket-000000-45cb22b9`.
- Instruction: “Please go to the frozen food shelf next to the produce shelf.”

<div class="demo-grid">
  <figure>
    <img src="img/recipes/supermarket/floor.png" alt="Seed 0 supermarket floor map with spawn and goal markers">
    <figcaption>Floor map at seed 0.</figcaption>
  </figure>
  <figure>
    <img src="img/recipes/supermarket/front.png" alt="Seed 0 supermarket front-camera view from the initial robot pose">
    <figcaption>Front camera at the initial pose, fast quality.</figcaption>
  </figure>
</div>

## Mall

A shopping corridor with store entrances: use this for destinations identified by shop names.

- Recipe: `mall`; seed: `0`; world: `mall-000000-1cf0f877`.
- Instruction: “Head to the clothing store.”

<div class="demo-grid">
  <figure>
    <img src="img/recipes/mall/floor.png" alt="Seed 0 mall floor map with spawn and goal markers">
    <figcaption>Floor map at seed 0.</figcaption>
  </figure>
  <figure>
    <img src="img/recipes/mall/front.png" alt="Seed 0 mall front-camera view from the initial robot pose">
    <figcaption>Front camera at the initial pose, fast quality.</figcaption>
  </figure>
</div>

## Plaza

An outdoor square with buildings and street furniture: use this for open-space navigation and building destinations.

- Recipe: `plaza`; seed: `0`; world: `plaza-000000-d2138cd1`.
- Instruction: “Please go to the police station.”

<div class="demo-grid">
  <figure>
    <img src="img/recipes/plaza/floor.png" alt="Seed 0 plaza floor map with spawn and goal markers">
    <figcaption>Floor map at seed 0.</figcaption>
  </figure>
  <figure>
    <img src="img/recipes/plaza/front.png" alt="Seed 0 plaza front-camera view from the initial robot pose">
    <figcaption>Front camera at the initial pose, fast quality.</figcaption>
  </figure>
</div>

## Hospital

Department rooms around corridors: use this for room and department destinations.

- Recipe: `hospital`; seed: `1`; world: `hospital-000001-eaccf5e0`.
- Instruction: “Go to the green vending machine.”

<div class="demo-grid">
  <figure>
    <img src="img/recipes/hospital/floor.png" alt="Seed 1 hospital floor map with spawn and goal markers">
    <figcaption>Floor map at seed 1.</figcaption>
  </figure>
  <figure>
    <img src="img/recipes/hospital/front.png" alt="Seed 1 hospital front-camera view from the initial robot pose">
    <figcaption>Front camera at the initial pose, fast quality.</figcaption>
  </figure>
</div>

## Restaurant

Tables and chairs around an open kitchen: use this for routes through a dining layout and counter destinations.

- Recipe: `restaurant`; seed: `1`; world: `restaurant-000001-02c8957a`.
- Instruction: “Go to the aisle-side table for four near the dining tables.”

<div class="demo-grid">
  <figure>
    <img src="img/recipes/restaurant/floor.png" alt="Seed 1 restaurant floor map with spawn and goal markers">
    <figcaption>Floor map at seed 1.</figcaption>
  </figure>
  <figure>
    <img src="img/recipes/restaurant/front.png" alt="Seed 1 restaurant front-camera view from the initial robot pose">
    <figcaption>Front camera at the initial pose, fast quality.</figcaption>
  </figure>
</div>
