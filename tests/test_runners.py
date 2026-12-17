# SPDX-License-Identifier: Apache-2.0
"""`runners.make_policy`: which constructor each policy name reaches, and what stays lazy."""

import subprocess
import sys
from types import SimpleNamespace
from typing import NamedTuple

import pytest

from waymark_sim import runners
from waymark_sim.policy.vlm_nav.settings import Thinking, VLMNavOptions

ENV = object()
BRIDGE = object()


class Construction(NamedTuple):
    """One row of the decision table: a name, the callable it must reach, and with what."""

    policy: str
    module: str
    attribute: str
    args: tuple
    kwargs: dict


CONSTRUCTIONS = [
    Construction("astar", "waymark_sim.oracle.astar_oracle", "AStarOracle", (ENV,), {}),
    Construction(
        "omnivla",
        "waymark_sim.policy",
        "OmniVLAPolicy",
        (),
        {"checkpoint": None, "goal_modality": "pose", "replan_every": 2},
    ),
    Construction(
        "vlm", "waymark_sim.policy.vlm_nav.policy", "build_policy", (ENV, VLMNavOptions()), {}
    ),
    Construction("nav2-plan", "waymark_sim.ros.nav2_plan_oracle", "Nav2PlanOracle", (BRIDGE,), {}),
    Construction(
        "nav2-closed", "waymark_sim.ros.nav2_cl_oracle", "Nav2ClosedLoopOracle", (BRIDGE,), {}
    ),
]


def recording_constructor(*args, **kwargs) -> SimpleNamespace:
    return SimpleNamespace(args=args, kwargs=kwargs)


def stub_module(monkeypatch, module: str, attribute: str) -> None:
    """Stand in for a lazily imported module, so no name here needs torch, openai or ROS."""
    monkeypatch.setitem(sys.modules, module, SimpleNamespace(**{attribute: recording_constructor}))


def test_the_table_covers_every_policy_name():
    assert sorted(row.policy for row in CONSTRUCTIONS) == sorted(runners.POLICIES)


@pytest.mark.parametrize("row", CONSTRUCTIONS, ids=lambda row: row.policy)
def test_a_name_reaches_its_constructor(monkeypatch, row):
    stub_module(monkeypatch, row.module, row.attribute)
    built = runners.make_policy(row.policy, env=ENV, bridge=BRIDGE)
    assert built.args == row.args
    assert built.kwargs == row.kwargs


def test_options_reach_the_policy_that_reads_them(monkeypatch):
    stub_module(monkeypatch, "waymark_sim.policy", "OmniVLAPolicy")
    options = runners.PolicyOptions(checkpoint="ckpt", goal_modality="image", replan_every=5)
    built = runners.make_policy("omnivla", options=options)
    assert built.kwargs == {"checkpoint": "ckpt", "goal_modality": "image", "replan_every": 5}


def test_vlm_options_reach_the_vlm_policy(monkeypatch):
    stub_module(monkeypatch, "waymark_sim.policy.vlm_nav.policy", "build_policy")
    vlm_options = VLMNavOptions(thinking=Thinking.ON)
    built = runners.make_policy(
        "vlm", env=ENV, options=runners.PolicyOptions(vlm_options=vlm_options)
    )
    assert built.args == (ENV, vlm_options)


def test_an_unknown_name_says_which_names_exist():
    choices = "('astar', 'omnivla', 'vlm', 'nav2-plan', 'nav2-closed')"
    with pytest.raises(ValueError) as raised:
        runners.make_policy("bogus")
    assert str(raised.value) == f"unknown policy 'bogus' (choose from {choices})"


def test_importing_runners_loads_no_heavy_dependency():
    code = (
        "import sys; import waymark_sim.runners; "
        "sys.exit(any(name in sys.modules for name in ('torch', 'openai', 'rclpy')))"
    )
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0
