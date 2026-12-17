# SPDX-License-Identifier: Apache-2.0
"""Generated facade geometry: namespacing, budgets, and sign-board clearance.

None of these need a GPU: everything asserted here is about the meshes
`facade` builds, not about how they shade.
"""

import numpy as np
import pytest
from shapely.geometry import Point, Polygon

from waymark_sim.core.serialization import world_to_yaml
from waymark_sim.gen.generate import generate_world
from waymark_sim.maps.occupancy import OccupancyGrid
from waymark_sim.render.architecture import ARCH_PREFIX, architecture_meshes
from waymark_sim.render.config import quality_preset
from waymark_sim.render.facade import (
    BAND_MARGIN,
    FRAME_OVERHANG,
    MAX_PROJECTION,
    _free_band,
    facade_meshes,
    facade_spec,
)
from waymark_sim.render.signs import sign_reservations

CLAD = ("mall", "plaza", "hospital")  # the restaurant places no `store`


def _fronts(recipe, seed=0):
    world = generate_world(recipe, seed)
    arch = architecture_meshes(world, quality_preset("high"))
    fronts = {
        key.split("/", 2)[-1]: meshes
        for key, meshes in arch.items()
        if key.startswith(f"{ARCH_PREFIX}front")
    }
    return world, fronts


@pytest.mark.parametrize("recipe", CLAD)
def test_every_clad_entity_gets_a_facade(recipe):
    world, fronts = _fronts(recipe)
    clad = {e.id for e in world.entities if e.category in ("store", "building")}
    assert clad and set(fronts) == clad


@pytest.mark.parametrize("recipe", CLAD)
def test_facade_primitive_budget(recipe):
    """The regression alarm for the whole draw-call design. Emitted one mesh
    per box this would be ~90 primitives per building; merged it is two."""
    _, fronts = _fronts(recipe)
    assert max(len(meshes) for meshes in fronts.values()) <= 2


@pytest.mark.parametrize("recipe", CLAD)
def test_facade_is_high_quality_only(recipe):
    world = generate_world(recipe, 0)
    assert architecture_meshes(world, quality_preset("fast")) == {}


@pytest.mark.parametrize("recipe", CLAD)
def test_facade_leaves_the_world_and_grid_untouched(recipe):
    world = generate_world(recipe, 3)
    before_yaml = world_to_yaml(world)
    before_grid = OccupancyGrid.from_world(world, 0.05).data.copy()
    architecture_meshes(world, quality_preset("high"))
    assert world_to_yaml(world) == before_yaml
    np.testing.assert_array_equal(OccupancyGrid.from_world(world, 0.05).data, before_grid)


@pytest.mark.parametrize("recipe", CLAD)
def test_facade_is_deterministic(recipe):
    _, first = _fronts(recipe)
    _, second = _fronts(recipe)
    assert set(first) == set(second)
    for key, meshes in first.items():
        for a, b in zip(meshes, second[key], strict=True):
            np.testing.assert_array_equal(a.vertices, b.vertices)


@pytest.mark.parametrize("recipe", CLAD)
def test_glazing_never_overlaps_a_sign_board(recipe):
    """A pane sharing a sign board's height would z-fight it. The trim is one
    merged mesh spanning the whole elevation, so the check that means anything
    is on the glazing, which is the piece `_free_band` positions."""
    world, fronts = _fronts(recipe)
    entities = {e.id: e for e in world.entities}
    for eid, meshes in fronts.items():
        glazing = [m for m in meshes if hasattr(m.visual, "material")]
        for mesh in glazing:
            # Per pane, not per mesh: the glazing of a whole building is one
            # merged mesh, so its z-extent spans every storey by construction.
            # `textured_quads` lays panes down as consecutive runs of 4.
            panes = mesh.vertices.reshape(-1, 4, 3)[..., 2] - entities[eid].z_offset
            for b0, b1, _ in sign_reservations(entities[eid]):
                overlaps = (panes.min(axis=1) < b1 - 0.04) & (panes.max(axis=1) > b0 + 0.04)
                assert not overlaps.any(), f"{eid}: {overlaps.sum()} panes cross a sign board"


@pytest.mark.parametrize("recipe", CLAD)
def test_nothing_proud_of_the_face_covers_a_sign_board(recipe):
    """The doorway is the piece that can reach a board: it spans 0-2.2 m, which
    straddles the waist band, so it has to clear the board sideways."""
    world, fronts = _fronts(recipe)
    entities = {e.id: e for e in world.entities}
    for eid, meshes in fronts.items():
        entity = entities[eid]
        yaw = entity.pose[2]
        rot = np.array([[np.cos(-yaw), -np.sin(-yaw)], [np.sin(-yaw), np.cos(-yaw)]])
        xs = [p[0] for p in entity.local_polygon("visual")]
        x_face = max(xs)
        for b0, b1, half_w in sign_reservations(entity):
            for mesh in meshes:
                local = (mesh.vertices[:, :2] - np.array(entity.pose[:2])) @ rot.T
                z = mesh.vertices[:, 2] - entity.z_offset
                # Anything at or beyond the sign plane, inside the board's
                # height and inside its width, would hide the text.
                hit = (
                    (local[:, 0] > x_face + 0.015)
                    & (np.abs(local[:, 1]) < half_w)
                    & (z > b0)
                    & (z < b1)
                )
                assert not hit.any(), f"{eid}: geometry in front of a sign board"


@pytest.mark.parametrize("recipe", CLAD)
def test_facade_projection_is_bounded(recipe):
    """Facade detail must not grow the entity's apparent footprint. The robot
    plans against the collision polygon, which none of this appears in, so a
    canopy that reached far past the wall would be an obstacle the camera sees
    and the planner does not."""
    world, fronts = _fronts(recipe)
    entities = {e.id: e for e in world.entities}
    for eid, meshes in fronts.items():
        entity = entities[eid]
        allowed = Polygon(entity.local_polygon("collision")).buffer(MAX_PROJECTION)
        yaw = entity.pose[2]
        rot = np.array([[np.cos(-yaw), -np.sin(-yaw)], [np.sin(-yaw), np.cos(-yaw)]])
        for mesh in meshes:
            local = (mesh.vertices[:, :2] - np.array(entity.pose[:2])) @ rot.T
            worst = max(
                allowed.exterior.distance(Point(p)) if not allowed.covers(Point(p)) else 0.0
                for p in local
            )
            assert worst == 0.0, f"{eid}: facade reaches {worst:.2f} m past its footprint"


def test_a_narrow_shopfront_still_clears_its_own_sign():
    """Regression: the doorway used to sit at a fixed fraction of the frontage,
    which on a narrow store landed inside the centred waist board."""
    world = generate_world("mall", 0)
    store = next(e for e in world.entities if e.category == "store")
    narrow = store.__class__(
        **{
            **store.__dict__,
            "id": "store_narrow",
            "footprint": ((-3.0, -2.0), (3.0, -2.0), (3.0, 2.0), (-3.0, 2.0)),
        }
    )
    spec = facade_spec(narrow, 0)
    assert spec is not None
    meshes = facade_meshes(narrow, quality_preset("high"), seed=0)
    assert meshes
    half_w = sign_reservations(narrow)[0][2]
    for mesh in meshes:
        local = mesh.vertices[:, :2] - np.array(narrow.pose[:2])
        yaw = narrow.pose[2]
        rot = np.array([[np.cos(-yaw), -np.sin(-yaw)], [np.sin(-yaw), np.cos(-yaw)]])
        local = local @ rot.T
        z = mesh.vertices[:, 2]
        hit = (local[:, 0] > 2.0 + 0.015) & (np.abs(local[:, 1]) < half_w) & (z > 0.35) & (z < 0.90)
        assert not hit.any()


@pytest.mark.parametrize("band_lo,band_hi", [(0.35, 0.90), (1.20, 1.60), (2.60, 3.10)])
@pytest.mark.parametrize("z0,z1", [(0.2, 4.0), (0.5, 2.5), (1.0, 3.4)])
def test_frame_clearance_covers_the_window_frame(band_lo, band_hi, z0, z1):
    """`_free_band` has to clear the frame, not just the glass.

    `_glazed_band` draws its head and cill `FRAME_OVERHANG` *past* the band it
    is handed, so reserving only `BAND_MARGIN` puts the frame back on the sign
    the margin had just cleared. The general rule, rather than one worked
    example: whatever band comes back, growing it by the overhang must still
    leave `BAND_MARGIN` between the frame and the reserved board.

    Pinned directly because no shipped recipe can reach it -- the effect needs a
    frontage under ~4.2 m and the narrowest placed today is 5.90 m, so
    `test_a_narrow_shopfront_still_clears_its_own_sign` above cannot fire on it.
    """
    reserved = [(band_lo, band_hi, 1.0)]
    band = _free_band(z0, z1, reserved)
    if band is None:
        return  # the reservation ate the band; nothing is drawn at all
    frame_lo, frame_hi = band[0] - FRAME_OVERHANG, band[1] + FRAME_OVERHANG
    assert not (frame_lo < band_hi and frame_hi > band_lo), (
        f"frame [{frame_lo:.3f}, {frame_hi:.3f}] reaches the board [{band_lo}, {band_hi}]"
    )
    if (band[0], band[1]) == (z0, z1):
        # The reservation never overlapped the glass, so nothing was shrunk. The
        # frame may sit flush against such a board; the rule below is about the
        # bands `_free_band` did move, which is the whole of the claim.
        return
    gap = min(abs(frame_lo - band_hi), abs(band_lo - frame_hi))
    assert gap >= BAND_MARGIN - 1e-9, f"only {gap:.3f} m of margin, wanted {BAND_MARGIN}"
