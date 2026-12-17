# SPDX-License-Identifier: Apache-2.0
import hashlib
import io
import sys
import zipfile
from pathlib import Path

import pytest
import trimesh

from waymark_sim.gen import mesh_assets, texture_assets

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import fetch_assets
import fetch_textures


def test_mesh_fetch_verifies_before_parsing_or_replacing(tmp_path, monkeypatch):
    monkeypatch.setattr(mesh_assets, "MESHES_DIR", tmp_path)
    spec = mesh_assets.AssetSpec(
        key="fixture",
        category="plant",
        file="fixture.glb",
        source_url="https://example.invalid/fixture.glb",
        license="CC0-1.0",
        source_sha256=hashlib.sha256(b"pinned source").hexdigest(),
    )
    spec.path.write_bytes(b"existing output")
    cache = {spec.source_url: b"changed source"}

    with pytest.raises(ValueError, match="source SHA-256 mismatch"):
        fetch_assets.fetch(spec, cache, force=True)
    assert spec.path.read_bytes() == b"existing output"

    source_bytes = trimesh.creation.box().export(file_type="glb")
    cache[spec.source_url] = source_bytes
    assert fetch_assets.fetch(spec, cache, force=True, update_hashes=True) == (
        hashlib.sha256(source_bytes).hexdigest()
    )
    assert isinstance(trimesh.load(spec.path, force="scene"), trimesh.Scene)


@pytest.mark.parametrize(
    ("member", "expected"),
    [
        ("model.glb", {"model.glb", "textures/material.jpg", "models2/other.glb"}),
        ("models/model.glb", {"models/model.glb", "models/textures/material.jpg"}),
    ],
)
def test_zip_extracts_only_the_models_subtree(member, expected, monkeypatch):
    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, "w") as archive:
        for name in expected | {"models2/other.glb"}:
            archive.writestr(name, b"fixture")
    spec = mesh_assets.AssetSpec(
        "fixture", "plant", "fixture.glb", "fixture.zip", "CC0-1.0", source_member=member
    )

    def check_extracted(path, **kwargs):
        assert path.is_file()
        root = path.parents[len(Path(member).parts) - 1]
        files = {item.relative_to(root).as_posix() for item in root.rglob("*") if item.is_file()}
        assert files == expected

    monkeypatch.setattr(fetch_assets.trimesh, "load", check_extracted)
    fetch_assets._load_scene(spec, {spec.source_url: zip_buffer.getvalue()})


def test_mesh_fetch_preserves_old_glb_when_decimation_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(mesh_assets, "MESHES_DIR", tmp_path)
    spec = mesh_assets.AssetSpec("fixture", "plant", "fixture.glb", "fixture.glb", "CC0-1.0")
    spec.path.write_bytes(b"existing output")
    source = trimesh.Scene(trimesh.creation.icosphere(subdivisions=1)).export(file_type="glb")
    monkeypatch.setattr(fetch_assets, "MAX_ASSET_TRIS", 64)

    def fail_simplification(mesh, target):
        raise ValueError("backend failed")

    monkeypatch.setattr(fetch_assets, "_simplify", fail_simplification)
    with pytest.raises(ValueError, match="backend failed"):
        fetch_assets.fetch(spec, {spec.source_url: source}, force=True, update_hashes=True)
    assert spec.path.read_bytes() == b"existing output"


def test_texture_fetch_keeps_old_file_until_update_is_requested(tmp_path, monkeypatch):
    monkeypatch.setattr(texture_assets, "TEXTURES_DIR", tmp_path)
    monkeypatch.setattr(fetch_textures, "TEXTURES_DIR", tmp_path)
    spec = texture_assets.TextureSpec("fixture", "floor/fixture", "fixture.png", "CC0-1.0")
    ref = texture_assets.MapRef(
        "color", "fixture.png", sha256=hashlib.sha256(b"pinned").hexdigest()
    )
    ref.path.write_bytes(b"existing output")
    source_bytes = b"changed source"
    cache = {spec.source_url: source_bytes}

    with pytest.raises(ValueError, match="source SHA-256 mismatch"):
        fetch_textures.fetch_map(spec, ref, cache, force=True)
    assert ref.path.read_bytes() == b"existing output"

    assert fetch_textures.fetch_map(spec, ref, cache, force=True, update_hashes=True) == (
        ref.file,
        hashlib.sha256(source_bytes).hexdigest(),
    )
    assert ref.path.read_bytes() == source_bytes


@pytest.mark.parametrize(
    ("arguments", "expected_category"), [([], "plant"), (["--only", "tree"], "tree")]
)
def test_tree_download_is_opt_in(monkeypatch, arguments, expected_category):
    manifest = {
        category: [
            mesh_assets.AssetSpec(category, category, f"{category}.glb", "fixture.glb", "CC0-1.0")
        ]
        for category in ("plant", "tree")
    }
    selected_categories: list[str] = []

    def record_fetch(spec, _cache, _force, *, update_hashes):
        selected_categories.append(spec.category)

    monkeypatch.setattr(fetch_assets, "load_manifest", lambda: manifest)
    monkeypatch.setattr(fetch_assets, "fetch", record_fetch)
    monkeypatch.setattr(sys, "argv", ["fetch_assets.py", *arguments])
    fetch_assets.main()
    assert selected_categories == [expected_category]
