# Verification and review record

Read the current recipe guide and the implementations it references. Reuse
`generate_world`, `validate_world`, `FloorMapRenderer` and the existing artifact
exporter rather than implementing another validation pipeline.

## Default configuration

Replace `NAME` with the registered recipe key:

```bash
pixi run gen-world -- --recipe NAME --seed 0 --out out/NAME
pixi run gen-world -- --recipe NAME --seed 1 --out out/NAME
pixi run gen-world -- --recipe NAME --seed 2 --out out/NAME
pixi run gen-maps -- --recipes NAME --seeds 3 --out out/NAME/floormaps
pixi run typecheck
pixi run test tests/test_recipes.py tests/test_determinism.py tests/test_oracle.py -k NAME
```

`gen-world` prints the actual instruction and writes `floor_map.png` and the
world dump beneath `out/NAME/<world_id>/`. Open the PNG and show it to the user;
also quote the actual `world.instruction.texts` and target entity id. A successful
generation may prune some goals: compare surviving goal ids with every required
destination, not merely `result.ok`.

For a confirmed ceiling choice, inspect the intended 3D views at the quality
used by the user. Check both the robot view and any requested overview, including
whether inspection-only hiding preserves the ceiling in the robot view. A floor
map or a quality preset that already omits architecture cannot establish that the
choice works in the intended renderer. Record the setting/control used and the
observed visibility; mark unperformed 3D checks pending.

Check initial target visibility and the perceptibility of each allowed
instruction cue using the agreed evaluation views/sensors, not the overview
alone. Inspect relevant spawn/seed cases and sign orientation, occlusion and
readability where applicable. Check requested junctions, dead ends or detours
with the existing path tools and previews. Verify coupled variation and any
agreed difficulty bounds across the seed/config matrix; distinguish structural
checks from measured agent performance.

For the detail/speed priority, record the actual supported rendering settings
and show a representative view for user review. If a speed target was agreed,
measure the specified workload and record hardware, settings and timing results.
Without a target, report the chosen tradeoff without inventing a performance
pass threshold. Mark checks requiring unavailable rendering or hardware pending.

## Config and fixed conditions

The generation CLI has no config override flag. Write a temporary Python check
under `out/NAME/` and run it with `pixi run python out/NAME/verify.py`. Import
`generate_world` from `waymark_sim.gen.generate` and pass each spec case's
overrides as its third argument. For every config case run every seed 0, 1 and 2.
Call `validate_world` with the world's configured `map_resolution`, assert
`ok`, and report `reasons` on failure. Verify required goal ids survived and
`world.goals[world.instruction.goal_index].entity_id` equals the requested target
when specified (first assert that `world.instruction` is present).

Use `scripts.gen_world.export_world_artifacts(world, out_root)` to export each
case; add the repo root to the temporary check's import search path if needed
to import `scripts`. Use separate case directories under `out/NAME/` so even
equivalent configs do not overwrite a prior result. For representative invalid
configs, assert the documented failure and record its message.

Implement the spec's fixed checks on entity ids, poses, category/names,
geometry, spawn, required routes and any other confirmed invariant. Compare
across seeds and supported config cases only where the spec requires equality;
for a config-relative invariant assert its geometric relation instead. Check raw
builder attempts as well when fixed conditions must survive retries. Verify
same-seed identity and that permitted variation stays within its agreed domain.
Check entity-footprint containment and unwanted overlaps explicitly: the shared
gate measures navigability, not every spatial intention or overlapping fixture.
Use the existing inflated occupancy grid/path tools for required routes.

Read the recipe guide's test enumeration checklist and run the applicable
individual tests when integration changes their lists. If a fixed-world intent
conflicts with common seed-variety tests, report the incompatibility to the user;
do not weaken those tests or conceal the failure.

## Review evidence

Save `out/NAME/review.md` with:

- Interview summary, confirmed intent and remaining uncertainties.
- Spec and recipe paths; integration files changed; manual edits preserved.
- One row per seed/config: overrides, generation/validation result, required
  goals and instruction target, fixed/variation/overlap/route checks, artifact path.
- Actual instruction texts and preview PNG paths; show the images in the chat.
- Automated command results and failures, including type checking and tests.
- User feedback and revisions. Mark user confirmation pending until received.

After changes to user documentation run:

```bash
pixi run -e docs docs-build --strict
pixi run -e docs docs-check-translations --strict
```

The feature's own acceptance test additionally needs a fresh clone in Claude
Code: confirm `/world-interview` completion/discovery, invoke it, and interview
“a small cafe with entrance, counter and toilet; navigate to the toilet”. Confirm
authentication/permissions at runtime, the YAML and Python outputs, registration,
seed/config checks, preview and actual instructions. Record that conversation's
summary and feedback. Automated file checks do not establish this result.
Do not commit until user testing and code review have happened.
