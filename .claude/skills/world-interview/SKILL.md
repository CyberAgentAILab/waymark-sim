---
name: world-interview
description: Interview the user to create or update a waymark-sim world recipe. Capture intent and fixed/variable constraints in a YAML spec, generate and integrate Python, then validate and show previews and instructions.
argument-hint: "[world name or existing specs/<name>.yaml]"
---

# Interview a world into a recipe

Work from the repository root. Read `CLAUDE.md` and
`docs/development/adding-a-recipe.md` before implementation; the latter owns
the Python recipe contract and integration checklist. Read
[the spec reference](references/spec.md) and [verification](references/verification.md).
Use existing pixi tasks. Do not create a YAML compiler, loader or runtime.

## 1. Establish intent

Read the request and any supplied spec/recipe first. For an update, read both
files and their git diffs before asking questions. Keep a brief ledger of
answered questions, unresolved points and proposed implementation choices.

Use AskUserQuestion for the interview, in small rounds whose prerequisites
are settled. Ask only unanswered questions. Start with the research purpose,
evaluation target and intended instruction destination. Then confirm the views
and sensors used for evaluation (for example robot RGB, LiDAR or an overview),
whether the destination may be visible from spawn or must be discovered, and
which cues instructions may use (colour, signs, names or spatial relations).
Explain how these choices affect visibility, identifiability and task difficulty.
Then cover:

1. Facility, scale, areas and their relative positions (for example, the toilet
   to the right of the entrance, the counter at the back).
2. What must remain fixed across seeds; what varies with seed or config;
   parameter defaults, supported ranges and invalid combinations. Clarify which
   variations may occur together, which labels/colours remain stable when layout
   changes, and whether difficulty should stay comparable across seeds.
3. Landmark categories, stable ids, English/Japanese names, destination and
   disambiguation intent. Run `pixi run catalog -- --json` and select only
   categories in that output. Explain plausible choices in the user's terms.
4. Obstacles, passages and required routes, spawn location/orientation rules.
   Ask whether routes should be direct or include junctions, dead ends or detours;
   connectivity alone does not establish the intended navigation challenge.
5. Appearance, colours and language. For indoor scenes, ask whether a ceiling
   is needed and whether the user needs to inspect the interior from above.
   Explain that a ceiling can obscure the 3D overview; distinguish omitting it
   from hiding it only in an inspection view. Reuse an explicit answer rather
   than asking again.
6. Visual detail versus speed. Ask whether the priority is realistic appearance,
   fast repeated evaluation or a balance, and which details are essential.
   Explain effects on rendering cost and visual occlusion. Derive supported
   quality/settings yourself; ask for a numerical speed target only if it matters
   to the user's purpose.

Adapt follow-up depth to the evaluation purpose and reuse already answered
questions. Confirm views/sensors, initial visibility, instruction cues and the
visual-detail/speed priority; do not turn every example into a mandatory feature.

Ask about intent, not coordinates. Derive coordinates, orientation, footprint
sizes, clearance and routes yourself. Present proposed technical choices
alongside their effect on the requested experience. Do not silently settle
unresolved intent or copy template examples as the user's answers. If the
request is infeasible, explain the conflict and ask which intention may change.

## 2. Capture the specification

Use `specs/<name>.yaml`, following the reference template. Choose an unused
Python module name and registry key; check for collisions before writing.
Record confirmed intent, fixed invariants, allowed variation, config boundaries,
and concrete verification expectations. Summarize them to the user and resolve
remaining intent questions before generating Python. YAML is the source of
intent and constraints; it is a design document that Claude reads, not an input
accepted by `world-document` or its JSON Schema.

## 3. Generate and integrate

Generate `src/waymark_sim/gen/recipes/<name>.py` using the recipe guide's
`build(seed, cfg, attempt) -> World` contract and existing helpers. Follow its
required checklist, including the registry import, mypy file allow-list,
applicable test enumerations, floor appearance and bilingual documentation.
Reuse catalog categories; do not add categories to accommodate the interview.
If a specific entity must be the instruction destination, use its stable id as
`instruction_target` in config and verify the resulting instruction targets it.

Resolve the ceiling choice against the current renderer before implementation.
A recipe without ceiling entities can still receive a render-time ceiling.
Inspect supported world config and viewer controls; do not invent a config key
or set `outdoor` merely to remove an indoor ceiling, since it also changes
lighting, sky and fog. If the confirmed choice needs unsupported behavior,
explain the gap and resolve the implementation scope with the user.

Translate each fixed invariant and each variation rule into a check. A fixed
position must survive retries as well as seed changes; use separate named RNG
streams only for permitted variation. Follow the guide for clutter, reachable
goals and supported config checks. Do not change shared validation or weaken
existing tests to admit a requested layout. A permanently fixed spawn/geometry
can conflict with seed-variety tests: expose that conflict instead of claiming
that the common suite passes.

## 4. Verify, show and revise

Follow the verification reference for seeds 0, 1 and 2 and representative config
boundaries. Repair overlap, clearance, route and other technical failures
without changing confirmed intent. If repairing requires changing intent,
return to AskUserQuestion. Show the actual preview PNGs and generated instruction
texts to the user, including the requested destination. Ask whether the result
matches their intent; revise the YAML and Python together and repeat checks.

Keep generated worlds, previews, temporary verification scripts and the review
record under `out/<name>/`. Record the interview summary, spec/recipe paths,
seed/config matrix, fixed-condition results, command failures and user feedback.
Distinguish automated checks from human confirmation. Never mark an unseen
preview, unrun seed/config case or unperformed user test as passed.

## 5. Updating an existing recipe

Interview the change intent after reading the existing YAML, Python and diffs.
Compare the implementation with the spec and identify manual Python edits.
Explain conflicts before replacing code; preserve edits unrelated to the
requested change. If provenance is unclear, ask the user to resolve the conflict.
Update the YAML's confirmed intent, make a focused Python change, and rerun the
verification matrix including unchanged fixed conditions. There is no automatic
bidirectional synchronization. Follow repository review rules: do not commit
before user testing and code review, and do not merge automatically.
