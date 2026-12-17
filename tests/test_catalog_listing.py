# SPDX-License-Identifier: Apache-2.0
"""`pixi run catalog`: every category, with the sizes shipped recipes use."""

from __future__ import annotations

import json
import sys
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

from waymark_sim.core.types import Entity
from waymark_sim.gen.catalog import default_catalog
from waymark_sim.gen.common import rect_footprint
from waymark_sim.gen.world_document import DOCUMENT_RECIPE

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import catalog as catalog_script


@pytest.fixture(scope="module")
def json_entries() -> list[dict]:
    """The script's ``--json`` output, generated once for the module."""
    buffer = StringIO()
    with mock.patch.object(sys, "argv", ["catalog.py", "--json"]), redirect_stdout(buffer):
        catalog_script.main()
    return json.loads(buffer.getvalue())


def test_json_lists_every_catalog_key(json_entries: list[dict]) -> None:
    assert [entry["key"] for entry in json_entries] == list(default_catalog().categories)


def test_json_carries_the_catalog_values(json_entries: list[dict]) -> None:
    for entry in json_entries:
        spec = default_catalog().spec(entry["key"])
        assert entry["names"] == spec.names
        assert entry["height"] == spec.height
        assert entry["landmark"] == spec.landmark
        assert entry["texture"] == spec.texture
        assert entry["color_choices"] == [choice.key for choice in spec.color_choices]


@pytest.mark.parametrize("recipe", ["restaurant", "supermarket"])
def test_categories_of_a_recipe_have_observed_sizes(json_entries: list[dict], recipe: str) -> None:
    sizes_by_key = {entry["key"]: entry["observed_sizes"] for entry in json_entries}
    recipe_categories = {
        entity.category
        for seed in catalog_script.SEEDS
        for entity in catalog_script.generate_world(recipe, seed).entities
    }
    assert recipe_categories
    for category in recipe_categories:
        sizes = sizes_by_key[category]
        assert 0 < len(sizes) <= catalog_script.MAX_SIZES_PER_CATEGORY, category
        assert all(len(size["size"]) == 2 and size["count"] > 0 for size in sizes)


def test_table_has_one_row_per_category(json_entries: list[dict]) -> None:
    lines = catalog_script.table(json_entries).splitlines()
    assert len(lines) == len(json_entries) + 1
    assert all(
        line.split()[0] == entry["key"] for line, entry in zip(lines[1:], json_entries, strict=True)
    )


def _box(category: str, width: float, depth: float, **overrides: float) -> Entity:
    return Entity(
        id=f"{category}_{width}x{depth}",
        category=category,
        pose=(0.0, 0.0, 0.0),
        footprint=rect_footprint(width, depth),
        height=1.0,
        **overrides,
    )


def _worlds(entities_by_recipe: dict[str, list[Entity]]) -> dict[str, list[SimpleNamespace]]:
    """Stand-in worlds: ``observe_sizes`` reads nothing but ``entities``."""
    return {
        recipe: [SimpleNamespace(entities=entities)]
        for recipe, entities in entities_by_recipe.items()
    }


def _entry(entities_by_recipe: dict[str, list[Entity]], key: str) -> catalog_script.CatalogEntry:
    observations = catalog_script.observe_sizes(_worlds(entities_by_recipe))
    entries = catalog_script.catalog_entries(default_catalog(), observations)
    return next(entry for entry in entries if entry["key"] == key)


def test_inexpressible_entity_is_counted_not_sized() -> None:
    key = next(iter(default_catalog().categories))
    entry = _entry({"restaurant": [_box(key, 1.0, 2.0), _box(key, 3.0, 4.0, z_offset=0.5)]}, key)
    assert entry["unexportable"] == 1
    assert [size["size"] for size in entry["observed_sizes"]] == [[1.0, 2.0]]


def test_float_noise_merges_into_one_size_listing_every_recipe() -> None:
    key = next(iter(default_catalog().categories))
    noisy_width = 1.2 + 1e-12
    entry = _entry({"plaza": [_box(key, 1.2, 0.8)], "mall": [_box(key, noisy_width, 0.8)]}, key)
    assert entry["observed_sizes"] == [
        {"size": [1.2, 0.8], "count": 2, "recipes": ["mall", "plaza"]}
    ]


def test_sizes_keep_the_most_frequent_up_to_the_cap() -> None:
    key = next(iter(default_catalog().categories))
    entities = [_box(key, float(width), 1.0) for width in range(1, 7) for _ in range(width)]
    entry = _entry({"restaurant": entities}, key)
    widths = [size["size"][0] for size in entry["observed_sizes"]]
    # The listing promises the top five; spelt out so a changed cap fails here.
    assert widths == [6.0, 5.0, 4.0, 3.0, 2.0]


def test_document_recipe_is_not_generated(monkeypatch: pytest.MonkeyPatch) -> None:
    generated: list[str] = []

    def fake_generate_world(recipe: str, seed: int) -> SimpleNamespace:
        generated.append(recipe)
        return SimpleNamespace(entities=[])

    recipes = [DOCUMENT_RECIPE, "restaurant"]
    monkeypatch.setattr(catalog_script, "available_recipes", lambda: recipes)
    monkeypatch.setattr(catalog_script, "generate_world", fake_generate_world)
    monkeypatch.setattr(sys, "argv", ["catalog.py", "--json"])
    with redirect_stdout(StringIO()):
        catalog_script.main()
    assert set(generated) == {"restaurant"}


def test_sizes_one_millimetre_apart_stay_distinct() -> None:
    key = next(iter(default_catalog().categories))
    entry = _entry({"restaurant": [_box(key, 1.2, 0.8), _box(key, 1.201, 0.8)]}, key)
    assert sorted(size["size"][0] for size in entry["observed_sizes"]) == [1.2, 1.201]


@pytest.mark.parametrize("count", [1, 2])
def test_table_shows_the_inexpressible_count_only_when_nonzero(count: int) -> None:
    key = next(iter(default_catalog().categories))
    inexpressible = _entry({"restaurant": [_box(key, 3.0, 4.0, z_offset=0.5)] * count}, key)
    expressible = _entry({"restaurant": [_box(key, 1.0, 2.0)]}, key)
    row = catalog_script.table([inexpressible]).splitlines()[1]
    assert f"{count} not expressible" in row
    assert "not expressible" not in catalog_script.table([expressible])
