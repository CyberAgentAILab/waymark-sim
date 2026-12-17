# SPDX-License-Identifier: Apache-2.0
"""The CLI's JSON contract: first failing stage and all derived goal diagnostics."""

from __future__ import annotations

import copy
import json
import sys
from functools import partial
from pathlib import Path

import pytest

from waymark_sim.gen.generate import generate_world
from waymark_sim.gen.validate import validate_world
from waymark_sim.gen.world_document import (
    YamlValue,
    build_document_world,
    document_to_yaml,
    world_to_document,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import world_document as cli

RESULT_KEYS = {"ok", "stage", "errors", "goals", "instruction", "world_id", "preview"}


@pytest.fixture(scope="module")
def restaurant_document() -> dict[str, YamlValue]:
    return world_to_document(generate_world("restaurant", 0))


def invoke_json(document: dict, tmp_path: Path, monkeypatch, capsys) -> tuple[int, dict]:
    path = tmp_path / "document.yaml"
    path.write_text(document_to_yaml(document))
    monkeypatch.setattr(
        sys, "argv", ["world_document", "--document", str(path), "--out", str(tmp_path), "--json"]
    )
    with pytest.raises(SystemExit) as raised:
        cli.main()
    captured = capsys.readouterr()
    assert captured.err == ""
    result = json.loads(captured.out)
    assert set(result) == RESULT_KEYS
    return raised.value.code, result


@pytest.fixture
def json_cli(tmp_path, monkeypatch, capsys):
    return partial(invoke_json, tmp_path=tmp_path, monkeypatch=monkeypatch, capsys=capsys)


@pytest.mark.parametrize(
    ("fault", "stage", "message"),
    [
        ("unknown", "schema", "unknown key"),
        ("duplicate", "schema", "duplicate entity id"),
        ("zero_size", "schema", "size must be positive"),
        ("missing", "schema", "missing required key"),
        ("spawn", "validation", "not in free space"),
        ("instruction", "generation", "no unambiguous instruction"),
    ],
)
def test_first_failed_stage(restaurant_document, json_cli, fault, stage, message):
    document = copy.deepcopy(restaurant_document)
    _apply_document_fault(document, fault)
    code, result = json_cli(document)
    assert code == 1 and result["ok"] is False
    assert result["stage"] == stage
    assert any(message in error for error in result["errors"])
    assert result["instruction"] is None and result["world_id"] is None
    if stage == "schema":
        assert result["goals"] == [] and result["preview"] is None
    else:
        assert result["goals"] and Path(result["preview"]).is_file()


def _apply_document_fault(document, fault):
    if fault == "unknown":
        document["robot_raduis"] = 0.3
    elif fault == "duplicate":
        document["entities"].append(copy.deepcopy(document["entities"][0]))
    elif fault == "zero_size":
        document["entities"][0]["size"] = [0.0, 1.0]
    elif fault == "missing":
        del document["robot_radius"]
    elif fault == "spawn":
        document["spawn"] = next(e["at"] for e in document["entities"] if e["id"] == "wall_n")
    elif fault == "instruction":
        _add_ambiguous_target(document)


def _add_ambiguous_target(document):
    target = next(e for e in document["entities"] if e["id"] == "kitchen_prep_1")
    document["entities"].append({**target, "id": "duplicate_prep"})
    document["instruction_target"] = target["id"]


@pytest.mark.parametrize("block_goal", [False, True])
def test_success_keeps_all_derived_goals(restaurant_document, json_cli, block_goal):
    document = copy.deepcopy(restaurant_document)
    original_goal = build_document_world(document).goals[0]
    if block_goal:
        document["entities"].append(
            {"id": "block", "category": "wall", "at": list(original_goal.pose), "size": [0.8, 0.8]}
        )
    raw_world = build_document_world(document)
    validation = validate_world(raw_world, resolution=0.05)
    code, result = json_cli(document)
    assert code == 0 and result["ok"] is True and result["stage"] == "ok"
    assert result["errors"] == []
    _assert_goal_diagnostics(result, raw_world, validation)
    if block_goal:
        _assert_pruned_goal(result, original_goal.entity_id)
    _assert_generated_result(result)


def _assert_pruned_goal(result, entity_id):
    assert any(goal["entity_id"] == entity_id and not goal["reachable"] for goal in result["goals"])


def _assert_goal_diagnostics(result, raw_world, validation):
    assert len(result["goals"]) == len(raw_world.goals)
    for index, (reported, goal) in enumerate(zip(result["goals"], raw_world.goals, strict=True)):
        assert reported == {
            "entity_id": goal.entity_id,
            "pose": list(goal.pose),
            "reachable": index in validation.reachable_goal_indices,
        }


def _assert_generated_result(result):
    assert set(result["instruction"]) == {"en", "ja"}
    assert all(result["instruction"].values())
    assert result["world_id"]
    assert Path(result["preview"]).read_bytes().startswith(b"\x89PNG")


@pytest.mark.parametrize("text", ["[broken", "null", "entities: []"])
def test_malformed_yaml_is_one_json_result(text, tmp_path, monkeypatch, capsys):
    path = tmp_path / "bad.yaml"
    path.write_text(text)
    monkeypatch.setattr(sys, "argv", ["world_document", "--document", str(path), "--json"])
    with pytest.raises(SystemExit) as raised:
        cli.main()
    result = json.loads(capsys.readouterr().out)
    assert raised.value.code == 1
    assert set(result) == RESULT_KEYS
    assert result["stage"] == "schema" and result["errors"]


def test_json_requires_a_document(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["world_document", "--json"])
    with pytest.raises(SystemExit) as raised:
        cli.main()
    captured = capsys.readouterr()
    assert raised.value.code == 2
    assert captured.out == ""
    assert "--json requires --document" in captured.err


def test_human_export_output(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["world_document", "--out", str(tmp_path)])
    with pytest.raises(SystemExit) as raised:
        cli.main()
    lines = capsys.readouterr().out.splitlines()
    assert raised.value.code == 0
    assert lines[0] == f"document: {tmp_path / 'world_document.yaml'}"
    assert lines[1] == f"preview: {tmp_path / 'world_document_preview.png'}"
    assert lines[2].startswith("generated document-")
    assert lines[3:] == ["occupancy grid byte-identical: True", "entity differences: none"]
