# SPDX-License-Identifier: Apache-2.0
"""Hospital recipe: an outpatient entrance hall (U-shaped reception facing
the door, waiting-chair rows in front of it), a double-loaded main corridor
of department rooms, and two slim island wings -- rooms stacked north-south,
fronts facing the central hall -- hugging the hall's flanks, so the floor
from each wing out to the side wall stays one large open space and the free
floor ringing each wing gives the network loops (default 40 x 25 m, entrance
on the south wall).

    +------------------------------------------------------+ north
    | [dept][dept][dept][dept][dept][dept]   north bank    |
    |==================  main corridor  ===================|
    |            +----+   staff area    +----+            |
    |    open    |west| == reception == |east|    open    |
    |    space   |wing| chairs | chairs |wing|    space   |
    |            +----+ (facing recep.) +----+            |
    |                      ==door==                       |
    +------------------------------------------------------+ south

Every structural position -- walls, rooms, counter, chair rows, vending
machines -- is a pure function of the config. The seed only touches
semantics (department-to-room assignment, vending colors), the spawn
pose and the clutter substream; there is no "layout" stream. The
corridor network, and the nav-graph hint derived from it, is therefore
identical on every seed (the same property the supermarket has, and the
opposite of the mall's seed-placed corridor furniture).

Zoning: the regions name the places a planner can reason about -- the
patient-dense waiting area and reception queue, and the staff area behind
the counter. They are semantic only, exactly like the other recipes'
regions: nothing in collision, LiDAR or the occupancy grid knows about them.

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
from waymark_sim.gen.recipes.palettes import STORE_PALETTE

DEFAULTS = {
    "n_clutter": 6,
    "width": 40.0,
    "depth": 25.0,
    "wall_thickness": 0.2,
    "corridor_y": 14.0,  # south edge of the main corridor
    "corridor_width": 3.5,
    "ring_corridor_width": 2.0,  # south corridor strip; also the minimum wing-to-wall clearance
    "min_corridor_width": 1.6,
    "min_room_width": 2.0,
    "hall_width": 16.0,  # outpatient entrance hall, centered on width / 2
    "n_north_rooms": 6,
    "island_depth": 5.0,  # wing depth from the side ring corridor toward the hall
    "n_sw_rooms": 2,  # 0 = no island wing; the whole hall flank stays open floor
    "n_se_rooms": 2,
    "n_vending": 2,
    "n_bench_rows": 3,  # two waiting-chair columns x this many rows
    "robot_radius": 0.30,
    "map_resolution": 0.05,
    "lang": "en",
}

CLUTTER_SPECS = [
    ("trash_bin", 0.5, 0.5, 0.9),
    ("wet_floor_sign", 0.42, 0.42, 0.65),
]
# Rooms only: clutter in front of the reception would stand in the hall's
# lateral walkway, which the nav-graph hint treats as always open.
CLUTTER_HOSTS = ("store",)

# (key, en, ja) -- same shape as mall.GENRES. The fascia / cladding colours
# live in palettes.STORE_PALETTE under the same keys ("pharmacy" is shared
# with the mall vocabulary on purpose).
DEPARTMENTS = [
    ("internal", "internal medicine department", "内科"),
    ("surgery", "surgery department", "外科"),
    ("pediatrics", "pediatrics department", "小児科"),
    ("radiology", "radiology department", "放射線科"),
    ("cardiology", "cardiology department", "循環器内科"),
    ("orthopedics", "orthopedics department", "整形外科"),
    ("ophthalmology", "ophthalmology department", "眼科"),
    ("dermatology", "dermatology department", "皮膚科"),
    ("neurology", "neurology department", "神経内科"),
    ("ent", "ENT department", "耳鼻咽喉科"),
    ("laboratory", "laboratory", "検査室"),
    ("pharmacy", "pharmacy", "薬局"),
]

_INVISIBLE = EntityFlags(
    collidable=True, lidar_visible=False, camera_visible=False, floorplan_visible=False
)

_COUNTER_SIZE = (0.7, 6.0)  # reception counter (depth, length), faces the door
_WING_LEN = 1.5  # the U's return wings, kept clear of the hall's lateral leg
_BENCH_ROW_Y0 = 4.5  # first waiting-chair row
_BENCH_ROW_PITCH = 2.5  # row spacing, wide enough to walk between rows


def _department_room(entity_id, department, cx, cy, yaw, width_along_wall, depth, spec):
    key, en, ja = department
    _, cladding = STORE_PALETTE[key]
    return box_entity(
        entity_id,
        "store",
        (cx, cy, yaw),  # local +x = front (faces the corridor)
        depth,
        width_along_wall,
        height=spec.height,
        color_rgb=cladding,
        texture=spec.texture,
        names={"en": en, "ja": ja},
        semantics={"genre": key},
        is_landmark=True,
    )


@register("hospital", DEFAULTS)
def build(seed: int, cfg: dict, attempt: int = 0) -> World:
    rng_sem = named_rng(seed, "semantics", attempt)
    rng_spawn = named_rng(seed, "spawn", attempt)
    cat = default_catalog()

    w, d, t = cfg["width"], cfg["depth"], cfg["wall_thickness"]
    cw = float(cfg["corridor_width"])
    ring = float(cfg["ring_corridor_width"])
    y_c0 = float(cfg["corridor_y"])  # corridor south edge
    y_c1 = y_c0 + cw  # corridor north edge
    hall_x0 = w / 2 - cfg["hall_width"] / 2
    hall_x1 = w / 2 + cfg["hall_width"] / 2
    n_north = int(cfg["n_north_rooms"])
    n_sw = int(cfg["n_sw_rooms"])
    n_se = int(cfg["n_se_rooms"])
    n_bench_rows = int(cfg["n_bench_rows"])
    counter_depth, counter_len = _COUNTER_SIZE
    counter_cy = y_c0 - 1.8  # reception stands just south of the corridor
    # Island wings: slim banks, rooms stacked north-south with fronts facing
    # the hall, hugging the hall's flanks so the floor from each wing out to
    # the side wall stays one large open space.
    isl_depth = float(cfg["island_depth"])
    isl_y0, isl_y1 = t + ring, y_c0
    sw_x0, sw_x1 = hall_x0 - isl_depth, hall_x0
    se_x0, se_x1 = hall_x1, hall_x1 + isl_depth
    # Room unit widths, named once: the guard below and the placement loops
    # must validate and use the same numbers.
    unit_n = (w - 2 * t) / n_north
    # A wing with zero rooms is simply absent (open floor); inf drops it
    # out of the min-width guard below.
    unit_sw = (isl_y1 - isl_y0) / n_sw if n_sw else float("inf")
    unit_se = (isl_y1 - isl_y0) / n_se if n_se else float("inf")

    # -- constructive guards (a config that cannot work fails loudly) ----------
    if min(cw, ring) < cfg["min_corridor_width"]:
        raise ValueError(
            f"corridor width {min(cw, ring):.2f} < min {cfg['min_corridor_width']}: "
            f"widen the corridors"
        )
    if n_sw or n_se:
        wall_gap = sw_x0 - t  # se mirrors sw by construction
        if wall_gap < ring:
            raise ValueError(
                f"island depth {cfg['island_depth']:.2f} crowds the side wall "
                f"(gap {wall_gap:.2f} < ring corridor {ring}): reduce it"
            )
    side_clear = (cfg["hall_width"] - counter_len) / 2
    if side_clear < cfg["min_corridor_width"]:
        raise ValueError(
            f"hall walkway beside the reception {side_clear:.2f} < min "
            f"{cfg['min_corridor_width']}: widen the hall"
        )
    n_rooms = n_north + n_sw + n_se
    if n_rooms > len(DEPARTMENTS):
        raise ValueError(f"{n_rooms} rooms > {len(DEPARTMENTS)} departments: reduce room counts")
    if min(unit_n, unit_sw, unit_se) < cfg["min_room_width"]:
        raise ValueError(
            f"room width {min(unit_n, unit_sw, unit_se):.2f} < min {cfg['min_room_width']}: "
            f"reduce room counts or widen the hospital"
        )
    bench_top = _BENCH_ROW_Y0 + _BENCH_ROW_PITCH * (n_bench_rows - 1) + 0.28
    if bench_top > counter_cy - 2.2:
        raise ValueError(f"{n_bench_rows} bench rows would crowd the reception: reduce the rows")

    wall = cat.spec("wall")
    wall_kw = dict(height=wall.height, color_rgb=wall.color_rgb, texture=wall.texture)
    entities: list[Entity] = []

    # -- walls + south entrance -------------------------------------------------
    door_x0, door_x1 = w / 2 - 1.5, w / 2 + 1.5
    entities += [
        box_entity("wall_n", "wall", (w / 2, d - t / 2, 0.0), w, t, **wall_kw),
        box_entity("wall_w", "wall", (t / 2, d / 2, 0.0), t, d - 2 * t, **wall_kw),
        box_entity("wall_e", "wall", (w - t / 2, d / 2, 0.0), t, d - 2 * t, **wall_kw),
        box_entity("wall_s0", "wall", (door_x0 / 2, t / 2, 0.0), door_x0, t, **wall_kw),
        box_entity("wall_s1", "wall", ((door_x1 + w) / 2, t / 2, 0.0), w - door_x1, t, **wall_kw),
        # Invisible barrier closing the door opening (robot stays inside).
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

    # -- department rooms: north bank + two ringed island banks -------------------
    store_spec = cat.spec("store")
    dep_idx = rng_sem.permutation(len(DEPARTMENTS))
    di = 0

    def next_department():
        nonlocal di
        dept = DEPARTMENTS[int(dep_idx[di])]
        di += 1
        return dept

    # North bank: n_north rooms across the full width, front south.
    room_xs = [t + unit_n * (i + 0.5) for i in range(n_north)]
    for i, cx in enumerate(room_xs):
        cy = (y_c1 + d - t) / 2
        entities.append(
            _department_room(
                f"room_n{i}",
                next_department(),
                cx,
                cy,
                -np.pi / 2,
                unit_n,
                d - t - y_c1,
                store_spec,
            )
        )
    # Island wings, fronts facing the central hall; the south corridor strip
    # runs along their south face, open floor between wing and side wall.
    for side, cx, yaw, n_units, uw in (
        ("sw", (sw_x0 + sw_x1) / 2, 0.0, n_sw, unit_sw),
        ("se", (se_x0 + se_x1) / 2, np.pi, n_se, unit_se),
    ):
        for i in range(n_units):
            cy = isl_y0 + uw * (i + 0.5)
            entities.append(
                _department_room(
                    f"room_{side}{i}",
                    next_department(),
                    cx,
                    cy,
                    yaw,
                    uw,
                    isl_depth,
                    store_spec,
                )
            )

    # -- U-shaped reception at the head of the hall, facing the door --------------
    svc = cat.spec("service_counter")
    svc_kw = dict(height=svc.height, color_rgb=svc.color_rgb, texture=svc.texture)
    entities.append(
        box_entity(
            "reception_0",
            "service_counter",
            (w / 2, counter_cy, -np.pi / 2),  # front south, toward the entrance
            counter_depth,
            counter_len,
            names={"en": "reception desk", "ja": "受付カウンター"},
            is_landmark=True,
            **svc_kw,
        )
    )
    # Wings hang flush with the counter's back edge and return south.
    wing_cy = counter_cy + counter_depth / 2 - _WING_LEN / 2
    for side, sx in (("w", -1.0), ("e", 1.0)):
        entities.append(
            box_entity(
                f"reception_wing_{side}",
                "service_counter",
                (w / 2 + sx * (counter_len + counter_depth) / 2, wing_cy, -np.pi / 2),
                _WING_LEN,
                counter_depth,
                names={"en": "reception desk", "ja": "受付カウンター"},
                **svc_kw,
            )
        )

    # -- waiting-chair rows: two columns flanking the door-to-reception walkway ---
    seat = cat.spec("waiting_bench")
    bench_cols = (hall_x0 + 3.5, hall_x1 - 3.5)
    bench_i = 0
    for row in range(n_bench_rows):
        by = _BENCH_ROW_Y0 + _BENCH_ROW_PITCH * row
        for bx in bench_cols:
            entities.append(
                box_entity(
                    f"waiting_bench_{bench_i}",
                    "waiting_bench",
                    (bx, by, np.pi / 2),  # front (+x, seat facing) toward the reception
                    0.55,
                    2.1,
                    height=seat.height,
                    color_rgb=seat.color_rgb,
                    texture=seat.texture,
                    names=dict(seat.names),
                    is_landmark=bench_i == 0,  # one canonical row (others identical)
                )
            )
            bench_i += 1

    # -- corner plants --------------------------------------------------------------
    plant = cat.spec("plant")
    corner_plants = (
        ("plant_0", (hall_x0 + 0.55, 7.5), 0.0),  # hall west edge, front east
        # Against the party wall between the 5th and 6th north rooms; the east
        # corridor end now belongs to the ring junction and must stay clear.
        ("plant_1", (t + unit_n * (n_north - 1), y_c1 - 0.3), -np.pi / 2),
    )
    for pid, (px, py), yaw in corner_plants:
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

    # -- vending machines: a row against the south wall east of the entrance,
    # facing the waiting area -------------------------------------------------------
    vend = cat.spec("vending_machine")
    n_vend = min(int(cfg["n_vending"]), len(vend.color_choices))
    color_idx = rng_sem.choice(len(vend.color_choices), size=n_vend, replace=False)
    for i in range(n_vend):
        color = vend.color_choices[int(color_idx[i])]
        entities.append(
            box_entity(
                f"vending_{i}",
                "vending_machine",
                (hall_x1 - 1.3 - 1.8 * i, t + 0.33, np.pi / 2),
                0.65,
                0.9,
                height=vend.height,
                color_rgb=color.rgb,
                texture=vend.texture,
                names=dict(vend.names),
                semantics={"color": color.key},
                is_landmark=True,
            )
        )

    # -- info board against the corridor's west end wall, front east ---------------
    info = cat.spec("info_board")
    entities.append(
        box_entity(
            "info_board_0",
            "info_board",
            (t + 0.18, y_c0 + cw / 2, 0.0),
            0.35,
            1.2,
            height=info.height,
            color_rgb=info.color_rgb,
            texture=info.texture,
            names=dict(info.names),
            is_landmark=True,
        )
    )

    # -- regions: the zone vocabulary a downstream planner reasons over ------------
    regions = [
        Region(
            id="entrance",
            polygon=(
                (door_x0 - 0.5, t),
                (door_x1 + 0.5, t),
                (door_x1 + 0.5, 2.8),
                (door_x0 - 0.5, 2.8),
            ),
            names={"en": "entrance", "ja": "入口"},
        ),
        Region(
            # The queue zone in front of the counter, inside the U.
            id="reception",
            polygon=(
                (w / 2 - counter_len / 2, counter_cy - 2.2),
                (w / 2 + counter_len / 2, counter_cy - 2.2),
                (w / 2 + counter_len / 2, counter_cy - 0.35),
                (w / 2 - counter_len / 2, counter_cy - 0.35),
            ),
            names={"en": "reception", "ja": "受付"},
        ),
        Region(
            # Patient-dense seating: the place a careful planner slows down.
            id="waiting_area",
            polygon=(
                (hall_x0 + 1.5, _BENCH_ROW_Y0 - 1.0),
                (hall_x1 - 1.5, _BENCH_ROW_Y0 - 1.0),
                (hall_x1 - 1.5, bench_top + 0.5),
                (hall_x0 + 1.5, bench_top + 0.5),
            ),
            names={"en": "waiting area", "ja": "待合"},
        ),
        Region(
            # Staff-side strip behind the counter, up to the corridor edge.
            id="staff_area",
            polygon=(
                (w / 2 - counter_len / 2, counter_cy + counter_depth / 2),
                (w / 2 + counter_len / 2, counter_cy + counter_depth / 2),
                (w / 2 + counter_len / 2, y_c0),
                (w / 2 - counter_len / 2, y_c0),
            ),
            names={"en": "staff area", "ja": "スタッフエリア"},
        ),
        Region(
            id="main_corridor",
            polygon=((t, y_c0), (w - t, y_c0), (w - t, y_c1), (t, y_c1)),
            names={"en": "main corridor", "ja": "中央廊下"},
        ),
    ]

    # -- navigable / spawn / goals ---------------------------------------------------
    interior = shapely_box(t, t, w - t, d - t)
    robot_radius = float(cfg["robot_radius"])
    spawn = random_free_pose(interior, entities, rng_spawn, robot_radius)
    # Floor clutter last, on its own RNG substream so every draw above
    # stays byte-identical and existing layouts do not move. Keep clear of the
    # spawn point too, or clutter could be placed on top of it.
    entities.extend(
        place_clutter(
            entities,
            interior,
            named_rng(seed, "clutter", attempt),
            robot_radius,
            CLUTTER_SPECS,
            int(cfg["n_clutter"]),
            CLUTTER_HOSTS,
            avoid=[
                spawn[:2],
                *[goal_in_front(e, robot_radius).pose[:2] for e in entities if e.is_landmark],
            ],
        )
    )
    navigable = navigable_from_entities(interior, entities)
    goals = [goal_in_front(e, robot_radius) for e in entities if e.is_landmark]

    # -- structural nav graph hint: spine + hall chain + two flank loops ------------
    # The hall chain runs door -> waiting -> around the reception into the
    # corridor; each flank leg closes a loop through the open floor between
    # its wing and the outer wall. All of it is a pure function of the config,
    # like everything above (also the anchor lines for any future corridor
    # floor overlays).
    rise_w, rise_e = hall_x0 + 1.5, hall_x1 - 1.5  # clear of wings and chairs
    ring_w_x, ring_e_x = t + ring / 2, w - t - ring / 2  # outer-wall legs
    ring_y = t + ring / 2  # south-strip centerline
    # An absent wing must not leak island_depth into the hint: leg midpoint.
    wr2_x = (sw_x0 + sw_x1) / 2 if n_sw else (ring_w_x + rise_w) / 2
    er2_x = (se_x0 + se_x1) / 2 if n_se else (ring_e_x + rise_e) / 2
    xs = sorted([ring_w_x, ring_e_x, rise_w, rise_e, *room_xs])
    y_spine = y_c0 + cw / 2
    y_lat = counter_cy - 1.7  # lateral leg, between the chair rows and the counter
    nodes = [GraphNodeSpec(id=f"s{i}", xy=(float(x), y_spine)) for i, x in enumerate(xs)]
    nodes += [
        GraphNodeSpec(id="c0", xy=(w / 2, 1.8)),  # by the door
        GraphNodeSpec(id="c1", xy=(w / 2, 6.5)),  # mid-walkway between the chair columns
        GraphNodeSpec(id="c2", xy=(w / 2, y_lat)),  # in front of the reception
        GraphNodeSpec(id="hw", xy=(rise_w, y_lat)),
        GraphNodeSpec(id="he", xy=(rise_e, y_lat)),
        # West loop: down the west wall, along the south strip, into the hall.
        GraphNodeSpec(id="wr0", xy=(ring_w_x, 7.5)),
        GraphNodeSpec(id="wr1", xy=(ring_w_x, ring_y)),
        GraphNodeSpec(id="wr2", xy=(wr2_x, ring_y)),
        GraphNodeSpec(id="hsw", xy=(rise_w, 1.8)),
        # East loop, mirrored.
        GraphNodeSpec(id="er0", xy=(ring_e_x, 7.5)),
        GraphNodeSpec(id="er1", xy=(ring_e_x, ring_y)),
        GraphNodeSpec(id="er2", xy=(er2_x, ring_y)),
        GraphNodeSpec(id="hse", xy=(rise_e, 1.8)),
    ]
    edges = [(f"s{i}", f"s{i + 1}") for i in range(len(xs) - 1)]
    edges += [
        ("c0", "c1"),
        ("c1", "c2"),
        ("c2", "hw"),
        ("c2", "he"),
        ("hw", f"s{xs.index(rise_w)}"),
        ("he", f"s{xs.index(rise_e)}"),
        (f"s{xs.index(ring_w_x)}", "wr0"),
        ("wr0", "wr1"),
        ("wr1", "wr2"),
        ("wr2", "hsw"),
        ("hsw", "c0"),
        (f"s{xs.index(ring_e_x)}", "er0"),
        ("er0", "er1"),
        ("er1", "er2"),
        ("er2", "hse"),
        ("hse", "c0"),
    ]
    hint = GraphSpec(nodes=tuple(nodes), edges=tuple(edges))

    return World(
        schema_version=1,
        world_id="",  # filled by generate_world
        recipe="hospital",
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
