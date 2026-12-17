# Interview a world recipe

Use `/world-interview` in Claude Code to turn a description of a place and a
navigation task into a Python recipe. Describe intentions such as “a small cafe,
with a toilet to the right of the entrance and a counter at the back; navigate
to the toilet”. Claude asks about unresolved intent, derives geometry, validates
it and shows previews and the actual instruction.

## Start an interview

You need Claude Code and the [pixi environment](getting-started.md). Clone this
repository, run `pixi install`, and open Claude Code from the repository root.
The project skill is included at `.claude/skills/world-interview/SKILL.md`;
check that `/world-interview` appears in slash completion. No separate skill
download is needed.

Invoke it with an optional name or description:

```text
/world-interview my_cafe
```

`my_cafe` is an example new recipe name; choose an unused name. Then describe
the task in your own words, for example:

> I want to evaluate navigation to a cafe restroom. Keep the entrance, counter
> and restrooms fixed across seeds, but vary the starting pose and clutter.
> Let me change the table count through configuration.

1. Answer the unresolved intent questions: purpose, destination, relative
   layout, fixed conditions and allowed variation. Claude derives coordinates
   and selects existing categories; you do not need to write geometry.
2. Review the proposed specification before generation. Confirm defaults,
   config boundaries and what must stay fixed across seeds and retries.
3. Inspect the generated previews and instruction texts. Request corrections
   until the layout and destination match your intent.

Claude Code authentication and permission prompts depend on your installation.
If the skill is absent, check that `.claude/skills/world-interview/SKILL.md`
exists and reopen Claude Code in the repository root.

The interview also covers landmark English/Japanese names, obstacles, passages,
spawn and appearance. For an indoor scene, Claude asks whether you need a
ceiling and whether you want to inspect the interior from above. Specify whether
the ceiling should be omitted or hidden only during inspection: it can obscure
the 3D overview. The answer is recorded in the spec and checked in the intended
3D views, since a floor map cannot show ceiling visibility. Claude checks current
renderer support and explains any implementation gap before proceeding; changing
an indoor scene to outdoor also changes its lighting, sky and fog.

The interview also confirms:

- Evaluation views and sensors, such as robot RGB or LiDAR: they determine which
  observations must contain the needed information.
- Whether the destination may be visible from spawn or must be discovered, and
  which instruction cues are allowed: this avoids accidentally revealing the
  goal or referring to features the robot cannot perceive.
- Direct routes versus junctions, dead ends or detours: reachability alone does
  not establish the intended navigation challenge.
- Which variations may occur together, stable names/colours and whether difficulty
  should stay comparable across seeds: these choices help interpret comparisons.
- Realistic appearance, fast repeated evaluation or a balance, including essential
  details: rendering settings affect both runtime and visual occlusion. A numerical
  speed target is needed only when relevant to your purpose.

Claude reuses answers already supplied and adjusts follow-up depth to the purpose.
These choices are recorded in the spec with verification expectations. Visibility
and cues are checked in the agreed views/sensors; any agreed speed target needs
measurements with the workload, hardware and settings recorded. Unperformed
checks remain pending.

Claude reads available categories with
`pixi run catalog -- --json` and checks overlap, clearance and required routes.

## Outputs and verification

| File | Role |
|---|---|
| `specs/<name>.yaml` | Git-manageable source of intent, fixed constraints, seed/config variation and verification cases |
| `src/waymark_sim/gen/recipes/<name>.py` | Generated Python using the existing recipe contract |
| `out/<name>/` | Generated worlds, preview PNGs, temporary checks and `review.md` evidence |

The YAML structure and template live beside the skill in `references/spec.md`.
Claude reads that design document and writes Python; there is no dedicated
compiler or runtime. The [recipe guide](development/adding-a-recipe.md) owns the
implementation contract and integration checklist, including the registry import
and mypy file list.

Claude checks seeds 0, 1 and 2 at defaults and representative config boundaries
recorded in the spec, verifies required goals and fixed conditions, and runs the
applicable individual tests and type checking. Impossible configs must fail
clearly. Ask to see the preview PNGs and actual instruction texts, especially the
selected destination. Technical repairs can repeat automatically; changing your
intent requires another question. `out/<name>/review.md` records the matrix,
interview summary, failures, preview paths and your feedback. Generated artifacts
stay under `out/`; the skill itself installs no permanent cafe recipe.

### Try the generated recipe

After Claude has generated and registered the recipe, replace `NAME` below with
its registry key from `specs/<name>.yaml`. Run these commands from the repository root:

```bash
pixi run gen-world -- --recipe NAME --seed 0 --out out/NAME
pixi run gen-maps -- --recipes NAME --seeds 3 --out out/NAME/floormaps
```

`gen-world` prints the actual instructions and saves `floor_map.png` under
`out/NAME/<world_id>/`. The second command writes a comparison of seeds 0, 1
and 2 to `out/NAME/floormaps/NAME_tiles.png`. Compare the fixed parts, permitted
variation and required destinations with the specification and review record.

To inspect the generated world interactively, with the
[viewer requirements](getting-started.md#quirks) met:

```bash
pixi run sim -- --recipe NAME --seed 0
```

Open `http://localhost:8080` and click a free floor point to set a goal.
See [Interactive play](interactive-play.md) for the controls. These commands
select a registered Python recipe; they do not load the interview YAML.
Config-boundary checks use the Python API and are recorded by Claude in
`out/NAME/review.md`; the generation CLI has no config override flag.

## Update a recipe

Pass the existing specification and describe only the intended change:

```text
/world-interview specs/my_cafe.yaml
```

For example, ask to increase the supported table count while keeping the
entrance and restrooms fixed. Claude reads
the current YAML, Python and diffs, asks about change intent, preserves unrelated
manual Python edits and raises conflicts before replacing code. YAML and Python
are updated together through review; there is no automatic bidirectional sync.
Repeat the seed/config checks and preview confirmation after updates.

## Choose a format

A [world document](world-document.md) describes one fixed layout and can be
loaded by `world-document` or the browser editor. Its JSON Schema applies only
to that format. An interview spec describes intent and possible variation across
seeds/configs; it requires Claude to implement a Python recipe. Do not send an
interview spec to the world-document loader or apply its schema to it.

## Feature acceptance

Before committing a generated recipe, confirm its specification, integrated
Python, seed/config results, fixed conditions, previews and actual instructions.
Record your feedback in `out/<name>/review.md` for code review. Repository rules
require user testing and code review before commits; merging is manual.

A local Claude Code user trial has exercised invocation and recipe generation.
Fresh-clone slash completion and authentication have not been independently
verified; automated file checks do not establish discovery or interview usability.
