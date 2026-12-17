# Evaluation results

To try a small seed comparison first, see
[Compare seeds](user-guide.md#compare-seeds).

This run measures the existing privileged A* oracle on the five shipped recipes.
It uses the ground-truth pose, goal and occupancy grid, followed by line-of-sight
path smoothing and pure pursuit. It does not evaluate perception, instruction
understanding or real-world transfer. Nav2 and OmniVLA appear in the
[policy demos](policies.md#demos), but were not evaluated here.

## Measured results

On 2026-12-09, seeds **0–19 inclusive** were evaluated once per recipe, with no
recipe configuration overrides. All 100 episodes succeeded with zero recorded
collisions. The table on [Home](index.md#result) rounds mean SPL to four decimal
places; the [unaltered evaluation report](results/oracle-report.json) contains the
full precision, mean steps, collision totals and failed-seed lists. No failed
seeds were removed; every list is empty in this run.

These results cover this finite set of generated episodes. They do not establish
success on other seeds or configurations, nor compare policies. SPL of 1 does not
imply that the continuous driven path is an exact shortest path: the reference is
a discretized grid path, while the oracle smooths it and stops within the goal
radius.

## Reproduce the run

The recorded run used the lock file listed below. The report includes the Git commit,
whether the source had uncommitted changes, the seeds, the lock file hash and the
runtime versions.

```bash
pixi run --locked oracle-eval -- --seeds 20 --out out/research-summary-eval
```

The current checkout requires pixi 0.85.0 or newer. The runtime versions in the
table record the original measurement environment. The command writes
`out/research-summary-eval/report.json`. It also saves trajectory PNGs for failed
episodes; none were generated in this run. Use a fresh output directory when
repeating the command to avoid retaining artifacts from an earlier run.
`tests/test_oracle.py` checks the failed seeds and collision count for each recipe
and allows an absolute tolerance of 0.001 on mean SPL.

| Setting | Value used |
|---|---|
| Environment | `Linux-6.18.58.1-microsoft-standard-WSL2-x86_64-with-glibc2.39`, pixi `default` environment |
| Runtime | pixi 0.85.0; Python 3.12.13; NumPy 1.26.4; SciPy 1.17.1; Shapely 2.1.2; Gymnasium 1.3.0 |
| Lock file SHA-256 | `d682a0853593b3ed0b7d868fd6114b3dfbe0b58b62eae6b2a3e883414890d061` |
| Episode selection | All five registered recipes, one generated start/goal pair per seed, seeds 0–19 |
| Environment factory | `runners.make_env(recipe, camera=False, lang=None)`; no rendering, no image or instruction observations |
| Simulation | `dt=0.05 s`, `frame_skip=4` (0.2 s control period), at most 1,000 control steps; velocity limits 1.0 m/s and 2.0 rad/s |
| World defaults | Robot radius 0.30 m; occupancy resolution 0.05 m, except plaza 0.10 m; recipe defaults from the measured commit |
| Oracle | `runners.make_policy("astar", env=env)`; extra inflation margin 0.15 m, lookahead 0.5 m, pursuit maximum speed 0.8 m/s, recovery 5 steps |

The entry point and aggregation are defined in
[`scripts/run_oracle_eval.py`](https://github.com/CyberAgentAILab/waymark-sim/blob/main/scripts/run_oracle_eval.py).
Its factories are in
[`runners.py`](https://github.com/CyberAgentAILab/waymark-sim/blob/main/src/waymark_sim/runners.py),
with defaults in
[`config.py`](https://github.com/CyberAgentAILab/waymark-sim/blob/main/src/waymark_sim/config.py)
and the
[recipe registry and modules](https://github.com/CyberAgentAILab/waymark-sim/tree/main/src/waymark_sim/gen/recipes).
The
[A* oracle implementation](https://github.com/CyberAgentAILab/waymark-sim/blob/main/src/waymark_sim/oracle/astar_oracle.py)
specifies smoothing, pursuit and recovery.

## Metric definitions

An episode succeeds when the robot's XY distance to the goal is at most the
goal's radius (0.5 m for the generated goals). The loop ends on success or the
1,000-step limit; no explicit stop action or yaw match is required. These rules
are implemented by
[`WaymarkEnv`](https://github.com/CyberAgentAILab/waymark-sim/blob/main/src/waymark_sim/env/waymark_env.py).
Success rate is successes divided by all evaluated episodes for that recipe.

For each episode, let `L` be the reset-time `shortest_path_length`: the A* path
length from spawn to goal on the occupancy grid inflated by the robot radius
plus a 0.05 m margin (0.35 m total in this run)
(see
[`OccupancyGrid`](https://github.com/CyberAgentAILab/waymark-sim/blob/main/src/waymark_sim/maps/occupancy.py)).
Let `P` be the sum of XY displacements between successive true poses at control
steps. The evaluator computes `SPL = L / max(P, L)` on success with positive `L`,
and zero otherwise (including a missing reference length). Mean SPL averages
these values over **all 20 episodes**, including failures as zero. This matches
the shipped evaluator rather than substituting a test threshold or a different
reference path definition.
