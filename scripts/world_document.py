# SPDX-License-Identifier: Apache-2.0
"""Export, preview and round-trip-check an editable YAML world document.

    pixi run world-document                          # restaurant seed 0 -> YAML, preview, check
    pixi run world-document -- --document edited.yaml  # regenerate an edited document

Without ``--document`` the recipe world is exported to ``<out>/world_document.yaml``, loaded
back through the ``generate_world`` gate with the same seed, and compared with the original:
the occupancy grid byte for byte, and every entity field. With ``--document`` the file is
loaded instead. Either way ``<out>/world_document_preview.png`` shows the floor map with
entity ids, the derived goals (reachable ones filled, pruned ones crossed), the spawn and any
validation error.
"""

from __future__ import annotations

import argparse
import json
import sys
import textwrap
from dataclasses import asdict, dataclass, field, fields, replace
from enum import StrEnum
from pathlib import Path
from typing import NamedTuple

import matplotlib

matplotlib.use("Agg", force=False)
import matplotlib.pyplot as plt
import yaml
from matplotlib.figure import Figure
from matplotlib.ticker import MultipleLocator

from waymark_sim.core.types import Entity, Pose, World
from waymark_sim.gen.generate import GenerationError, generate_world
from waymark_sim.gen.validate import ValidationResult, validate_world
from waymark_sim.gen.world_document import (
    build_document_world,
    document_errors,
    document_from_yaml,
    document_to_yaml,
    generate_from_document,
    world_to_document,
)
from waymark_sim.maps.floorplan import FloorMapRenderer
from waymark_sim.maps.occupancy import OccupancyGrid

INCHES_PER_METRE = 0.6
PREVIEW_DPI = 110
TITLE_FONT_SIZE = 9
# Average glyph width as a fraction of the font size, for wrapping the title to the figure.
GLYPH_WIDTH_PER_POINT = 0.6
# Artist gid that marks an entity-id label, so a reader of the figure can pick them out.
ENTITY_ID_GID = "entity_id"


class RoundTripReport(NamedTuple):
    grid_identical: bool
    entity_differences: list[str]


def main() -> None:
    arguments = _parse_arguments()
    if arguments.json:
        result = document_result(arguments.document, arguments.seed, arguments.out)
        print(json.dumps(asdict(result), ensure_ascii=False))
        sys.exit(0 if result.ok else 1)
    arguments.out.mkdir(parents=True, exist_ok=True)
    preview_path = arguments.out / "world_document_preview.png"
    try:
        if arguments.document is None:
            document_path = _export(arguments.recipe, arguments.seed, arguments.out)
        else:
            document_path = arguments.document
        document = document_from_yaml(document_path.read_text())
        raw_world = build_document_world(document, arguments.seed)
        errors = document_errors(document)
        if errors:
            raise ValueError("; ".join(errors))
    except (OSError, ValueError, yaml.YAMLError) as error:
        # A malformed or misspelt document is a user error, not a crash: one line, no traceback.
        save_error_preview(f"error: {error}", preview_path)
        sys.exit(f"error: {error}")
    validation = validate_world(raw_world, resolution=_resolution(raw_world))
    save_preview(raw_world, validation, preview_path)
    print(f"preview: {preview_path}")
    sys.exit(_report_generation(document, arguments))


def _parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--recipe", default="restaurant", help="recipe to export (no --document)")
    parser.add_argument("--seed", type=int, default=0, help="recipe seed; mesh/instruction seed")
    parser.add_argument("--document", type=Path, default=None, help="load this YAML instead")
    parser.add_argument("--out", type=Path, default=Path("out/world_document"))
    parser.add_argument(
        "--json", action="store_true", help="emit one JSON result (needs --document)"
    )
    arguments = parser.parse_args()
    if arguments.json and arguments.document is None:
        parser.error("--json requires --document")
    return arguments


class Stage(StrEnum):
    SCHEMA = "schema"
    VALIDATION = "validation"
    GENERATION = "generation"
    OK = "ok"


@dataclass(frozen=True)
class DerivedGoal:
    entity_id: str
    pose: Pose
    reachable: bool


@dataclass(frozen=True)
class DocumentResult:
    ok: bool = False
    stage: Stage = Stage.SCHEMA
    errors: list[str] = field(default_factory=list)
    goals: list[DerivedGoal] = field(default_factory=list)
    instruction: dict[str, str] | None = None
    world_id: str | None = None
    preview: str | None = None


def document_result(document_path: Path, seed: int, out_dir: Path) -> DocumentResult:
    """Report the first failed stage, retaining every raw goal once validation is possible."""
    try:
        document = document_from_yaml(document_path.read_text())
        raw_world = build_document_world(document, seed)
        errors = document_errors(document)
    except (OSError, TypeError, ValueError, yaml.YAMLError) as error:
        return DocumentResult(errors=[str(error)])
    if errors:
        return DocumentResult(errors=errors)
    validation, result = _document_diagnostics(raw_world, out_dir)
    if not validation.ok:
        return replace(result, stage=Stage.VALIDATION, errors=validation.reasons)
    return _generated_document_result(document, seed, result)


def _document_diagnostics(
    raw_world: World, out_dir: Path
) -> tuple[ValidationResult, DocumentResult]:
    validation = validate_world(raw_world, resolution=_resolution(raw_world))
    out_dir.mkdir(parents=True, exist_ok=True)
    preview_path = out_dir / "world_document_preview.png"
    save_preview(raw_world, validation, preview_path)
    goals = [
        DerivedGoal(goal.entity_id or "", goal.pose, index in validation.reachable_goal_indices)
        for index, goal in enumerate(raw_world.goals)
    ]
    return validation, DocumentResult(goals=goals, preview=str(preview_path))


def _generated_document_result(document: dict, seed: int, result: DocumentResult) -> DocumentResult:
    try:
        world = generate_from_document(document, seed)
    except GenerationError as error:
        return replace(result, stage=Stage.GENERATION, errors=[str(error)])
    instruction_texts: dict[str, str] | None = None
    if world.instruction is not None:
        instruction_texts = world.instruction.texts
    return replace(
        result,
        ok=True,
        stage=Stage.OK,
        world_id=world.world_id,
        instruction=instruction_texts,
    )


def _export(recipe: str, seed: int, out_dir: Path) -> Path:
    document_path = out_dir / "world_document.yaml"
    document_path.write_text(document_to_yaml(world_to_document(generate_world(recipe, seed))))
    print(f"document: {document_path}")
    return document_path


def _report_generation(document: dict, arguments: argparse.Namespace) -> int:
    try:
        world = generate_from_document(document, arguments.seed)
    except GenerationError as error:
        print(f"generate_world rejected the document: {error}")
        return 1
    print(f"generated {world.world_id}: {world.instruction.text if world.instruction else ''}")
    if arguments.document is not None:
        return 0
    report = round_trip_report(generate_world(arguments.recipe, arguments.seed), world)
    print(f"occupancy grid byte-identical: {report.grid_identical}")
    print(f"entity differences: {report.entity_differences or 'none'}")
    return 0 if report.grid_identical and not report.entity_differences else 1


def round_trip_report(original: World, reloaded: World) -> RoundTripReport:
    resolution = _resolution(original)
    original_grid = OccupancyGrid.from_world(original, resolution).data.tobytes()
    reloaded_grid = OccupancyGrid.from_world(reloaded, resolution).data.tobytes()
    reloaded_by_id = {entity.id: entity for entity in reloaded.entities}
    differences = [
        f"{entity.id} missing" for entity in original.entities if entity.id not in reloaded_by_id
    ]
    differences += [
        f"{entity_id} added"
        for entity_id in reloaded_by_id.keys() - {e.id for e in original.entities}
    ]
    for entity in original.entities:
        differences += _field_differences(entity, reloaded_by_id.get(entity.id, entity))
    return RoundTripReport(original_grid == reloaded_grid, differences)


def _field_differences(original: Entity, reloaded: Entity) -> list[str]:
    # Every Entity field, mesh_asset included: both sides were generated with the same seed.
    names = [field.name for field in fields(Entity)]
    return [
        f"{original.id}.{name}"
        for name in names
        if getattr(original, name) != getattr(reloaded, name)
    ]


def _resolution(world: World) -> float:
    return float(world.config.get("map_resolution", 0.05))


# -- preview ---------------------------------------------------------------------------------


def save_error_preview(message: str, path: Path) -> None:
    """Replace a stale map even when the document cannot produce a world."""
    figure, axes = plt.subplots(figsize=(10, 4))
    axes.set_axis_off()
    axes.set_title(
        textwrap.fill(message, width=85),
        loc="left",
        fontsize=TITLE_FONT_SIZE,
        color="tab:red",
        parse_math=False,
    )
    figure.tight_layout()
    try:
        figure.savefig(path, dpi=PREVIEW_DPI)
    finally:
        plt.close(figure)


def save_preview(world: World, validation: ValidationResult, path: Path) -> None:
    figure = draw_preview(world, validation)
    figure.savefig(path, dpi=PREVIEW_DPI)
    plt.close(figure)


def draw_preview(world: World, validation: ValidationResult) -> Figure:
    """Floor map + entity ids + derived goals + spawn + validation errors, in world metres."""
    xmin, ymin, xmax, ymax = world.bounds
    floor_map = FloorMapRenderer(world, resolution=_resolution(world), draw_labels=False).render()
    figure, axes = plt.subplots(
        figsize=((xmax - xmin) * INCHES_PER_METRE, (ymax - ymin) * INCHES_PER_METRE)
    )
    axes.imshow(floor_map.rgb, extent=(xmin, xmax, ymin, ymax))
    axes.xaxis.set_major_locator(MultipleLocator(1.0))
    axes.yaxis.set_major_locator(MultipleLocator(1.0))
    axes.grid(visible=True, linewidth=0.5, alpha=0.3)
    _draw_entity_ids(axes, world)
    _draw_goals(axes, world, validation.reachable_goal_indices)
    axes.plot(*world.spawn[:2], marker="*", markersize=18, color="tab:blue", label="spawn")
    title_width = int(
        (xmax - xmin) * INCHES_PER_METRE * 72 / (TITLE_FONT_SIZE * GLYPH_WIDTH_PER_POINT)
    )
    errors = _validation_errors(world, validation)
    summary = "validation errors: " + ("; ".join(errors) if errors else "none")
    axes.set_title(
        textwrap.fill(summary, width=title_width),
        loc="left",
        fontsize=TITLE_FONT_SIZE,
        color="tab:red" if errors else "black",
    )
    axes.legend(loc="upper right", fontsize=8)
    figure.tight_layout()
    return figure


def _draw_entity_ids(axes: plt.Axes, world: World) -> None:
    for entity in world.entities:
        axes.text(
            *entity.pose[:2], entity.id, fontsize=5, ha="center", va="center", gid=ENTITY_ID_GID
        )


def _draw_goals(axes: plt.Axes, world: World, reachable_indices: list[int]) -> None:
    reachable = [
        goal.pose[:2] for index, goal in enumerate(world.goals) if index in reachable_indices
    ]
    pruned = [
        goal.pose[:2] for index, goal in enumerate(world.goals) if index not in reachable_indices
    ]
    if reachable:
        axes.scatter(
            *zip(*reachable, strict=True), s=30, color="tab:green", label="goal (reachable)"
        )
    if pruned:
        axes.scatter(
            *zip(*pruned, strict=True), s=60, marker="x", color="tab:red", label="goal (pruned)"
        )


def _validation_errors(world: World, validation: ValidationResult) -> list[str]:
    pruned_ids = [
        goal.entity_id or "?"
        for index, goal in enumerate(world.goals)
        if index not in validation.reachable_goal_indices
    ]
    errors = list(validation.reasons)
    if pruned_ids:
        errors.append(f"unreachable goals: {', '.join(pruned_ids)}")
    return errors


if __name__ == "__main__":
    main()
