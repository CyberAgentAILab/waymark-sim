# SPDX-License-Identifier: Apache-2.0
"""Parametric retail fixtures: budgets, isolation and footprint containment."""

import itertools
from functools import cache

import numpy as np
import pytest
from shapely.geometry import Point, Polygon

from waymark_sim.core.serialization import world_to_yaml
from waymark_sim.gen.generate import generate_world
from waymark_sim.maps.occupancy import OccupancyGrid
from waymark_sim.render.config import quality_preset
from waymark_sim.render.fixtures import FIXTURE_BUILDERS, fixture_meshes, shelf_board_heights
from waymark_sim.render.mesh import world_meshes
from waymark_sim.render.signs import sign_reservations

HIGH = quality_preset("high")
FIXTURE_RECIPES = ("supermarket", "hospital", "restaurant")  # between them, every builder


@cache
def _built(recipe="supermarket", seed=0):
    """(world, its fixture entities). Cached: the tests below are read-only and
    now ask for the same two worlds a dozen times each."""
    world = generate_world(recipe, seed)
    return world, [e for e in world.entities if e.category in FIXTURE_BUILDERS]


def test_every_builder_category_is_exercised_by_a_recipe():
    """A builder nothing places is a builder nothing checks."""
    placed = set()
    for recipe in FIXTURE_RECIPES:
        _, entities = _built(recipe)
        placed |= {e.category for e in entities}
    assert placed == set(FIXTURE_BUILDERS)


@pytest.mark.parametrize("recipe", FIXTURE_RECIPES)
def test_fixture_primitive_budget(recipe):
    """One primitive per finish, not one per box: a gondola is ~40 boxes."""
    world, entities = _built(recipe)
    for entity in entities:
        meshes = fixture_meshes(entity, HIGH, world.seed)
        assert meshes and len(meshes) <= 6, f"{entity.id}: {len(meshes or [])} primitives"


@pytest.mark.parametrize("recipe", FIXTURE_RECIPES)
def test_fixtures_are_high_quality_only(recipe):
    world, entities = _built(recipe)
    for entity in entities:
        assert fixture_meshes(entity, quality_preset("fast"), world.seed) is None


@pytest.mark.parametrize("recipe", FIXTURE_RECIPES)
def test_fixtures_never_appear_outside_the_visual_purpose(recipe):
    """Collision, LiDAR and semantic geometry must stay the plain prism."""
    world, entities = _built(recipe)
    ids = {e.id for e in entities}
    for purpose in ("collision", "lidar", "semantic"):
        for eid, meshes in world_meshes(world, purpose, quality="high").items():
            if eid in ids:
                assert len(meshes) == 1, f"{eid} is not a single prism for {purpose}"


def test_fixtures_leave_the_world_and_grid_untouched():
    world = generate_world("supermarket", 4)
    before_yaml = world_to_yaml(world)
    before_grid = OccupancyGrid.from_world(world, 0.05).data.copy()
    world_meshes(world, "visual", quality="high")
    assert world_to_yaml(world) == before_yaml
    np.testing.assert_array_equal(OccupancyGrid.from_world(world, 0.05).data, before_grid)


@pytest.mark.parametrize("recipe", FIXTURE_RECIPES)
def test_fixtures_stay_inside_their_own_footprint(recipe):
    """Unlike a facade, a fixture *is* the entity: nothing may stick out past
    the polygon the planner treats as solid."""
    world, entities = _built(recipe)
    for entity in entities:
        allowed = Polygon(entity.local_polygon("collision")).buffer(0.05)
        yaw = entity.pose[2]
        rot = np.array([[np.cos(-yaw), -np.sin(-yaw)], [np.sin(-yaw), np.cos(-yaw)]])
        for mesh in fixture_meshes(entity, HIGH, world.seed):
            local = (mesh.vertices[:, :2] - np.array(entity.pose[:2])) @ rot.T
            assert all(allowed.covers(Point(p)) for p in local), entity.id
            assert mesh.vertices[:, 2].max() <= entity.z_offset + entity.height + 0.05, entity.id


@pytest.mark.parametrize("recipe", FIXTURE_RECIPES)
def test_fixtures_are_deterministic(recipe):
    world, entities = _built(recipe)
    for entity in entities:
        first = fixture_meshes(entity, HIGH, world.seed)
        second = fixture_meshes(entity, HIGH, world.seed)
        for a, b in zip(first, second, strict=True):
            np.testing.assert_array_equal(a.vertices, b.vertices)


def test_no_fixture_carries_a_metallic_roughness_texture():
    """The pyrender/glTF channel conflict `materials` documents applies here
    too: roughness and metallic stay scalar."""
    world, entities = _built()
    for entity in entities:
        for mesh in fixture_meshes(entity, HIGH, world.seed):
            assert mesh.visual.material.metallicRoughnessTexture is None


def test_emissive_panes_use_a_factor_of_one():
    """pyrender squares `emissiveFactor`, so only 1.0 leaves the authored
    interior image intact."""
    world, entities = _built()
    for entity in entities:
        for mesh in fixture_meshes(entity, HIGH, world.seed):
            material = mesh.visual.material
            if getattr(material, "emissiveTexture", None) is not None:
                np.testing.assert_allclose(material.emissiveFactor, 1.0)


def test_shelf_boards_are_spaced_and_fit_the_unit():
    world, _ = _built()
    shelf = next(e for e in world.entities if e.category == "shelf")
    heights = shelf_board_heights(shelf)
    assert len(heights) >= 3
    assert heights[0] >= 0.2 and heights[-1] < shelf.height
    assert all(b - a > 0.2 for a, b in itertools.pairwise(heights))


def test_shelf_end_uprights_clear_the_end_cap_sign():
    """Regression: an upright flush with the face swallowed the end-cap board,
    which is the sign the goal camera is pointed at."""
    world, _ = _built()
    shelf = next(e for e in world.entities if e.category == "shelf")
    xs = [p[0] for p in shelf.local_polygon("visual")]
    yaw = shelf.pose[2]
    rot = np.array([[np.cos(-yaw), -np.sin(-yaw)], [np.sin(-yaw), np.cos(-yaw)]])
    bands = sign_reservations(shelf)
    for mesh in fixture_meshes(shelf, HIGH, world.seed):
        local = (mesh.vertices[:, :2] - np.array(shelf.pose[:2])) @ rot.T
        z = mesh.vertices[:, 2]
        for b0, b1, _ in bands or ((0.45, 0.85, 0.0),):
            hit = (local[:, 0] > max(xs) + 0.015) & (z > b0) & (z < b1)
            assert not hit.any()


@pytest.mark.parametrize(
    "extent,seats",
    [((1.00, 1.20), 2), ((1.40, 1.40), 4), ((2.30, 1.40), 6)],
)
def test_dining_table_seats_two_four_or_six(extent, seats):
    """The seat count is derived from the footprint, never passed in, so it is
    the builder -- not the recipe -- that has to be pinned. Counting seat pans
    rather than chairs, because a pan is the one part every chair has exactly
    one of."""
    from waymark_sim.gen.common import box_entity
    from waymark_sim.render.fixtures import CHAIR_RGB, PAINTED, Parts, _dining_table

    lx, ly = extent
    entity = box_entity("t", "dining_table", (0, 0, 0), lx, ly, height=0.92)
    parts = Parts()
    _dining_table(entity, HIGH, None, parts)
    chairs = parts.shaded[(*PAINTED, *CHAIR_RGB)]
    assert len(chairs) == 2 * seats, f"{len(chairs) / 2:g} chairs, wanted {seats}"


@pytest.mark.parametrize("category", sorted(FIXTURE_BUILDERS))
def test_a_fixture_is_never_a_single_flat_slab(category):
    """The point of building these is depth. A builder that emitted one box
    would pass every other check here."""
    # Whichever recipe places it first; that every category is placed at all is
    # `test_every_builder_category_is_exercised_by_a_recipe`.
    world, entity = next(
        (world, entity)
        for world, entities in map(_built, FIXTURE_RECIPES)
        for entity in entities
        if entity.category == category
    )
    meshes = fixture_meshes(entity, HIGH, world.seed)
    assert sum(len(m.faces) for m in meshes) > 12 * 3, category


@pytest.mark.parametrize("lx", [0.9, 1.0, 1.4, 1.8, 2.3, 2.8, 3.5])
@pytest.mark.parametrize("ly", [0.9, 1.1, 1.2, 1.4, 2.0, 2.6])
def test_dining_table_seating_follows_the_footprint_at_any_size(lx, ly):
    """The general rule behind the three sizes above, which pin only themselves.

    `_dining_table`'s docstring claims the arithmetic "holds at every size in
    between rather than only at the three that ship" -- so state the law and
    check it, rather than trusting three examples to imply it. Each face
    parallel to the long axis carries `int(long / SEAT_PITCH)` chairs, and the
    two ends carry one apiece once the short axis reaches `END_MIN`:

        chairs = 2 * max(1, int(long / SEAT_PITCH)) + (2 if short >= END_MIN else 0)

    Containment is asserted in the same sweep because it is the half of the
    claim that actually matters: the footprint is what the planner treats as
    solid, so a chair outside it is something the camera shows and the LiDAR
    does not.
    """
    import numpy as np

    from waymark_sim.gen.common import box_entity
    from waymark_sim.render.fixtures import (
        CHAIR_RGB,
        END_MIN,
        PAINTED,
        SEAT_PITCH,
        Parts,
        _dining_table,
    )

    entity = box_entity("t", "dining_table", (0, 0, 0), lx, ly, height=0.92)
    parts = Parts()
    _dining_table(entity, HIGH, None, parts)

    long_axis, short_axis = max(lx, ly), min(lx, ly)
    expected = 2 * max(1, int(long_axis / SEAT_PITCH)) + (2 if short_axis >= END_MIN else 0)
    chairs = parts.shaded[(*PAINTED, *CHAIR_RGB)]
    assert len(chairs) == 2 * expected, f"{len(chairs) / 2:g} chairs, wanted {expected}"

    for boxes in parts.shaded.values():
        for box in boxes:
            corners = np.asarray(box.vertices)[:, :2]
            assert np.all(np.abs(corners[:, 0]) <= lx / 2 + 1e-9), f"overhangs x at {lx}x{ly}"
            assert np.all(np.abs(corners[:, 1]) <= ly / 2 + 1e-9), f"overhangs y at {lx}x{ly}"
