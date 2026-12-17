# SPDX-License-Identifier: Apache-2.0
"""Every tuned number of the VLM navigation pipeline, in one place."""

from __future__ import annotations

# -- planner ---------------------------------------------------------------------
# The grid the feasibility check reads must be inflated by exactly what the
# planner searches, or a target the check accepts is one A* then refuses.
PLANNER_MARGIN_METERS = 0.15

# -- controller (the values AStarOracle uses) ------------------------------------
PURSUIT_LOOKAHEAD_METERS = 0.5
PURSUIT_SPEED_FRACTION = 0.8
RECOVERY_STEPS = 5
RECOVERY_LINEAR_SPEED = -0.3
ARRIVAL_TOLERANCE_METERS = 0.2
HEADING_TOLERANCE_RADIANS = 0.1
TURN_GAIN = 2.0

# -- goal ------------------------------------------------------------------------
CAMERA_HORIZONTAL_FOV_DEGREES = 100.0
LANDMARK_REACHED_METERS = 1.0

# -- policy ----------------------------------------------------------------------
STALL_WINDOW_STEPS = 25
STALL_PROGRESS_METERS = 0.05
MAX_VLM_REQUESTS = 40
MAX_REGENERATIONS = 3

# -- VLM -------------------------------------------------------------------------
DECODING_TEMPERATURE = 0.0
