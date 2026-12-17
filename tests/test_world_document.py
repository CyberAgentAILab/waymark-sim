# SPDX-License-Identifier: Apache-2.0
"""The editable YAML world document: restaurant round trip, hand edit, preview."""

from __future__ import annotations

import copy
import re
import sys
import textwrap
from dataclasses import replace
from itertools import pairwise
from pathlib import Path

import pytest
from matplotlib.figure import Figure

from waymark_sim.core.types import World
from waymark_sim.gen.generate import GenerationError, generate_world
from waymark_sim.gen.validate import ValidationResult, validate_world
from waymark_sim.gen.world_document import (
    YamlValue,
    build_document_world,
    document_from_yaml,
    document_to_yaml,
    generate_from_document,
    world_to_document,
)
from waymark_sim.maps.occupancy import OccupancyGrid

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import world_document as world_document_script

SEED = 0
RESOLUTION = 0.05
DOCS_PAGE = Path(__file__).resolve().parents[1] / "docs" / "world-document.md"
EXAMPLE_HEADING = "### A minimal document"
# The fields the acceptance criterion names, plus mesh_asset: choose_asset depends on the
# seed, and both sides of the round trip are generated with the same one.
COMPARED_FIELDS = (
    "category",
    "pose",
    "footprint",
    "height",
    "flags",
    "names",
    "color_rgb",
    "texture",
    "semantics",
    "is_landmark",
    "mesh_asset",
)


@pytest.fixture(scope="module")
def restaurant() -> World:
    return generate_world("restaurant", SEED)


@pytest.fixture(scope="module")
def document_text(restaurant: World) -> str:
    return document_to_yaml(world_to_document(restaurant))


@pytest.fixture(scope="module")
def reloaded(document_text: str) -> World:
    return generate_from_document(document_from_yaml(document_text), SEED)


def _entity_fields(world: World) -> dict[str, tuple]:
    return {e.id: tuple(getattr(e, name) for name in COMPARED_FIELDS) for e in world.entities}


def test_generate_world_rejects_unknown_instruction_language():
    with pytest.raises(GenerationError, match="unsupported instruction language: 'fr'"):
        generate_world("supermarket", 0, {"lang": "fr"})


def test_round_trip_keeps_the_occupancy_grid_byte_identical(restaurant: World, reloaded: World):
    original = OccupancyGrid.from_world(restaurant, RESOLUTION).data
    regenerated = OccupancyGrid.from_world(reloaded, RESOLUTION).data
    assert regenerated.shape == original.shape
    assert regenerated.tobytes() == original.tobytes()


def test_round_trip_keeps_every_entity_field(restaurant: World, reloaded: World):
    assert _entity_fields(reloaded) == _entity_fields(restaurant)


def test_round_trip_keeps_the_world_level_fields(restaurant: World, reloaded: World):
    assert reloaded.spawn == restaurant.spawn
    assert reloaded.regions == restaurant.regions
    assert {g.entity_id for g in reloaded.goals} == {g.entity_id for g in restaurant.goals}
    assert reloaded.nav_graph_hint is None


def test_document_writes_only_what_differs_from_the_catalog(document_text: str):
    document = document_from_yaml(document_text)
    wall = next(record for record in document["entities"] if record["id"] == "wall_n")
    assert wall == {
        "id": "wall_n",
        "category": "wall",
        "at": [13.0, 20.9, 0.0],
        "size": [26.0, 0.2],
        # perimeter_walls leaves names empty where the catalog names the category, so the
        # document has to say so explicitly.
        "names": {},
    }
    assert "goals" not in document and "nav_graph_hint" not in document


def test_document_is_a_fixed_point_of_load_then_export(document_text: str):
    document = document_from_yaml(document_text)
    assert world_to_document(build_document_world(document, SEED)) == document
    assert document_from_yaml(document_to_yaml(document)) == document


def test_moving_a_dining_table_regenerates_it_at_the_new_position(document_text: str):
    document = copy.deepcopy(document_from_yaml(document_text))
    table = next(record for record in document["entities"] if record["category"] == "dining_table")
    x, y, yaw = table["at"]
    table["at"] = [x + 0.2, y, yaw]

    edited = generate_from_document(document, SEED)

    assert edited.entity(table["id"]).pose == pytest.approx((x + 0.2, y, yaw))
    assert edited.instruction is not None


def test_an_edited_document_that_blocks_the_spawn_is_rejected_by_the_gate(document_text: str):
    document = copy.deepcopy(document_from_yaml(document_text))
    wall = next(record for record in document["entities"] if record["id"] == "wall_n")
    document["spawn"] = list(wall["at"])  # inside the north wall

    with pytest.raises(GenerationError, match=r"spawn \(13\.0, 20\.9\) not in free space") as error:
        generate_from_document(document, SEED)
    # A fixed world fails every attempt the same way: one reason, not ten copies of it.
    assert str(error.value).count("not in free space") == 1


def test_a_rejected_document_is_validated_once(document_text: str, monkeypatch):
    document = copy.deepcopy(document_from_yaml(document_text))
    wall = next(record for record in document["entities"] if record["id"] == "wall_n")
    document["spawn"] = list(wall["at"])  # inside the north wall, so unreachable
    validated: list[World] = []

    def counting_validate_world(world: World, resolution: float = RESOLUTION) -> ValidationResult:
        validated.append(world)
        return validate_world(world, resolution)

    # Both modules that call the validator, so a fallback to generate_world's retry loop
    # would be counted as well.
    monkeypatch.setattr("waymark_sim.gen.world_document.validate_world", counting_validate_world)
    monkeypatch.setattr("waymark_sim.gen.generate.validate_world", counting_validate_world)

    with pytest.raises(GenerationError, match="not in free space"):
        generate_from_document(document, SEED)
    assert len(validated) == 1


def test_an_edited_document_loses_the_goal_it_walls_off(document_text: str, reloaded: World):
    document = copy.deepcopy(document_from_yaml(document_text))
    raw = build_document_world(document, SEED)
    walled_off = raw.goals[0]
    assert walled_off.entity_id in {goal.entity_id for goal in reloaded.goals}
    x, y, _ = walled_off.pose
    document["entities"].append(
        {"id": "edit_block", "category": "wall", "at": [x, y, 0.0], "size": [0.8, 0.8]}
    )

    edited = generate_from_document(document, SEED)

    kept = {goal.entity_id for goal in edited.goals}
    assert walled_off.entity_id not in kept
    assert kept, "only the walled-off goal should be pruned"


def _misspell_document(document: dict) -> None:
    document["robot_raduis"] = 0.3


def _misspell_region(document: dict) -> None:
    document["regions"][0]["nmaes"] = {}


def _misspell_entity(document: dict) -> None:
    table = next(record for record in document["entities"] if record["category"] == "dining_table")
    table["heigth"] = 2.0


def _misspell_flag(document: dict) -> None:
    document["entities"][0]["flags"] = {"colidable": False}


@pytest.mark.parametrize(
    ("misspell", "typo"),
    [
        (_misspell_document, "robot_raduis"),
        (_misspell_region, "nmaes"),
        (_misspell_entity, "heigth"),
        (_misspell_flag, "colidable"),
    ],
)
def test_a_misspelt_key_is_refused_rather_than_dropped(document_text: str, misspell, typo: str):
    document = copy.deepcopy(document_from_yaml(document_text))
    misspell(document)

    with pytest.raises(ValueError, match=typo):
        build_document_world(document, SEED)


def _misspell_robot_radius(document: dict) -> None:
    document["robot_radus"] = document.pop("robot_radius")


def test_a_misspelt_required_key_is_reported_as_unknown(document_text: str):
    document = copy.deepcopy(document_from_yaml(document_text))
    _misspell_robot_radius(document)

    with pytest.raises(ValueError, match=r"document: unknown key\(s\) \['robot_radus'\]"):
        generate_from_document(document, SEED)


@pytest.mark.parametrize(
    ("record_path", "key", "where"),
    [
        ((), "bounds", "document"),
        ((), "spawn", "document"),
        ((), "robot_radius", "document"),
        ((), "entities", "document"),
        (("entities", 0), "id", "entity #0"),
        (("entities", 0), "category", "entity"),
        (("entities", 0), "at", "entity"),
        (("regions", 0), "id", "region #0"),
        (("regions", 0), "polygon", "region"),
    ],
)
def test_a_missing_required_key_is_located_in_the_error(
    document_text: str, record_path: tuple, key: str, where: str
):
    document = copy.deepcopy(document_from_yaml(document_text))
    record = document
    for step in record_path:
        record = record[step]
    del record[key]
    if where in ("entity", "region"):
        where = f"{where} '{record['id']}'"

    expected = rf"^{re.escape(where)}: missing required key\(s\) \['{key}'\]$"
    with pytest.raises(ValueError, match=expected):
        generate_from_document(document, SEED)


@pytest.mark.parametrize("size", [[0], [1.0, 1.0, 1.0], "12", 1, [1.0, None], ["wide", 1.0]])
def test_a_size_without_two_lengths_is_a_value_error(document_text: str, size: object):
    document = copy.deepcopy(document_from_yaml(document_text))
    entity_id = document["entities"][0]["id"]
    document["entities"][0]["size"] = size

    expected = rf"^entity {re.escape(repr(entity_id))}: size must be \[width, depth\]$"
    with pytest.raises(ValueError, match=expected):
        generate_from_document(document, SEED)


def test_an_unknown_category_is_a_value_error(document_text: str):
    document = copy.deepcopy(document_from_yaml(document_text))
    document["entities"][0]["category"] = "spaceship"

    with pytest.raises(ValueError, match="unknown category 'spaceship'"):
        build_document_world(document, SEED)


def test_the_cli_reports_a_missing_key_in_one_line(
    document_text: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    document = document_from_yaml(document_text)
    del document["robot_radius"]
    document_path = tmp_path / "world_document.yaml"
    document_path.write_text(document_to_yaml(document))
    monkeypatch.setattr(
        sys, "argv", ["world_document", "--document", str(document_path), "--out", str(tmp_path)]
    )

    with pytest.raises(SystemExit) as raised:
        world_document_script.main()

    assert str(raised.value.code) == "error: document: missing required key(s) ['robot_radius']"


def test_integer_semantics_survive_the_round_trip(restaurant: World):
    entity = replace(restaurant.entities[0], semantics={"seats": 4})
    document = world_to_document(replace(restaurant, entities=[entity]))

    seats = document_from_yaml(document_to_yaml(document))["entities"][0]["semantics"]["seats"]
    assert seats == 4 and isinstance(seats, int)


def test_export_preserves_a_nonrectangular_footprint(restaurant: World):
    skewed = replace(restaurant.entities[0], footprint=((0.0, 0.0), (1.0, 0.0), (0.0, 1.0)))
    world = replace(restaurant, entities=[skewed])
    document = world_to_document(world)
    assert document["entities"][0]["footprint"] == [[0.0, 0.0], [1.0, 0.0], [0.0, 1.0]]
    assert build_document_world(document).entities[0].footprint == skewed.footprint


def test_preview_annotates_the_floor_map(document_text: str, tmp_path: Path):
    world = build_document_world(document_from_yaml(document_text), SEED)
    pruned_goal = world.goals[0]
    validation_reason = "spawn blocked"
    validation = ValidationResult(False, [validation_reason], list(range(1, len(world.goals))))

    figure = world_document_script.draw_preview(world, validation)
    axes = figure.axes[0]

    drawn_ids = {
        text.get_text()
        for text in axes.texts
        if text.get_gid() == world_document_script.ENTITY_ID_GID
    }
    assert drawn_ids == {entity.id for entity in world.entities}
    legend = {text.get_text() for text in axes.get_legend().get_texts()}
    assert legend == {"spawn", "goal (reachable)", "goal (pruned)"}
    title = axes.get_title(loc="left")
    assert validation_reason in title and f"unreachable goals: {pruned_goal.entity_id}" in title
    assert axes._left_title.get_color() == "tab:red"

    path = tmp_path / "preview.png"
    world_document_script.save_preview(world, validation, path)
    assert path.read_bytes().startswith(b"\x89PNG")


def test_preview_reports_the_goal_the_real_validator_prunes(document_text: str, reloaded: World):
    document = copy.deepcopy(document_from_yaml(document_text))
    walled_off = build_document_world(document, SEED).goals[0]
    assert walled_off.entity_id in {goal.entity_id for goal in reloaded.goals}
    x, y, _ = walled_off.pose
    document["entities"].append(
        {"id": "edit_block", "category": "wall", "at": [x, y, 0.0], "size": [0.8, 0.8]}
    )
    world = build_document_world(document, SEED)

    figure = world_document_script.draw_preview(world, validate_world(world, RESOLUTION))

    title = figure.axes[0].get_title(loc="left")
    assert f"unreachable goals: {walled_off.entity_id}" in title


def test_preview_title_is_plain_without_errors_and_wraps_a_long_one(document_text: str):
    world = build_document_world(document_from_yaml(document_text), SEED)
    clean = ValidationResult(True, [], list(range(len(world.goals))))
    every_goal_pruned = ValidationResult(False, ["spawn blocked"], [])

    clean_title = world_document_script.draw_preview(world, clean).axes[0]._left_title
    long_title = world_document_script.draw_preview(world, every_goal_pruned).axes[0]._left_title

    assert clean_title.get_text() == "validation errors: none"
    assert clean_title.get_color() == "black"
    assert "\n" in long_title.get_text()


def test_preview_grid_matches_one_metre_ticks(restaurant: World):
    figure = world_document_script.draw_preview(restaurant, validate_world(restaurant, RESOLUTION))
    figure.canvas.draw()
    axes = figure.axes[0]
    for axis, gridlines in (
        (axes.xaxis, axes.get_xgridlines()),
        (axes.yaxis, axes.get_ygridlines()),
    ):
        ticks = axis.get_majorticklocs()
        assert len(ticks) > 1
        assert all(right - left == pytest.approx(1.0) for left, right in pairwise(ticks))
        assert all(tick == pytest.approx(round(tick)) for tick in ticks)
        assert gridlines and all(line.get_visible() for line in gridlines)
        assert all(0 < line.get_alpha() < 1 for line in gridlines)
        assert all(line.get_zorder() > axes.images[0].get_zorder() for line in gridlines)
    world_document_script.plt.close(figure)


@pytest.mark.parametrize(
    "failure", ["unknown-key", "mathtext-key", "missing-key", "yaml", "missing-file"]
)
def test_cli_replaces_stale_preview_with_document_error(
    failure: str,
    restaurant: World,
    document_text: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    preview_path = tmp_path / "world_document_preview.png"
    world_document_script.save_preview(
        restaurant, validate_world(restaurant, RESOLUTION), preview_path
    )
    previous_preview = preview_path.read_bytes()
    document_path = tmp_path / "edited.yaml"
    _write_failing_preview_document(failure, document_text, document_path)
    saved_titles = _record_preview_titles(monkeypatch)
    monkeypatch.setattr(
        sys, "argv", ["world_document.py", "--document", str(document_path), "--out", str(tmp_path)]
    )
    with pytest.raises(SystemExit) as exit_info:
        world_document_script.main()
    exit_code = exit_info.value.code
    _assert_error_preview_replaces_map(preview_path, previous_preview, saved_titles[0], exit_code)


def _assert_error_preview_replaces_map(
    preview_path: Path, previous_preview: bytes, saved_title: str, exit_code: object
) -> None:
    assert exit_code and str(exit_code).startswith("error: ")
    assert "".join(saved_title.split()) == "".join(str(exit_code).split())
    assert preview_path.read_bytes().startswith(b"\x89PNG")
    assert preview_path.read_bytes() != previous_preview


def _write_failing_preview_document(failure: str, document_text: str, document_path: Path):
    document = document_from_yaml(document_text)
    if failure == "unknown-key":
        document["spwan"] = document.pop("spawn")
    if failure == "mathtext-key":
        document["$x^$"] = document.pop("spawn")
    if failure == "missing-key":
        del document["robot_radius"]
    if failure != "missing-file":
        document_path.write_text(document_to_yaml(document))
    if failure == "yaml":
        document_path.write_text("spawn: [")


def _record_preview_titles(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    saved_titles: list[str] = []
    original_savefig = Figure.savefig

    def record_title(figure, *args, **kwargs):
        saved_titles.append(figure.axes[0].get_title(loc="left"))
        return original_savefig(figure, *args, **kwargs)

    monkeypatch.setattr(Figure, "savefig", record_title)
    return saved_titles


def test_cli_does_not_claim_success_when_error_preview_cannot_be_written(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    (tmp_path / "world_document_preview.png").mkdir()
    monkeypatch.setattr(
        sys,
        "argv",
        ["world_document.py", "--document", str(tmp_path / "absent"), "--out", str(tmp_path)],
    )
    with pytest.raises(OSError):
        world_document_script.main()


def test_cli_reports_a_misspelt_document_in_one_line(document_text: str, tmp_path: Path):
    document = copy.deepcopy(document_from_yaml(document_text))
    document["langauge"] = "ja"
    path = tmp_path / "typo.yaml"
    path.write_text(document_to_yaml(document))
    arguments = ["world_document.py", "--document", str(path), "--out", str(tmp_path)]

    with pytest.MonkeyPatch.context() as patch, pytest.raises(SystemExit) as exit_info:
        patch.setattr(sys, "argv", arguments)
        world_document_script.main()

    assert str(exit_info.value.code).startswith("error: document: unknown key(s) ['langauge']")


def _fenced_blocks(markdown: str, language: str) -> list[str]:
    """Bodies of the ```<language> fenced blocks in ``markdown``, indentation removed."""
    pattern = rf"^[ \t]*```{language}[ \t]*\n(.*?)^[ \t]*```[ \t]*$"
    return [textwrap.dedent(body) for body in re.findall(pattern, markdown, re.M | re.S)]


def _example_section() -> str:
    return DOCS_PAGE.read_text().split(EXAMPLE_HEADING, 1)[1]


def _example_document() -> dict[str, YamlValue]:
    return document_from_yaml(_fenced_blocks(_example_section(), "yaml")[0])


def _quoted_error(marker: str) -> str:
    lines = [
        line
        for block in _fenced_blocks(DOCS_PAGE.read_text(), "text")
        for line in block.splitlines()
        if line.startswith("ValueError: ") and marker in line
    ]
    assert len(lines) == 1, f"expected one quoted error containing {marker!r}, got {lines}"
    return lines[0]


@pytest.mark.docs
def test_the_docs_example_generates_the_instruction_the_page_states():
    section = _example_section()
    stated = re.search(r"\*([^*\n]+)\*", section.split("```yaml", 1)[0])
    assert stated is not None, "the example paragraph states no *instruction*"

    world = generate_from_document(_example_document(), SEED)

    assert world.instruction is not None
    assert world.instruction.texts["en"] == stated.group(1)


def _misspell_spawn(document: dict) -> None:
    document["spwan"] = document.pop("spawn")


def _drop_robot_radius(document: dict) -> None:
    del document["robot_radius"]


@pytest.mark.docs
@pytest.mark.parametrize(
    ("break_document", "marker"),
    [
        (_misspell_spawn, "unknown key(s)"),
        (_drop_robot_radius, "document: missing required key(s)"),
    ],
)
def test_the_docs_quote_the_error_the_code_raises(break_document, marker: str):
    document = _example_document()
    break_document(document)

    with pytest.raises(ValueError) as raised:
        generate_from_document(document, SEED)

    assert f"ValueError: {raised.value}" == _quoted_error(marker)


@pytest.mark.parametrize("seed", range(5))
def test_instruction_target_is_used_without_changing_goals(document_text: str, seed: int):
    document = document_from_yaml(document_text)
    unpinned = generate_from_document(document, seed)
    document["instruction_target"] = "kitchen_prep_1"

    pinned = generate_from_document(document, seed)

    assert pinned.goal.entity_id == "kitchen_prep_1"
    assert pinned.goals == unpinned.goals
    assert "plating counter" in pinned.instruction.texts["en"]


def _block_instruction_target(document: dict, only_target: bool) -> None:
    target_goal = next(
        goal for goal in build_document_world(document).goals if goal.entity_id == "kitchen_prep_1"
    )
    if only_target:
        for record in document["entities"]:
            record["landmark"] = record["id"] == "kitchen_prep_1"
    x, y, _ = target_goal.pose
    document["entities"].append(
        {"id": "edit_block", "category": "wall", "at": [x, y, 0.0], "size": [0.8, 0.8]}
    )


@pytest.mark.parametrize("only_target", [False, True])
def test_a_pruned_instruction_target_fails_instead_of_selecting_another(
    document_text: str, only_target: bool, monkeypatch: pytest.MonkeyPatch
):
    document = document_from_yaml(document_text)
    document["instruction_target"] = "kitchen_prep_1"
    _block_instruction_target(document, only_target)

    def forbid_retry(*args, **kwargs):
        pytest.fail("a fixed pruned target must be rejected before the generation retry loop")

    monkeypatch.setattr("waymark_sim.gen.world_document.generate_world", forbid_retry)
    with pytest.raises(GenerationError, match="instruction target kitchen_prep_1 not reachable"):
        generate_from_document(document)


@pytest.mark.parametrize("target", ["missing", "wall_n", None, 42, ["kitchen_prep_1"]])
def test_instruction_target_must_name_a_landmark(document_text: str, target: object):
    document = document_from_yaml(document_text)
    document["instruction_target"] = target

    with pytest.raises(ValueError, match=r"instruction_target .* must name a landmark entity"):
        generate_from_document(document)


def test_instruction_target_export(document_text: str):
    document = document_from_yaml(document_text)
    assert "instruction_target" not in document
    document["instruction_target"] = "kitchen_prep_1"
    world = generate_from_document(document)
    exported = document_from_yaml(document_to_yaml(world_to_document(world)))

    assert exported["instruction_target"] == "kitchen_prep_1"


def test_pinned_target_survives_document_round_trip(document_text: str):
    document = document_from_yaml(document_text)
    document["instruction_target"] = "kitchen_prep_1"
    world = generate_from_document(document)
    exported = document_from_yaml(document_to_yaml(world_to_document(world)))

    assert generate_from_document(exported, seed=4).goal.entity_id == "kitchen_prep_1"


def test_recipe_target_changes_do_not_reuse_a_cached_instruction():
    first = generate_world("restaurant", SEED, {"instruction_target": "kitchen_prep_1"})
    second = generate_world("restaurant", SEED, {"instruction_target": "table_0_0"})
    again = generate_world("restaurant", SEED, {"instruction_target": "kitchen_prep_1"})

    assert first.goal.entity_id == again.goal.entity_id == "kitchen_prep_1"
    assert second.goal.entity_id == "table_0_0"
    assert first.world_id != second.world_id
    assert first.goals == second.goals


def test_ambiguous_target_fails_even_when_another_goal_is_describable(document_text: str):
    document = document_from_yaml(document_text)
    target = next(record for record in document["entities"] if record["id"] == "kitchen_prep_1")
    duplicate = {**target, "id": "duplicate_prep"}
    document["entities"].append(duplicate)
    document["instruction_target"] = "kitchen_prep_1"

    with pytest.raises(GenerationError, match="no unambiguous instruction"):
        generate_from_document(document)
    del document["instruction_target"]
    assert generate_from_document(document).goal.entity_id not in {
        "kitchen_prep_1",
        "duplicate_prep",
    }
