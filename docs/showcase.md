# Examples and research

These examples are maintained by the waymark-sim project and already appear in
this documentation. They show possible uses of the simulator; they are not
reports of adoption by external teams. Follow each source for its artifacts,
requirements and reproduction conditions.

## Project examples

### Choose scenes for a navigation experiment

Compare the five shipped recipes before choosing an experimental setting. The
[recipe examples](recipes.md) pair a floor map, robot-view image and generated
instruction for each scene, using each recipe's listed seed and shared rendering settings. They
exercise procedural generation and camera rendering, with commands and a
machine-readable manifest for reproducing the images.

### Check an oracle baseline

The [recorded A* evaluation](results.md) exercises generated episodes and
closed-loop navigation across all five recipes. Its outputs include an
[unaltered JSON report](results/oracle-report.json), metric definitions and the
measured implementation and configuration.

The oracle uses ground-truth pose, goal and occupancy. This finite run checks
planning and control; it does not measure image or instruction understanding,
compare learned policies or establish real-world transfer.

### Connect navigation policies

The [policy demos](policies.md#demos) contain project-produced clips of A*,
Nav2 closed-loop control and OmniVLA in the supermarket. They illustrate the
shared policy interface, the ROS bridge and waypoint actions. The source page
links the GIF/MP4 artifacts and gives the capture tasks and environment
requirements.

These clips are integration examples, not a comparative benchmark. In the
OmniVLA clip the model receives a **pose goal**; the displayed language caption
does not mean that this run evaluates language-conditioned navigation. Nav2 and
OmniVLA are not part of the recorded A* evaluation above.

## Research reference

The CoRS study used waymark-sim for its path-planning experiments.
See [Commonsense-Grounded Path Planning from Abstract Instructions](https://arxiv.org/abs/2609.22813)
and the [citation details](citing.md).

## Suggest an example

[Open an issue](https://github.com/CyberAgentAILab/waymark-sim/issues/new) with
the purpose, simulator features used, outputs and an accessible original source.
For a paper, include its publication link; for a project demo, identify it as
such. Confirm that the text and media may be linked or published, and give the
recipe, policy, code revision and relevant reproduction conditions when available.
