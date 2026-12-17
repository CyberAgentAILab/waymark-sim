# SPDX-License-Identifier: Apache-2.0
"""Learned policies. `OmniVLAPolicy` and `VLMNavPolicy` are exported lazily so that
importing this package never pulls torch or openai (the sim core and default env
stay free of both)."""

from __future__ import annotations

__all__ = ["OmniVLAPolicy", "VLMNavPolicy"]


def __getattr__(name: str):
    if name == "OmniVLAPolicy":
        from waymark_sim.policy.omnivla_policy import OmniVLAPolicy

        return OmniVLAPolicy
    if name == "VLMNavPolicy":
        from waymark_sim.policy.vlm_nav.policy import VLMNavPolicy

        return VLMNavPolicy
    raise AttributeError(name)
