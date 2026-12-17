# SPDX-License-Identifier: Apache-2.0
"""The JSON schema a VLM answer is constrained to.

`rationale` comes first on purpose: constrained decoding writes keys in schema
order, and with the numbers first the model committed to x=y=0 before it had
said where it meant to go. Reasoning first, then the pose it argued for.
"""

from __future__ import annotations

from typing import Final

from waymark_sim.policy.vlm_nav.clients import JsonObject

POSE_SCHEMA_NAME: Final = "posenav_pose"

POSE_SCHEMA: Final[JsonObject] = {
    "type": "object",
    "properties": {
        "rationale": {"type": "string"},
        "x": {"type": "number", "description": "metres forward of the robot"},
        "y": {"type": "number", "description": "metres to the robot's left"},
        "theta": {"type": "number", "description": "heading change, radians, CCW positive"},
        "arrived": {"type": "boolean"},
    },
    "required": ["rationale", "x", "y", "theta", "arrived"],
    "additionalProperties": False,
}
