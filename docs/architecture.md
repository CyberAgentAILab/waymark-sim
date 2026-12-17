# Architecture

For the user-facing relationships between recipes, worlds, episodes and policies,
start with [Concepts](concepts.md). This page explains the implementation's design
decisions and package structure.

## Design principles

The system follows eight decisions made up front. They explain *why* the code is shaped
the way it is.

1. **2.5D — footprints are the single source of truth.** A world is a set of 2D polygons
   (+ height + semantics); 3D is an extrusion for rendering only. Five *use-specific*
   geometries are derived from the same entity and kept distinct: *collision*, *lidar*,
   *visual*, *semantic* (instructions / floor map / landmark linking) and *nav*
   (free space for goal sampling &amp; planning). Per-entity flags gate them:
   `collidable`, `lidar_visible`, `camera_visible`,
   `floorplan_visible`. No physics engine — a unicycle kinematic integrator plus
   circle-vs-polygon collision (shapely); LiDAR is vectorized ray-segment intersection.
2. **Single-process, synchronous.** A plain `action = policy(obs, info)` loop.
   Sim time is decoupled from wall-clock, so a slow policy never changes the control period.
   Physics `dt = 0.05 s` and control period `0.2 s`
   (`frame_skip = 4`) are separate.
3. **ROS-free core, thin bridge.** The core never imports `rclpy`. ROS 2 is a
   bridge that runs the core in real time, publishes `/clock /odom /tf /scan /map`
   and subscribes `/cmd_vel`. The map is the ground-truth occupancy grid handed to
   `map_server` (no SLAM); localization is ground truth. Three oracle tiers: pure
   Python A*, `Nav2PlanOracle`, `Nav2ClosedLoopOracle`.
4. **Determinism &amp; customizability.** Identical `(recipe, config, seed)`
   ⇒ identical world (no global RNG). Three ways to customize: override a recipe's config,
   edit the generated `World` in Python, or serialize to YAML and hand-edit.
5. **Five recipes.** supermarket (~30×20&nbsp;m indoor), mall (~60×40&nbsp;m indoor),
   plaza (~80×60&nbsp;m outdoor), hospital (~40×25&nbsp;m indoor), restaurant
   (~26×21&nbsp;m indoor). The navigable region is explicit in the world; generation runs a
   connectivity check and retries on failure. Three of them — the supermarket, the hospital
   and the restaurant — derive *every* structural position from the config, so their
   circulation never moves with the seed and they can ship a
   [nav-graph hint](env-api.md) instead of leaving the graph to be skeletonized.
   <br>They are also chosen to pose *different shapes of free space*, which is what a
   planner actually meets: a comb of parallel aisles (supermarket), a corridor with rooms
   off it (mall, hospital), an open field (plaza), and — in the restaurant — a genuine
   two-dimensional **lattice** of table islands, where many routes between two points are
   near enough the same length that no single obstacle is decisive. Its hint carries 25
   independent cycles against the hospital's 3. The rows are zoned by table size —
   two-tops nearest the door, four-tops in the middle, six-tops at the back, which is how a
   dining room is actually laid out — so the gap a robot threads changes with the row while
   the column pitch, and therefore the streets, stay straight. The restaurant is also the
   only world with a **dead end**: its kitchen is open to the dining room over a solid
   14&nbsp;m pass counter, and the single gap at that counter's east end is the only way in,
   so a plan has to commit to entering and backing out.
   <br>`World.spawn` is a uniform-random pose in the eroded navigable free space
   (`gen/common.py::random_free_pose`), drawn from
   `named_rng(seed, "spawn", attempt)` before clutter is placed (clutter's own
   stream then avoids it, the same way it already avoids goal poses), so each seed still
   yields exactly one deterministic `(start, goal)` pair — an eval loop that
   already iterates `--seeds N` (e.g. `pixi run oracle-eval`) gets
   randomized start/goal pairs across worlds with no script changes. A goal candidate is
   only admitted into the episode pool if its actual A* path length from spawn — not
   straight-line distance, since a wall can force a detour — is at least
   `MIN_START_GOAL_PATH_LENGTH` (`gen/validate.py`), so a seed never
   yields a trivially short episode.
6. **Headless, server-side rendering.** pyrender + EGL behind a
   `render(camera_pose, camera_model) -> rgb` abstraction; the core is
   renderer-agnostic. Visuals get real investment (textures, sky/sun) to shrink the sim-to-real
   gap for image policies; fisheye is a post-process approximation of a wide render.
7. **viser for visualization.** Interactive, but a read-only mirror — the sim never
   depends on it. The viewer never touches the env directly; it enqueues commands
   (`{"type": "set_goal", …}`) applied via `env.apply_command()`.
8. **Floor map in two forms.** Images (`floor_map_rgb` for humans,
   `floor_map_semantic` for learning) and a topological **nav graph** (a
   `networkx.Graph`, JSON-serializable). Graph derivation prefers a recipe-provided
   structure, falling back to a skeleton of the free space.

## Layering & the composition root

Packages are layered bottom-up; heavy dependencies are lazy-imported at the leaves. The
entry-point script and the runners factory are the only place the concerns are wired together.

```mermaid
flowchart BT
  subgraph root[" "]
    run_sim["<b>scripts/run_sim.py</b><br/>composition root · loop · CLI"]
    runners["<b>runners.py</b><br/>env / policy / bridge factory"]
  end
  subgraph leaves[" "]
    oracle["<b>oracle</b><br/>A* + pursuit"]
    policy["<b>policy</b><br/>OmniVLA · VLM"]
    ros["<b>ros</b><br/>bridge · Nav2"]
    render["<b>render</b><br/>pyrender/EGL"]
    viz["<b>viz</b><br/>viser"]
  end
  env["<b>env</b><br/>WaymarkEnv · actions"]
  subgraph genmaps[" "]
    gen["<b>gen</b><br/>recipes · catalog · instructions"]
    maps["<b>maps</b><br/>occupancy · A* · floor map · nav graph"]
  end
  core["<b>core</b><br/>types · world index · collision · lidar · frames · rng · serialization"]
  core --> genmaps
  genmaps --> env
  env -- "depend on" --> leaves
  leaves -- "builds & drives" --> root
```

<p class="caption">core / gen / maps / env are torch-, ROS- and GL-free. oracle · policy · ros · render · viz sit on top; run_sim.py + runners.py compose them.</p>

## One geometry, many derivations

Every downstream representation is computed from the same 2D footprints, so they stay
mutually consistent by construction.

```mermaid
flowchart TB
  world["<b>World = 2D footprints</b><br/>polygon + height + semantics + per-use flags"]
  world --> collision["<b>collision</b><br/>circle vs polygon, rollback"]
  world --> lidar["<b>2D LiDAR</b><br/>ray vs segments"]
  world --> grid["<b>occupancy grid</b><br/>A* · Nav2 map"]
  world --> floormap["<b>floor map</b><br/>RGB · semantic · nav graph"]
  world --> render3d["<b>3D render</b><br/>extrusion + render-time architecture"]
```

## Signage — entity identity in the camera

Identity-bearing entities are readable in the rendered views, not just colored: every mall
store (16 genres), plaza building (16 business types from
`gen/recipes/genres.py`, assigned per seed and landmark-linked into
instructions), hospital department room (12 departments, drawn without replacement so every
room name is a usable instruction reference),
kiosk (6 types), supermarket shelf (8 departments) and fridge carries
**camera-only sign boards** — textured quads mounted just outside the footprint
(`render/signs.py`). Each entity gets a waist-height board (z&nbsp;≈&nbsp;0.35–0.95&nbsp;m,
legible from the `goal_rgb` camera ~0.7&nbsp;m away) plus a high fascia or hanging
board for corridor/plaza distances. Sign text resolves at render time from
`(category, names, semantics)`; text is drawn with DejaVuSans
(`render/text.py`, **English-only** — the bundled font has no CJK, so ja names
are available in instructions and floor-map labels). Japanese floor-map labels
need a CJK-capable font configured in Matplotlib; the default DejaVu Sans may
omit those glyphs. Signs exist only for the
*visual* geometry purpose: collision, LiDAR, occupancy and nav never see them, and the
serialized world is byte-unchanged. The viser viewer ships sign quads through its
material-preserving GLB path, so the same text is readable in the browser. Goal validation
additionally requires clearance beyond the robot radius
(`GOAL_CLEARANCE_MARGIN` in `gen/validate.py`), dropping goals squeezed
into slots a pursuit controller cannot reliably track into.

## Module map

| package | responsibility | key symbols |
|---|---|---|
| `core/` | world model &amp; physics primitives (numpy 1.x/2.x-safe) | `types` (`Entity`, `PolygonSpec`, `GoalSpec`, `Instruction`, `GraphSpec`, `World`), `WorldGeometryIndex` (shapely STRtree), `CollisionChecker` (rollback), `Lidar`, `kinematics` (`unicycle_step`, `wrap_angle`), `frames`, `rng`, `serialization` |
| `gen/` | procedural world generation (recipes, catalog, instructions) | `generate_world`, `recipes/` (supermarket · mall · plaza · hospital · restaurant), `recipes/genres.py` (building/kiosk vocabularies), `recipes/palettes.py` (cladding + fascia palettes), `common.place_clutter`, `AssetCatalog`, `InstructionGenerator` (en/ja, always unambiguous), `mesh_assets`, `texture_assets` (photo PBR manifest), `validate_world` |
| `maps/` | derived spatial representations | `OccupancyGrid` (`from_world`/`inflated`/`astar`/`save_ros`), `build_nav_graph`, `skeleton_graph`, `FloorMapRenderer` |
| `env/` | the Gymnasium environment | `WaymarkEnv`, `PurePursuit`, `parse_action` |
| `oracle/` | policy protocol + privileged oracle | `Policy` (Protocol), `BasePolicy`, `AStarOracle` |
| `policy/` | learned policies (lazy torch / openai) | `OmniVLAPolicy`, `omnivla_adapters`, `_prismatic_loader`, `vlm_nav` (`VLMNavPolicy`) |
| `render/` | pyrender/EGL offscreen rendering | `Renderer`, `RenderConfig` / `QualityPreset`, `CameraModel`; [render layers, constraints and source modules](rendering.md#photorealism) |
| `viz/` | browser viewer · world-document editor | `VizServer`, `WorldEditor` |
| `ros/` | ROS 2 bridge &amp; Nav2 oracles | `SimBridge`, `conversions`, `Nav2PlanOracle`, `Nav2ClosedLoopOracle` |
| `config.py` | runtime knobs (frozen dataclasses) | `SimConfig`, `ObsConfig`, `LidarConfig` |
| `runners.py` | shared env/policy/bridge wiring | `POLICIES`, `make_env`, `setup_ros_bridge`, `make_policy` |
