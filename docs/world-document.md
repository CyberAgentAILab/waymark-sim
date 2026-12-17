# World document format {#world-document}

For a short export → edit → validate → run walkthrough, see
[Edit a layout](user-guide.md#edit-a-layout).

A world document is a short YAML file that describes one fixed world for you to edit by hand.
Entities are written relative to the asset catalog, and the file holds no seed. Loading it
puts it through the same `generate_world` gate a recipe meets. The format lives in
`src/waymark_sim/gen/world_document.py`. Export one with `pixi run world-document`, and edit
it in a text editor or in the [browser editor](env-api.md#world-editor).
{ .lead }

For settings that belong to the environment rather than this YAML, see the
[Configuration reference](configuration.md#world-document-boundary).

```mermaid
flowchart TB
  recipe["Recipe"] --> export["world-document<br/>Export"]
  export --> yaml["YAML layout"]
  yaml --> edit["Text or world-editor<br/>Edit"]
  edit --> check["world-document<br/>--document FILE<br/>Validate"]
  check -- "errors" --> edit
  check -- "ok" --> load["generate_from_document<br/>World"]
  load --> env["WaymarkEnv(world=world)<br/>Run"]
```

Export or write a layout, edit it, validate it, then load it from Python (see [Usage](#usage)).
The viewer command `pixi run sim` generates recipe worlds; it does not accept a document file.

## Document or full dump

To describe intent and variation across seeds/configs, use the
[world interview](world-interview.md) to create a YAML design spec and a Python
recipe. That spec is a separate format; this page and its JSON Schema describe
fixed world documents only.

The repository has two YAML formats for a world, built for different jobs:

| | full dump (`core.serialization`) | world document (`gen/world_document`) |
|---|---|---|
| holds | the whole `World`: goals, instruction, nav-graph hint, `world_id`, `meta`, every entity field | the layout only: bounds, spawn, `robot_radius`, regions, entities, and the pass-through config keys |
| entities | every field the `Entity` holds, absolute rather than catalog-relative (empty and default-valued optional fields are left out) | only the fields that differ from the entity's catalog category |
| loading | `world_from_yaml`: exact round trip, no checks | `generate_from_document`: through the `generate_world` gate |
| use it to | save and reload a generated world exactly, or snapshot a world you edited in Python | write or hand-edit a layout, and have it checked the way a recipe is |

Use the full dump when you need the identical `World` back. Use a document when you are
writing the layout yourself: the gate rejects a layout the robot cannot use, and it derives the
goals and the instruction for you.

## JSON Schema for editors

The [world document JSON Schema](schema/world_document.schema.json) uses draft 2020-12.
It describes the loader's keys, required fields, numeric array lengths, exclusive `size` / `footprint` geometry, entity flags and
catalog categories. Each category includes its catalog names, height and landmark default
in its description. It helps an agent choose valid keys before writing a document and lets
editors offer completion and flag unknown keys or categories.

With the VS Code YAML extension (yaml-language-server), put this comment on the first line
of an export at `out/world_document/world_document.yaml`:

```yaml
# yaml-language-server: $schema=../../docs/schema/world_document.schema.json
```

The path is relative to the YAML file; adjust it for documents elsewhere. The built site
also serves the JSON at `schema/world_document.schema.json`, relative to the site root;
use the URL from your deployed site if you need a shared schema URL.

Regenerate the file after changing the loader's keys, entity flags or the catalog:

```bash
pixi run world-document-schema
```

Tests check that the generated schema matches the checked-in file and that every shipped
recipe's seed-0 export validates. Adding a loader key requires defining its schema as well:
regeneration fails rather than silently omitting an unsupported key. The original four pass-through
config keys remain unconstrained, as the document loader carries their values verbatim.
`instruction_target` is a string entity id; the loader additionally checks landmark membership.

The schema checks syntax. Duplicate ids, reachability, placement and other world constraints
still require loading through `generate_from_document` and its `generate_world` gate.
Schema validation does not replace those checks.

## Top-level keys

| key | required | value |
|---|---|---|
| `bounds` | yes | `[xmin, ymin, xmax, ymax]` in metres; the navigable area is this box minus the collidable entities |
| `spawn` | yes | `[x, y, yaw]`, the robot's start pose |
| `robot_radius` | yes | robot radius in metres, used for the goal poses and the gate's inflated grid |
| `entities` | yes | list of [entity records](#entity-records) |
| `regions` | no | list of [region records](#region-records); defaults to none |
| `map_resolution` | no | passed through to the config verbatim (occupancy-grid resolution for the gate, the env's occupancy/planning grid and the nav graph; the gate defaults to `0.05`). The env's floor-map observation ignores it and uses `WaymarkEnv(floor_map_resolution=…)` |
| `instruction_target` | no | entity id of a landmark to use for the instruction; no fallback to another goal |
| `lang` | no | passed through verbatim (instruction language; the gate defaults to `en`) |
| `outdoor` | no | passed through verbatim (renderer) |
| `lidar_range_max` | no | passed through verbatim (env) |

The config keys are read outside a recipe, by the pipeline, the env and the renderer. The
exporter writes each one only when the source world's config has it.

Set `instruction_target: kitchen_prep_1` to direct the instruction to the plating counter
in the example below. This selects the instruction target without changing `world.goals`.
Omitting it keeps seed-based goal selection. Python recipes can use the same config key.
The browser editor refuses deleting, renaming or clearing the landmark flag of the pinned
entity before changing history or the displayed world.

## Entity records

```yaml
- id: kitchen_prep_1                 # required, unique
  category: service_counter          # required, a key under `categories:` in the catalog
  at: [12.2, 18.1, -1.5707963267948966]  # required, [x, y, yaw] of the centre
  size: [0.8, 4.0]                   # required, [width, depth] before rotation
  names: {en: plating counter, ja: 盛り付け台}
  semantics: {use: prep}
```

| key | required | default when omitted |
|---|---|---|
| `id` | yes | |
| `category` | yes | |
| `at` | yes | |
| `size` | one of `size` / `footprint` | `[width, depth]` for a centred rectangle |
| `footprint` | one of `size` / `footprint` | local CCW polygon vertices, as described below |
| `height` | no | the category's `height` |
| `color_rgb` | no | the category's `color_rgb`; write `null` for no tint |
| `texture` | no | the category's `texture` |
| `names` | no | the category's `names` (`{en: …, ja: …}`); write `{}` for an unnamed entity |
| `semantics` | no | `{}` |
| `landmark` | no | the category's `landmark`; `true` makes the entity a goal |
| `flags` | no | all `true`; give only the ones to change, from `collidable`, `lidar_visible`, `camera_visible` and `floorplan_visible` |

`category` must be one of the keys under `categories:` in
`src/waymark_sim/assets/catalog/landmarks.yaml`, and the category defaults come from that entry. To see
every category with its defaults and the `size` values the shipped recipes actually give it,
run `pixi run catalog` (`-- --json` for a machine-readable array). The catalog holds no
default size, because one category is sized differently per recipe (a table grows with its
seat count), so the listed sizes are observations to pick from, not recommendations. Each
observed size is rounded to three decimal places (millimetres) before it is counted, so float
noise does not list one size twice. An entity with `geom_overrides`, a `z_offset`, or a nonrectangular footprint is left out
of the rectangle-size observations and counted in the existing `--json` field `unexportable`;
the table retains its `N not expressible` label. Here that means not expressible as a
rectangle size: a nonrectangular footprint can still be exported as a document polygon. Listing generates every recipe at seeds 0–2 and takes a few seconds;
nothing is cached. The exporter
writes a field only when it differs from that default, so an exported wall needs only `id`,
`category`, `at`, `size` and `names: {}`, the last because walls carry no name and the
`wall` category does.

### Polygon footprints

Give exactly one of `size` and `footprint`. `size` keeps the existing centred rectangle
format. `footprint` is an ordered list of entity-local `[x, y]` vertices in metres; `at`
places and rotates that local shape in the world. For example:

```yaml
- id: triangular_obstacle
  category: wall
  at: [5.0, 6.0, 0.0]
  footprint: [[0.0, 0.0], [2.0, 0.0], [0.0, 3.0]]
  names: {}
```

The polygon must have at least three distinct finite numeric vertices, a simple exterior
with positive area, no holes, and counterclockwise (CCW) order. Do not repeat the first
vertex at the end. The loader rejects clockwise input to match the existing `Entity`
contract; it does not reorder valid vertices. Export writes a centred rectangle as `size`
and other valid polygons as `footprint`, preserving their coordinates and order without
rounding or bounding-box approximation. The plaza's fountain therefore exports as a polygon.

The [browser editor](env-api.md#world-editor) moves, rotates, resizes, duplicates
and saves polygons without changing their form. Width/depth resize scales local
vertices about the existing origin; changing height alone preserves them.
Its boxes approximate the preview only: validation uses the actual polygon.
Adding from a polygon example creates a rectangle of the same extents; there is
no vertex-editing UI.

## Region records

```yaml
- id: kitchen
  polygon: [[0.2, 14.4], [16.2, 14.4], [16.2, 20.8], [0.2, 20.8]]
  names: {en: kitchen, ja: 厨房}
```

`id` and `polygon` (a list of `[x, y]` vertices) are required; `names` defaults to `{}`.
Regions are areas the instruction generator can name, and they place nothing.

## What a document does not hold

- **Goals.** Each `landmark` entity gets one goal, placed by `goal_in_front` with the
  document's `robot_radius`. The gate then drops any goal that is not reachable from spawn,
  lacks clearance for the robot, or is less than `MIN_START_GOAL_PATH_LENGTH` of path from
  spawn.
- **`nav_graph_hint`.** The nav graph falls back to the skeleton graph of the occupancy grid.
- **`world_id`, `meta`, the instruction and the seed.** The caller passes the seed to
  `generate_from_document`; the gate assigns the rest when the document loads, and a loaded
  world's id has the form `document-<seed>-<hash>`.

## Loading, validation and errors

`generate_from_document(document, seed)` registers the document as the seed-free recipe
`document` and calls `generate_world`. That runs the same gate as any recipe: world
validation, pruning of unreachable goals, instruction generation and `choose_asset`. The layout
never depends on `seed`, which picks only the mesh variants and the instruction.

- **Unknown keys** raise `ValueError`, at the top level, in an entity, in a region and inside
  `flags`, so a misspelt key is reported rather than silently dropped:

    ```text
    ValueError: document: unknown key(s) ['spwan']; expected a subset of ['bounds', 'entities', 'instruction_target', 'lang', 'lidar_range_max', 'map_resolution', 'outdoor', 'regions', 'robot_radius', 'spawn']
    ```

- **A missing required key** raises `ValueError` naming the record and the key. Entities
  and regions are named by `id`, or by their 0-based position in the list when `id` is the missing key:

    ```text
    ValueError: document: missing required key(s) ['robot_radius']
    ValueError: entity #3: missing required key(s) ['id']
    ```

    Unknown keys are checked first, so a misspelt required key such as `robot_radus` is
    reported as unknown rather than as missing.

- **A `size` that is not a list of two numbers** (`[width, depth]`; a scalar or a string such as `"12"` counts) raises `ValueError` naming the
  entity: `ValueError: entity 'wall_n': size must be [width, depth]`.
- **Missing or conflicting geometry** raises `ValueError`: exactly one of `size` or `footprint`
  is required.
- **An invalid polygon** raises `ValueError` naming the footprint: malformed vertices,
  nonnumeric or nonfinite coordinates, duplicate vertices, degenerate or self-intersecting
  exteriors, and clockwise order are rejected by the loader. The schema checks array structure
  and geometry exclusivity; polygon validity still requires runtime loading.
- **A `category` the catalog does not define** raises `ValueError`.
- **An invalid instruction target** (an id that is absent or is not a landmark) raises
  `ValueError` when loading a document. If its goal is pruned, generation raises
  `GenerationError` with `instruction target <id> not reachable`. A reachable target that
  cannot be uniquely described fails with `no unambiguous instruction`. The CLI and browser
  editor report these errors too; neither silently chooses another goal.
- **A layout the gate rejects** raises `GenerationError` without repeating `MAX_ATTEMPTS`
  identical attempts. A document builds the same world on every attempt, so `generate_from_document` runs
  `validate_world` once on the raw world (`build_document_world`) before handing the document
  to `generate_world`, and raises on its reasons there instead of failing all `MAX_ATTEMPTS`
  attempts the same way:
  `GenerationError: document seed=0 failed validation: spawn (13.0, 20.9) not in free space`.
  The Python API, `pixi run world-document` and the editor all report a rejected layout with
  this error. Only the instruction draw, which does vary by attempt, is still retried.

## Limits

This format began as a rectangle-only spike and now also supports local polygons:

- `size` defines an axis-aligned centred rectangle; `footprint` defines a simple CCW exterior.
  Rotate either with the yaw in `at`. Holes in entity footprints are unsupported.
- Exporting an entity with `geom_overrides` or a `z_offset` raises `ValueError`.
- The document still omits the nav-graph hint and rendering style. Keeping geometry and
  occupancy through a round trip does not promise identical navigation graphs or decoration.

## Usage

Export a recipe world, check that it comes back through the gate unchanged, and write a
preview to `out/world_document/`. Then regenerate from a file you edited:

```bash
pixi run world-document -- --recipe restaurant --seed 0
pixi run world-document -- --document out/world_document/world_document.yaml
```

For an agent editing a document, add `--json` to emit exactly one JSON object to stdout:

```bash
pixi run world-document -- --document out/world_document/world_document.yaml --json
```

The result always has `ok`, `stage`, `errors`, `goals`, `instruction`, `world_id` and
`preview`. `stage` is the first failed step: `schema` for YAML loading, unknown or missing
keys, duplicate entity ids or nonpositive sizes; `validation` for `validate_world` on the
raw layout; `generation` for a later `GenerationError` (such as an ambiguous instruction);
or `ok` on success. Failures exit with a nonzero code. Structural checks also run in the
human-readable CLI.

Once validation runs, `goals` contains **every** derived goal, including pruned ones, as
`{"entity_id": "...", "pose": [x, y, yaw], "reachable": true}`. Reachability comes from
the raw world's validation result. `preview` is the PNG path. Before validation, these
fields are `[]` and `null`. On success, `instruction` holds `en` and `ja` text and
`world_id` holds the generated id; on failure both are `null`. `errors` is a list of
failure reasons, empty on success; pruning alone is not a failure.

`--json` requires `--document`: export and round-trip checking retain their human-readable
output. Without `--json`, the existing output format stays the same.

The preview PNG shows entity ids, derived goals, spawn and validation errors over the
floor map, with faint grid lines aligned to the x/y ticks every 1 m. Without `--json`,
if a document has unknown or missing keys, invalid YAML, or cannot be read, the command replaces the
previous preview with an empty figure whose title contains the error. It still exits
with an error. The preview is written to `<out>/world_document_preview.png` (`--out`
defaults to `out/world_document/`); the output directory must be writable.

From Python, load a document and drive the env with it:

```python
from pathlib import Path

from waymark_sim.env.waymark_env import WaymarkEnv
from waymark_sim.gen.world_document import document_from_yaml, generate_from_document

document = document_from_yaml(Path("out/world_document/world_document.yaml").read_text())
world = generate_from_document(document, seed=0)
env = WaymarkEnv(world=world)
observation, info = env.reset(seed=0)
```

`world_to_document(world)` followed by `document_to_yaml(...)` goes the other way.

### A minimal document

The document below is cut down from the restaurant seed 0 export: one wall and two named
landmarks. It passes `generate_from_document` as written,
and with `seed=0` generates the instruction *Navigate to the plating counter.*

```yaml
bounds: [0.0, 0.0, 26.0, 21.0]
spawn: [24.0, 3.55, -0.25]
robot_radius: 0.3
map_resolution: 0.05
lang: en
regions:
- id: kitchen
  polygon: [[0.2, 14.4], [16.2, 14.4], [16.2, 20.8], [0.2, 20.8]]
  names: {en: kitchen, ja: 厨房}
entities:
- id: wall_w
  category: wall
  at: [0.1, 10.5, 0.0]
  size: [0.2, 20.6]
  names: {}
- id: kitchen_prep_1
  category: service_counter
  at: [12.2, 18.1, -1.5707963267948966]
  size: [0.8, 4.0]
  names: {en: plating counter, ja: 盛り付け台}
  semantics: {use: prep}
- id: table_0_0
  category: dining_table
  at: [3.28, 5.9, 0.0]
  size: [1.0, 1.2]
  names: {en: corner table for two, ja: 隅の2人席}
  semantics: {section: corner, seats: '2'}
```
