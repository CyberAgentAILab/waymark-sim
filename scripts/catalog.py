# SPDX-License-Identifier: Apache-2.0
"""List the catalog categories with the footprint sizes the shipped recipes actually use.

    pixi run catalog              # human-readable table
    pixi run catalog -- --json    # one JSON object per category, for an agent

Each category shows its catalog values (``names``, ``height``, ``landmark``, ``texture``, the
``color_choices`` keys) and its observed sizes: the ``size: [w, d]`` a world document would
carry, collected from every shipped recipe at seeds 0-2 and ranked by how often it occurs.
Each size is rounded to ``SIZE_DECIMALS`` (3) decimal places, millimetres, before it is
counted, so float noise does not split one size into several. These are observations, not
recommendations. An entity without an exportable rectangle size is left out of the sizes
and counted under
``unexportable``; the table retains ``N not expressible`` for that rectangle-size count.
Nonrectangular polygons can still be exported by the world-document format.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Mapping
from typing import NamedTuple, TypedDict

from waymark_sim.core.types import Entity, World
from waymark_sim.gen.catalog import AssetCatalog, CategorySpec, default_catalog
from waymark_sim.gen.generate import generate_world
from waymark_sim.gen.recipes import available_recipes
from waymark_sim.gen.world_document import DOCUMENT_RECIPE, rectangle_size

SEEDS = (0, 1, 2)
MAX_SIZES_PER_CATEGORY = 5
SIZE_DECIMALS = 3

type Size = tuple[float, float]


class SizeObservations(NamedTuple):
    counts: dict[str, Counter[Size]]
    recipes: dict[tuple[str, Size], set[str]]
    unexportable: Counter[str]


class ObservedSize(TypedDict):
    size: list[float]
    count: int
    recipes: list[str]


class CatalogEntry(TypedDict):
    """The JSON shape ``--json`` prints for one category."""

    key: str
    names: dict[str, str]
    height: float
    landmark: bool
    texture: str | None
    color_choices: list[str]
    observed_sizes: list[ObservedSize]
    unexportable: int


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", action="store_true", help="print a JSON array instead")
    arguments = parser.parse_args()
    shipped = [recipe for recipe in available_recipes() if recipe != DOCUMENT_RECIPE]
    worlds = {recipe: [generate_world(recipe, seed) for seed in SEEDS] for recipe in shipped}
    entries = catalog_entries(default_catalog(), observe_sizes(worlds))
    print(json.dumps(entries, ensure_ascii=False, indent=2) if arguments.json else table(entries))


def observe_sizes(worlds: Mapping[str, Iterable[World]]) -> SizeObservations:
    """Count each category's document ``size`` over ``worlds``, keyed by recipe name."""
    observations = SizeObservations(defaultdict(Counter), defaultdict(set), Counter())
    for recipe, entity in _recipe_entities(worlds):
        _observe_entity(observations, recipe, entity)
    return observations


def _recipe_entities(worlds: Mapping[str, Iterable[World]]) -> Iterator[tuple[str, Entity]]:
    """Every entity of every world, paired with the recipe that generated it."""
    return (
        (recipe, entity)
        for recipe, recipe_worlds in worlds.items()
        for world in recipe_worlds
        for entity in world.entities
    )


def _observe_entity(observations: SizeObservations, recipe: str, entity: Entity) -> None:
    try:
        width, depth = rectangle_size(entity)
    except ValueError:
        observations.unexportable[entity.category] += 1
        return
    size = (round(width, SIZE_DECIMALS), round(depth, SIZE_DECIMALS))
    observations.counts[entity.category][size] += 1
    observations.recipes[(entity.category, size)].add(recipe)


def catalog_entries(catalog: AssetCatalog, observations: SizeObservations) -> list[CatalogEntry]:
    """One JSON-ready record per catalog category, in catalog order."""
    return [_catalog_entry(key, spec, observations) for key, spec in catalog.categories.items()]


def _catalog_entry(key: str, spec: CategorySpec, observations: SizeObservations) -> CatalogEntry:
    return {
        "key": key,
        "names": dict(spec.names),
        "height": spec.height,
        "landmark": spec.landmark,
        "texture": spec.texture,
        "color_choices": [choice.key for choice in spec.color_choices],
        "observed_sizes": _observed_sizes(key, observations),
        "unexportable": observations.unexportable[key],
    }


def _observed_sizes(key: str, observations: SizeObservations) -> list[ObservedSize]:
    frequent = observations.counts[key].most_common(MAX_SIZES_PER_CATEGORY)
    return [
        {"size": list(size), "count": count, "recipes": sorted(observations.recipes[(key, size)])}
        for size, count in frequent
    ]


def table(entries: list[CatalogEntry]) -> str:
    header = ("key", "en", "ja", "height", "landmark", "texture", "colors", "observed sizes")
    rows = [header] + [_table_row(entry) for entry in entries]
    widths = [max(len(row[column]) for row in rows) for column in range(len(header) - 1)]
    return "\n".join(
        "  ".join(cell.ljust(width) for cell, width in zip(row, widths, strict=False))
        + "  "
        + row[-1]
        for row in rows
    )


def _table_row(entry: CatalogEntry) -> tuple[str, ...]:
    return (
        entry["key"],
        entry["names"].get("en", ""),
        entry["names"].get("ja", ""),
        f"{entry['height']:g}",
        "yes" if entry["landmark"] else "",
        entry["texture"] or "",
        ",".join(entry["color_choices"]),
        _sizes_cell(entry),
    )


def _sizes_cell(entry: CatalogEntry) -> str:
    sizes = [
        f"{size['size'][0]:g}x{size['size'][1]:g} ({', '.join(size['recipes'])})"
        for size in entry["observed_sizes"]
    ]
    if entry["unexportable"]:
        sizes.append(f"{entry['unexportable']} not expressible")
    return "; ".join(sizes) or "-"


if __name__ == "__main__":
    main()
