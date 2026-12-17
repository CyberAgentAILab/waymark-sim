# SPDX-License-Identifier: Apache-2.0
"""Photo-texture manifest and material assembly.

These never need the downloaded images: every assertion is about the manifest,
the fallback path, or a synthesized map set.
"""

import numpy as np
import pytest
import trimesh
from PIL import Image

from waymark_sim.gen.catalog import default_catalog
from waymark_sim.gen.texture_assets import (
    MAP_ROLES,
    MapRef,
    TextureSpec,
    choose_texture,
    load_manifest,
    texture_manifest,
)
from waymark_sim.render.materials import (
    DEFAULT_FINISH,
    FINISH_BY_CATEGORY,
    finish,
    is_tinted,
    photo_material,
    procedural_material,
)

TINTED_CATEGORIES = {"vending_machine", "promo_bin", "kiosk", "flower_bed"}


def test_shipped_manifest_is_valid():
    manifest = load_manifest()
    assert manifest, "the shipped manifest should declare at least one slot"
    for slot, variants in manifest.items():
        assert variants, f"{slot} has no variants"
        for spec in variants:
            assert "color" in spec.maps
            assert set(spec.maps) <= set(MAP_ROLES)
            assert spec.license == "CC0-1.0"
            for ref in spec.maps.values():
                assert ref.sha256 and len(ref.sha256) == 64, f"{spec.ref}/{ref.role} unpinned"


def test_manifest_files_are_unique():
    files = [ref.file for v in texture_manifest().values() for s in v for ref in s.maps.values()]
    assert len(set(files)) == len(files)


@pytest.mark.parametrize("slot", ["floor/supermarket", "wall", "pillar", "path"])
def test_choose_texture_is_deterministic_and_spreads(slot):
    assert choose_texture(slot, "wall_n", 0) is choose_texture(slot, "wall_n", 0)
    picked = {choose_texture(slot, f"e_{i}", 0).key for i in range(30)}
    assert len(picked) == len(texture_manifest()[slot])


def test_variant_tile_m_overrides_the_slot_default(tmp_path):
    """Physical scale belongs to the photographed material, not the slot: a
    polished slab and a 200 mm tile both belong on a mall floor."""
    path = tmp_path / "manifest.yaml"
    path.write_text(
        "schema_version: 3\nslots:\n  wall:\n    tile_m: 2.5\n    variants:\n"
        "      - key: inherits\n        maps: {color: {file: a.jpg}}\n"
        "      - key: overrides\n        tile_m: 0.6\n        maps: {color: {file: b.jpg}}\n"
    )
    inherits, overrides = load_manifest(path)["wall"]
    assert inherits.tile_m == 2.5
    assert overrides.tile_m == 0.6


def test_unknown_slot_is_rejected(tmp_path):
    bad = tmp_path / "manifest.yaml"
    bad.write_text("schema_version: 2\nslots:\n  not_a_category:\n    variants: []\n")
    with pytest.raises(ValueError, match=r"not in landmarks\.yaml"):
        load_manifest(bad)


def test_recipe_slot_requires_a_catalog_category_base(tmp_path):
    """ "<category>/<recipe>" is legal; a refinement of a non-category is not."""
    good = tmp_path / "good.yaml"
    good.write_text(
        "schema_version: 3\nslots:\n  store/hospital:\n    variants:\n"
        "      - key: k\n        maps: {color: {file: a.jpg}}\n"
    )
    assert load_manifest(good)["store/hospital"]
    bad = tmp_path / "bad.yaml"
    bad.write_text("schema_version: 3\nslots:\n  not_a_category/hospital:\n    variants: []\n")
    with pytest.raises(ValueError, match=r"not in landmarks\.yaml"):
        load_manifest(bad)


def test_recipe_slot_wins_over_the_bare_category_for_its_recipe(tmp_path, monkeypatch):
    """A recipe with a refined slot resolves to it; every other recipe keeps
    drawing from the bare category's pool (no downloads needed: fake images)."""
    from waymark_sim.gen import texture_assets
    from waymark_sim.render.materials import photo_spec

    (tmp_path / "manifest.yaml").write_text(
        "schema_version: 3\nslots:\n"
        "  store:\n    variants:\n"
        "      - key: shared_a\n        maps: {color: {file: a.jpg}}\n"
        "      - key: shared_b\n        maps: {color: {file: b.jpg}}\n"
        "  store/hospital:\n    variants:\n"
        "      - key: clinical\n        maps: {color: {file: c.jpg}}\n"
    )
    for name in ("a.jpg", "b.jpg", "c.jpg"):
        (tmp_path / name).write_bytes(b"x")
    monkeypatch.setattr(texture_assets, "TEXTURES_DIR", tmp_path)
    monkeypatch.setattr(texture_assets, "MANIFEST_PATH", tmp_path / "manifest.yaml")
    texture_assets.texture_manifest.cache_clear()
    try:
        hospital = {photo_spec("store", f"e_{i}", 0, recipe="hospital").key for i in range(30)}
        assert hospital == {"clinical"}
        mall = {photo_spec("store", f"e_{i}", 0, recipe="mall").key for i in range(30)}
        assert mall == {"shared_a", "shared_b"}
    finally:
        texture_assets.texture_manifest.cache_clear()


def test_variant_without_a_colour_map_is_rejected(tmp_path):
    bad = tmp_path / "manifest.yaml"
    bad.write_text(
        "schema_version: 2\nslots:\n  wall:\n    variants:\n"
        "      - key: k\n        maps:\n          normal: {file: a.jpg}\n"
    )
    with pytest.raises(ValueError, match="colour map"):
        load_manifest(bad)


def test_every_catalog_category_has_a_finish():
    """A missing entry silently falls back to matte dielectric, which is wrong
    for anything metal."""
    missing = set(default_catalog().categories) - set(FINISH_BY_CATEGORY)
    assert not missing, f"no SurfaceFinish for {sorted(missing)}"
    assert finish("nonexistent") is DEFAULT_FINISH


def test_metal_categories_are_actually_metallic():
    for category in ("checkout", "atm", "cart_area"):
        assert finish(category).metallic > 0.5
    for category in ("wall", "pillar", "bench"):
        assert finish(category).metallic == 0.0


def test_tint_applies_exactly_to_the_categories_named_in_instructions():
    tinted = {c for c in default_catalog().categories if is_tinted(c)}
    assert tinted == TINTED_CATEGORIES


def _fake_spec(color_file: str = "missing.jpg", **kw) -> TextureSpec:
    return TextureSpec(
        key="k",
        slot="wall",
        source_url="",
        license="CC0-1.0",
        maps={"color": MapRef(role="color", file=color_file)},
        **kw,
    )


def test_no_material_ever_carries_a_metallic_roughness_texture():
    """pyrender reads mr.r as roughness and mr.g as metallic; the glTF spec and
    three.js read green and blue. No single packing satisfies both."""
    img = Image.fromarray(np.full((8, 8, 3), 128, dtype=np.uint8))
    for category in default_catalog().categories:
        assert procedural_material(img, category).metallicRoughnessTexture is None
        assert (
            photo_material(_fake_spec(), category, (1.0, 0.0, 0.0)).metallicRoughnessTexture is None
        )


def test_photo_material_tints_only_identity_bearing_categories():
    # trimesh stores baseColorFactor as uint8 RGBA, not the float we hand it.
    red = (1.0, 0.2, 0.2)
    tinted = photo_material(_fake_spec(), "vending_machine", red).baseColorFactor
    np.testing.assert_allclose(tinted[:3], (255, 51, 51), atol=1)
    plain = photo_material(_fake_spec(), "wall", red).baseColorFactor
    np.testing.assert_allclose(plain[:3], (255, 255, 255), atol=1)


def test_neutralized_photos_share_one_brightness_whatever_the_source(tmp_path):
    """The tint has to decide value as well as hue, or one palette colour comes
    out at as many brightnesses as the slot has variants -- and the instruction
    names that colour. Two very different photos must neutralize to the same
    mean, and to grey, so only `baseColorFactor` carries the colour."""
    grad = np.linspace(0.35, 1.0, 32)[None, :, None]
    means = []
    for name, rgb in (("dark.jpg", (70, 30, 25)), ("bright.jpg", (215, 205, 185))):
        src = tmp_path / name
        Image.fromarray((np.full((32, 32, 3), rgb) * grad).astype(np.uint8)).save(src)
        # MapRef.path is TEXTURES_DIR / file; an absolute `file` resolves to itself.
        material = photo_material(_fake_spec(str(src)), "promo_bin", (1.0, 0.2, 0.2))
        base = np.asarray(material.baseColorTexture)
        assert base.std(axis=2).max() == 0, f"{name}: hue survived neutralization"
        means.append(float(base.mean()))
    assert abs(means[0] - means[1]) < 3.0, means


def test_fast_downsamples_photo_maps_and_drops_relief(tmp_path):
    """`fast` exists to be cheap. The shipped floors are 2K, so without this the
    training path would upload full-resolution colour, normal and AO maps."""
    src = tmp_path / "big.jpg"
    Image.fromarray(np.full((1024, 1024, 3), 128, dtype=np.uint8)).save(src)
    spec = TextureSpec(
        key="k",
        slot="wall",
        source_url="",
        license="CC0-1.0",
        maps={role: MapRef(role=role, file=str(src)) for role in ("color", "normal", "ao")},
    )
    # MapRef.path is TEXTURES_DIR / file; an absolute `file` resolves to itself.
    high = photo_material(spec, "wall", None)
    assert high.baseColorTexture.size == (1024, 1024)
    assert high.normalTexture is not None and high.occlusionTexture is not None

    fast = photo_material(spec, "wall", None, max_px=512, pbr_maps=False)
    assert max(fast.baseColorTexture.size) == 512
    assert fast.normalTexture is None and fast.occlusionTexture is None


@pytest.mark.parametrize("recipe", ["supermarket", "mall", "plaza", "hospital", "restaurant"])
def test_no_mesh_in_any_recipe_carries_a_metallic_roughness_texture(recipe):
    """Stronger than the per-category check: walks every material that actually
    reaches the renderer, including the ground, architecture and sign boards."""
    from waymark_sim.gen.generate import generate_world
    from waymark_sim.render.mesh import ground_mesh, world_meshes

    meshes = [ground_mesh(generate_world(recipe, 0))]
    meshes += [m for group in world_meshes(generate_world(recipe, 0)).values() for m in group]
    for mesh in meshes:
        material = getattr(mesh.visual, "material", None)
        assert getattr(material, "metallicRoughnessTexture", None) is None


@pytest.mark.parametrize("recipe", ["supermarket", "mall", "plaza", "hospital", "restaurant"])
def test_every_slot_falls_back_when_nothing_is_downloaded(recipe, tmp_path, monkeypatch):
    """A fresh clone has no images and no network. Every surface must still
    build a material from its procedural generator."""
    from waymark_sim.gen import texture_assets
    from waymark_sim.gen.generate import generate_world
    from waymark_sim.render.mesh import ground_mesh, world_meshes

    monkeypatch.setattr(texture_assets, "TEXTURES_DIR", tmp_path)
    world = generate_world(recipe, 0)
    groups = world_meshes(world)
    assert ground_mesh(world).visual.material is not None
    for key, group in groups.items():
        for mesh in group:
            material = getattr(mesh.visual, "material", None)
            assert material is not None or mesh.visual.face_colors is not None, key


def _textured_box() -> trimesh.Trimesh:
    img = Image.fromarray(np.full((8, 8, 3), 128, dtype=np.uint8))
    mesh = trimesh.creation.box(extents=[1, 1, 1])
    mesh.visual = trimesh.visual.TextureVisuals(
        uv=np.zeros((len(mesh.vertices), 2)),
        material=trimesh.visual.material.PBRMaterial(
            baseColorTexture=img, normalTexture=img, occlusionTexture=img
        ),
    )
    return mesh


def test_pbr_maps_survive_a_glb_round_trip(tmp_path):
    """The viser mirror ships materials through a GLB blob; the normal map is
    only worth authoring if it arrives intact. The occlusion map takes the same
    path and is dropped one step earlier on purpose -- see below."""
    mesh = _textured_box()
    scene = trimesh.Scene()
    scene.add_geometry(mesh, node_name="m", geom_name="m")
    reloaded = trimesh.load(
        trimesh.util.wrap_as_stream(scene.export(file_type="glb")), file_type="glb"
    )
    material = next(iter(reloaded.geometry.values())).visual.material
    assert material.baseColorTexture is not None
    assert material.normalTexture is not None
    assert material.occlusionTexture is not None


def test_the_browser_payload_drops_occlusion_maps():
    """three.js skips a mesh carrying an occlusion map while a shadow-casting
    directional light is in the scene, so those entities rendered as nothing in
    the viewer. Only the AO map goes: the normal map is the reason the browser
    gets a material-preserving GLB at all, and the offscreen render -- the one
    AO measurably changes -- never sees this path."""
    from waymark_sim.viz.viser_app import drop_occlusion_maps, partition_world_meshes

    plain = trimesh.creation.box(extents=[1, 1, 1])
    prisms, assets = partition_world_meshes([_textured_box(), plain])
    assert len(prisms) == 1 and len(assets) == 1
    drop_occlusion_maps(assets)
    material = assets[0].visual.material
    assert material.occlusionTexture is None
    assert material.normalTexture is not None and material.baseColorTexture is not None


@pytest.mark.parametrize("recipe", ["supermarket", "mall", "plaza"])
def test_browser_payload_carries_no_occlusion_map(recipe):
    """The ground was the call site that got missed: it is uploaded separately
    from the entity GLB but along the same path, and every floor photo ships an
    AO map, so whole recipes rendered with no floor at all. Assembling the
    payload in one function is what makes this checkable per recipe.

    Scoped to `browser_payload`, which is the world geometry. The viewer's
    other uploads -- the robot GLB and the goal cylinder -- are built from
    scalar-coloured materials with no image maps at all, so they cannot trip
    this; anything textured added later belongs in `browser_payload`."""
    from waymark_sim.gen.generate import generate_world
    from waymark_sim.viz.viser_app import browser_payload

    ground, prisms, assets = browser_payload(generate_world(recipe, 0))
    for mesh in [ground, *prisms, *assets]:
        material = getattr(mesh.visual, "material", None)
        assert getattr(material, "occlusionTexture", None) is None
