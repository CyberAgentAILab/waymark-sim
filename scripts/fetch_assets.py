# SPDX-License-Identifier: Apache-2.0
"""Download CC0 mesh assets listed in assets/meshes/manifest.yaml.

Each entry is downloaded (zip member or direct file), loaded with trimesh and
re-exported as a single self-contained GLB — one uniform runtime format no
matter the upstream packaging. Existing normalized GLBs are reused unless
`--force` is given. Downloads are checked against their pinned source hashes.
The large tree scans are downloaded only with `--only tree`.

Usage: pixi run fetch-assets [--only CATEGORY] [--force] [--update-hashes]
"""

from __future__ import annotations

import argparse
import hashlib
import io
import sys
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

import numpy as np
import trimesh

from _fetch_common import download, verify_source_sha256
from waymark_sim.gen.mesh_assets import MANIFEST_PATH, AssetSpec, load_manifest

LARGE_MESH_CATEGORY = "tree"


def _load_scene(spec: AssetSpec, cache: dict[str, bytes]) -> trimesh.Scene:
    """Load the source model.

    Three source shapes, all normalized to GLB afterwards:
    - `files`: multi-file glTF (Poly Haven) — main .gltf at source.url plus
      (relative path -> url) siblings, downloaded into one temp dir.
    - `member`: a model inside a zip. Extract the member's parent directory
      so relative references to external textures still resolve.
    - plain url: single self-contained file.
    """
    if spec.source_files:
        with tempfile.TemporaryDirectory() as tmp:
            main = Path(tmp) / Path(spec.source_url.split("?")[0]).name
            main.write_bytes(download(spec.source_url, cache))
            for rel, url in spec.source_files:
                dest = Path(tmp) / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(download(url, cache))
            return trimesh.load(main, force="scene")
    data = download(spec.source_url, cache)
    if spec.source_member:
        with tempfile.TemporaryDirectory() as tmp:
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                member_dir = PurePosixPath(spec.source_member).parent
                for name in zf.namelist():
                    if PurePosixPath(name).is_relative_to(member_dir):
                        zf.extract(name, tmp)
            return trimesh.load(Path(tmp) / spec.source_member, force="scene")
    file_type = Path(spec.source_url.split("?")[0]).suffix.lstrip(".").lower() or "glb"
    return trimesh.load(io.BytesIO(data), file_type=file_type, force="scene")


def _source_sha256(spec: AssetSpec, cache: dict[str, bytes]) -> str:
    """Hash of the downloaded source bytes. Unlike the normalized GLB (whose
    bytes vary by trimesh/PIL/zlib across platforms), the source is identical
    everywhere, so this pin stays valid on every OS. Order is fixed: the main
    URL then each source_files sibling (already sorted in AssetSpec)."""
    digest = hashlib.sha256()
    digest.update(download(spec.source_url, cache))
    for _, url in spec.source_files:
        digest.update(download(url, cache))
    return digest.hexdigest()


# Triangle budget per asset. Generous enough that a photoscan keeps its
# silhouette and its surface detail at observation resolution, small enough
# that a plaza with eight trees stays inside the frame budget.
MAX_ASSET_TRIS = 120_000
MIN_FACES_TO_SIMPLIFY = 64
MIN_SIMPLIFIED_FACES = 32


def _simplify(geom, target_faces: int):
    """Decimate one mesh, carrying its UVs and material across.

    `Trimesh.simplify_quadric_decimation` returns `ColorVisuals`: it collapses
    edges without touching the vertex attributes, so the UVs and the PBR
    material are silently dropped and the asset renders flat grey. That is not
    a hypothetical -- it is what shipped, and it hit every asset over the budget
    at once, which meant one plant and *all five* trees.

    `fast_simplification` exposes the collapse list, and replaying it yields an
    old-vertex -> new-vertex map. A collapse keeps one endpoint, so taking the
    surviving vertex's UV is the correct remap rather than an approximation.

    Cost: this is **two passes** over the source mesh, and the package offers no
    single-pass way to get the mapping (`simplify` / `replay_simplification` are
    the whole API). Measured on `pine_tree_01`'s 17.2 M triangles that is upwards
    of 20 minutes at ~8 GB of RSS. It is a one-time, opt-in fetch and correctness
    beats speed here -- a materialless photoscan renders flat grey -- but the
    largest scans are genuinely slow, which is why `_decimate` announces itself
    before starting.
    """
    import fast_simplification

    vertices = np.asarray(geom.vertices, dtype=np.float32)
    faces = np.asarray(geom.faces, dtype=np.int32)
    points, new_faces, collapses = fast_simplification.simplify(
        vertices, faces, target_count=target_faces, return_collapses=True
    )
    uv = getattr(geom.visual, "uv", None)
    material = getattr(geom.visual, "material", None)
    if uv is None or material is None:
        return trimesh.Trimesh(vertices=points, faces=new_faces, process=False)
    _, _, mapping = fast_simplification.replay_simplification(vertices, faces, collapses)
    mapping = np.asarray(mapping)
    kept = mapping >= 0
    new_uv = np.zeros((len(points), 2), dtype=np.float64)
    new_uv[mapping[kept]] = np.asarray(uv)[: len(mapping)][kept]
    return trimesh.Trimesh(
        vertices=points,
        faces=new_faces,
        visual=trimesh.visual.TextureVisuals(uv=new_uv, material=material),
        process=False,
    )


def _decimation_targets(scene: trimesh.Scene, total: int) -> dict[str, int]:
    candidates = {
        name: geom
        for name, geom in scene.geometry.items()
        if hasattr(geom, "faces") and len(geom.faces) >= MIN_FACES_TO_SIMPLIFY
    }
    reducible_faces = sum(len(mesh.faces) - MIN_SIMPLIFIED_FACES for mesh in candidates.values())
    fixed_faces = total - reducible_faces
    if fixed_faces > MAX_ASSET_TRIS:
        raise ValueError(f"mesh cannot fit the {MAX_ASSET_TRIS:,}-triangle budget")
    ratio = (MAX_ASSET_TRIS - fixed_faces) / reducible_faces
    return {
        name: MIN_SIMPLIFIED_FACES + int((len(mesh.faces) - MIN_SIMPLIFIED_FACES) * ratio)
        for name, mesh in candidates.items()
    }


def _decimate(spec: AssetSpec, scene) -> None:
    """Cap an asset's triangle count in place.

    Poly Haven's glTF `include` list serves the geometry `.bin` from its
    highest-resolution folder no matter which texture resolution you ask for,
    and nothing in the API offers a lower-poly variant. Measured on the shipped
    set: `pine_tree_01` arrived as 17.2 million triangles in a 779 MB GLB, and
    the plaza plants eight of them -- for objects a few dozen pixels tall in a
    320x240 observation.

    Decimating at fetch time rather than at load time means the cost is paid
    once, the repository stays a sane size, and `source_sha256` still means what
    it says: it pins the bytes we downloaded, not the normalized GLB, so
    changing this budget never invalidates a pin.
    """
    total = sum(len(g.faces) for g in scene.geometry.values() if hasattr(g, "faces"))
    if total <= MAX_ASSET_TRIS:
        return
    # Announced before the work, not after: `_simplify` runs two passes over the
    # source mesh, so `pine_tree_01`'s 17.2 M triangles hold the process for tens
    # of minutes at several GB of RSS. Printing only the result makes that look
    # like a hang.
    print(f"  decimating {spec.ref}: {total:,} tris -> ~{MAX_ASSET_TRIS:,} (slow for large scans)")
    for name, target_faces in _decimation_targets(scene, total).items():
        try:
            scene.geometry[name] = _simplify(scene.geometry[name], target_faces)
        except ImportError as error:
            raise RuntimeError("install fast-simplification to fetch oversized meshes") from error
    after = sum(len(g.faces) for g in scene.geometry.values() if hasattr(g, "faces"))
    if after > MAX_ASSET_TRIS:
        raise ValueError(f"mesh still exceeds the {MAX_ASSET_TRIS:,}-triangle budget: {after:,}")
    textured = sum(
        1 for g in scene.geometry.values() if getattr(g.visual, "material", None) is not None
    )
    print(
        f"  decimated {spec.ref}: {total:,} -> {after:,} tris "
        f"({textured}/{len(scene.geometry)} still textured)"
    )


def fetch(
    spec: AssetSpec, cache: dict[str, bytes], force: bool, *, update_hashes: bool = False
) -> str | None:
    """Fetch + normalize one asset. Returns the source sha256 when (re)fetched,
    or None if the GLB already exists (idempotent skip).

    Idempotency is by file existence: the normalized GLB is not bit-reproducible
    across platforms, so its hash cannot gate the skip. On (re)fetch the
    downloaded source is verified before it is parsed or the output is replaced."""
    target = spec.path
    if not force and target.exists():
        print(f"  up to date: {spec.ref}")
        return None
    digest = _source_sha256(spec, cache)
    verify_source_sha256(spec.source_sha256, digest, update_hashes=update_hashes)
    scene = _load_scene(spec, cache)
    if not scene.geometry:
        raise RuntimeError(f"{spec.ref}: loaded scene has no geometry")
    _decimate(spec, scene)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".glb.tmp")
    tmp.write_bytes(scene.export(file_type="glb"))
    trimesh.load(tmp, file_type="glb", force="scene")  # validate round-trip
    tmp.replace(target)
    print(f"  wrote {spec.file} source_sha256={digest[:12]}…")
    return digest


def update_manifest_hashes(hashes: dict[str, str]) -> None:
    """Rewrite source_sha256 lines in place, preserving manifest formatting."""
    import re

    text = MANIFEST_PATH.read_text()
    current: str | None = None
    out = []
    for line in text.splitlines(keepends=True):
        m = re.match(r"\s+- key: (\S+)", line)
        if m:
            current = m.group(1)
        m = re.match(r"(\s+)source_sha256:", line)
        if m and current is not None:
            for ref, digest in hashes.items():
                if ref.endswith(f"/{current}"):
                    line = f"{m.group(1)}source_sha256: {digest}\n"
        out.append(line)
    MANIFEST_PATH.write_text("".join(out))
    print(f"updated {len(hashes)} source_sha256 entries in {MANIFEST_PATH}")


def main() -> None:
    # Python block-buffers stdout when it is a pipe rather than a tty, so under
    # `pixi run fetch-assets > log` every line below sits in the buffer until the
    # run ends. That is not cosmetic here: one asset can hold the process for
    # tens of minutes (see `_decimate`), and a long task that prints nothing is
    # indistinguishable from a hung one.
    sys.stdout.reconfigure(line_buffering=True)
    argv = [a for a in sys.argv[1:] if a != "--"]
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", default=None, help="restrict to one category; tree is opt-in")
    parser.add_argument("--force", action="store_true", help="re-download even if the GLB exists")
    parser.add_argument(
        "--update-hashes",
        action="store_true",
        help="write source_sha256 values into the manifest (use with --force)",
    )
    args = parser.parse_args(argv)

    manifest = load_manifest()
    if not manifest:
        sys.exit(f"no manifest at {MANIFEST_PATH}")

    new_hashes: dict[str, str] = {}
    failures: list[str] = []
    for category, specs in manifest.items():
        if args.only and category != args.only:
            continue
        if args.only is None and category == LARGE_MESH_CATEGORY:
            print("tree: skipped by default; run with --only tree to fetch the large scans")
            continue
        print(f"{category}:")
        for spec in specs:
            try:
                # Keep source bytes only until this asset has been normalized.
                digest = fetch(spec, {}, args.force, update_hashes=args.update_hashes)
                if digest:
                    new_hashes[spec.ref] = digest
            except Exception as e:
                failures.append(f"{spec.ref}: {e}")
                print(f"  FAILED {spec.ref}: {e}")

    if args.update_hashes and new_hashes:
        update_manifest_hashes(new_hashes)

    if failures:
        sys.exit(f"{len(failures)} asset(s) failed: {failures}")
    print("all assets ready")


if __name__ == "__main__":
    main()
