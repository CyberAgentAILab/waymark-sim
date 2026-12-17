# SPDX-License-Identifier: Apache-2.0
"""Restaurant recipe: an open (live) kitchen behind a long pass counter, a
lattice of dining tables in two-, four- and six-seat sizes, a counter-seat run
with its back bar, and a solid back-of-house block whose face carries the staff
and restroom doors (default 26 x 21 m, entrance on the south wall).

    +---------------------------------------------------------------------+ N
    | [reach-in]  [==== cook line + hood ====][ shelf ][ dish station ]|sh |
    | [freezer ]  [===== prep island =====]  [= plating =]             |el |
    |                     KITCHEN (open)                             gap|f |
    |=[=========== KITCHEN COUNTER, no stools ===================]=|  |    |
    |   [STAFF ROOM]        [MEN'S RESTROOM]      [WOMEN'S RESTROOM]  block|
    |  ##  ##  ##  ##  ##   6-tops                              | ctr |    |
    |  ##  ##  ##  ##  ##   4-tops                              | ctr |    |
    |  ##  ##  ##  ##  ##   2-tops                              | ctr |    |
    | P     bench    [host] [menu] [cashier]                        P      |
    +---------------------------====door====-------------------------------+ S

What this recipe is for. The other four recipes give a planner a comb of
parallel aisles (supermarket), a corridor (mall, hospital) or an open field
(plaza). A dining room is none of those: free space is a genuine *lattice*, so
between any two points there are many routes of nearly equal length and many
places a single obstacle costs nothing. The hint below carries 25 independent
cycles against the hospital's 2.

Table sizes are zoned by row -- two-tops nearest the door, four-tops in the
middle, six-tops at the back -- which is how a real dining room is laid out and
which also varies the width of the gap a robot threads at each row. The column
pitch is the widest row's, so the streets stay straight and only the row heights
differ; `ROW_PLAN` is the whole of that decision.

The kitchen is *open*: there is no wall between it and the dining room, only the
pass counter, so the cook line, the hood and the islands are all in frame from
the floor. A single gap at the counter's east end is the staff entry, which
keeps the kitchen the world's only dead end -- the one place a plan has to
commit to going in and backing out.

Back of house is a solid block, not rooms. What a diner needs is not a modelled
toilet but an answer to "where is it", so the block's face carries three doors
with plaques on them. The block being solid is what stops sixty square metres of
unreachable floor opening up behind them.

Every structural position is a pure function of the config. The seed only
touches semantics (which section name lands on which table), the spawn pose
and the clutter substream; there is no "layout" stream, so the lattice, the
network and the hint derived from them are identical on every seed.

Aisle width is guaranteed constructively in both axes, the way the supermarket
guarantees it in one: (block - sum occupied) / (n + 1) >= min width.

Entity front convention: local +x faces the open space (used for goal poses).
"""

from __future__ import annotations

import numpy as np
from shapely.geometry import box as shapely_box

from waymark_sim.core.rng import named_rng
from waymark_sim.core.types import (
    Entity,
    EntityFlags,
    GraphNodeSpec,
    GraphSpec,
    Region,
    World,
)
from waymark_sim.gen.catalog import default_catalog
from waymark_sim.gen.common import (
    box_entity,
    goal_in_front,
    navigable_from_entities,
    place_clutter,
    random_free_pose,
)
from waymark_sim.gen.recipes import register

DEFAULTS = {
    "n_clutter": 6,
    "width": 26.0,
    "depth": 21.0,
    "wall_thickness": 0.2,
    "door_width": 3.0,  # the front entrance opening
    # -- back of house --------------------------------------------------------
    "boh_depth": 6.4,  # band depth, measured down from the north wall
    "boh_height": 3.0,  # the solid block behind the doors
    "kitchen_width": 16.0,  # kitchen outer extent from the west wall
    "kitchen_counter_depth": 0.8,
    "kitchen_counter_gap": 1.6,  # staff / robot entry at the counter's east end
    "kitchen_north_band": 0.9,  # cook line and dish station depth
    "kitchen_north_aisle": 1.4,  # cook line -> islands
    "kitchen_island_depth": 0.8,
    "kitchen_island_len": 6.0,  # prep island
    "kitchen_island_gap": 1.6,  # cross aisle between the two islands
    "kitchen_plating_len": 4.0,  # plating island
    "kitchen_west_band": 0.8,  # reach-ins against the west wall
    "kitchen_west_aisle": 1.6,  # reach-ins -> prep island
    "kitchen_shelf_band": 0.5,  # dry-goods shelving depth
    "range_len": 5.0,
    "dish_len": 3.4,
    "n_boh_doors": 3,
    "door_frontage": 1.0,  # leaf width
    "door_reveal": 0.22,  # how far the leaf stands PROUD of the block
    # -- dining floor ---------------------------------------------------------
    "n_table_cols": 5,
    "n_table_rows": 3,  # must match len(ROW_PLAN)
    "table_block_y": 3.6,  # south edge of the table block
    "counter_len": 7.2,
    "counter_y": 8.0,
    "counter_depth": 1.2,  # the run plus its stool band
    "counter_gangway": 0.9,  # staff side between the counter and the back bar
    "back_bar_depth": 0.4,
    "walkway_y": 1.9,  # entrance walkway centreline
    # -- constructive minima --------------------------------------------------
    "min_aisle_width": 1.6,  # N-S streets: every table goal lands in one
    "min_row_aisle": 1.0,  # E-W cross aisles: pass-throughs, never a goal
    "min_pass_aisle": 1.4,  # the cross aisle the kitchen counter's goal is in
    "min_counter_len": 4.0,
    "min_kitchen_aisle": 1.2,
    "robot_radius": 0.30,
    "map_resolution": 0.05,
    "lang": "en",
}

# South -> north: (seats, x extent, y extent). The x extents differ only so a
# six-top can be a rectangle; the column pitch is max(lx), so the streets stay
# straight and a narrow row simply gets more room at its own row. The seat count
# is not passed to the renderer -- `render.fixtures._dining_table` derives it
# from the footprint -- so these three numbers are the whole specification.
ROW_PLAN = ((2, 1.00, 1.20), (4, 1.40, 1.40), (6, 2.30, 1.40))
SEAT_WORDS = {2: "two", 4: "four", 6: "six"}

# Clearances the constructive guards below compare against. Named rather than
# written into the comparisons because each is a different physical claim, and
# a bare number in a guard says which one it is only to whoever wrote it.
WALKWAY_CLEARANCE = 1.2  # walkway centreline -> the first row of tables
DOOR_SEPARATION = 1.2  # blank block face between two back-of-house door leaves
KITCHEN_LINE_GAP = 1.6  # cook line -> dish station along the kitchen's north wall
COUNTER_END_CLEARANCE = 1.0  # floor left past both ends of the counter-seat run
DOOR_HEADROOM = 0.2  # block height above the door's architrave head
# Thinnest door leaf that still renders as a door. This mirrors
# `render.fixtures.MIN_FIXTURE_EXTENT` and cannot import it: `gen` sits below
# `render` and importing upward would pull trimesh into world generation. A test
# asserts the two agree, so the copy cannot drift silently.
MIN_DOOR_REVEAL = 0.2
# A doorway a 0.30 m robot drives through: its diameter, the collision margin
# the planner inflates by on each side, and a hand's width so a pursuit
# controller that overshoots slightly still clears the jamb.
ROBOT_DOORWAY_MARGIN = 0.05
ROBOT_DOORWAY_SLACK = 0.2

CLUTTER_SPECS = [
    ("trash_bin", 0.5, 0.5, 0.9),
    ("wet_floor_sign", 0.42, 0.42, 0.65),
]
# Counters only. Clutter loose in the table lattice would stand in the aisles
# the nav-graph hint treats as always open; a bin at the end of a counter run is
# where one actually lives.
CLUTTER_HOSTS = ("service_counter",)

# (key, en adjective, ja adjective). Drawn without replacement and combined with
# the row's seat count, so every named table is unique in both languages *and*
# says how many it seats -- which is the thing a diner actually asks for.
TABLE_SECTIONS = [
    ("window", "window", "窓際"),
    ("center", "center", "中央"),
    ("corner", "corner", "隅"),
    ("aisle", "aisle-side", "通路側"),
    ("quiet", "quiet", "静かな"),
    ("garden", "garden-view", "庭側"),
]

# West to east on the block's face. Fixed, never drawn from a vocabulary: "where
# is the toilet" must have an answer on every seed. The leaf colours are chosen
# low-luminance and mutually distinct, because `signs._plate_rgb` derives the
# plaque colour from `color_rgb` and white text needs a dark plate.
BOH_DOORS = [
    ("staff", "staff room", "スタッフルーム", (0.30, 0.24, 0.18)),
    ("men", "men's restroom", "男子トイレ", (0.20, 0.26, 0.36)),
    ("women", "women's restroom", "女子トイレ", (0.36, 0.22, 0.28)),
]

_INVISIBLE = EntityFlags(
    collidable=True, lidar_visible=False, camera_visible=False, floorplan_visible=False
)

_HOST_SIZE = (0.6, 1.4)  # host stand (depth, length), faces the door
_CASHIER_SIZE = (0.8, 1.8)
_BENCH_SIZE = (0.55, 2.1)
_MENU_SIZE = (0.35, 1.2)
_HOST_DX, _MENU_DX, _CASHIER_DX = 3.2, 4.6, 6.4  # east of the world centreline
_BENCH_DX = 2.5  # west of the door's west jamb


@register("restaurant", DEFAULTS)
def build(seed: int, cfg: dict, attempt: int = 0) -> World:
    rng_sem = named_rng(seed, "semantics", attempt)
    rng_spawn = named_rng(seed, "spawn", attempt)
    cat = default_catalog()

    w, d, t = float(cfg["width"]), float(cfg["depth"]), float(cfg["wall_thickness"])
    boh_d, boh_h = float(cfg["boh_depth"]), float(cfg["boh_height"])
    kw = float(cfg["kitchen_width"])
    kc_d, kc_gap = float(cfg["kitchen_counter_depth"]), float(cfg["kitchen_counter_gap"])
    kb_n, k_ail_n = float(cfg["kitchen_north_band"]), float(cfg["kitchen_north_aisle"])
    k_isl_d, k_isl_l = float(cfg["kitchen_island_depth"]), float(cfg["kitchen_island_len"])
    k_isl_gap, k_pl_l = float(cfg["kitchen_island_gap"]), float(cfg["kitchen_plating_len"])
    kb_w, k_ail_w = float(cfg["kitchen_west_band"]), float(cfg["kitchen_west_aisle"])
    kb_shelf = float(cfg["kitchen_shelf_band"])
    range_len, dish_len = float(cfg["range_len"]), float(cfg["dish_len"])
    n_doors, door_f = int(cfg["n_boh_doors"]), float(cfg["door_frontage"])
    door_reveal = float(cfg["door_reveal"])
    n_cols, n_rows = int(cfg["n_table_cols"]), int(cfg["n_table_rows"])
    counter_len, counter_y = float(cfg["counter_len"]), float(cfg["counter_y"])
    counter_d = float(cfg["counter_depth"])
    gangway, back_d = float(cfg["counter_gangway"]), float(cfg["back_bar_depth"])
    walkway_y = float(cfg["walkway_y"])
    robot_radius = float(cfg["robot_radius"])

    y_b = d - t - boh_d  # back-of-house band south face
    kx1 = t + kw  # kitchen / block boundary
    door_x0, door_x1 = w / 2 - cfg["door_width"] / 2, w / 2 + cfg["door_width"] / 2
    k_w = kx1 - t  # kitchen interior width
    kiy0 = y_b + kc_d  # kitchen interior south edge (behind the counter)
    k_d = (d - t) - kiy0  # kitchen interior depth
    kc_len = k_w - kc_gap  # counter run length
    boh_frontage = (w - t) - kx1
    k_ail_s = k_d - kb_n - k_ail_n - k_isl_d  # derived south strip
    k_ail_e = k_w - kb_w - k_ail_w - k_isl_l - k_isl_gap - k_pl_l - kb_shelf
    # The dining block, bounded west by the wall and east by the counter assembly.
    xb0 = t
    xb1 = w - t - back_d - gangway - counter_d
    yb0, yb1 = float(cfg["table_block_y"]), y_b
    bench_cx = door_x0 - _BENCH_DX
    island_x = max(lx for _, lx, _ in ROW_PLAN)
    row_ly = [ly for _, _, ly in ROW_PLAN]
    aisle_x = (xb1 - xb0 - n_cols * island_x) / (n_cols + 1)
    aisle_y = (yb1 - yb0 - sum(row_ly)) / (n_rows + 1)

    # -- constructive guards (a config that cannot work fails loudly) ----------
    if n_doors < 1:
        raise ValueError(
            f"n_boh_doors {n_doors}: the two restrooms are the point of the back-of-house "
            f"block, so a block with no doors on it is not a restaurant this recipe can build"
        )
    if boh_frontage <= 0 or k_d <= 0:
        raise ValueError(
            f"kitchen_width {kw:.2f} / boh_depth {boh_d:.2f} leave no back-of-house block "
            f"({boh_frontage:.2f} m) or no kitchen depth ({k_d:.2f} m)"
        )
    door_pitch = boh_frontage / n_doors
    if n_rows != len(ROW_PLAN):
        raise ValueError(
            f"n_table_rows {n_rows} != len(ROW_PLAN) {len(ROW_PLAN)}: the row plan fixes the "
            f"seat count per row (2/4/6); edit ROW_PLAN to change it"
        )
    if xb1 <= xb0 or yb1 <= yb0:
        raise ValueError(
            "the counter assembly and the back of house leave no dining floor: widen the "
            "restaurant or shrink them"
        )
    if aisle_x < cfg["min_aisle_width"]:
        raise ValueError(
            f"table aisle {aisle_x:.2f} < min {cfg['min_aisle_width']} (the back row's "
            f"{island_x:.2f} m six-tops set the column pitch): reduce n_table_cols or widen "
            f"the restaurant"
        )
    if aisle_y < cfg["min_row_aisle"]:
        raise ValueError(
            f"cross aisle {aisle_y:.2f} < min {cfg['min_row_aisle']}: move table_block_y south "
            f"or shorten the rows in ROW_PLAN"
        )
    if aisle_y < cfg["min_pass_aisle"]:
        raise ValueError(
            f"the aisle in front of the kitchen counter is {aisle_y:.2f} < "
            f"{cfg['min_pass_aisle']}, and the counter's own goal stands in it: reduce "
            f"boh_depth or move table_block_y south"
        )
    if yb0 < walkway_y + WALKWAY_CLEARANCE:
        raise ValueError(
            f"table_block_y {yb0:.2f} leaves no entrance walkway at y={walkway_y:.2f}: "
            f"move the table block north"
        )
    if kc_gap < 2 * (robot_radius + ROBOT_DOORWAY_MARGIN) + ROBOT_DOORWAY_SLACK:
        raise ValueError(
            f"kitchen entry gap {kc_gap:.2f} m is too narrow for a {robot_radius:.2f} m robot: "
            f"widen kitchen_counter_gap"
        )
    if kc_len < cfg["min_counter_len"]:
        raise ValueError(
            f"the entry gap leaves only {kc_len:.2f} m of kitchen counter (min "
            f"{cfg['min_counter_len']}): narrow kitchen_counter_gap or widen the kitchen"
        )
    need_w = kb_w + k_ail_w + k_isl_l + k_isl_gap + k_pl_l + cfg["min_kitchen_aisle"] + kb_shelf
    need_d = kb_n + k_ail_n + k_isl_d + cfg["min_kitchen_aisle"]
    if k_w < need_w or k_d < need_d:
        raise ValueError(
            f"kitchen interior {k_w:.2f} x {k_d:.2f} m cannot hold the cook line, the two "
            f"islands and the dish station (needs {need_w:.2f} x {need_d:.2f}): raise "
            f"kitchen_width / boh_depth or shrink the islands"
        )
    if range_len + dish_len + KITCHEN_LINE_GAP > k_w - kb_w - kb_shelf:
        raise ValueError(
            f"the cook line ({range_len:.2f}) and the dish station ({dish_len:.2f}) overrun "
            f"the kitchen's north wall: shorten them"
        )
    if door_pitch < door_f + DOOR_SEPARATION:
        raise ValueError(
            f"back-of-house doors would touch: pitch {door_pitch:.2f} < frontage "
            f"{door_f:.2f} + {DOOR_SEPARATION} m; reduce n_boh_doors or door_frontage"
        )
    if door_reveal < MIN_DOOR_REVEAL:
        raise ValueError(
            f"door_reveal {door_reveal:.2f} < {MIN_DOOR_REVEAL}: `fixtures.fixture_meshes` "
            f"refuses a footprint that thin, so the leaf would render as a bare plank"
        )
    if boh_h < cat.spec("door").height + DOOR_HEADROOM:
        raise ValueError(
            f"boh_height {boh_h:.2f} cannot carry a {cat.spec('door').height:.2f} m door"
        )
    if counter_len > (yb1 - yb0) - COUNTER_END_CLEARANCE:
        raise ValueError("the counter run overruns the dining floor: shorten counter_len")
    if n_doors > len(BOH_DOORS) or n_cols > len(TABLE_SECTIONS):
        raise ValueError(
            f"{n_doors}/{n_cols} doors/table sections exceed the vocabularies "
            f"({len(BOH_DOORS)}/{len(TABLE_SECTIONS)}): reduce the counts"
        )

    wall = cat.spec("wall")
    wall_kw = dict(height=wall.height, color_rgb=wall.color_rgb, texture=wall.texture)
    entities: list[Entity] = []

    # -- perimeter walls + south entrance -------------------------------------
    entities += [
        box_entity("wall_n", "wall", (w / 2, d - t / 2, 0.0), w, t, **wall_kw),
        box_entity("wall_w", "wall", (t / 2, d / 2, 0.0), t, d - 2 * t, **wall_kw),
        box_entity("wall_e", "wall", (w - t / 2, d / 2, 0.0), t, d - 2 * t, **wall_kw),
        box_entity("wall_s0", "wall", (door_x0 / 2, t / 2, 0.0), door_x0, t, **wall_kw),
        box_entity("wall_s1", "wall", ((door_x1 + w) / 2, t / 2, 0.0), w - door_x1, t, **wall_kw),
        # Invisible barrier closing the door opening (the robot stays inside).
        box_entity(
            "door_barrier",
            "barrier",
            (w / 2, t / 2, 0.0),
            door_x1 - door_x0,
            t,
            height=cat.spec("barrier").height,
            flags=_INVISIBLE,
        ),
    ]

    # -- back of house: one solid block, three doors on its face --------------
    # A `wall` rather than a room: its footprint is subtracted from the navigable
    # region, so nothing opens up behind the doors, and it picks up skirting and
    # a cornice from `render.architecture` so it reads as the back wall of the
    # dining room rather than a dropped box.
    entities.append(
        box_entity(
            "boh_block",
            "wall",
            ((kx1 + w - t) / 2, (y_b + d - t) / 2, 0.0),
            boh_frontage,
            (d - t) - y_b,
            height=boh_h,
            color_rgb=wall.color_rgb,
            texture=wall.texture,
        )
    )
    door_spec = cat.spec("door")
    door_cxs = [kx1 + door_pitch * (i + 0.5) for i in range(n_doors)]
    for i, cx in enumerate(door_cxs):
        _, en, ja, leaf = BOH_DOORS[i]
        entities.append(
            box_entity(
                f"boh_door_{i}",
                "door",
                (cx, y_b - door_reveal / 2, -np.pi / 2),  # front south, onto the floor
                door_reveal,
                door_f,
                height=door_spec.height,
                color_rgb=leaf,
                texture=door_spec.texture,
                names={"en": en, "ja": ja},
                is_landmark=True,
            )
        )

    # -- the open kitchen ------------------------------------------------------
    # No dividing wall at all: the counter below is the only thing between the
    # dining room and the line, which is what makes the cooking visible.
    kix0, kiy1 = t, d - t
    band_cy = kiy1 - kb_n / 2  # cook line and dish station centreline
    range_cx = kix0 + kb_w + range_len / 2
    dish_cx = kix0 + k_w - kb_shelf - dish_len / 2 - 0.7
    for eid, cat_key, cx, run in (
        ("kitchen_range_0", "range_line", range_cx, range_len),
        ("kitchen_dish_0", "dish_station", dish_cx, dish_len),
    ):
        spec = cat.spec(cat_key)
        entities.append(
            box_entity(
                eid,
                cat_key,
                (cx, band_cy, -np.pi / 2),  # front south, toward the islands
                kb_n,
                run,
                height=spec.height,
                color_rgb=spec.color_rgb,
                texture=spec.texture,
                names=dict(spec.names),
                is_landmark=True,
            )
        )
    shelf = cat.spec("shelf")
    shelf_kw = dict(height=shelf.height, color_rgb=shelf.color_rgb, texture=shelf.texture)
    # `_shelf` reads local x as the run length, so both shelf runs are rotated so
    # the run lands on x -- otherwise a 5 m gondola renders 0.5 m long with 5 m
    # deep decks.
    n_shelf_cx = (range_cx + range_len / 2 + dish_cx - dish_len / 2) / 2
    n_shelf_len = (dish_cx - dish_len / 2) - (range_cx + range_len / 2) - 0.4
    entities.append(
        box_entity(
            "kitchen_shelf_n",  # fills the north wall between the line and the dish
            "shelf",
            (n_shelf_cx, kiy1 - kb_shelf / 2, -np.pi / 2),
            n_shelf_len,
            kb_shelf,
            names=dict(shelf.names),
            semantics={"department": "dry goods"},
            **shelf_kw,
        )
    )
    island_cy = kiy1 - kb_n - k_ail_n - k_isl_d / 2
    svc = cat.spec("service_counter")
    svc_kw = dict(height=svc.height, color_rgb=svc.color_rgb, texture=svc.texture)
    for eid, cx, run, en, ja in (
        ("kitchen_prep_0", kix0 + kb_w + k_ail_w + k_isl_l / 2, k_isl_l, "prep counter", "調理台"),
        (
            "kitchen_prep_1",
            kix0 + kb_w + k_ail_w + k_isl_l + k_isl_gap + k_pl_l / 2,
            k_pl_l,
            "plating counter",
            "盛り付け台",
        ),
    ):
        entities.append(
            box_entity(
                eid,
                "service_counter",
                (cx, island_cy, -np.pi / 2),
                k_isl_d,
                run,
                names={"en": en, "ja": ja},
                # `use` picks the stainless open-under island in both the fixture
                # builder and the dressing rule. Deliberately no `service` board:
                # a steel table in an open kitchen is self-identifying, and a
                # 2.6 m sign hung over the middle of it is what stops the room
                # reading.
                semantics={"use": "prep"},
                is_landmark=True,
                **svc_kw,
            )
        )
    fridge = cat.spec("fridge_case")
    for eid, cy, content, en, ja in (
        ("kitchen_fridge", island_cy + 0.3, "chilled", "reach-in fridge", "業務用冷蔵庫"),
        ("kitchen_freezer", island_cy - 1.9, "frozen", "reach-in freezer", "業務用冷凍庫"),
    ):
        entities.append(
            box_entity(
                eid,
                "fridge_case",
                (kix0 + kb_w / 2, cy, 0.0),  # west wall, front east
                kb_w,
                1.8,
                height=fridge.height,
                color_rgb=fridge.color_rgb,
                texture=fridge.texture,
                names={"en": en, "ja": ja},
                # `content` is what `signs.sign_label` reads; `department` is
                # what `dressing` reads for the stock palette behind the glass.
                semantics={"content": content, "department": content},
                is_landmark=True,
            )
        )
    entities.append(
        box_entity(
            "kitchen_shelf_e",
            "shelf",
            (kix0 + k_w - kb_shelf / 2, island_cy + 0.3, np.pi / 2),  # east wall, run N-S
            2.8,
            kb_shelf,
            names=dict(shelf.names),
            semantics={"department": "pass"},
            **shelf_kw,
        )
    )

    # -- the kitchen counter: pass, display and the only barrier --------------
    kc_cx = t + kc_len / 2
    entities.append(
        box_entity(
            "kitchen_counter_0",
            "service_counter",
            (kc_cx, y_b + kc_d / 2, -np.pi / 2),  # front south, onto the dining floor
            kc_d,
            kc_len,
            names={"en": "kitchen counter", "ja": "厨房カウンター"},
            semantics={"service": "kitchen"},
            is_landmark=True,
            **svc_kw,
        )
    )

    # -- the dining lattice ----------------------------------------------------
    cum = [sum(row_ly[:i]) for i in range(n_rows + 1)]
    table_x = [xb0 + aisle_x * (j + 1) + island_x * (j + 0.5) for j in range(n_cols)]
    table_y = [yb0 + aisle_y * (i + 1) + cum[i] + row_ly[i] / 2 for i in range(n_rows)]
    aisle_cx = [xb0 + aisle_x * (j + 0.5) + island_x * j for j in range(n_cols + 1)]
    aisle_cy = [yb0 + aisle_y * (i + 0.5) + cum[i] for i in range(n_rows + 1)]
    table_spec = cat.spec("dining_table")
    section_idx = rng_sem.permutation(len(TABLE_SECTIONS))
    for j, cx in enumerate(table_x):
        for i, cy in enumerate(table_y):
            seats, lx, ly = ROW_PLAN[i]
            # One table per column is the goal for that street; the rest keep
            # the catalog name and stay out of `world.landmarks`, so a lattice
            # of identical tables can never make a reference ambiguous. Taking
            # row `j % n_rows` means the named ones cover every seat size.
            named = i == j % n_rows
            key, en_adj, ja_adj = TABLE_SECTIONS[int(section_idx[j])]
            names = (
                {
                    "en": f"{en_adj} table for {SEAT_WORDS[seats]}",
                    "ja": f"{ja_adj}の{seats}人席",
                }
                if named
                else dict(table_spec.names)
            )
            entities.append(
                box_entity(
                    f"table_{j}_{i}",
                    "dining_table",
                    (cx, cy, 0.0),  # front east, into its own street
                    lx,
                    ly,
                    height=table_spec.height,
                    color_rgb=table_spec.color_rgb,
                    texture=table_spec.texture,
                    names=names,
                    semantics={"section": key, "seats": str(seats)} if named else {},
                    is_landmark=named,
                )
            )

    # -- counter seats down the east wall, plus the back bar behind them ------
    counter_spec = cat.spec("counter_seating")
    entities.append(
        box_entity(
            "counter_0",
            "counter_seating",
            (xb1 + counter_d / 2, counter_y, np.pi),  # front west, onto the floor
            counter_d,
            counter_len,
            height=counter_spec.height,
            color_rgb=counter_spec.color_rgb,
            texture=counter_spec.texture,
            names=dict(counter_spec.names),
            is_landmark=True,
        )
    )
    entities.append(
        box_entity(
            "back_bar",
            "shelf",
            (w - t - back_d / 2, counter_y, -np.pi / 2),  # run north-south
            counter_len,
            back_d,
            names=dict(shelf.names),
            semantics={"department": "drinks"},
            **shelf_kw,
        )
    )

    # -- front of house: host stand, cashier, waiting bench, menu board -------
    host_d, host_len = _HOST_SIZE
    entities.append(
        box_entity(
            "host_stand_0",
            "service_counter",
            (w / 2 + _HOST_DX, yb0 - host_d / 2 - 0.2, -np.pi / 2),  # front south, at the door
            host_d,
            host_len,
            names={"en": "host stand", "ja": "案内係のスタンド"},
            semantics={"service": "host"},
            is_landmark=True,
            **svc_kw,
        )
    )
    checkout = cat.spec("checkout")
    cash_d, cash_len = _CASHIER_SIZE
    entities.append(
        box_entity(
            "cashier_0",
            "checkout",
            (w / 2 + _CASHIER_DX, yb0 - cash_d / 2 - 0.1, -np.pi / 2),
            cash_d,
            cash_len,
            height=checkout.height,
            color_rgb=checkout.color_rgb,
            texture=checkout.texture,
            names={"en": "cashier counter", "ja": "レジカウンター"},
            semantics={"service": "cashier"},
            is_landmark=True,
        )
    )
    bench = cat.spec("waiting_bench")
    bench_d, bench_len = _BENCH_SIZE
    entities.append(
        box_entity(
            "waiting_bench_0",
            "waiting_bench",
            (bench_cx, t + bench_d / 2, np.pi / 2),  # against the south wall, seats north
            bench_d,
            bench_len,
            height=bench.height,
            color_rgb=bench.color_rgb,
            texture=bench.texture,
            names=dict(bench.names),
            is_landmark=True,
        )
    )
    info = cat.spec("info_board")
    menu_d, menu_len = _MENU_SIZE
    entities.append(
        box_entity(
            "menu_board_0",
            "info_board",
            (w / 2 + _MENU_DX, t + menu_d / 2, np.pi / 2),
            menu_d,
            menu_len,
            height=info.height,
            color_rgb=info.color_rgb,
            texture=info.texture,
            names={"en": "menu board", "ja": "メニューボード"},
            is_landmark=True,
        )
    )

    # -- corner plants ---------------------------------------------------------
    # Two, sharing the catalog name on purpose: their plain reference is
    # ambiguous and the region reference resolves them, which is the one place
    # this recipe exercises that half of the instruction generator. Their
    # nearby-region sets must stay disjoint -- see the regions below.
    plant = cat.spec("plant")
    service_y = yb1 - aisle_y  # north edge of the table zone / south of the line
    plant_places = (
        ("plant_0", (t + 0.45, 1.0), 0.0),  # south-west lobby corner
        ("plant_1", (w - t - 0.3, service_y + 0.5), np.pi),  # east end of the service line
    )
    for pid, (px, py), yaw in plant_places:
        entities.append(
            box_entity(
                pid,
                "plant",
                (px, py, yaw),
                0.5,
                0.5,
                height=plant.height,
                color_rgb=plant.color_rgb,
                texture=plant.texture,
                names=dict(plant.names),
                is_landmark=True,
            )
        )

    # -- regions: the zone vocabulary a floor plan talks about ----------------
    regions = [
        Region(
            id="entrance",
            polygon=(
                (door_x0 - 0.5, t),
                (door_x1 + 0.5, t),
                (door_x1 + 0.5, yb0 - 0.4),
                (door_x0 - 0.5, yb0 - 0.4),
            ),
            names={"en": "entrance", "ja": "入口"},
        ),
        Region(
            id="waiting_area",
            polygon=(
                (bench_cx - bench_len / 2 - 0.5, t),
                (door_x0 - 0.5, t),
                (door_x0 - 0.5, yb0 - 0.2),
                (bench_cx - bench_len / 2 - 0.5, yb0 - 0.2),
            ),
            names={"en": "waiting area", "ja": "待合スペース"},
        ),
        Region(
            # North edge stops one cross aisle short of the counter: that top
            # aisle is circulation rather than seating, and the trim is what
            # keeps the two plants' region sets disjoint.
            id="table_area",
            polygon=(
                (aisle_cx[0], yb0),
                (aisle_cx[-1], yb0),
                (aisle_cx[-1], service_y),
                (aisle_cx[0], service_y),
            ),
            names={"en": "dining tables", "ja": "テーブル席"},
        ),
        Region(
            id="counter_area",
            polygon=(
                (aisle_cx[-1], counter_y - counter_len / 2 - 0.5),
                (w - t, counter_y - counter_len / 2 - 0.5),
                (w - t, counter_y + counter_len / 2 + 0.5),
                (aisle_cx[-1], counter_y + counter_len / 2 + 0.5),
            ),
            names={"en": "counter seats", "ja": "カウンター席"},
        ),
        Region(
            id="service_line",
            polygon=((t, service_y), (w - t, service_y), (w - t, y_b), (t, y_b)),
            names={"en": "service line", "ja": "サービスライン"},
        ),
        Region(
            id="kitchen",
            polygon=((t, y_b), (kx1, y_b), (kx1, d - t), (t, d - t)),
            names={"en": "kitchen", "ja": "厨房"},
        ),
        Region(
            id="staff_area",
            polygon=(
                (kx1, y_b - 1.0),
                (door_cxs[0] + door_pitch / 2, y_b - 1.0),
                (door_cxs[0] + door_pitch / 2, d - t),
                (kx1, d - t),
            ),
            names={"en": "staff area", "ja": "スタッフエリア"},
        ),
        Region(
            id="restrooms",
            polygon=(
                (door_cxs[0] + door_pitch / 2, y_b - 1.0),
                (w - t, y_b - 1.0),
                (w - t, d - t),
                (door_cxs[0] + door_pitch / 2, d - t),
            ),
            names={"en": "restrooms", "ja": "トイレ"},
        ),
    ]

    # -- structural nav-graph hint --------------------------------------------
    # The lattice carries both the cross-aisle centrelines and the island-row
    # centrelines. The row lines are what make goal attachment exact: a table
    # goal sits on one of them, inside its own street. Horizontal edges run only
    # on the cross-aisle rows -- a hop at a row centre would cross an island.
    lat_y = sorted(set(aisle_cy) | set(table_y))
    row_rows = {round(y, 6) for y in aisle_cy}
    nodes = [
        GraphNodeSpec(id=f"t{j}_{k}", xy=(float(x), float(y)))
        for j, x in enumerate(aisle_cx)
        for k, y in enumerate(lat_y)
    ]
    edges = [
        (f"t{j}_{k}", f"t{j}_{k + 1}") for j in range(len(aisle_cx)) for k in range(len(lat_y) - 1)
    ]
    edges += [
        (f"t{j}_{k}", f"t{j + 1}_{k}")
        for j in range(len(aisle_cx) - 1)
        for k, y in enumerate(lat_y)
        if round(y, 6) in row_rows
    ]

    # South walkway: the host stand, the cashier, the bench, the menu.
    walk_x = sorted(
        set(aisle_cx) | {w / 2, bench_cx, w / 2 + _HOST_DX, w / 2 + _MENU_DX, w / 2 + _CASHIER_DX}
    )
    nodes += [GraphNodeSpec(id=f"w{i}", xy=(float(x), walkway_y)) for i, x in enumerate(walk_x)]
    edges += [(f"w{i}", f"w{i + 1}") for i in range(len(walk_x) - 1)]
    edges += [(f"w{walk_x.index(x)}", f"t{j}_0") for j, x in enumerate(aisle_cx)]

    # The lattice's top row already *is* the service line where the lattice
    # reaches; east of it -- across the block, where there are no tables above --
    # the chain continues on its own nodes. Reusing the lattice ids rather than
    # laying a second row on the same y is what stops the two colliding.
    line_y = aisle_cy[-1]
    gap_cx = t + kc_len + kc_gap / 2
    line_x = sorted(set(aisle_cx) | set(door_cxs) | {kc_cx, gap_cx})
    lat_top = {round(x, 6): f"t{j}_{len(lat_y) - 1}" for j, x in enumerate(aisle_cx)}
    line_ids: list[str] = []
    for i, x in enumerate(line_x):
        known = lat_top.get(round(x, 6))
        if known is None:
            nodes.append(GraphNodeSpec(id=f"s{i}", xy=(float(x), line_y)))
        line_ids.append(known or f"s{i}")
    edges += [(line_ids[i], line_ids[i + 1]) for i in range(len(line_ids) - 1)]

    # Kitchen: a ring around the islands rather than a dead-end star, entered
    # through the counter gap, so even the one room a plan must back out of
    # offers a choice inside it.
    ks_y = island_cy - k_isl_d / 2 - k_ail_s / 2
    kn_y = island_cy + k_isl_d / 2 + k_ail_n / 2
    kx_w = kix0 + kb_w + k_ail_w / 2
    kx_mid = kix0 + kb_w + k_ail_w + k_isl_l + k_isl_gap / 2
    kx_e = kix0 + k_w - kb_shelf - k_ail_e / 2
    prep_cx = kix0 + kb_w + k_ail_w + k_isl_l / 2
    plate_cx = kix0 + kb_w + k_ail_w + k_isl_l + k_isl_gap + k_pl_l / 2
    ks_x = [kx_w, prep_cx, kx_mid, plate_cx, kx_e]
    nodes += [GraphNodeSpec(id="kg", xy=(gap_cx, y_b + kc_d / 2))]  # in the entry gap
    nodes += [GraphNodeSpec(id=f"ks{i}", xy=(float(x), ks_y)) for i, x in enumerate(ks_x)]
    nodes += [GraphNodeSpec(id=f"kn{i}", xy=(float(x), kn_y)) for i, x in enumerate(ks_x)]
    nodes += [GraphNodeSpec(id="kw0", xy=(kx_w, island_cy + 0.3))]
    edges += [(line_ids[line_x.index(gap_cx)], "kg"), ("kg", f"ks{len(ks_x) - 1}")]
    edges += [(f"ks{i}", f"ks{i + 1}") for i in range(len(ks_x) - 1)]
    edges += [(f"kn{i}", f"kn{i + 1}") for i in range(len(ks_x) - 1)]
    # Verticals: the west wall (via the reach-ins), the island cross aisle and
    # the east aisle. Three of them is what closes the ring into real cycles.
    edges += [("ks0", "kw0"), ("kw0", "kn0"), ("ks2", "kn2"), ("ks4", "kn4")]
    hint = GraphSpec(nodes=tuple(nodes), edges=tuple(dict.fromkeys(edges)))

    # -- navigable / spawn / goals --------------------------------------------
    interior = shapely_box(t, t, w - t, d - t)
    spawn = random_free_pose(interior, entities, rng_spawn, robot_radius)
    # Floor clutter last, on its own RNG substream so every draw above stays
    # byte-identical and existing layouts do not move.
    entities.extend(
        place_clutter(
            entities,
            interior,
            named_rng(seed, "clutter", attempt),
            robot_radius,
            CLUTTER_SPECS,
            int(cfg["n_clutter"]),
            CLUTTER_HOSTS,
            # Landmark goals *and* every hint node: a bin parked on a node
            # makes the hint describe a route the grid does not have, which is
            # a lie no test catches until the reachability assertion trips.
            # The spawn too, or a bin could land on top of the robot.
            avoid=[spawn[:2]]
            + [goal_in_front(e, robot_radius).pose[:2] for e in entities if e.is_landmark]
            + [node.xy for node in nodes],
        )
    )
    navigable = navigable_from_entities(interior, entities)
    goals = [goal_in_front(e, robot_radius) for e in entities if e.is_landmark]

    return World(
        schema_version=1,
        world_id="",  # filled by generate_world
        recipe="restaurant",
        seed=seed,
        config=dict(cfg),
        bounds=(0.0, 0.0, w, d),
        entities=entities,
        navigable=navigable,
        regions=regions,
        spawn=spawn,
        goals=goals,
        robot_radius=robot_radius,
        nav_graph_hint=hint,
    )
