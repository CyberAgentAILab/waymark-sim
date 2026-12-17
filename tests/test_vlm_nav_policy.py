# SPDX-License-Identifier: Apache-2.0
"""The policy's decisions, driven by a scripted VLM on a small world with no renderer.

The caps (40 requests, 3 regenerations) and the stall window (25 steps without
progress, so the 26th command) are written here as literals, not imported, so a
changed constant fails a test.
"""

import dataclasses
from collections.abc import Callable
from typing import Any, NamedTuple

import numpy as np
import pytest

from waymark_sim.config import ObsConfig
from waymark_sim.core.types import GoalSpec, Instruction
from waymark_sim.env.waymark_env import WaymarkEnv
from waymark_sim.policy.vlm_nav.clients import (
    ContentPart,
    JsonObject,
    TokenUsage,
    VLMError,
    VLMReply,
)
from waymark_sim.policy.vlm_nav.policy import VLMNavPolicy
from waymark_sim.policy.vlm_nav.settings import MapCondition, VLMNavOptions

# The robot spawns at (2, 2) facing +x; the box's footprint is x 6..8, y 6.5..7.5.
INSIDE_THE_BOX = {"x": 5.0, "y": 5.0, "theta": 0.0}
TWO_METRES_AHEAD = {"x": 2.0, "y": 0.0, "theta": 0.0}
TURN_ON_THE_SPOT = {"x": 0.0, "y": 0.0, "theta": 1.0}
INSTRUCTION = "Go to the box."
FAR_GOAL = (9.0, 9.0, 0.0)
USAGE = TokenUsage(input=1000, cached=0, output=100, reasoning=None)
CAMERA = lambda: b"\x89PNG-frame"  # noqa: E731


class ScriptedVLM(NamedTuple):
    """A VLM and the list of every prompt it has been sent."""

    model: str
    ask: Callable[..., VLMReply]
    prompts: list[str]


def scripted_vlm(pose_answer: Callable[[int], dict[str, Any]]) -> ScriptedVLM:
    """A VLM whose answers come from `pose_answer(call index)`."""
    prompts: list[str] = []

    def ask(parts: list[ContentPart], schema: Any, schema_name: str, max_sends: int) -> VLMReply:
        call = len(prompts)
        prompts.append("\n".join(part.text for part in parts if part.text))
        answer = {"rationale": f"scripted {call}", "arrived": False, **pose_answer(call)}
        return VLMReply(answer, None, USAGE, 0.5)

    return ScriptedVLM("scripted", ask, prompts)


class Run(NamedTuple):
    env: WaymarkEnv
    policy: VLMNavPolicy
    vlm: ScriptedVLM
    info: dict


def started(toy_world, pose_answer, goal=FAR_GOAL) -> Run:
    instruction = Instruction(text=INSTRUCTION, texts={"en": INSTRUCTION})
    world = dataclasses.replace(
        toy_world, instruction=instruction, goals=[GoalSpec(pose=goal, radius=0.5)]
    )
    env = WaymarkEnv(recipe=world.recipe, world=world, obs_config=ObsConfig(lidar=False))
    obs, info = env.reset()
    vlm = scripted_vlm(pose_answer)
    policy = VLMNavPolicy(env, vlm, MapCondition.NONE, camera=CAMERA)
    policy.reset(obs, info)
    return Run(env, policy, vlm, info)


def driven(run: Run, steps: int) -> tuple[Run, list[np.ndarray]]:
    """`steps` control steps through the real env, and the commands they issued."""
    info, commands = run.info, []
    for _ in range(steps):
        command = run.policy({}, info)
        _obs, _reward, _terminated, _truncated, info = run.env.step(command)
        commands.append(command)
    return run._replace(info=info), commands


def test_the_body_frame_answer_becomes_the_world_target(toy_world):
    run, _ = driven(started(toy_world, lambda _: TWO_METRES_AHEAD), 1)
    assert run.policy.planned_path[-1] == pytest.approx((4.0, 2.0))


def test_the_vlm_is_asked_once_per_drive_rather_than_every_step(toy_world):
    run, _ = driven(started(toy_world, lambda _: TWO_METRES_AHEAD), 5)
    assert len(run.vlm.prompts) == 1


def test_reaching_the_full_pose_asks_again(toy_world):
    answers = [TWO_METRES_AHEAD, TURN_ON_THE_SPOT]
    run, _ = driven(started(toy_world, lambda call: answers[min(call, 1)]), 40)
    assert len(run.vlm.prompts) >= 2
    assert run.env.true_pose[0] == pytest.approx(4.0, abs=0.25)
    assert "you chose (x=+2.00 m, y=+0.00 m, theta=+0.00 rad)" in run.vlm.prompts[1]


def test_a_refused_pose_is_asked_again_three_times_with_the_reason(toy_world):
    run, commands = driven(started(toy_world, lambda _: INSIDE_THE_BOX), 1)
    prompts = run.vlm.prompts
    assert len(prompts) == 4
    assert "planner refused" not in prompts[0]
    assert prompts[3].count("inside an obstacle") == 3
    np.testing.assert_array_equal(commands[0], [0.0, 0.0])


def test_every_refusal_counts_toward_the_40_request_cap(toy_world):
    run, commands = driven(started(toy_world, lambda _: INSIDE_THE_BOX), 15)
    assert len(run.vlm.prompts) == 40
    assert not np.any(commands)
    assert run.env.true_pose[:2] == pytest.approx((2.0, 2.0))


def test_a_decision_near_the_cap_never_overshoots_it(toy_world):
    # 38 feasible answers leave room for only 2 of a refused decision's 4 attempts.
    def answer(call: int) -> dict[str, float]:
        return TURN_ON_THE_SPOT if call < 38 else INSIDE_THE_BOX

    run, _ = driven(started(toy_world, answer), 400)
    assert len(run.vlm.prompts) == 40


def test_retried_sends_count_toward_the_40_request_cap(toy_world):
    """Every answer took 3 sends, so 14 answers would be 42: the 14th may only spend 1."""
    budgets: list[int] = []
    run = started(toy_world, lambda _: INSIDE_THE_BOX)
    plain_ask = run.vlm.ask

    def ask(parts: list[ContentPart], schema: Any, schema_name: str, max_sends: int) -> VLMReply:
        budgets.append(max_sends)
        return plain_ask(parts, schema, schema_name, max_sends)._replace(sends=min(3, max_sends))

    run.policy.vlm = run.vlm._replace(ask=ask)
    run.policy.reset({}, run.info)
    driven(run, 15)
    assert budgets[0] == 40
    assert budgets[-1] == 1
    assert sum(min(3, budget) for budget in budgets) == 40


def test_a_drive_without_progress_stalls_into_a_new_question(toy_world):
    run = started(toy_world, lambda _: TWO_METRES_AHEAD)
    # Standing still by construction: the commands are never applied to the env.
    calls_per_step = []
    for _ in range(53):
        run.policy({}, run.info)
        calls_per_step.append(len(run.vlm.prompts))
    # The stall fires on the 26th command without progress.
    assert calls_per_step.index(2) == 26
    assert calls_per_step.index(3) == 52


def test_a_collision_during_a_drive_backs_off(toy_world):
    run, _ = driven(started(toy_world, lambda _: TWO_METRES_AHEAD), 2)
    command = run.policy({}, {**run.info, "collision": True})
    np.testing.assert_array_equal(command, np.array([-0.3, 0.0], dtype=np.float32))


def test_a_collision_from_before_the_drive_does_not_back_off(toy_world):
    run = started(toy_world, lambda _: TWO_METRES_AHEAD)
    command = run.policy({}, {**run.info, "collision": True})
    assert command[0] > 0.0


def test_arrived_holds_with_no_more_requests(toy_world):
    run, commands = driven(started(toy_world, lambda _: {**TWO_METRES_AHEAD, "arrived": True}), 5)
    assert len(run.vlm.prompts) == 1
    assert not np.any(commands)
    assert run.policy.planned_path is None


def test_arrived_on_an_unreachable_pose_is_not_regenerated(toy_world):
    run, _ = driven(started(toy_world, lambda _: {**INSIDE_THE_BOX, "arrived": True}), 3)
    assert len(run.vlm.prompts) == 1


def test_env_success_holds_with_no_more_requests(toy_world):
    run = started(toy_world, lambda _: TWO_METRES_AHEAD, goal=(2.0, 2.0, 0.0))
    assert run.info["success"]
    run, commands = driven(run, 3)
    assert run.vlm.prompts == []
    assert not np.any(commands)


def test_a_new_instruction_starts_over_with_no_history(toy_world):
    run, _ = driven(started(toy_world, lambda _: {**TWO_METRES_AHEAD, "arrived": True}), 2)
    run.env.apply_command({"type": "set_instruction", "text": "Go to the door."})
    run, _ = driven(run, 2)
    assert len(run.vlm.prompts) == 2
    assert "Goal: Go to the door." in run.vlm.prompts[1]
    assert "none yet" in run.vlm.prompts[1]


def test_a_new_instruction_ignores_success_at_the_old_goal(toy_world):
    run = started(toy_world, lambda _: TWO_METRES_AHEAD, goal=(2.0, 2.0, 0.0))
    run.env.apply_command({"type": "set_instruction", "text": "Go to the door."})
    run, _ = driven(run._replace(info={**run.info, **run.env.instruction_info()}), 1)
    assert len(run.vlm.prompts) == 1


def failing_after(answers: int) -> Callable[[int], JsonObject]:
    """Refused poses for the first `answers` requests, then a backend failure."""

    def answer(call: int) -> JsonObject:
        if call >= answers:
            raise VLMError("Qwen failed: APIConnectionError")
        return INSIDE_THE_BOX

    return answer


def test_a_failed_vlm_holds_with_the_reason(toy_world):
    run, commands = driven(started(toy_world, failing_after(0)), 3)
    assert len(run.vlm.prompts) == 1
    assert not np.any(commands)
    assert run.policy.failure == "Qwen failed: APIConnectionError"
    assert run.policy.hold_reason == "the VLM request failed: Qwen failed: APIConnectionError"


def test_a_failure_mid_decision_keeps_the_answers_before_it(toy_world, capsys):
    run, _ = driven(started(toy_world, failing_after(2)), 1)
    assert run.policy.failure is not None
    assert capsys.readouterr().out.count("inside an obstacle") == 2


def test_a_new_instruction_recovers_from_a_failure(toy_world):
    run, _ = driven(started(toy_world, failing_after(0)), 2)
    run.env.apply_command({"type": "set_instruction", "text": "Go to the door."})
    run.policy.vlm = scripted_vlm(lambda _: TWO_METRES_AHEAD)
    run, commands = driven(run._replace(info={**run.info, **run.env.instruction_info()}), 1)
    assert run.policy.failure is None
    assert run.policy.hold_reason is None
    assert np.any(commands)


def test_nothing_is_held_while_driving(toy_world):
    run, _ = driven(started(toy_world, lambda _: TWO_METRES_AHEAD), 2)
    assert run.policy.hold_reason is None
    assert run.policy.failure is None


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param({"y": 0.0, "theta": 0.0}, id="missing-x"),
        pytest.param({"x": "ahead", "y": 0.0, "theta": 0.0}, id="text-x"),
        pytest.param({"x": None, "y": 0.0, "theta": 0.0}, id="null-x"),
        pytest.param({"x": float("nan"), "y": 0.0, "theta": 0.0}, id="nan-x"),
        pytest.param({"x": 1.0, "y": float("inf"), "theta": 0.0}, id="infinite-y"),
        pytest.param({"x": 10**400, "y": 0.0, "theta": 0.0}, id="overflowing-x"),
        pytest.param({**TWO_METRES_AHEAD, "arrived": "false"}, id="text-arrived"),
    ],
)
def test_an_answer_outside_the_schema_holds_rather_than_raises(toy_world, answer):
    run, commands = driven(started(toy_world, lambda _: answer), 2)
    assert len(run.vlm.prompts) == 1
    assert not np.any(commands)
    assert "no usable" in str(run.policy.failure)


def test_an_absurdly_distant_pose_is_refused_not_a_crash(toy_world):
    run, _ = driven(started(toy_world, lambda _: {"x": 1e300, "y": 0.0, "theta": 0.0}), 1)
    assert len(run.vlm.prompts) == 4
    assert run.policy.failure is None


def test_a_failure_never_quotes_the_models_answer(toy_world):
    run, _ = driven(started(toy_world, lambda _: {"x": "<model text>", "y": 0, "theta": 0}), 1)
    assert "<model text>" not in str(run.policy.hold_reason)


def test_reset_starts_a_fresh_episode(toy_world):
    run, _ = driven(started(toy_world, lambda _: INSIDE_THE_BOX), 15)
    obs, info = run.env.reset()
    run.policy.reset(obs, info)
    run, _ = driven(run._replace(info=info), 1)
    assert len(run.vlm.prompts) == 44
    assert "none yet" in run.vlm.prompts[-1]


def test_the_map_condition_reaches_the_prompt(toy_world):
    run = started(toy_world, lambda _: TWO_METRES_AHEAD)
    policy = VLMNavPolicy(run.env, run.vlm, MapCondition.RAW_YAML, camera=CAMERA)
    policy.reset({}, run.info)
    policy({}, run.info)
    assert "The world file of this building follows" in run.vlm.prompts[-1]
    assert "box_0" in run.vlm.prompts[-1]


def test_the_prompt_never_shows_the_map_frame_position(toy_world):
    run, _ = driven(started(toy_world, lambda _: TWO_METRES_AHEAD), 1)
    assert "x=+0.00 m, y=+0.00 m" in run.vlm.prompts[0]
    assert "x=+2.00 m, y=+2.00 m" not in run.vlm.prompts[0]


def test_no_camera_is_refused_at_construction(toy_world):
    env = WaymarkEnv(recipe=toy_world.recipe, world=toy_world, obs_config=ObsConfig(lidar=False))
    with pytest.raises(ValueError, match="needs a camera"):
        VLMNavPolicy(env, scripted_vlm(lambda _: TWO_METRES_AHEAD), MapCondition.NONE)


def on_generated_world(pose_answer) -> Run:
    """Supermarket seed 0: the env says "Please go to the frozen food shelf next to the
    produce shelf."; mapless-vlm-nav's episode for this landmark says the text below."""
    env = WaymarkEnv(recipe="supermarket", obs_config=ObsConfig(lidar=False, instruction=True))
    obs, info = env.reset(seed=0)
    assert "next to the produce shelf" in info["instruction"]
    vlm = scripted_vlm(pose_answer)
    policy = VLMNavPolicy(env, vlm, MapCondition.NONE, camera=CAMERA)
    policy.reset(obs, info)
    return Run(env, policy, vlm, info)


def test_the_vlm_is_told_the_bare_reference_not_the_env_sentence():
    run, _ = driven(on_generated_world(lambda _: TURN_ON_THE_SPOT), 1)
    assert "Goal: Go to the frozen food shelf.\n" in run.vlm.prompts[0]
    assert run.info["instruction"] not in run.vlm.prompts[0]


def test_a_goal_with_no_landmark_keeps_the_env_sentence(toy_world):
    run, _ = driven(started(toy_world, lambda _: TWO_METRES_AHEAD), 1)
    assert f"Goal: {INSTRUCTION}\n" in run.vlm.prompts[0]


def test_a_typed_instruction_is_sent_as_typed():
    run, _ = driven(on_generated_world(lambda _: TURN_ON_THE_SPOT), 1)
    run.env.apply_command({"type": "set_instruction", "text": "Please find the exit"})
    run, _ = driven(run, 2)  # the env's info carries a new instruction from the next step on
    assert "Goal: Please find the exit\n" in run.vlm.prompts[-1]


def test_clearing_a_typed_instruction_restores_the_reference():
    run, _ = driven(on_generated_world(lambda _: TURN_ON_THE_SPOT), 1)
    generated = run.info["instruction"]
    run.env.apply_command({"type": "set_instruction", "text": generated})
    run, _ = driven(run, 2)
    assert f"Goal: {generated}\n" in run.vlm.prompts[-1]
    run.env.apply_command({"type": "set_instruction", "text": ""})
    run, _ = driven(run, 2)
    assert "Goal: Go to the frozen food shelf.\n" in run.vlm.prompts[-1]


def test_model_rationale_is_escaped_in_terminal_output(toy_world, capsys):
    rationale = "進む\x1b[2J\r\nsecond line"
    run = started(toy_world, lambda _: {**TWO_METRES_AHEAD, "rationale": rationale})
    driven(run, 1)
    output = capsys.readouterr().out

    assert repr(rationale) in output
    assert "\x1b" not in output
    assert "\r" not in output


def at_the_landmark(toy_world, spawn) -> Run:
    """The toy box's footprint is x 6..8, y 6.5..7.5; its goal point is far from `spawn`."""
    instruction = Instruction(text=INSTRUCTION, texts={"en": INSTRUCTION})
    goal = GoalSpec(pose=(1.0, 9.0, 0.0), entity_id="box_0", radius=0.5)
    world = dataclasses.replace(toy_world, instruction=instruction, goals=[goal], spawn=spawn)
    env = WaymarkEnv(recipe=world.recipe, world=world, obs_config=ObsConfig(lidar=False))
    obs, info = env.reset()
    vlm = scripted_vlm(lambda _: TURN_ON_THE_SPOT)
    policy = VLMNavPolicy(env, vlm, MapCondition.NONE, camera=CAMERA)
    policy.reset(obs, info)
    return Run(env, policy, vlm, info)


@pytest.mark.parametrize(
    ("spawn", "holds"),
    [
        ((7.0, 5.7, np.pi / 2), True),  # 0.8 m from the footprint, facing it
        ((7.0, 5.7, -np.pi / 2), False),  # as close, facing away
        ((7.0, 5.3, np.pi / 2), False),  # facing it, 1.2 m away
    ],
)
def test_holds_only_within_1_m_of_the_goal_landmark_in_view(toy_world, spawn, holds):
    run, _ = driven(at_the_landmark(toy_world, spawn), 1)
    assert not run.info["success"]
    assert (run.vlm.prompts == []) == holds


def test_a_typed_instruction_is_not_stopped_by_the_env_goal_landmark(toy_world):
    run = at_the_landmark(toy_world, (7.0, 5.7, np.pi / 2))
    run.env.apply_command({"type": "set_instruction", "text": "Go to the door."})
    run, _ = driven(run, 2)  # the env's info carries a new instruction from the next step on
    assert len(run.vlm.prompts) == 1
    assert "Goal: Go to the door.\n" in run.vlm.prompts[0]


def test_an_unconfigured_run_shows_the_map():
    assert VLMNavOptions().map_condition == MapCondition.SUMMARY_IMAGE
