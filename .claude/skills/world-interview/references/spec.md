# Recipe specification

This YAML describes user intent and constraints for Claude to implement in
Python. No runtime reads it and no JSON Schema is supplied. The fixed world
document schema describes another format; do not attach it to these specs.
The Python contract lives only in `docs/development/adding-a-recipe.md`.

Copy the template to `specs/<name>.yaml`. Replace all angle-bracket placeholders
using confirmed answers or derived technical choices. `null` means unresolved,
not an instruction to invent a default; resolve it before implementation.
Empty lists mean the user confirmed there are no constraints in that section.
Extend a section when needed to express the interview; do not build a parser.

```yaml
spec_version: 1
name: <unique_python_module_and_registry_key>
purpose: <research_goal>
evaluation: <what_success_measures>
observation:
  views_and_sensors: []  # Confirm evaluation views/sensors and inspection views.
  initial_target_visibility: <visible_hidden_or_unconstrained_with_reason>
instruction:
  intent: <requested_navigation_task>
  target_entity_id: <stable_landmark_id_or_null_if_unrestricted>
  lang: <en_or_ja>
  allowed_cues: []  # Confirm colour, signs, names, spatial relations, etc.
facility:
  description: <kind_and_scale>
  areas: []  # Each: id, names (en/ja), relative placement and role.
fixed:
  - id: <invariant_id>
    intent: <what_must_not_change>
    verification: <check_across_seeds_configs_and_retries>
variation:
  - concern: <what_may_change>
    driver: <seed_or_config_key>
    constraints: <allowed_domain_and_preserved_relationships>
    coupling: <what_may_vary_together_and_what_must_remain_stable>
config:
  defaults: {}  # All agreed knobs, including pipeline keys used by the recipe.
  supported_ranges: {}  # Inclusive/exclusive bounds and units; enums if finite.
  invalid_combinations: []
landmarks:
  - id: <stable_id>
    category: <from_live_catalog>
    names: {en: <english_name>, ja: <japanese_name>}
    placement: <relative_position_and_front_facing_direction>
    geometry: <derived_size_and_placement_rule_in_metres>
    appearance: <catalog_colour_choice_or_other_confirmed_style>
obstacles: []  # Non-landmark furniture, clutter and collision constraints.
routes: []  # Connections, clearance, blockages and intended route choices.
difficulty: <navigation_challenge_and_whether_to_keep_it_comparable_across_seeds>
spawn:
  placement: <fixed_or_variable_rule>
  orientation: <fixed_or_variable_rule_in_radians>
appearance:
  ceiling:
    required: null  # Confirm true/false for indoor scenes; explain if inapplicable.
    inspection: <needed_views_and_whether_to_hide_ceiling_only_for_inspection>
  detail_priority: <realism_speed_or_balance_and_essential_details>
  # Add floor, lighting and derived supported rendering settings.
verification:
  seeds: [0, 1, 2]
  config_cases: []  # Named cases with overrides; min/max and coupled boundaries.
  fixed_checks: []  # Link invariant ids to measurable assertions.
  variation_checks: []  # Check allowed domains and required variety.
  invalid_cases: []  # Overrides expected to fail clearly, with reasons.
  observation_checks: []  # Initial visibility and perceptibility of allowed cues.
  difficulty_checks: []  # Route choices and agreed comparability across seeds.
  performance_checks: []  # Agreed speed targets/settings; no invented threshold.
unresolved: []
```

Record relative intent separately from the derived geometric rule, so a later
change of dimensions does not erase why the rule exists. Include explicit config
cases even when there are no variable knobs (one default case with `{}`
overrides). Boundaries should include coupled constraints such as the narrowest
supported room with the largest supported robot and furniture count. Record which
cases are representative; do not call sampling an exhaustive proof.

Keep the ceiling decision in `appearance` and record the supported rendering
mechanism as a derived implementation choice. Add a verification expectation for
the intended 3D views; a floor-map PNG alone cannot verify ceiling visibility.
For an existing spec without this section, ask rather than infer the answer.

Record how the agreed evaluation views/sensors, instruction cues, route challenge
and detail/speed priority will be checked. Convert subjective difficulty into
reviewable expectations with the user; do not claim a layout metric proves agent
performance. Numerical speed targets are optional. If one is agreed, record the
hardware, workload and rendering settings needed to interpret a measurement.

For a cafe, an interview might establish an entrance, a counter at the back,
a toilet to the entrance's right and the toilet as destination. That sentence
alone does not settle dimensions, viewpoint for “right”, the toilet's category,
names, passage width, spawn or variable furniture count: ask about unresolved
intent and propose the geometry. No cafe recipe is installed by this skill.
