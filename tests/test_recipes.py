# SPDX-License-Identifier: Apache-2.0
import numpy as np
import pytest
from shapely.geometry import Point, Polygon

from waymark_sim.gen.generate import generate_world
from waymark_sim.gen.recipes import available_recipes
from waymark_sim.gen.validate import MIN_START_GOAL_PATH_LENGTH
from waymark_sim.maps.occupancy import OccupancyGrid

N_SEEDS = 20
# A spawn "sampled over the whole free space" must spread further than the old
# per-recipe entrance jitter (at most ±1.5 m, i.e. a ~3.4 m box diagonal).
MIN_SPAWN_SPREAD = 5.0


def _navigable_contains(world, xy) -> bool:
    for spec in world.navigable:
        poly = Polygon(spec.exterior, holes=[list(h) for h in spec.holes])
        if poly.contains(Point(xy)):
            return True
    return False


@pytest.mark.parametrize("recipe", available_recipes())
def test_generation_success_and_invariants(recipe):
    for seed in range(N_SEEDS):
        world = generate_world(recipe, seed)

        assert world.instruction is not None
        for lang in ("en", "ja"):
            assert world.instruction.texts[lang].strip()

        assert world.goals, f"{recipe} seed={seed}: no goals"
        goal = world.goal
        assert _navigable_contains(world, goal.pose[:2]), (
            f"{recipe} seed={seed}: goal {goal.entity_id} at {goal.pose[:2]} not navigable"
        )
        assert _navigable_contains(world, world.spawn[:2])

        # Goal entity must exist and be a landmark.
        entity = world.entity(goal.entity_id)
        assert entity.is_landmark


@pytest.mark.parametrize("recipe", available_recipes())
def test_seeds_produce_different_worlds(recipe):
    w0 = generate_world(recipe, 0)
    w1 = generate_world(recipe, 1)
    assert w0.entities != w1.entities or w0.instruction != w1.instruction


@pytest.mark.parametrize("recipe", available_recipes())
def test_every_goal_is_a_real_episode_from_spawn(recipe):
    """Validation admits a goal only if its A* path from the spawn is at least
    MIN_START_GOAL_PATH_LENGTH, so no seed yields a trivially short episode."""
    for seed in range(5):
        short = [
            (goal_id, length)
            for goal_id, length in _spawn_to_goal_path_lengths(generate_world(recipe, seed))
            if length is None or length < MIN_START_GOAL_PATH_LENGTH
        ]
        assert not short, f"{recipe} seed={seed}: goals too close to spawn {short}"


def _spawn_to_goal_path_lengths(world) -> list[tuple[str, float | None]]:
    resolution = world.config.get("map_resolution", 0.05)
    inflated = OccupancyGrid.from_world(world, resolution).inflated(world.robot_radius + 0.05)
    return [
        (goal.entity_id, inflated.shortest_path_length(world.spawn[:2], goal.pose[:2]))
        for goal in world.goals
    ]


@pytest.mark.parametrize("recipe", available_recipes())
def test_spawn_varies_across_seeds(recipe):
    """The spawn is sampled over the whole free space, not jittered around one
    entrance, so a per-seed eval loop sees many start locations."""
    spawns = np.array([generate_world(recipe, seed).spawn[:2] for seed in range(8)])
    spread = spawns.max(axis=0) - spawns.min(axis=0)
    assert float(np.linalg.norm(spread)) > MIN_SPAWN_SPREAD, (
        f"{recipe}: spawns cluster within {spread}"
    )


@pytest.mark.slow
def test_supermarket_100_seeds():
    retries = []
    for seed in range(100):
        world = generate_world("supermarket", seed)
        retries.append(world.meta["retries"])
    assert np.mean(retries) < 1.0  # nearly all seeds succeed on the first attempt


# -- floor clutter --------------------------------------------------------------

CLUTTER_CATEGORIES = ("trash_bin", "hydrant", "wet_floor_sign")


@pytest.mark.parametrize("recipe", available_recipes())
@pytest.mark.parametrize("seed", range(4))
def test_clutter_is_purely_additive(recipe, seed):
    """Clutter draws from its own `named_rng` substream, so adding it must not
    move a single existing entity, the spawn, or the goal pool. That is the
    whole reason for a dedicated stream rather than an extra draw on an
    existing one -- an extra draw would reshuffle every layout on every seed.
    """
    with_clutter = generate_world(recipe, seed)
    without = generate_world(recipe, seed, config={"n_clutter": 0})
    base = [e for e in with_clutter.entities if e.category not in CLUTTER_CATEGORIES]

    assert [e.id for e in base] == [e.id for e in without.entities]
    for a, b in zip(base, without.entities, strict=True):
        assert a.pose == b.pose and a.footprint == b.footprint and a.color_rgb == b.color_rgb
    assert with_clutter.spawn == without.spawn
    assert [g.entity_id for g in with_clutter.goals] == [g.entity_id for g in without.goals]


@pytest.mark.parametrize("recipe", available_recipes())
def test_clutter_is_placed_collidable_and_never_a_goal(recipe):
    """Clutter exists so the camera and the LiDAR agree about it; it is not a
    destination, so it must stay out of the instruction vocabulary."""
    world = generate_world(recipe, 0)
    clutter = [e for e in world.entities if e.category in CLUTTER_CATEGORIES]
    assert clutter, f"{recipe} placed no clutter"
    goal_ids = {g.entity_id for g in world.goals}
    for entity in clutter:
        assert entity.flags.collidable and entity.flags.lidar_visible
        assert entity.flags.camera_visible
        assert not entity.is_landmark and entity.id not in goal_ids


# -- hospital -------------------------------------------------------------------
#
# The hospital is the second recipe whose corridor network is a pure function of
# its config (the supermarket is the first), which is what lets it ship a
# nav-graph hint. `test_navgraph.py` checks the hint itself; what follows is the
# layout property that hint rests on, plus the department vocabulary.


@pytest.fixture(scope="module")
def hospital_worlds():
    """Default-config hospital worlds shared by the read-only tests below."""
    return [generate_world("hospital", seed) for seed in range(10)]


@pytest.mark.parametrize(
    "config",
    [
        {"corridor_width": 1.0},  # narrower than min_corridor_width
        {"ring_corridor_width": 1.0},  # ring corridors too narrow
        {"hall_width": 7.0},  # reception leaves no walkway beside it
        {"n_north_rooms": 10},  # 14 rooms > len(DEPARTMENTS)
        {"width": 22.0},  # island wings fall below min_room_width
        {"n_bench_rows": 5},  # chair rows would crowd the reception
    ],
)
def test_infeasible_hospital_config_fails_loudly(config):
    """Every position is derived, so a config that cannot work is knowable up
    front: say so instead of exhausting all ten generation attempts."""
    with pytest.raises(ValueError):
        generate_world("hospital", 0, config=config)


def test_hospital_department_names_are_unique_per_world(hospital_worlds):
    """Departments are drawn without replacement, so every room name stays a
    usable plain instruction reference."""
    for world in hospital_worlds:
        rooms = [e for e in world.entities if e.category == "store"]
        for lang in ("en", "ja"):
            names = [e.names[lang] for e in rooms]
            assert len(names) == len(set(names)), f"seed={world.seed} lang={lang}"


def test_hospital_departments_overlap_mall_genres_only_at_pharmacy():
    """Departments and mall genres share `STORE_PALETTE`, so a second overlap
    would silently hand one palette entry to two vocabularies."""
    from waymark_sim.gen.recipes.hospital import DEPARTMENTS
    from waymark_sim.gen.recipes.mall import GENRES

    overlap = {key for key, *_ in DEPARTMENTS} & {key for key, *_ in GENRES}
    assert overlap == {"pharmacy"}


def test_hospital_corridor_furniture_never_moves_with_the_seed():
    """What the nav-graph hint rests on. The mall places corridor furniture per
    seed, so its extracted graph varies with the seed; every obstacle standing
    in the hospital corridor must be config-fixed instead. Clutter is off
    because it is the one element deliberately drawn from the seed -- the
    claim here is about the structure the hint describes."""
    from waymark_sim.core.world_index import entity_world_polygon

    occupants = set()
    for seed in range(10):
        world = generate_world("hospital", seed, config={"n_clutter": 0})
        # The corridor the hint runs down is already published as a region.
        corridor = next(r for r in world.regions if r.id == "main_corridor")
        band = Polygon(corridor.polygon).buffer(-0.01)
        occupants.add(
            frozenset(
                (e.id, e.pose)
                for e in world.entities
                if e.flags.collidable and entity_world_polygon(e).intersects(band)
            )
        )
    assert len(occupants) == 1, "corridor obstacles moved with the seed"


def test_hospital_regions_name_the_semantic_places(hospital_worlds):
    """The zone vocabulary a hospital instruction or planner reasons over:
    the patient-dense places and the staff side of the counter."""
    regions = {r.id: r for r in hospital_worlds[0].regions}
    assert set(regions) == {"entrance", "reception", "waiting_area", "staff_area", "main_corridor"}
    for region in regions.values():
        for lang in ("en", "ja"):
            assert region.names[lang].strip()


# -- restaurant -----------------------------------------------------------------
#
# The third recipe whose structure is a pure function of its config, and the
# first whose free space is a two-dimensional *lattice* rather than a comb or a
# corridor. `test_navgraph.py` checks the hint; what follows is the layout and
# vocabulary that hint rests on.


@pytest.fixture(scope="module")
def restaurant_worlds():
    """Default-config restaurant worlds shared by the read-only tests below."""
    return [generate_world("restaurant", seed) for seed in range(10)]


@pytest.mark.parametrize(
    "config",
    [
        {"kitchen_counter_gap": 0.6},  # a 0.30 m robot cannot fit through it
        {"kitchen_counter_gap": 13.0},  # the gap eats the counter run
        {"n_table_cols": 8},  # street aisles fall below min_aisle_width
        {"n_table_rows": 4},  # no such row in ROW_PLAN
        {"kitchen_width": 3.0},  # no room for the line, the islands and the dish
        {"boh_depth": 4.0},  # the kitchen is too shallow for the same four
        {"boh_depth": 8.4},  # ... and too deep leaves no aisle at the counter
        {"kitchen_island_len": 12.0},  # the islands overrun the kitchen
        {"n_boh_doors": 9},  # > len(BOH_DOORS)
        {"door_frontage": 3.0},  # leaves under 1.2 m between door leaves
        {"door_reveal": 0.12},  # under the fixture floor: an invisible door
        {"width": 16.0},  # no back-of-house block left at all
        {"table_block_y": 2.0},  # no entrance walkway left south of the tables
        {"counter_len": 12.0},  # the counter run overruns the dining floor
    ],
)
def test_infeasible_restaurant_config_fails_loudly(config):
    """Every position is derived, so a config that cannot work is knowable up
    front: say so instead of exhausting all ten generation attempts."""
    with pytest.raises(ValueError):
        generate_world("restaurant", 0, config=config)


def test_restaurant_landmark_names_are_unique_per_world(restaurant_worlds):
    """The instruction generator separates landmarks by *English base name*, so
    a lattice of fifteen identical tables would make every plain reference
    ambiguous. One table per street is named -- from a vocabulary drawn without
    replacement -- and the rest are not landmarks at all. The two potted plants
    are the deliberate exception: they share a name so that the region
    reference, and not the plain one, has to resolve them."""
    for world in restaurant_worlds:
        named = [e for e in world.landmarks if e.category != "plant"]
        for lang in ("en", "ja"):
            names = [e.names[lang] for e in named]
            assert len(names) == len(set(names)), f"seed={world.seed} lang={lang}"
        plants = [e for e in world.landmarks if e.category == "plant"]
        assert len({e.names["en"] for e in plants}) == 1 and len(plants) == 2


def test_restaurant_always_has_both_restrooms(restaurant_worlds):
    """The regression guard for the defect this layout revision exists to fix.

    The restrooms used to be drawn from `BOH_ROOMS` without replacement, so a
    seed could get one of them or neither (seeds 1, 3 and 5 all did). "Where is
    the toilet" must have an answer on every seed, so the pair is placed
    unconditionally and is not part of any vocabulary."""
    for world in restaurant_worlds:
        names = {e.names["en"] for e in world.landmarks}
        assert {"men's restroom", "women's restroom"} <= names, world.seed
        # And they must be reachable destinations, not just scenery.
        goal_ids = {g.entity_id for g in world.goals}
        rooms = [e for e in world.landmarks if e.names["en"].endswith("restroom")]
        assert {e.id for e in rooms} <= goal_ids


def test_restaurant_seats_two_four_and_six(restaurant_worlds):
    """The dining floor is zoned by row -- two-tops nearest the door, six-tops
    at the back -- and one table per column is named, so every world offers a
    goal at each size. The seat count is in the name because that is the thing a
    diner asks for."""
    for world in restaurant_worlds:
        named = [e for e in world.landmarks if e.category == "dining_table"]
        assert {e.semantics["seats"] for e in named} == {"2", "4", "6"}
        for entity in named:
            seats = entity.semantics["seats"]
            assert seats in entity.names["ja"], entity.names["ja"]
        # Row zoning: the footprint grows monotonically toward the back.
        by_y = sorted(
            (e for e in world.entities if e.category == "dining_table"),
            key=lambda e: e.pose[1],
        )
        widths = [max(p[0] for p in e.local_polygon("collision")) * 2 for e in by_y]
        assert widths == sorted(widths), "table sizes must grow from the door inward"


def test_restaurant_unnamed_tables_stay_out_of_the_goal_pool(restaurant_worlds):
    """The un-named tables are real obstacles and must be collidable and
    visible -- they are simply not destinations."""
    for world in restaurant_worlds:
        goal_ids = {g.entity_id for g in world.goals}
        tables = [e for e in world.entities if e.category == "dining_table"]
        assert len(tables) == 15 and sum(e.is_landmark for e in tables) == 5
        for table in tables:
            assert table.flags.collidable and table.flags.lidar_visible
            if not table.is_landmark:
                assert table.id not in goal_ids


def test_restaurant_dining_floor_furniture_never_moves_with_the_seed():
    """What the nav-graph hint rests on. Every table and counter on the
    dining floor must be config-fixed; clutter is off because it is the one
    element deliberately drawn from the seed."""
    from waymark_sim.core.world_index import entity_world_polygon

    occupants = set()
    for seed in range(10):
        world = generate_world("restaurant", seed, config={"n_clutter": 0})
        floor = next(r for r in world.regions if r.id == "table_area")
        band = Polygon(floor.polygon).buffer(-0.01)
        occupants.add(
            frozenset(
                (e.id, e.pose)
                for e in world.entities
                if e.flags.collidable and entity_world_polygon(e).intersects(band)
            )
        )
    assert len(occupants) == 1, "dining floor obstacles moved with the seed"


def test_restaurant_kitchen_is_enterable(restaurant_worlds):
    """The kitchen is open to the dining room over its counter, but the counter
    is solid, so the one gap at its east end is the only way in -- which is what
    keeps the kitchen the world's only dead end. The gap has to be genuinely
    navigable, and the goals inside have to survive validation."""
    from waymark_sim.maps.occupancy import OccupancyGrid

    world = restaurant_worlds[0]
    cfg = world.config
    inside = Polygon(next(r for r in world.regions if r.id == "kitchen").polygon)
    goal_ids = {g.entity_id for g in world.goals}
    in_kitchen = [e for e in world.landmarks if inside.contains(Point(e.pose[0], e.pose[1]))]
    assert {e.id for e in in_kitchen} <= goal_ids and len(in_kitchen) >= 5
    # No barrier anywhere but the front door: the counter, not a wall, is what
    # separates the line from the floor.
    assert [e.id for e in world.entities if e.category == "barrier"] == ["door_barrier"]
    # And a robot-sized disc fits through the gap at the counter's east end.
    grid = OccupancyGrid.from_world(world, 0.05)
    free = grid.inflated(world.robot_radius + 0.05).free_mask()
    gap_x = cfg["wall_thickness"] + cfg["kitchen_width"] - cfg["kitchen_counter_gap"] / 2
    gap_y = (
        cfg["depth"] - cfg["wall_thickness"] - cfg["boh_depth"] + cfg["kitchen_counter_depth"] / 2
    )
    gy, gx = grid.world_to_grid(np.asarray([gap_x, gap_y]))
    assert free[gy, gx], "the kitchen entry gap is not navigable"


def test_restaurant_regions_name_the_semantic_places(restaurant_worlds):
    """The zone vocabulary a restaurant floor plan is described in."""
    regions = {r.id: r for r in restaurant_worlds[0].regions}
    assert set(regions) == {
        "entrance",
        "waiting_area",
        "table_area",
        "counter_area",
        "service_line",
        "restrooms",
        "staff_area",
        "kitchen",
    }
    for region in regions.values():
        for lang in ("en", "ja"):
            assert region.names[lang].strip()


def test_door_reveal_floor_matches_the_fixture_builder():
    """`restaurant.MIN_DOOR_REVEAL` is a copy of `fixtures.MIN_FIXTURE_EXTENT`,
    and has to be: `gen` sits below `render`, so importing the real constant
    would pull trimesh into world generation. A copy that drifts is worse than
    the magic number it replaced -- the recipe would accept a reveal the
    renderer silently refuses, and the door would ship as a bare plank with no
    error anywhere. This is the assertion that stops that."""
    from waymark_sim.gen.recipes.restaurant import MIN_DOOR_REVEAL
    from waymark_sim.render.fixtures import MIN_FIXTURE_EXTENT

    assert MIN_DOOR_REVEAL == MIN_FIXTURE_EXTENT
