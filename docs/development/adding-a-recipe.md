# Adding a recipe

A recipe is one Python function that turns `(seed, config, attempt)`
into a `World`. Everything else — validation, the instruction, the occupancy grid,
the nav graph, the floor map, the render — is derived from that `World` by code
you do not touch. This page is the procedure for adding a sixth one; the shipped
`supermarket` is the smallest complete example and `restaurant` is the
one that exercises every optional layer.
{ .lead }

!!! note
    Every step below was checked by building a throwaway recipe, registering it
    exactly as written here, and running the suites that parametrise on
    `available_recipes()`. Two things this guide got wrong on the first pass are
    called out where they belong: a recipe that places no floor clutter **fails a test**, and
    a recipe module missing from the mypy allow-list **passes type-checking silently**.

## The contract

A recipe module lives in `gen/recipes/<name>.py` and registers one builder:

```python
from waymark_sim.core.types import World
from waymark_sim.gen.recipes import register

DEFAULTS = {...}                       # every knob the layout reads, with its default

@register("<name>", DEFAULTS)
def build(seed: int, cfg: dict, attempt: int = 0) -> World: ...
```

`generate_world(recipe, seed, config)` merges `config` over
`DEFAULTS` and calls `build` with the result, so the function sees
every key it declared. Registration happens at import time, which is why the module also
has to be named in the import list at the bottom of `gen/recipes/__init__.py` —
until it is, `get_recipe` raises `KeyError` and nothing else knows the
recipe exists.

### What the recipe fills, and what it leaves blank

| `World` field | who sets it | notes |
|---|---|---|
| `schema_version` | recipe | always `1` |
| `recipe` · `seed` · `config` | recipe | the registered name, the seed as passed, and `dict(cfg)` — a copy of the merged config, so the world carries its own rather than a reference to the pipeline's |
| `bounds` | recipe | `(xmin, ymin, xmax, ymax)`; every shipped recipe uses `(0, 0, width, depth)` |
| `entities` | recipe | walls, fixtures, landmarks, clutter — each a footprint polygon in its local frame plus a pose |
| `navigable` | recipe | free space as `PolygonSpec`s; `navigable_from_entities(interior, entities)` subtracts every collidable footprint from an interior polygon |
| `regions` | recipe | named areas for instructions and the floor map only — collision, LiDAR and the grid never see them |
| `spawn` | recipe | `(x, y, yaw)`; must land in free space after robot inflation. Draw it with `random_free_pose(interior, entities, rng_spawn, robot_radius)` *before* placing clutter, and pass it in clutter's `avoid` list |
| `goals` | recipe | one `GoalSpec` per candidate destination, each with an `entity_id`; `goal_in_front(entity, robot_radius)` builds one from a landmark. **Pruned** to the reachable ones downstream |
| `robot_radius` | recipe | pass `cfg["robot_radius"]`; the env reads it back from the world |
| `nav_graph_hint` | recipe, optional | a `GraphSpec` of junction nodes and straight edges. Leave `None` to get the skeleton fallback — see [optional layers](#recipe-optional) |
| `world_id` | `generate_world` | pass `""`; becomes `<recipe>-<seed, 6 digits>-<8 hex chars of the config hash>`, e.g. `room-000000-8be6d21f` |
| `instruction` | `generate_world` | leave unset |
| `Entity.mesh_asset` | `generate_world` | leave unset on every entity; a deterministic post-pass assigns a manifest variant per category |
| `meta` | `generate_world` | gains `retries` and `generator_version` |

### Rules the pipeline relies on

- **Draw randomness only from `named_rng(seed, "<stream>", attempt)`.**
  Never the global generator, never one stream for everything. Each concern gets its own
  name — `"semantics"`, `"spawn"`, `"clutter"` — so adding a
  draw to one stream cannot move anything drawn from another; that independence is what the
  "clutter is purely additive" test measures. `attempt` is how a retry gets a fresh
  layout while staying a pure function of the seed.
- **Local `+x` is an entity's front.** `goal_in_front` places the goal
  pose along the entity's `+x` axis and turns it to face the entity; a landmark whose
  open side is not `+x` gets a goal inside a wall.
- **Fail loudly on an impossible config.** Check the constructive invariants (an aisle
  narrower than the minimum, more rooms than names) and raise `ValueError` before
  placing anything. A silently bad layout is retried ten times and then surfaces as a
  `GenerationError` naming one failure reason for all ten attempts.
- **Landmarks are the instruction vocabulary.** An entity with
  `is_landmark=True` is a goal candidate and a thing an instruction can name;
  `names` carries the `en` / `ja` display names and
  `semantics["color"]` a key from the catalog's `color_choices`.
  Clutter, walls and furniture that is not a destination stay `is_landmark=False`.
- **Place floor clutter.** Call `place_clutter` from a dedicated
  `"clutter"` stream with the recipe's own `(category, width, depth,
  height)` specs, host categories and the goal poses to keep clear. This is a
  requirement, not a nicety: `test_recipes.py` asserts that seed 0 of every
  registered recipe contains collidable, LiDAR-visible clutter that is not a goal — the
  first dry run of this page failed exactly there.
- **Config keys read outside the recipe.** `robot_radius`,
  `map_resolution` (occupancy-grid cell size; env floor maps use the separate
  `WaymarkEnv(floor_map_resolution=…)` argument) and `lang` (the
  instruction's primary language) are read by the pipeline; `n_clutter` by
  convention; `outdoor` switches the render to sky, fog and no ceiling; and
  `lidar_range_max` overrides the sensor's 12&nbsp;m default (the plaza sets
  30). All of them are looked up in `world.config`, never by recipe name, so a
  new recipe declares what it needs in `DEFAULTS` and nothing else changes.

## What happens downstream

`gen/generate.py` runs the same loop for every recipe, up to
`MAX_ATTEMPTS = 10` times:

1. **Build** — `build(seed, cfg, attempt)`.
2. **Validate** (`gen/validate.py`) — rasterise the world at
   `map_resolution`, inflate by `robot_radius + 0.05`, and require that
   the spawn is free and that at least **90%** of free cells are reachable from it. Goals
   are kept only if reachable with a further `GOAL_CLEARANCE_MARGIN` of
   0.15&nbsp;m, which drops goals squeezed into slots a pursuit controller cannot track into,
   and only if their A* path from the spawn is at least `MIN_START_GOAL_PATH_LENGTH`
   (3&nbsp;m), which drops trivially short episodes. A failure here retries with `attempt + 1`.
3. **Instruction** (`gen/instructions.py`) — shuffle the surviving goals and
   take the first whose landmark has an *unambiguous* reference: plain name, name plus
   colour, name near a region, or name next to another uniquely named landmark. Two
   identical vending machines with no colour, no nearby region and no distinct neighbour
   yield no instruction, and the attempt is retried. This is why regions, colour choices and
   varied landmark names are worth having even when the layout does not need them.
4. **Assets** — `choose_asset(category, entity_id, seed)` assigns a mesh
   variant to every entity whose category has one in the manifest; no RNG stream is consumed.
5. **Identity** — `world_id` and `meta` are stamped and the world
   is returned. Everything after this point — grid, nav graph, floor map, render — is derived
   on demand by the env.

The nav graph (`maps/navgraph.py`) takes `nav_graph_hint` verbatim when
one is present and otherwise skeletonises the inflated free space. Either way it then
attaches one `landmark_front` node per goal — joined to the nearest graph node
by a straight edge if the line is free, else by grid A* — and stamps every edge with its
length and `min_width` (twice the sampled centre-to-obstacle distance on the
original grid). This approximate width does not validate edge collision safety. Hint edges themselves are transcribed, not repaired: an
edge through a seed-placed obstacle is a hint bug, which is why the recipes that ship one
keep every structural position a pure function of the config.

## A minimal recipe

The skeleton below is the throwaway recipe the checklist was verified with, and it runs as
written: registered under the name `room` it passes `ruff`, generates,
and clears the auto-adapting suites. It uses only the field names from
`core/types.py` and helpers from `gen/common.py`; the numbers are
placeholders.

```python
from shapely.geometry import box

from waymark_sim.core.rng import named_rng
from waymark_sim.core.types import Entity, Region, World
from waymark_sim.gen.catalog import default_catalog
from waymark_sim.gen.common import (
    box_entity,
    goal_in_front,
    navigable_from_entities,
    perimeter_walls,
    place_clutter,
    random_free_pose,
)
from waymark_sim.gen.recipes import register

DEFAULTS = {
    "width": 12.0,
    "depth": 8.0,
    "n_vending": 2,
    "n_clutter": 2,
    "robot_radius": 0.30,
    "map_resolution": 0.05,
    "lang": "en",
}


@register("room", DEFAULTS)
def build(seed: int, cfg: dict, attempt: int = 0) -> World:
    rng_semantics = named_rng(seed, "semantics", attempt)  # one stream per concern
    rng_spawn = named_rng(seed, "spawn", attempt)
    rng_clutter = named_rng(seed, "clutter", attempt)
    catalog = default_catalog()
    width, depth, robot_radius = cfg["width"], cfg["depth"], cfg["robot_radius"]

    wall = catalog.spec("wall")
    entities: list[Entity] = perimeter_walls(
        (0.0, 0.0, width, depth), height=wall.height, color_rgb=wall.color_rgb, texture=wall.texture
    )
    vending = catalog.spec("vending_machine")
    colours = rng_semantics.choice(len(vending.color_choices), size=cfg["n_vending"], replace=False)
    for index, colour_index in enumerate(colours):
        choice = vending.color_choices[int(colour_index)]
        entities.append(
            box_entity(
                f"vending_{index}",
                "vending_machine",
                (width - 1.0, 2.0 + 2.0 * index, 3.14159),  # local +x faces into the room
                0.9,
                1.0,
                vending.height,
                names=dict(vending.names),
                color_rgb=choice.rgb,
                semantics={"color": choice.key},
                is_landmark=True,
            )
        )

    interior = box(0.2, 0.2, width - 0.2, depth - 0.2)
    goals = [goal_in_front(e, robot_radius) for e in entities if e.is_landmark]
    spawn = random_free_pose(interior, entities, rng_spawn, robot_radius)  # before clutter
    entities += place_clutter(  # required: a test asserts it
        entities,
        interior,
        rng_clutter,
        robot_radius,
        specs=[("trash_bin", 0.5, 0.5, 0.9)],
        count=cfg["n_clutter"],
        host_categories=("wall",),
        avoid=[spawn[:2], *(g.pose[:2] for g in goals)],
    )
    regions = [
        Region(
            id="east_wall",
            polygon=((9.0, 0.2), (11.8, 0.2), (11.8, 7.8), (9.0, 7.8)),
            names={"en": "east wall", "ja": "東の壁"},
        )
    ]
    return World(
        schema_version=1,
        world_id="",
        recipe="room",
        seed=seed,
        config=dict(cfg),
        bounds=(0.0, 0.0, width, depth),
        entities=entities,
        navigable=navigable_from_entities(interior, entities),
        regions=regions,
        spawn=spawn,
        goals=goals,
        robot_radius=robot_radius,
    )
```

Registered and generated, seed 0 of this recipe produces *"Head to the white vending
machine."* — the colour is what makes the reference unambiguous — and passes the
generation, determinism and A*-oracle suites unchanged.

## Checklist

Three tiers. Stop after the first and you have a recipe that generates, validates, drives
and is tested; the second is where it starts to *look* like its namesake; the third
needs no edit at all and is listed so nobody goes looking.

### Required

| where | what | if you skip it |
|---|---|---|
| `gen/recipes/<name>.py` | the module: `DEFAULTS`, `@register`, `build`, clutter | — |
| `gen/recipes/__init__.py` | add the module to the import list at the bottom | `KeyError: unknown recipe`; no test ever sees it |
| `assets/catalog/landmarks.yaml` | any new category: `height`, `names` (en/ja), `landmark: true` if it can be a goal, optional `color_rgb` / `color_choices` / `texture` | `KeyError` from `catalog.spec`. A `semantics["color"]` key that is not in the category's `color_choices` fails *silently*: the instruction comes out as *"Head to the None vending machine."* and is accepted as unambiguous |
| `pyproject.toml` → `[tool.mypy] files` | add the module path | **nothing** — mypy reports success on the files it was given, so the new module is never checked |
| `render/textures.py` → `FLOOR_BY_RECIPE` | a `(kind, colour)` row for the floor | a grey checkerboard floor. The robot-shell contrast test also measures against this floor, so pick a value with ≥ 0.30 luminance separation from one of the two shells |
| `tests/test_robot.py`, `test_architecture.py`, `test_lighting.py`, `test_dressing.py` | append to the `RECIPES` tuple at the top of each | the robot, ceiling, rig and dressing invariants are never checked on the new world |
| `tests/test_signs.py`, `test_materials.py`, `test_mesh_assets.py` | append to the literal five-recipe lists: two `parametrize` lists in each of the first two, and in `test_mesh_assets.py` two `parametrize` lists plus one inline `for recipe in (…)` loop | same — a green suite proves less than it looks. The *subset* lists are deliberate — `HINT_RECIPES`, `FIXTURE_RECIPES`, `CLAD`, the indoor-only lists in `test_architecture` / `test_lighting` / `test_sky`, and the three recipes with a `floor/<recipe>` photo slot in `test_materials` — so join one only if the recipe has the property it tests |
| `docs/` pages, `README.md` | the recipe count and lists in [Architecture](../architecture.md), the module map, the quickstart comment, the `--recipe` row, and the README's recipe enumerations | stale docs |
| `pixi run gen-maps`, `docs/img/floormaps.png` | `gen-maps` writes one tile per recipe to `out/floormaps/<recipe>_tiles.png`; the composite in `docs/img/` is assembled by hand from those tiles — nothing in the repo writes it — so rebuild it and its `alt` text | the floor-map figure omits the recipe |

### Optional render layers {#recipe-optional}

Each of these has a fallback, named in the last column, and none of them can reach an
`Entity`: the serialized world and the grid are byte-identical whether or not
they are set.

| where | what it buys | fallback |
|---|---|---|
| `render/lighting.py` → `_INDOOR_PROFILES` | the interior's character: fill strength, fixture colour and intensity, ambient tint, viewer environment map | the warm retail row |
| `render/lighting.py` → `_SUN_AIM` | sun elevation and azimuth, so the key light rakes in from the door | an indoor or outdoor default chosen by `config["outdoor"]` |
| `render/lighting.py` → `_FIXTURE_LAYOUT` | where the four ceiling fixtures sit (the restaurant moves one over the kitchen) | a square grid over the bounds |
| `assets/textures/manifest.yaml` → `floor/<recipe>` | a photo floor instead of the procedural one | `FLOOR_BY_RECIPE` |
| `assets/textures/manifest.yaml` → `<category>/<recipe>` | a per-recipe refinement of a shared category's material (`store/hospital` is the one shipped) | the bare category slot |
| `render/fixtures.py` → `FIXTURE_BUILDERS`, `render/dressing.py` → `RULES`, `render/materials.py` → `FINISH_BY_CATEGORY` | a built fixture, stock on its decks, and a surface finish — keyed on **category**, not recipe, so an existing category needs nothing and a new one needs all three | an extruded prism with the catalog colour or texture |
| `render/signs.py` | boards resolve from `(category, names, semantics)`; a counter opts in with `semantics["service"]` | no board |
| `render/facade.py` | storefront geometry — only for `store` and `building` entities | a prism |
| `gen/recipes/palettes.py`, `genres.py` | genre vocabularies and fascia colours, if the recipe places stores, buildings or kiosks | — |
| `World.nav_graph_hint` | a graph the planner can trust instead of a skeleton, and a place for the recipe's topology to be asserted (the restaurant pins 25 cycles). Requires every structural position to be a pure function of the config; `tests/test_navgraph.py` checks that the hint is byte-identical across seeds and that every node stands in free space. Add the recipe to `HINT_RECIPES` there | skeleton of the inflated free space — the mall and plaza ship none on purpose, to keep that path exercised |

### Auto-adapting — no edit

- `tests/test_recipes.py`, `test_determinism.py` and
  `test_oracle.py` parametrise on `available_recipes()`: generation
  invariants over 20 seeds, seed-to-seed variety, additive clutter, same-seed identity,
  immunity to global-RNG pollution, a serialized world and grid that no render quality
  perturbs, and the A* oracle's ≥&nbsp;95% success bar all apply the moment the recipe
  registers.
- `pixi run gen-maps`, `oracle-eval` and `omnivla-eval`
  default to `available_recipes()`; every `--recipe` flag is a free
  string; `pixi.toml` names no recipe.
- The env, the ROS bridge, the viewer and the renderer read `world.config` and
  `world.recipe` — nothing enumerates recipe names outside the tables above.

## Verifying it

```bash
# does it register, generate and describe itself?
pixi run python -c "from waymark_sim.gen.generate import generate_world as g; w = g('<name>', 0); print(w.world_id, w.instruction.texts)"

# the suites that pick the recipe up automatically (the oracle one takes a minute)
pixi run test tests/test_recipes.py tests/test_determinism.py tests/test_oracle.py -k <name>

# a look at it
pixi run render-preview -- --recipe <name>
pixi run sim -- --recipe <name> --autopilot

# then the whole gate
pixi run check-hooks
```

!!! warning
    The third-person camera hangs `third_back = 2.2`&nbsp;m behind
    the robot. A spawn closer than that to the wall behind it puts the camera outside the room,
    and `third_rgb` shows the back of a wall — a flat grey frame with nothing wrong in
    the logs. Because `random_free_pose` samples position *and* heading over the
    whole free space, some seeds start that way; this is an accepted trade-off of spawn
    diversity, and it clears as soon as the robot moves off the wall. It does not affect
    `front_rgb`, LiDAR or any metric.
