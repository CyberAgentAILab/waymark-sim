# SPDX-License-Identifier: Apache-2.0
"""The map material never carries the answer: no spawn, goals, instruction or route."""

import copy

import yaml

from waymark_sim.core.serialization import world_to_dict
from waymark_sim.gen.common import box_entity
from waymark_sim.gen.generate import generate_world
from waymark_sim.policy.vlm_nav.map_inputs import (
    map_context,
    raw_world_yaml,
    strip_answer_keys,
    summary_world_yaml,
)
from waymark_sim.policy.vlm_nav.settings import MapCondition

ANSWER_KEYS = {"spawn", "goals", "instruction"}
PNG_SIGNATURE = b"\x89PNG"


WORLD_DICT_WITH_ANSWERS = {
    "spawn": [1, 2, 0],
    "goals": [],
    "instruction": {"text": "Go"},
    "meta": {"route": [1], "retries": 0},
    "entities": [],
    "bounds": [0, 0, 1, 1],
}


def test_strip_keeps_only_the_non_answer_keys():
    stripped = strip_answer_keys(WORLD_DICT_WITH_ANSWERS)
    assert set(stripped) == {"meta", "entities", "bounds"}
    assert stripped["meta"] == {"retries": 0}


def test_strip_leaves_its_input_unmodified():
    world_dict = copy.deepcopy(WORLD_DICT_WITH_ANSWERS)
    strip_answer_keys(world_dict)
    assert world_dict == WORLD_DICT_WITH_ANSWERS


def test_raw_yaml_is_the_world_minus_the_answer_keys(toy_world):
    parsed = yaml.safe_load(raw_world_yaml(toy_world))
    full = world_to_dict(toy_world)
    assert set(parsed) == set(full) - ANSWER_KEYS
    assert parsed["entities"] == full["entities"]


def test_raw_yaml_removes_configured_instruction_target():
    world = generate_world("supermarket", 0, {"instruction_target": "shelf_2a"})
    full = world_to_dict(world)
    parsed = yaml.safe_load(raw_world_yaml(world))

    assert world.config["instruction_target"] == "shelf_2a"
    assert parsed["config"] == {
        key: value for key, value in full["config"].items() if key != "instruction_target"
    }
    assert parsed["entities"] == full["entities"]


def test_no_generated_world_leaks_its_instruction_or_route_to_the_vlm():
    world = generate_world("supermarket", 0)
    assert world.instruction is not None
    for condition in (MapCondition.RAW_YAML, MapCondition.SUMMARY_IMAGE):
        text = map_context(condition, world).text
        assert world.instruction.text not in text
        parsed = yaml.safe_load(text)
        assert not ANSWER_KEYS & set(parsed)
        assert "route" not in (parsed.get("meta") or {})


def summary_yaml_with_an_atm(world) -> str:
    world.entities.append(
        box_entity("atm_0", "atm", pose=(3.0, 4.0, 1.5), width=0.8, depth=0.6, height=1.6)
    )
    return summary_world_yaml(world)


def test_summary_carries_the_bounds(toy_world):
    summary = yaml.safe_load(summary_yaml_with_an_atm(toy_world))
    assert summary["bounds"] == [0.0, 0.0, 10.0, 10.0]


def test_summary_leaves_out_walls(toy_world):
    summary = yaml.safe_load(summary_yaml_with_an_atm(toy_world))
    assert "wall" not in {entity["category"] for entity in summary["entities"]}


def test_summary_gives_an_entity_its_centre_size_yaw(toy_world):
    summary = yaml.safe_load(summary_yaml_with_an_atm(toy_world))
    by_name = {entity["name"]: entity for entity in summary["entities"]}
    assert by_name["atm_0"]["center"] == [3.0, 4.0]
    assert sorted(by_name["atm_0"]["size"]) == [0.6, 0.8]
    assert by_name["atm_0"]["yaw"] == 1.5


def test_each_condition_shows_its_own_material(toy_world):
    none = map_context(MapCondition.NONE, toy_world)
    raw = map_context(MapCondition.RAW_YAML, toy_world)
    summary = map_context(MapCondition.SUMMARY_IMAGE, toy_world)
    assert (none.text, none.image_png) == (None, None)
    assert raw.text == raw_world_yaml(toy_world) and raw.image_png is None
    assert summary.text == summary_world_yaml(toy_world)
    assert summary.image_png is not None and summary.image_png.startswith(PNG_SIGNATURE)
