# SPDX-License-Identifier: Apache-2.0
"""Shared env / policy / ROS-bridge construction for the entry-point scripts.

One place for the wiring that used to be copy-pasted across run_sim.py,
run_omnivla_eval.py, run_oracle_eval.py and ros/run_bridge.py. Kept
torch- and ros-free at import time: the omnivla policy, the render config,
and rclpy/SimBridge are all imported lazily so the sim core stays lean and
the default env never pulls torch (cf. policy/__init__.py's lazy __getattr__).
"""

from __future__ import annotations

from typing import Any, NamedTuple

from waymark_sim.config import ObsConfig, SimConfig
from waymark_sim.env import WaymarkEnv


def make_env(
    recipe: str = "supermarket",
    *,
    camera: bool = True,
    policy: str | None = None,
    max_lin_vel: float | None = None,
    lang: str | None = "en",
    quality: str = "high",
) -> WaymarkEnv:
    """Build a WaymarkEnv.

    camera=True attaches a RenderConfig. OmniVLA gets front_rgb/goal_rgb in
    the observation dict each step. VLM renders a front frame when it queries
    the model. The viewer can render on demand via WaymarkEnv.camera_frame. max_lin_vel
    defaults to 0.5 for OmniVLA (its trained/deployed regime; the env's
    waypoint pursuit would otherwise overshoot the ~0.7 m chunk at 1.0 m/s)
    and 1.0 otherwise.
    """
    obs_config = ObsConfig()
    render_config = None
    if camera:
        from waymark_sim.render.config import RenderConfig

        render_config = RenderConfig(quality=quality)
        camera_obs = policy == "omnivla"
        obs_config = ObsConfig(front_rgb=camera_obs, goal_rgb=camera_obs, instruction=True)
    if max_lin_vel is None:
        max_lin_vel = 0.5 if policy == "omnivla" else 1.0
    return WaymarkEnv(
        recipe=recipe,
        obs_config=obs_config,
        render_config=render_config,
        sim_config=SimConfig(max_lin_vel=max_lin_vel),
        lang=lang,
    )


def setup_ros_bridge(env: WaymarkEnv, export_map):
    """Export the occupancy grid for Nav2, init rclpy, and wrap env in a
    SimBridge. Lazy ROS import: only reachable in the ros/full envs."""
    import rclpy

    from waymark_sim.ros.bridge import SimBridge

    env.get_occupancy_grid().save_ros(export_map)
    print(f"exported map to {export_map}/map.yaml (start Nav2: pixi run -e full nav2)")
    if not rclpy.ok():
        rclpy.init()
    return SimBridge(env)


class PolicyOptions(NamedTuple):
    """What a policy reads besides the env or the bridge; each name uses only its own."""

    checkpoint: str | None = None
    goal_modality: str = "pose"
    replan_every: int = 2
    # A vlm_nav.settings.VLMNavOptions, which this module cannot name at import time;
    # None means its defaults.
    vlm_options: Any = None


def _build_astar(env, _bridge, _options: PolicyOptions):
    from waymark_sim.oracle.astar_oracle import AStarOracle

    return AStarOracle(env)


def _build_omnivla(_env, _bridge, options: PolicyOptions):
    from waymark_sim.policy import OmniVLAPolicy

    return OmniVLAPolicy(
        checkpoint=options.checkpoint,
        goal_modality=options.goal_modality,
        replan_every=options.replan_every,
    )


def _build_vlm(env, _bridge, options: PolicyOptions):
    from waymark_sim.policy.vlm_nav.policy import build_policy
    from waymark_sim.policy.vlm_nav.settings import VLMNavOptions

    return build_policy(env, options.vlm_options or VLMNavOptions())


def _build_nav2_plan(_env, bridge, _options: PolicyOptions):
    from waymark_sim.ros.nav2_plan_oracle import Nav2PlanOracle

    return Nav2PlanOracle(bridge)


def _build_nav2_closed(_env, bridge, _options: PolicyOptions):
    from waymark_sim.ros.nav2_cl_oracle import Nav2ClosedLoopOracle

    return Nav2ClosedLoopOracle(bridge)


_POLICY_BUILDERS = {
    "astar": _build_astar,
    "omnivla": _build_omnivla,
    "vlm": _build_vlm,
    "nav2-plan": _build_nav2_plan,
    "nav2-closed": _build_nav2_closed,
}
POLICIES = tuple(_POLICY_BUILDERS)


def make_policy(
    name: str,
    *,
    env: WaymarkEnv | None = None,
    bridge=None,
    options: PolicyOptions | None = None,
):
    """Construct a policy by name. astar/omnivla/vlm take env; nav2-* take bridge.
    Torch (omnivla), openai (vlm) and ROS (nav2-*) imports are deferred to call time."""
    builder = _POLICY_BUILDERS.get(name)
    if builder is None:
        raise ValueError(f"unknown policy {name!r} (choose from {POLICIES})")
    return builder(env, bridge, options or PolicyOptions())
